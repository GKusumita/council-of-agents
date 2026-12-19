"""Human-readable Chief of Staff client for chat.py and main.py interactive."""
import re
import sys


HELP_TEXT = """Try these commands
  status
  projects
  show project demo
  create project demo for client Kushi: Build an FAQ tool with tests
  delegate project demo: Add a search function
  add task: Review the QA report
  list tasks
  move task abc12345 to done
  good morning
  quit

Creating a project with a brief or delegating work sends a task to the
Manager with a US$2 limit. Use "create project demo" to save just the name.
Free-form chat can use OpenRouter when configured."""


def handle_message(message, request):
    command = message.strip().lower()
    if command == "help":
        return {"message": HELP_TEXT}
    if command == "status":
        info = request("/api/status")
        return {"message": (
            f"Worker {info['worker']['state']} | {info['projects_count']} projects | "
            f"{info['board']['total_tasks']} tasks | {info['unread_messages']} unread messages"
        )}
    return request("/api/chat", {"agent": "chief-of-staff", "message": message})


def format_response(result):
    message = result.get("message", "")
    return f"[ERROR] {message}" if result.get("status") == "error" else message


def run_chat(request):
    print("Council of Agents | Chief of Staff\nType help for examples or quit to exit.")
    pending_column = None
    while True:
        try:
            message = input("\nYou > ").strip()
        except (EOFError, KeyboardInterrupt):
            return
        if not message:
            continue
        if message.lower() in ("quit", "exit", "bye", "goodbye"):
            return
        if pending_column:
            if message.lower() in ("cancel", "never mind"):
                pending_column = None
                continue
            if re.fullmatch(r"[0-9a-fA-F]{6,32}", message):
                message = f"move task {message} to {pending_column}"
            pending_column = None
        try:
            result = handle_message(message, request)
        except (RuntimeError, ValueError) as exc:
            print(str(exc), file=sys.stderr)
            continue
        print(format_response(result))
        if result.get("status") == "needs_input":
            pending_column = result.get("target_column")


def main():
    from main import request
    if len(sys.argv) == 1:
        return run_chat(request)
    try:
        result = handle_message(" ".join(sys.argv[1:]), request)
    except (RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    print(format_response(result))
    if result.get("status") == "error":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
