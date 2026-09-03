# Council of Agents

A local AI-powered executive council — a virtual company for solo founders.

## Quick Start

```bash
cd ~/council-of-agents
source venv/bin/activate

# Set your API key
export OPENROUTER_API_KEY="your-key-here"

# Check status
python main.py status

# Run tests
python main.py test

# Create a project
python main.py create my-project "Client Name" "Build a customer support bot"

# List projects
python main.py projects

# Chat with an agent
python main.py chat manager "What should I work on today?"

# Run a pipeline phase
python main.py run my-project development
```

## Architecture

See `ARCHITECTURE.md` for the full system design.

## Project Structure

```
council-of-agents/
├── ARCHITECTURE.md          # Full system design document
├── main.py                  # CLI entry point
├── config/
│   ├── agents.yaml          # Agent definitions and prompts
│   ├── settings.yaml        # API keys and system settings
│   └── skills.yaml          # Skills configuration
├── core/
│   ├── message_bus.py       # Inter-agent communication
│   ├── agent_runner.py      # AI agent runner (OpenRouter API)
│   └── project_manager.py   # Project lifecycle management
├── projects/                # Project memory and logs
├── workspace/               # Active development workspaces
├── skills/                  # Learned skills and templates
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
| Operations | Deployments and monitoring |
| Global Judge | Final consensus |
| Scribe | Memory and logging |

## License

Private — for your personal use only.
