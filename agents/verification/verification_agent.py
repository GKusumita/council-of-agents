"""
Council of Agents — Validation Agent
Validates that the RIGHT product is being built.
Checks alignment with client requirements, identifies gaps and misalignments.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin


class ValidationAgent(AgentMemoryMixin):
    """
    Verification Agent — "Are we building the RIGHT product?"
    
    Responsibilities:
    1. Read client requirements from project memory
    2. Review development output against requirements
    3. Check alignment with project goals
    4. Identify gaps and misalignments
    5. Produce verification report
    """

    def __init__(self, base_dir, config_dir=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("verification")
        AgentMemoryMixin.init(self, str(self.base_dir), "verification")

    def verify_project(self, project_name, requirements=None, dev_output=None):
        """
        Verify the project output against requirements.
        
        Loads from project memory if requirements/dev_output not provided.
        Returns a structured verification report.
        """
        # Load requirements from project memory if not provided
        if requirements is None:
            requirements = self._load_requirements(project_name)

        # Load development output if not provided
        if dev_output is None:
            dev_output = self._load_dev_output(project_name)

        if not requirements:
            return self._create_report(
                project_name, "FAIL",
                "No requirements found for project. Cannot verify."
            )

        if not dev_output:
            return self._create_report(
                project_name, "FAIL",
                "No development output found for project. Cannot verify."
            )

        # Build the verification report
        report = {
            "project": project_name,
            "agent": "verification",
            "status": "pending",
            "checks": [],
            "overall_result": None,
            "gaps": [],
            "recommendations": [],
        }

        # Check 1: Requirements coverage
        req_check = self._check_requirements_coverage(requirements, dev_output)
        report["checks"].append(req_check)

        # Check 2: Goal alignment
        goal_check = self._check_goal_alignment(project_name, dev_output)
        report["checks"].append(goal_check)

        # Check 3: Completeness
        completeness_check = self._check_completeness(requirements, dev_output)
        report["checks"].append(completeness_check)

        # Determine overall result
        all_passed = all(c["result"] == "PASS" for c in report["checks"])
        any_critical = any(c["result"] == "FAIL" for c in report["checks"])

        if any_critical:
            report["overall_result"] = "FAIL"
        elif all_passed:
            report["overall_result"] = "PASS"
        else:
            report["overall_result"] = "NEEDS_REVIEW"

        report["status"] = "complete"

        # Store the report
        self._store_report(project_name, report)
        self.save_interaction("assistant", json.dumps(report, ensure_ascii=False), intent="verification", summary=f"Verified {project_name}: {report['overall_result']}")

        # Notify Manager via message bus
        self.message_bus.send(
            from_agent="verification",
            to_agent="manager",
            msg_type="verification-request",
            phase="verification",
            content={
                "type": "verification-report",
                "project": project_name,
                "result": report["overall_result"],
                "report": report,
            },
            requires_action=True,
        )

        return report

    def _load_requirements(self, project_name):
        """Load project requirements from project memory."""
        req_path = (
            self.base_dir / "projects" / "master" / project_name
            / "requirements.md"
        )
        if req_path.exists():
            return req_path.read_text()
        return ""

    def _load_dev_output(self, project_name):
        """Load development output from project memory."""
        approaches_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "development" / "approaches"
        )
        output = {}
        if approaches_dir.exists():
            for f in approaches_dir.glob("*.json"):
                try:
                    with open(f) as fh:
                        output[f.stem] = json.load(fh)
                except (json.JSONDecodeError, IOError):
                    pass
        return output

    def _check_requirements_coverage(self, requirements, dev_output):
        """Check if all requirements are covered in the development output."""
        req_lower = requirements.lower()
        dev_text = json.dumps(dev_output).lower() if dev_output else ""

        # Extract key requirement terms (simple keyword matching)
        key_terms = []
        for line in requirements.split("\n"):
            line = line.strip()
            if line and not line.startswith("#") and len(line) > 10:
                # Use first few words as a key term
                words = line.split()[:4]
                key_terms.append(" ".join(words).lower())

        covered = []
        missing = []
        for term in key_terms[:10]:  # Check top 10 requirement lines
            if term in dev_text:
                covered.append(term)
            else:
                missing.append(term)

        coverage_pct = (len(covered) / len(key_terms) * 100) if key_terms else 100

        result = {
            "criterion": "Requirements Coverage",
            "result": "PASS" if coverage_pct >= 70 else "FAIL" if coverage_pct < 40 else "NEEDS_REVIEW",
            "details": f"{len(covered)}/{len(key_terms)} requirements covered ({coverage_pct:.0f}%)",
            "covered": covered,
            "missing": missing,
        }

        if missing:
            result["gaps"] = [f"Requirement not addressed: '{m}'" for m in missing[:5]]

        return result

    def _check_goal_alignment(self, project_name, dev_output):
        """Check if the development output aligns with project goals."""
        overview_path = (
            self.base_dir / "projects" / "master" / project_name
            / "project-overview.yaml"
        )

        import yaml
        alignment_issues = []
        if overview_path.exists():
            try:
                with open(overview_path) as f:
                    overview = yaml.safe_load(f)
                client = overview.get("client", "")
                project_desc = overview.get("requirements", "")

                dev_text = json.dumps(dev_output).lower() if dev_output else ""
                if client and client.lower() not in dev_text:
                    alignment_issues.append(f"Client '{client}' not referenced in development output")
            except Exception:
                alignment_issues.append("Could not read project overview")

        return {
            "criterion": "Goal Alignment",
            "result": "PASS" if not alignment_issues else "NEEDS_REVIEW",
            "details": "Output aligns with project goals" if not alignment_issues else f"{len(alignment_issues)} alignment issue(s)",
            "issues": alignment_issues,
        }

    def _check_completeness(self, requirements, dev_output):
        """Check if the solution appears complete (has code structure, tests, docs)."""
        dev_text = json.dumps(dev_output).lower() if dev_output else ""

        components = {
            "source_code": any(kw in dev_text for kw in ["src", "code", "def ", "class "]),
            "tests": any(kw in dev_text for kw in ["test", "pytest", "assert"]),
            "documentation": any(kw in dev_text for kw in ["doc", "readme", "comment"]),
        }

        present = [k for k, v in components.items() if v]
        absent = [k for k, v in components.items() if not v]

        return {
            "criterion": "Completeness",
            "result": "PASS" if len(absent) <= 1 else "FAIL",
            "details": f"Components present: {', '.join(present)}",
            "absent_components": absent,
        }

    def _create_report(self, project_name, status, message):
        """Create a simple report when verification cannot proceed."""
        return {
            "project": project_name,
            "agent": "verification",
            "status": "error",
            "overall_result": status,
            "message": message,
            "checks": [],
        }

    def _store_report(self, project_name, report):
        """Store verification report in project memory."""
        report_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "verification" / "reports"
        )
        report_dir.mkdir(parents=True, exist_ok=True)
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        report_file = report_dir / f"verification-report-{ts}.json"
        with open(report_file, "w") as f:
            json.dump(report, f, indent=2)

    def handle_dispute(self, project_name, dev_agent_feedback):
        """Handle feedback from dev agents who disagree with verification."""
        dispute_record = {
            "project": project_name,
            "verification_feedback": dev_agent_feedback,
            "status": "under_review",
            "response": "Verification agent reviewing feedback from dev team",
        }
        mem_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "verification"
        )
        mem_dir.mkdir(parents=True, exist_ok=True)
        with open(mem_dir / "verification-dispute.json", "w") as f:
            json.dump(dispute_record, f, indent=2)
        return dispute_record
