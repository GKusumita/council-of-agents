# Council of Agents

Manage projects, coordinate coding agents, inspect their work, and try a local missed-call receptionist. The dashboard and Manager run on this laptop.

## Quick Start

Open PowerShell in this folder with Python 3.11 or newer installed. Start Council with this command.

```powershell
.\scripts\Start-Local.ps1
```

The launcher creates or updates `.venv`, checks the agent prompts, imports legacy data, starts the Manager and opens the [dashboard](http://127.0.0.1:8080/). The first installation needs internet access for Python packages. Use `-NoBrowser` to skip opening a window.

To stop the server, run the following command.

```powershell
.\scripts\Stop-Local.ps1
```

## Try the receptionist

Open the [receptionist demo](http://127.0.0.1:8080/receptionist) directly or choose **Open receptionist demo** on the demo project. It runs locally without an API key. Calls, customer messages and owner replies are simulated. No live WhatsApp connection or VPS is required.

1. Choose **Simulate missed call**. Use fictional details.
2. Reply as the customer. Try **Nisha**, **Family portraits**, then **How much does it cost?**
3. Ask **Can I book a slot?** The owner receives a note in **Owner inbox**.
4. Enter an owner reply and choose **Reply & resolve**. Check the conversation and download the **Daily report** as a PDF.

See [Receptionist setup](receptionist/README.md) to customize the fictional studio, review local storage and test the event API.

## Working with Council

Use **New project** to save a brief. **Create & send to Manager** starts a metered coding task. The **Chief of Staff** button and interactive CLI support the same instructions. Try `List tasks`, `Show project demo` or `Add task: Review the daily report`. A command such as `Delegate project my-project: Add edge-case tests` queues work for the named project.

```powershell
.\.venv\Scripts\python.exe main.py interactive
```

### Runs and review

| Workflow | Development | Checks before founder review |
|---|---|---|
| Standard (default) | One developer edits an isolated copy | Python unit tests, requirements verification, QA and local judgment |
| Full Council | Two developers receive the same brief and work in parallel on separate copies | Both copies are tested. A local judge selects a passing candidate. Council retests the selected files and requests verification, QA, operations readiness and a global judgment. |

Choose **Runs** to see individual costs, review evidence, download the verified ZIP, request a revision or accept a result. Acceptance records your decision. It leaves your source unchanged. **Continue from these files** starts a separate task from a verified, accepted version of the same project. Use **Request revision** before acceptance to keep changes within the original task and budget. An unmodified project workspace can be empty for a new project.

The workflow supports Python projects with `unittest` tests under `tests/`. Test code executes under your local account. The execution copies and clean environment provide **no OS security sandbox**. Run only trusted work. Council does not deploy generated code.

### Provider and cost

Saving a project, viewing data, using the receptionist and running the regression suite require no OpenRouter calls. Model conversations and coding runs send relevant text and code to OpenRouter. Set `OPENROUTER_API_KEY` in the server's environment before starting it, or use the existing local `config/settings.yaml`. Restart the server after changing its configuration. Never commit a key.

Each task has a shared **US$2** limit across developers, reviews, repairs and revisions. This Council database also enforces **US$20 per local calendar month**, including pending reservations. This limit cannot track other apps or other Council databases. Model pricing or configuration problems block the task. The dashboard shows details and allows eligible retries.

### CLI examples

```powershell

# Check status
.\.venv\Scripts\python.exe main.py status

# Run tests
.\.venv\Scripts\python.exe test_e2e.py

# Create a project
.\.venv\Scripts\python.exe main.py create my-project "Client Name" "Build a customer support bot"

# List projects
.\.venv\Scripts\python.exe main.py projects

# Chat with an agent
.\.venv\Scripts\python.exe main.py chat manager "What should I work on today?"

# Submit one task. Reuse the operation ID only to retry that same submission.
.\.venv\Scripts\python.exe main.py run my-project --full --operation-id support-001
.\.venv\Scripts\python.exe main.py jobs
.\.venv\Scripts\python.exe main.py job RUN_ID

# Request a revision during review, then inspect the new result before acceptance
.\.venv\Scripts\python.exe main.py revise RUN_ID "Add a test for an empty request"
.\.venv\Scripts\python.exe main.py accept RUN_ID

# Start a new task from an accepted result
.\.venv\Scripts\python.exe main.py run my-project --from-run RUN_ID --brief "Document the API"
```

## Architecture

See [runtime, migration and recovery](ARCHITECTURE_REPAIR.md) and [local verification](LOCAL_VERIFICATION.md). The original [design](ARCHITECTURE.md) and [September pilot report](REPAIR_VERIFICATION.md) are historical references. The September pilot's cost ledger is separate from the local demo.

## Project Structure

```
council-of-agents/
├── ARCHITECTURE.md          # Full system design document
├── main.py                  # CLI entry point
├── config/
│   ├── agents.yaml          # Agent definitions and prompts
│   ├── settings.yaml        # Optional local settings, excluded from Git
│   └── skills.yaml          # Skills configuration
├── core/
│   ├── message_bus.py       # Inter-agent communication
│   ├── agent_runner.py      # AI agent runner (OpenRouter API)
│   └── project_manager.py   # Project lifecycle management
├── projects/                # Retained legacy import evidence
├── workspace/               # Retained legacy workspaces
├── receptionist/            # Missed-call simulator, playbook and daily PDF
├── scripts/                 # Launch, stop, migration and backups
├── tests/                   # Offline regression and workflow checks
├── agents/                  # Agent-specific files
├── dashboard/               # Web dashboard (kanban, visuals)
└── logs/                    # System logs
```

## Agents

| Agent | Role |
|-------|------|
| Chief of Staff | Calendar, tasks, daily priorities |
| Manager | Orchestrator and dispute resolver |
| Dev Agent 1 | Python developer (Sonnet) |
| Dev Agent 2 | Python developer (GPT-4o) |
| Local Judge | Compares dev solutions |
| Verification | Validates requirements alignment |
| QA | Tests and quality assurance |
| Operations | Local release readiness, monitoring and rollback advice |
| Global Judge | Final consensus |
| Scribe | Memory and logging |

## License

Private — for your personal use only.
