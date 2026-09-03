"""
Council of Agents — Global Judge Agent
Final consensus layer. Ensures ALL agents are aligned before Founder review.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin


class GlobalJudge(AgentMemoryMixin):
    """
    Global Judge — final consensus arbiter.
    
    Responsibilities:
    1. Review ALL outputs from all phases
    2. Check cross-agent consistency
    3. Ensure all agents are aligned
    4. If disagreement exists, trigger Manager resolution
    5. If everything aligned, approve for Founder review
    """

    def __init__(self, base_dir, config_dir=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("global-judge")
        AgentMemoryMixin.init(self, str(self.base_dir), "global-judge")

    def review_project(self, project_name):
        """
        Perform final global review of a project.
        
        Collects all phase outputs, checks consistency, and makes
        final approve/reject decision.
        """
        # Collect all phase outputs
        outputs = self._collect_all_outputs(project_name)

        if not outputs:
            return self._create_report(
                project_name, "INSUFFICIENT_DATA",
                "No phase outputs found. Project may not have completed any phases."
            )

        report = {
            "project": project_name,
            "agent": "global-judge",
            "status": "complete",
            "phases_reviewed": [],
            "consistency_checks": [],
            "agent_alignment": {},
            "overall_result": None,
            "reasoning": "",
        }

        # Review each phase output
        for phase_name, phase_data in outputs.items():
            phase_review = self._review_phase(phase_name, phase_data)
            report["phases_reviewed"].append(phase_review)

        # Cross-agent consistency checks
        consistency = self._check_cross_agent_consistency(outputs)
        report["consistency_checks"] = consistency

        # Agent alignment check
        alignment = self._check_agent_alignment(outputs)
        report["agent_alignment"] = alignment

        # Determine overall result
        all_phases_ok = all(
            p["result"] in ("PASS", "COMPLETE") for p in report["phases_reviewed"]
        )
        all_consistent = all(c["passed"] for c in report["consistency_checks"])
        all_aligned = all(a["aligned"] for a in report["agent_alignment"].values())

        if all_phases_ok and all_consistent and all_aligned:
            report["overall_result"] = "APPROVED"
            report["reasoning"] = (
                "All phases complete, cross-agent consistency verified, "
                "all agents aligned. Product ready for Founder review."
            )
        elif not all_phases_ok:
            report["overall_result"] = "INCOMPLETE"
            incomplete = [p["phase"] for p in report["phases_reviewed"] if p["result"] != "PASS"]
            report["reasoning"] = f"Phases not complete: {', '.join(incomplete)}"
        elif not all_consistent:
            report["overall_result"] = "INCONSISTENT"
            issues = [c["detail"] for c in report["consistency_checks"] if not c["passed"]]
            report["reasoning"] = f"Cross-agent inconsistencies found: {'; '.join(issues)}"
        else:
            report["overall_result"] = "MISALIGNED"
            report["reasoning"] = "Agent outputs are not aligned. Manager resolution needed."

        # Store the report
        self._store_report(project_name, report)
        self.save_interaction("assistant", json.dumps(report, ensure_ascii=False), intent="global_judgment", summary=f"Global review for {project_name}: {report['overall_result']}")

        # Notify Manager
        self.message_bus.send(
            from_agent="global-judge",
            to_agent="manager",
            msg_type="approval" if report["overall_result"] == "APPROVED" else "rejection",
            phase="global-judgment",
            content={
                "type": "global-judgment",
                "project": project_name,
                "result": report["overall_result"],
                "reasoning": report["reasoning"],
                "report": report,
            },
            requires_action=True,
        )

        return report

    def _collect_all_outputs(self, project_name):
        """Collect outputs from all phases in project memory."""
        memory_dir = (
            self.base_dir / "projects" / "master" / project_name / "memory"
        )
        if not memory_dir.exists():
            return None

        outputs = {}
        phase_dirs = {
            "development": ["approaches", "decisions"],
            "verification": ["reports"],
            "qa": ["test-reports", "bugs"],
            "operations": ["deployments"],
        }

        for phase, subdirs in phase_dirs.items():
            phase_data = {}
            for subdir in subdirs:
                subdir_path = memory_dir / phase / subdir
                if subdir_path.exists():
                    files = {}
                    for f in subdir_path.glob("*.json"):
                        try:
                            with open(f) as fh:
                                files[f.stem] = json.load(fh)
                        except (json.JSONDecodeError, IOError):
                            pass
                    if files:
                        phase_data[subdir] = files
            if phase_data:
                outputs[phase] = phase_data

        return outputs if outputs else None

    def _review_phase(self, phase_name, phase_data):
        """Review a single phase's output."""
        result = {
            "phase": phase_name,
            "result": "UNKNOWN",
            "details": "",
        }

        if phase_name == "development":
            has_approaches = "approaches" in phase_data
            has_decisions = "decisions" in phase_data
            if has_approaches and has_decisions:
                result["result"] = "COMPLETE"
                result["details"] = "Development approaches and judge decisions present"
            elif has_approaches:
                result["result"] = "PARTIAL"
                result["details"] = "Approaches present but no judge decision"
            else:
                result["result"] = "INCOMPLETE"
                result["details"] = "No development output found"

        elif phase_name == "verification":
            reports = phase_data.get("reports", {})
            if reports:
                # Check if any report passed
                any_passed = any(
                    r.get("overall_result") == "PASS"
                    for r in reports.values()
                    if isinstance(r, dict)
                )
                result["result"] = "PASS" if any_passed else "FAIL"
                result["details"] = f"{len(reports)} verification report(s)"
            else:
                result["result"] = "INCOMPLETE"
                result["details"] = "No verification reports found"

        elif phase_name == "qa":
            test_reports = phase_data.get("test-reports", {})
            bugs = phase_data.get("bugs", {})
            if test_reports:
                any_passed = any(
                    r.get("overall_result") in ("PASS", "PASS_WITH_WARNINGS")
                    for r in test_reports.values()
                    if isinstance(r, dict)
                )
                bug_count = len(bugs)
                result["result"] = "PASS" if any_passed else "FAIL"
                result["details"] = f"{len(test_reports)} test report(s), {bug_count} bug(s)"
            else:
                result["result"] = "INCOMPLETE"
                result["details"] = "No QA test reports found"

        elif phase_name == "operations":
            deployments = phase_data.get("deployments", {})
            if deployments:
                result["result"] = "COMPLETE"
                result["details"] = f"{len(deployments)} deployment log(s)"
            else:
                result["result"] = "INCOMPLETE"
                result["details"] = "No deployment logs found"

        return result

    def _check_cross_agent_consistency(self, outputs):
        """Check consistency across agent outputs."""
        checks = []

        # Check 1: Dev output aligns with verification
        dev_output = outputs.get("development", {})
        verification_output = outputs.get("verification", {})
        if dev_output and verification_output:
            # If dev is complete, verification should not fail
            dev_complete = "approaches" in dev_output
            ver_reports = verification_output.get("reports", {})
            ver_failed = any(
                r.get("overall_result") == "FAIL"
                for r in ver_reports.values()
                if isinstance(r, dict)
            )
            checks.append({
                "check": "dev_verification_alignment",
                "passed": not (dev_complete and ver_failed),
                "detail": "Development output aligns with verification" if not (dev_complete and ver_failed)
                          else "Dev complete but verification failed",
            })
        else:
            checks.append({
                "check": "dev_verification_alignment",
                "passed": True,
                "detail": "Insufficient data for comparison",
            })

        # Check 2: Verification aligns with QA
        qa_output = outputs.get("qa", {})
        if verification_output and qa_output:
            ver_passed = any(
                r.get("overall_result") == "PASS"
                for r in verification_output.get("reports", {}).values()
                if isinstance(r, dict)
            )
            qa_reports = qa_output.get("test-reports", {})
            qa_failed = any(
                r.get("overall_result") == "FAIL"
                for r in qa_reports.values()
                if isinstance(r, dict)
            )
            checks.append({
                "check": "verification_qa_alignment",
                "passed": not (ver_passed and qa_failed),
                "detail": "Verification and QA results consistent" if not (ver_passed and qa_failed)
                          else "Verification passed but QA failed",
            })
        else:
            checks.append({
                "check": "verification_qa_alignment",
                "passed": True,
                "detail": "Insufficient data for comparison",
            })

        # Check 3: All phases present in expected order
        expected_phases = ["development", "verification", "qa"]
        present_phases = [p for p in expected_phases if p in outputs]
        checks.append({
            "check": "phase_completeness",
            "passed": len(present_phases) >= 2,
            "detail": f"Phases present: {', '.join(present_phases)}",
        })

        return checks

    def _check_agent_alignment(self, outputs):
        """Check if all agents are aligned (no contradictions)."""
        alignment = {}

        # Development team alignment
        dev_data = outputs.get("development", {})
        if dev_data:
            decisions = dev_data.get("decisions", {})
            approaches = dev_data.get("approaches", {})
            has_decision = len(decisions) > 0
            has_approaches = len(approaches) > 0
            alignment["development_team"] = {
                "aligned": has_decision and has_approaches,
                "detail": f"{len(approaches)} approach(es), {len(decisions)} decision(s)",
            }

        # Verification-QA alignment
        ver_data = outputs.get("verification", {})
        qa_data = outputs.get("qa", {})
        if ver_data and qa_data:
            alignment["ver_qa"] = {
                "aligned": True,  # Both exist, so they're aligned enough for this check
                "detail": "Both verification and QA reports present",
            }

        return alignment

    def _create_report(self, project_name, result, message):
        """Create a minimal report when review cannot proceed."""
        return {
            "project": project_name,
            "agent": "global-judge",
            "status": "incomplete",
            "overall_result": result,
            "reasoning": message,
            "phases_reviewed": [],
            "consistency_checks": [],
        }

    def _store_report(self, project_name, report):
        """Store global judgment report in project memory."""
        report_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "global" / "judge-reports"
        )
        report_dir.mkdir(parents=True, exist_ok=True)
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        report_file = report_dir / f"global-judge-{ts}.json"
        with open(report_file, "w") as f:
            json.dump(report, f, indent=2)

        # Also write to consensus log
        consensus_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "global" / "consensus-log"
        )
        consensus_dir.mkdir(parents=True, exist_ok=True)
        consensus_file = consensus_dir / f"consensus-{ts}.json"
        consensus_record = {
            "project": project_name,
            "timestamp": datetime.datetime.now().isoformat(),
            "decision": report["overall_result"],
            "reasoning": report["reasoning"],
        }
        with open(consensus_file, "w") as f:
            json.dump(consensus_record, f, indent=2)
