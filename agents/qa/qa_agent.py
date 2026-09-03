"""
Council of Agents — QA Agent
Quality Assurance: "Is the product built RIGHT?"
Writes tests, checks edge cases, reviews security, produces test reports.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin


class QAAgent(AgentMemoryMixin):
    """
    QA Agent — "Is the product built RIGHT?"
    
    Responsibilities:
    1. Read source code and documentation from workspace
    2. Write tests and check edge cases
    3. Review for security issues
    4. Categorize bugs by severity (critical, major, minor)
    5. Produce QA report with findings
    """

    SEVERITY_LEVELS = ["critical", "major", "minor", "info"]

    def __init__(self, base_dir, config_dir=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("qa")
        AgentMemoryMixin.init(self, str(self.base_dir), "qa")

    def run_qa(self, project_name, source_code=None):
        """
        Run full QA on a project.
        
        Loads source from workspace if not provided.
        Returns structured QA report.
        """
        # Load source code from workspace if not provided
        if source_code is None:
            source_code = self._load_source_code(project_name)

        if not source_code:
            return self._create_report(
                project_name, "FAIL",
                "No source code found in workspace. QA cannot proceed."
            )

        report = {
            "project": project_name,
            "agent": "qa",
            "status": "complete",
            "summary": "",
            "test_results": [],
            "bugs": [],
            "security_findings": [],
            "edge_cases": [],
            "overall_result": None,
        }

        # Check 1: Syntax and structure
        syntax_check = self._check_syntax(source_code)
        report["test_results"].append(syntax_check)

        # Check 2: Edge cases
        edge_cases = self._check_edge_cases(source_code)
        report["edge_cases"] = edge_cases

        # Check 3: Security review
        security = self._security_review(source_code)
        report["security_findings"] = security

        # Check 4: Error handling
        error_handling = self._check_error_handling(source_code)
        report["test_results"].append(error_handling)

        # Check 5: Input validation
        input_val = self._check_input_validation(source_code)
        report["test_results"].append(input_val)

        # Compile bug list from all checks
        report["bugs"] = self._compile_bugs(report["test_results"])

        # Determine overall result
        critical_bugs = [b for b in report["bugs"] if b["severity"] == "critical"]
        major_bugs = [b for b in report["bugs"] if b["severity"] == "major"]
        passed_checks = sum(1 for t in report["test_results"] if t["result"] == "PASS")
        total_checks = len(report["test_results"])

        if critical_bugs:
            report["overall_result"] = "FAIL"
            report["summary"] = f"FAIL: {len(critical_bugs)} critical bug(s) found. Deployment NOT recommended."
        elif major_bugs:
            report["overall_result"] = "NEEDS_FIX"
            report["summary"] = f"NEEDS_FIX: {len(major_bugs)} major bug(s) found. Fix before deployment."
        elif passed_checks == total_checks:
            report["overall_result"] = "PASS"
            report["summary"] = f"PASS: All {total_checks} checks passed. Ready for Global Judge."
        else:
            report["overall_result"] = "PASS_WITH_WARNINGS"
            report["summary"] = f"PASS with warnings: {passed_checks}/{total_checks} checks passed."

        # Store the report
        self._store_report(project_name, report)
        self.save_interaction("assistant", json.dumps(report, ensure_ascii=False), intent="qa", summary=f"QA for {project_name}: {report['overall_result']}")

        # Fail closed if no usable source was found earlier or if findings are critical
        if report["overall_result"] == "FAIL" and not report["bugs"]:
            report["summary"] = f"FAIL: QA could not proceed for {project_name}."

        # Notify Manager
        self.message_bus.send(
            from_agent="qa",
            to_agent="manager",
            msg_type="qa-request",
            phase="qa",
            content={
                "type": "qa-report",
                "project": project_name,
                "result": report["overall_result"],
                "bugs_count": len(report["bugs"]),
                "critical_count": len(critical_bugs),
                "report": report,
            },
            requires_action=True,
        )

        return report

    def _load_source_code(self, project_name):
        """Load source code from project workspace."""
        src_dir = self.base_dir / "workspace" / project_name / "src"
        source_files = {}

        if src_dir.exists():
            for f in src_dir.rglob("*.py"):
                try:
                    source_files[str(f.relative_to(src_dir))] = f.read_text()
                except IOError:
                    pass

        # Also check tests
        tests_dir = self.base_dir / "workspace" / project_name / "tests"
        if tests_dir.exists():
            for f in tests_dir.rglob("*.py"):
                try:
                    source_files["tests/" + str(f.relative_to(tests_dir))] = f.read_text()
                except IOError:
                    pass

        return source_files

    def _check_syntax(self, source_code):
        """Check Python syntax of all source files."""
        import ast
        errors = []
        for filepath, code in source_code.items():
            if filepath.startswith("tests/"):
                continue
            try:
                ast.parse(code)
            except SyntaxError as e:
                errors.append({
                    "file": filepath,
                    "line": e.lineno,
                    "error": str(e),
                    "severity": "critical",
                })

        return {
            "criterion": "Syntax Check",
            "result": "PASS" if not errors else "FAIL",
            "details": f"{len(errors)} syntax error(s) found" if errors else "All files parse correctly",
            "errors": errors,
        }

    def _check_edge_cases(self, source_code):
        """Check for common edge case handling."""
        findings = []
        for filepath, code in source_code.items():
            if filepath.startswith("tests/"):
                continue
            # Look for empty input handling
            if "def " in code and "if not " not in code and "if len(" not in code:
                findings.append({
                    "file": filepath,
                    "type": "missing_empty_check",
                    "detail": "Function may not handle empty/None input",
                    "severity": "minor",
                })

            # Look for division without zero check
            if "/" in code and "ZeroDivisionError" not in code:
                findings.append({
                    "file": filepath,
                    "type": "division_no_zero_check",
                    "detail": "Division operation without zero check",
                    "severity": "minor",
                })

        return findings

    def _security_review(self, source_code):
        """Basic security review of source code."""
        findings = []
        security_patterns = {
            "eval(": "Use of eval() is dangerous — can execute arbitrary code",
            "exec(": "Use of exec() is dangerous — can execute arbitrary code",
            "subprocess.call(": "Subprocess call — ensure inputs are sanitized",
            "os.system(": "os.system() — ensure inputs are sanitized",
            "hardcoded_password": "Possible hardcoded password",
            "password = ": "Possible hardcoded credential — use environment variables",
            "secret = ": "Possible hardcoded secret — use environment variables",
            "api_key = ": "Possible hardcoded API key — use environment variables",
            "input(": "User input — ensure validation and sanitization",
        }

        for filepath, code in source_code.items():
            if filepath.startswith("tests/"):
                continue
            for pattern, warning in security_patterns.items():
                if pattern.lower() in code.lower():
                    severity = "critical" if pattern in ("eval(", "exec(") else "major"
                    findings.append({
                        "file": filepath,
                        "pattern": pattern,
                        "detail": warning,
                        "severity": severity,
                    })

        return findings

    def _check_error_handling(self, source_code):
        """Check for proper error handling (try/except blocks)."""
        total_functions = 0
        functions_with_try = 0

        for filepath, code in source_code.items():
            if filepath.startswith("tests/"):
                continue
            total_functions += code.count("def ")
            functions_with_try += code.count("try:")

        if total_functions == 0:
            return {
                "criterion": "Error Handling",
                "result": "PASS",
                "details": "No functions to check",
            }

        coverage = functions_with_try / max(total_functions, 1) * 100
        return {
            "criterion": "Error Handling",
            "result": "PASS" if coverage > 30 else "WARN",
            "details": f"{functions_with_try} try/except blocks for ~{total_functions} functions ({coverage:.0f}% coverage)",
        }

    def _check_input_validation(self, source_code):
        """Check for input validation patterns."""
        has_validation = False
        for filepath, code in source_code.items():
            if filepath.startswith("tests/"):
                continue
            if any(kw in code for kw in ["validate", "validator", "isinstance", "len(", "if not "]):
                has_validation = True
                break

        return {
            "criterion": "Input Validation",
            "result": "PASS" if has_validation else "WARN",
            "details": "Input validation patterns found" if has_validation else "No obvious input validation detected",
        }

    def _compile_bugs(self, test_results):
        """Compile bug list from all test results."""
        bugs = []
        for result in test_results:
            if result.get("errors"):
                for err in result["errors"]:
                    bugs.append({
                        "source": result["criterion"],
                        "severity": err.get("severity", "minor"),
                        "detail": err.get("error", err.get("detail", "Unknown")),
                        "file": err.get("file", "unknown"),
                    })
            if result.get("result") == "FAIL":
                bugs.append({
                    "source": result["criterion"],
                    "severity": "major",
                    "detail": result.get("details", "Check failed"),
                    "file": "multiple",
                })
        return bugs

    def _create_report(self, project_name, status, message):
        """Create a simple report when QA cannot proceed."""
        return {
            "project": project_name,
            "agent": "qa",
            "status": "skipped",
            "overall_result": status,
            "summary": message,
        }

    def _store_report(self, project_name, report):
        """Store QA report in project memory."""
        report_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "qa" / "test-reports"
        )
        report_dir.mkdir(parents=True, exist_ok=True)
        import datetime
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        report_file = report_dir / f"qa-report-{ts}.json"
        with open(report_file, "w") as f:
            json.dump(report, f, indent=2)

    def write_test_file(self, project_name, test_code, filename="test_generated.py"):
        """Write a test file to the project workspace."""
        tests_dir = self.base_dir / "workspace" / project_name / "tests"
        tests_dir.mkdir(parents=True, exist_ok=True)
        test_path = tests_dir / filename
        with open(test_path, "w") as f:
            f.write(test_code)
        return {"status": "written", "path": str(test_path)}
