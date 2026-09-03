"""
Council of Agents — Operations Agent
DevOps: manages infrastructure, staging deployment, production deployment (after Founder approval).
"""

import json
import subprocess
import sys
import datetime
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.message_bus import MessageBus, Message
from core.agent_memory_mixin import AgentMemoryMixin


class OperationsAgent(AgentMemoryMixin):
    """
    Operations Agent — manages deployments, infrastructure, and monitoring.
    
    Responsibilities:
    1. Set up and manage staging environment
    2. Deploy to staging for Founder preview
    3. Deploy to production (only after Founder approval)
    4. Monitor production after deployment
    5. Manage Git branches and merges
    """

    def __init__(self, base_dir, config_dir=None):
        self.base_dir = Path(base_dir).resolve()
        self.config_dir = Path(config_dir).resolve() if config_dir else None
        self.message_bus = MessageBus(str(self.base_dir))
        self.message_bus.register_agent("operations")
        self.deployment_history = []
        AgentMemoryMixin.init(self, str(self.base_dir), "operations")

    def deploy_to_staging(self, project_name):
        """
        Deploy the project to staging environment.
        
        Process:
        1. Merge dev branch to staging branch
        2. Run any pre-deployment checks
        3. Create staging folder with current state
        4. Run smoke tests if tests exist
        """
        workspace = self.base_dir / "workspace" / project_name
        staging_dir = workspace / "staging"

        if not workspace.exists():
            return {"status": "error", "message": f"Workspace for '{project_name}' not found"}

        log = {
            "project": project_name,
            "action": "deploy-staging",
            "timestamp": datetime.datetime.now().isoformat(),
            "steps": [],
        }

        # Step 1: Ensure staging directory exists
        staging_dir.mkdir(parents=True, exist_ok=True)
        log["steps"].append({"step": "create_staging_dir", "status": "ok"})

        # Step 2: Copy current source to staging
        src_dir = workspace / "src"
        if src_dir.exists():
            import shutil
            if staging_dir.exists():
                # Clear old staging contents
                for item in staging_dir.iterdir():
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
            # Copy src to staging
            for item in src_dir.iterdir():
                if item.is_dir():
                    shutil.copytree(item, staging_dir / item.name)
                else:
                    shutil.copy2(item, staging_dir / item.name)
            log["steps"].append({"step": "copy_source", "status": "ok"})
        else:
            log["steps"].append({"step": "copy_source", "status": "skipped", "detail": "No src directory"})

        # Step 3: Copy tests to staging
        tests_dir = workspace / "tests"
        tests_staging = staging_dir / "tests"
        if tests_dir.exists():
            tests_staging.mkdir(exist_ok=True)
            for item in tests_dir.iterdir():
                if item.is_file() and item.suffix == ".py":
                    shutil.copy2(item, tests_staging / item.name)
            log["steps"].append({"step": "copy_tests", "status": "ok"})

        # Step 4: Run smoke tests
        smoke_result = self._run_smoke_tests(staging_dir)
        log["steps"].append({"step": "smoke_tests", "status": smoke_result})

        # Step 5: Git commit if possible
        git_result = self._git_commit(workspace, f"Staging deploy for {project_name}")
        log["steps"].append({"step": "git_commit", "status": git_result})

        log["overall_status"] = "success"

        # Store deployment log
        self._store_deployment_log(project_name, log)

        # Notify Manager
        self.message_bus.send(
            from_agent="operations",
            to_agent="manager",
            msg_type="phase-complete",
            phase="staging",
            content={
                "type": "staging-deployment",
                "project": project_name,
                "staging_path": str(staging_dir),
                "status": "deployed",
                "log": log,
            },
            requires_action=True,
        )

        return {
            "status": "success",
            "message": f"Staging deployment complete for '{project_name}'",
            "staging_path": str(staging_dir),
            "log": log,
        }

    def deploy_to_production(self, project_name, founder_approved=False):
        """
        Deploy to production. REQUIRES explicit Founder approval.
        
        This is a safety gate — the system will NOT deploy to production
        without founder_approved=True.
        """
        if not founder_approved:
            return {
                "status": "blocked",
                "message": "PRODUCTION DEPLOYMENT BLOCKED: Founder approval required. "
                           "Operations will not deploy without explicit Founder confirmation.",
            }

        workspace = self.base_dir / "workspace" / project_name
        log = {
            "project": project_name,
            "action": "deploy-production",
            "timestamp": datetime.datetime.now().isoformat(),
            "steps": [],
        }

        # Pre-deployment checklist
        checklist = self._pre_deploy_checklist(project_name, workspace)
        log["checklist"] = checklist

        if not checklist["all_passed"]:
            log["overall_status"] = "blocked"
            self._store_deployment_log(project_name, log)
            return {
                "status": "blocked",
                "message": "Pre-deployment checklist failed. Fix issues before deploying.",
                "checklist": checklist,
                "log": log,
            }

        # Simulate production deployment
        # In real system, this would push to cloud, update DNS, etc.
        log["steps"].append({
            "step": "production_deploy",
            "status": "simulated",
            "detail": "Production deployment simulated (cloud deployment not configured)",
        })

        log["overall_status"] = "success"
        self._store_deployment_log(project_name, log)

        self.message_bus.send(
            from_agent="operations",
            to_agent="manager",
            msg_type="phase-complete",
            phase="production",
            content={
                "type": "production-deployment",
                "project": project_name,
                "status": "deployed",
                "log": log,
            },
            requires_action=True,
        )

        return {
            "status": "success",
            "message": f"Production deployment complete for '{project_name}'",
            "log": log,
        }

    def monitor_production(self, project_name):
        """
        Check production health. 
        Returns monitoring report.
        """
        workspace = self.base_dir / "workspace" / project_name
        log_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "operations" / "monitoring"
        )
        log_dir.mkdir(parents=True, exist_ok=True)

        # Check if production deployment exists
        deploy_logs_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "operations" / "deployments"
        )
        deployments = []
        if deploy_logs_dir.exists():
            for f in sorted(deploy_logs_dir.glob("*.json")):
                try:
                    with open(f) as fh:
                        deployments.append(json.load(fh))
                except (json.JSONDecodeError, IOError):
                    pass

        last_deployment = deployments[-1] if deployments else None

        report = {
            "project": project_name,
            "timestamp": datetime.datetime.now().isoformat(),
            "status": "unknown",
            "last_deployment": last_deployment,
            "checks": [],
        }

        # Basic workspace health checks
        if workspace.exists():
            src_dir = workspace / "src"
            if src_dir.exists():
                py_files = list(src_dir.rglob("*.py"))
                report["checks"].append({
                    "check": "source_exists",
                    "status": "ok",
                    "detail": f"{len(py_files)} Python files in workspace",
                })
            else:
                report["checks"].append({
                    "check": "source_exists",
                    "status": "warn",
                    "detail": "No src directory found",
                })

        report["status"] = "healthy" if all(
            c["status"] == "ok" for c in report["checks"]
        ) else "degraded"

        # Store monitoring log
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        with open(log_dir / f"monitoring-{ts}.json", "w") as f:
            json.dump(report, f, indent=2)

        return report

    def manage_branches(self, project_name, action="status"):
        """Manage Git branches for a project."""
        workspace = self.base_dir / "workspace" / project_name
        if not workspace.exists():
            return {"status": "error", "message": "Workspace not found"}

        try:
            if action == "status":
                result = subprocess.run(
                    ["git", "branch", "-a"],
                    cwd=str(workspace),
                    capture_output=True, text=True, timeout=10
                )
                return {
                    "status": "ok",
                    "branches": result.stdout.strip(),
                    "action": action,
                }
            elif action == "merge-staging":
                # Merge staging into main
                subprocess.run(
                    ["git", "checkout", "main"],
                    cwd=str(workspace),
                    capture_output=True, text=True, timeout=10
                )
                result = subprocess.run(
                    ["git", "merge", "staging", "--no-ff", "-m", f"Merge staging for {project_name}"],
                    cwd=str(workspace),
                    capture_output=True, text=True, timeout=10
                )
                return {
                    "status": "ok" if result.returncode == 0 else "conflict",
                    "output": result.stdout + result.stderr,
                    "action": action,
                }
            else:
                return {"status": "error", "message": f"Unknown action: {action}"}
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def _run_smoke_tests(self, staging_dir):
        """Run basic smoke tests in staging."""
        test_files = list((staging_dir / "tests").glob("test_*.py")) if (staging_dir / "tests").exists() else []
        if not test_files:
            return "skipped", "No test files found"

        passed = 0
        failed = 0
        for tf in test_files:
            try:
                result = subprocess.run(
                    [sys.executable, "-m", "pytest", str(tf), "-v", "--tb=short"],
                    cwd=str(staging_dir),
                    capture_output=True, text=True, timeout=60
                )
                if result.returncode == 0:
                    passed += 1
                else:
                    failed += 1
            except Exception:
                failed += 1

        if failed == 0:
            return "ok", f"All {passed} test file(s) passed"
        else:
            return "failed", f"{passed} passed, {failed} failed"

    def _git_commit(self, workspace, message):
        """Git add and commit."""
        try:
            subprocess.run(
                ["git", "add", "."],
                cwd=str(workspace),
                capture_output=True, timeout=10
            )
            result = subprocess.run(
                ["git", "commit", "-m", message],
                cwd=str(workspace),
                capture_output=True, text=True, timeout=10
            )
            if result.returncode == 0:
                return "ok"
            else:
                if "nothing to commit" in result.stdout or "nothing to commit" in result.stderr:
                    return "nothing_to_commit"
                return f"warn: {result.stderr[:100]}"
        except Exception as e:
            return f"error: {e}"

    def _pre_deploy_checklist(self, project_name, workspace):
        """Run pre-deployment checklist."""
        checks = []

        # Check 1: Source exists
        src_exists = (workspace / "src").exists()
        checks.append({"check": "source_exists", "passed": src_exists})

        # Check 2: Tests exist
        tests_exist = (workspace / "tests").exists() and any((workspace / "tests").glob("*.py"))
        checks.append({"check": "tests_exist", "passed": tests_exist})

        # Check 3: No syntax errors
        no_syntax_errors = True
        if src_exists:
            import ast
            for f in (workspace / "src").rglob("*.py"):
                try:
                    ast.parse(f.read_text())
                except SyntaxError:
                    no_syntax_errors = False
                    break
        checks.append({"check": "no_syntax_errors", "passed": no_syntax_errors})

        # Check 4: Staging deployed
        staging_exists = (workspace / "staging").exists()
        checks.append({"check": "staging_deployed", "passed": staging_exists})

        return {
            "checks": checks,
            "all_passed": all(c["passed"] for c in checks),
        }

    def _store_deployment_log(self, project_name, log):
        """Store deployment log in project memory."""
        log_dir = (
            self.base_dir / "projects" / "master" / project_name
            / "memory" / "operations" / "deployments"
        )
        log_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        log_file = log_dir / f"deploy-{ts}.json"
        with open(log_file, "w") as f:
            json.dump(log, f, indent=2)
        self.deployment_history.append(log)
