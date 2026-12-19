"""Council CLI client. Only the local server owns background workers."""
import argparse
import json
import os
from pathlib import Path
import sys
import urllib.error
import urllib.request
from urllib.parse import quote, urlparse
import uuid

ROOT = Path(__file__).resolve().parent


def request(path, payload=None):
    base = os.environ.get("COUNCIL_URL", "http://127.0.0.1:8080").rstrip("/")
    url = urlparse(base)
    if (url.scheme not in ("http", "https") or url.hostname not in ("127.0.0.1", "localhost", "::1")
            or url.username is not None or url.path or url.params or url.query or url.fragment):
        raise ValueError("Council CLI requires a local runtime URL")
    req = urllib.request.Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            error = json.loads(exc.read())
        except ValueError:
            error = {}
        message = error.get("error") or error.get("detail") if isinstance(error, dict) else None
        raise RuntimeError(message or f"Local runtime returned HTTP {exc.code}") from None
    except (urllib.error.URLError, OSError):
        raise RuntimeError("Local runtime unavailable. Run scripts/Start-Local.ps1.") from None


def parser():
    cli = argparse.ArgumentParser(description="Manage projects and verified runs on the local Council.")
    commands = cli.add_subparsers(dest="command")
    commands.add_parser("interactive", aliases=["shell"], help="chat with the Chief of Staff")
    commands.add_parser("dashboard", help="start the local server").add_argument("port", nargs="?", type=int, default=8080)
    commands.add_parser("status", help="show runtime and task status")
    commands.add_parser("projects", help="list projects")
    create = commands.add_parser("create", help="save a project without starting a run")
    create.add_argument("name")
    create.add_argument("client")
    create.add_argument("requirements", nargs="+")
    chat = commands.add_parser("chat", help="send one instruction to an agent")
    chat.add_argument("agent")
    chat.add_argument("message", nargs="+")
    run = commands.add_parser("run", help="submit a task with a shared US$2 limit")
    run.add_argument("project")
    run.add_argument("phase", nargs="?", help="accepted for compatibility, all checks still run")
    run.add_argument("--brief", help="task instructions (defaults to the saved project requirements)")
    run.add_argument("--operation-id", help="reuse this identifier when retrying the same submission")
    start = run.add_mutually_exclusive_group()
    start.add_argument("--council", action="store_true", help="work on an isolated copy of the Council source")
    start.add_argument("--from-run", help="start a new task from an accepted run of this project")
    run.add_argument("--full", action="store_true", help="use both developers and global review within the same budget")
    commands.add_parser("jobs", help="list runs and costs")
    for action, help_text in (
        ("job", "inspect a run, its evidence and cost ledger"),
        ("cancel", "cancel a run"),
        ("resume", "resume a blocked or cancelled run with the remaining budget"),
        ("accept", "accept a verified deliverable without applying the patch"),
        ("revise", "request changes within the original run budget"),
    ):
        command = commands.add_parser(action, help=help_text)
        command.add_argument("job_id")
        if action == "revise":
            command.add_argument("brief", nargs="+")
    commands.add_parser("test", help="run local regression tests")
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    command = args.command
    if command in (None, "interactive", "shell"):
        from chat import run_chat
        return run_chat(request)
    if command == "dashboard":
        import uvicorn
        from dashboard.api import create_app
        uvicorn.run(create_app(ROOT), host="127.0.0.1", port=args.port, timeout_graceful_shutdown=5)
        return
    if command == "test":
        import subprocess
        raise SystemExit(subprocess.call([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"], cwd=ROOT))
    if command in ("status", "projects", "jobs"):
        result = request("/api/" + command)
    elif command == "create":
        result = request("/api/projects", dict(name=args.name, client=args.client, requirements=" ".join(args.requirements)))
    elif command == "chat":
        result = request("/api/chat", dict(agent=args.agent, message=" ".join(args.message)))
    elif command == "run":
        project = request("/api/projects/" + quote(args.project, safe=""))
        brief = args.brief if args.brief is not None else project["requirements"]
        if not brief.strip():
            raise ValueError("Please supply a task with --brief.")
        payload = dict(project=project["id"], brief=brief, operation_id=args.operation_id or uuid.uuid4().hex)
        if args.council:
            payload["source"] = "council"
        if args.from_run:
            payload["base_job_id"] = args.from_run
        if args.full:
            payload["mode"] = "council"
        result = request("/api/jobs", payload)
    else:
        path = "/api/jobs/" + quote(args.job_id, safe="")
        if command == "job":
            result = request(path)
        else:
            payload = {"brief": " ".join(args.brief)} if command == "revise" else {}
            result = request(path + "/" + command, payload)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if command == "chat" and result.get("status") == "error":
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
