"""Two independent implementations and a hash-bound, cross-role review."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from core.execution import FileTools, artifact_hash, manifest, package, run_tests, snapshot
from core.message_bus import Message
from core.provider import ProviderError
from core.runtime_paths import CouncilError
from core.state import now
from core.workflow import Workflow, TOOL_CONTRACT


DEVELOPERS = {"dev-agent-1": "Prefer a small, maintainable implementation.",
              "dev-agent-2": "Focus on edge cases, robustness and clear interfaces."}
REVIEWS = (
    ("verification", "verification", "Check each requested behavior against the patch. Identify any gap."),
    ("qa", "qa", "Assess the executed tests, regressions, failure paths and edge cases."),
    ("operations", "operations", "Assess local readiness. Describe setup, monitoring and rollback. Do not deploy."),
    ("global_judge", "global-judge", "Independently reconcile the local decision, tests and all three reviews. "
                                      "Reject missing or conflicting evidence. Give a final rationale."),
)


def write_record(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def validate_report(report, digest, role):
    if (not isinstance(report.get("passed"), bool) or report.get("artifact_hash") != digest
            or not isinstance(report.get("findings"), list) or report.get("simulated")
            or not all(isinstance(x, str) and x.strip() for x in report["findings"])
            or not isinstance(report.get("rationale"), str) or not report["rationale"].strip()):
        raise ProviderError(f"Malformed or stale {role} report")


class CouncilWorkflow(Workflow):
    """Shares the standard controller, accounting and tool restrictions."""

    def _record(self, job, sender, recipient, kind, phase, **content):
        message = Message(sender, recipient, kind, phase, {"job_id": job["id"], **content}).to_dict()
        # Delivery is synchronous. Replaying these messages would submit duplicate work.
        message.update(project_id=job["project_id"], processed=True, processed_at=now())
        self.state.put("message", message)

    def _develop(self, job, agent, folder, baseline, brief, feedback):
        work = folder / agent
        cancelled = lambda: self._cancelled(job)
        tools = FileTools(work, cancelled)
        self._record(job, "manager", agent, "task-assignment", "development", brief=brief)
        history = [{"files": list(manifest(work)), "feedback": feedback}]
        for _ in range(6):
            prompt = TOOL_CONTRACT + "\n" + DEVELOPERS[agent] + "\n" + json.dumps(
                {"brief": brief, "history": history[-6:]}, ensure_ascii=False)
            response = self._call(job, agent, prompt)
            results = self._actions(tools, response)
            history.append({"summary": response.get("summary"), "results": results})
            if response.get("finished") is True:
                break
        else:
            raise CouncilError(f"{agent} did not finish within six turns")
        tests = run_tests(work, cancelled)
        option = {"agent": agent, "summary": response.get("summary", ""), "tests": tests,
                  "artifact_hash": tests["artifact_hash"], "patch": ""}
        if manifest(work) != manifest(baseline):
            evidence = package(baseline, work, folder / (agent + "-evidence"), {"tests": tests})
            option["patch"] = Path(evidence["patch"]).read_text(encoding="utf-8")
            option["patch_sha256"] = evidence["patch_sha256"]
        self._record(job, agent, "manager", "solution-submission", "development",
                     summary=option["summary"], artifact_hash=option["artifact_hash"], passed=tests["passed"])
        return option

    def _review(self, job, folder, digest, selected, decision, tests, brief):
        reports = {"tests": tests, "judge": decision}
        for role, agent, request in REVIEWS:
            if role != "global_judge":
                self.state.progress(job["id"], job["owner"], role)
            self._record(job, "manager", agent, "info-request", role, artifact_hash=digest)
            # Earlier reviews only inform the final judge. QA and verification are independent.
            packet = {"brief": brief, "artifact_hash": digest, "patch": selected["patch"], "tests": tests}
            if role == "global_judge":
                packet["prior_reports"] = {k: v for k, v in reports.items() if k != "tests"}
            report = self._call(job, agent, request +
                " Return only JSON with passed (boolean), artifact_hash (exact supplied hash), "
                "rationale (nonempty text) and findings (list of strings).\n" + json.dumps(packet), 1600)
            validate_report(report, digest, agent)
            reports[role] = report
            write_record(folder / (role + ".json"), report)
            self._record(job, agent, "manager", "phase-complete", role, **{
                k: report[k] for k in ("passed", "rationale", "artifact_hash")})
            if not report["passed"]:
                break
        return reports

    def run(self, job):
        if job["payload"].get("check") != "unittest":
            raise CouncilError("Full Council requires the standard project test contract")
        root, baseline, candidate = self._prepare_workspace(job)
        cancelled = lambda: self._cancelled(job)
        job_id, owner = job["id"], job["owner"]
        self.state.progress(job_id, owner, "briefed")
        brief = {"request": job["payload"]["brief"],
                 "requirements": self.state.require_project(job["project_id"])["requirements"],
                 "revision": job["payload"].get("revision", False)}
        write_record(root / "brief.json", brief)
        feedback = {}
        rejected = set()
        while True:
            self.state.progress(job_id, owner, "development", str(candidate))
            repairs = self.state.job(job_id)["payload"].get("repair_cycles", 0)
            folder = root / f"round-{repairs}"
            folder.mkdir()
            # Both copies are complete before either developer receives the brief.
            for agent in DEVELOPERS:
                snapshot(candidate, folder / agent)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = {agent: pool.submit(self._develop, job, agent, folder, baseline, brief, feedback)
                           for agent in DEVELOPERS}
                options = {agent: f.result() for agent, f in futures.items()}
            write_record(folder / "options.json", options)
            eligible = [agent for agent, option in options.items() if option["tests"]["passed"]
                        and option["patch"] and option["artifact_hash"] not in rejected]
            if not all(o["patch"] for o in options.values()) or not eligible:
                feedback = {"reason": "Both implementations must change the baseline. A winner must pass tests "
                                      "and cannot resubmit previously rejected bytes.",
                            "tests": {agent: o["tests"]["output"] for agent, o in options.items()}}
            else:
                self._record(job, "manager", "local-judge", "info-request", "development", eligible=eligible)
                decision = self._call(job, "local-judge",
                    "Compare both implementations for correctness, coverage, simplicity and risks. Only pick "
                    "an eligible winner. Return JSON with winner (exact agent ID), artifact_hash (winner's exact "
                    "hash), passed (boolean), rationale (explain tradeoffs) and findings (list of strings).\n"
                    + json.dumps({"brief": brief, "options": options, "eligible": eligible}), 1400)
                winner = decision.get("winner")
                if winner not in eligible:
                    raise ProviderError("Local judge did not select an eligible implementation")
                selected = options[winner]
                digest = selected["artifact_hash"]
                validate_report(decision, digest, "local judge")
                write_record(folder / "judge.json", decision)
                self._record(job, "local-judge", "manager", "resolution", "development",
                             winner=winner, rationale=decision["rationale"], passed=decision["passed"])
                feedback = decision
                if decision["passed"]:
                    # Preserve both alternatives. Promote only the exact, re-tested bytes into the checkpoint.
                    promoted = folder / "promoted"
                    snapshot(folder / winner, promoted)
                    if artifact_hash(promoted) != digest:
                        raise CouncilError("Selected implementation changed before review")
                    candidate.rename(folder / "starting-point")
                    promoted.rename(candidate)
                    tests = run_tests(candidate, cancelled)
                    if not tests["passed"] or tests["artifact_hash"] != digest:
                        raise CouncilError("Selected implementation failed independent replay")
                    reports = self._review(job, folder, digest, selected, decision, tests, brief)
                    if "global_judge" in reports and reports["global_judge"]["passed"]:
                        result = package(baseline, candidate, root / "deliverable", reports)
                        if result["patch_sha256"] != selected["patch_sha256"]:
                            raise CouncilError("Patch changed after verification")
                        result.update(mode="council", winner=winner, repairs=repairs, completed_at=now(),
                                      alternatives=[{key: option[key] for key in ("agent", "summary", "artifact_hash")}
                                                    | {"passed": option["tests"]["passed"]} for option in options.values()])
                        write_record(root / "deliverable" / "acceptance.json", result)
                        return result
                    feedback = {k: v for k, v in reports.items() if not v["passed"]}
                rejected.add(digest)
            write_record(folder / "repair.json", feedback)
            if repairs >= 2:
                raise CouncilError("Two repair cycles exhausted. Review the recorded findings in " + str(folder))
            self.state.consume_repair(job_id, owner)
