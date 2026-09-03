"""
Council of Agents — Web Dashboard
FastAPI backend serving kanban board, project overview, agent activity, and calendar views.
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

# Add project root to path
DASHBOARD_DIR = Path(__file__).parent.resolve()
BASE_DIR = DASHBOARD_DIR.parent
sys.path.insert(0, str(BASE_DIR))

from core.kanban import KanbanBoard
from core.project_manager import ProjectManager
from core.message_bus import MessageBus
from core.background_workers import start_manager_poller

app = FastAPI(title="Council of Agents — Dashboard")

# Initialize components
kanban = KanbanBoard(str(BASE_DIR / "projects" / "master"))
project_mgr = ProjectManager(str(BASE_DIR))
message_bus = MessageBus(str(BASE_DIR))
start_manager_poller(str(BASE_DIR), str(BASE_DIR / "config"))


# ── API ENDPOINTS ──────────────────────────────────────────────

@app.get("/api/kanban")
def api_kanban():
    """Get full kanban board state."""
    summary = kanban.get_board_summary()
    # Restructure for dashboard JS which expects .columns[col]
    return {
        "columns": {
            col: summary[col]["tasks"]
            for col in kanban.COLUMNS
        },
        "metadata": summary.get("metadata", {}),
    }


@app.get("/api/kanban/{column}")
def api_kanban_column(column: str):
    """Get tasks in a specific column."""
    return kanban.get_column(column)


@app.post("/api/kanban/add")
def api_add_task(request: Request):
    """Add a new task."""
    data = request.query_params
    task = kanban.add_task(
        title=data.get("title", "Untitled"),
        column=data.get("column", "to-do"),
        priority=data.get("priority", "medium"),
        description=data.get("description", ""),
        assigned_to=data.get("assigned_to"),
        project=data.get("project"),
    )
    return task


@app.post("/api/kanban/move")
def api_move_task(request: Request):
    """Move a task to a different column."""
    data = request.query_params
    return kanban.move_task(data.get("task_id"), data.get("column"))


@app.get("/api/projects")
def api_projects():
    """List all projects."""
    return project_mgr.list_projects()


@app.get("/api/projects/{name}")
def api_project_detail(name: str):
    """Get project details."""
    project = project_mgr.get_project(name)
    if not project:
        return JSONResponse({"error": "Not found"}, status_code=404)
    return project


@app.get("/api/messages")
def api_messages():
    """Get recent message bus activity."""
    log_candidates = [
        BASE_DIR / "logs" / "message-log.json",
        BASE_DIR / "logs" / "message_log.json",
    ]
    for log_path in log_candidates:
        if log_path.exists():
            with open(log_path) as f:
                log = json.load(f)
            return log[-200:]  # Last 200 messages
    return []


@app.get("/api/messages/inbox")
def api_messages_inbox():
    """Get all unread mailbox messages across agents."""
    unread = []
    mailboxes_dir = BASE_DIR / "mailboxes"
    if not mailboxes_dir.exists():
        return []
    for agent_dir in mailboxes_dir.iterdir():
        inbox = agent_dir / "inbox"
        if not inbox.exists():
            continue
        for msg_file in sorted(inbox.glob("*.json")):
            with open(msg_file) as f:
                msg = json.load(f)
            msg["_folder"] = "inbox"
            msg["_agent"] = agent_dir.name
            unread.append(msg)
    unread.sort(key=lambda m: m.get("timestamp", ""), reverse=True)
    return unread


def _find_message_path(message_id: str):
    mailboxes_dir = BASE_DIR / "mailboxes"
    if not mailboxes_dir.exists():
        return None
    for agent_dir in mailboxes_dir.iterdir():
        for folder_name in ("inbox", "read", "outbox"):
            folder = agent_dir / folder_name
            if not folder.exists():
                continue
            candidate = folder / f"{message_id}.json"
            if candidate.exists():
                return candidate
    return None


@app.get("/api/messages/{message_id}")
def api_message_detail(message_id: str):
    """Get a single message and its mailbox body."""
    log_candidates = [BASE_DIR / "logs" / "message-log.json", BASE_DIR / "logs" / "message_log.json"]
    for log_path in log_candidates:
        if not log_path.exists():
            continue
        with open(log_path) as f:
            log = json.load(f)
        for msg in reversed(log):
            if msg.get("id") == message_id:
                return msg
    candidate = _find_message_path(message_id)
    if candidate and candidate.exists():
        with open(candidate) as f:
            return json.load(f)
    return JSONResponse({"error": "Not found"}, status_code=404)


@app.post("/api/messages/{message_id}/mark-read")
def api_message_mark_read(message_id: str):
    """Move a message from inbox to read."""
    candidate = _find_message_path(message_id)
    if not candidate or not candidate.exists():
        return JSONResponse({"error": "Not found"}, status_code=404)
    if candidate.parent.name == "inbox":
        read_dir = candidate.parent.parent / "read"
        read_dir.mkdir(parents=True, exist_ok=True)
        target = read_dir / candidate.name
        candidate.rename(target)
        with open(target) as f:
            return json.load(f)
    with open(candidate) as f:
        return json.load(f)


@app.get("/api/canonical-checks")
def api_canonical_checks():
    """Lightweight audit of canonical stores for dashboard visibility."""
    projects = project_mgr.list_projects()
    log_exists = (BASE_DIR / "logs" / "message-log.json").exists()
    return {
        "project_count": len(projects),
        "message_log_exists": log_exists,
        "canonical_project_store": str(BASE_DIR / "projects" / "master"),
        "canonical_message_log": str(BASE_DIR / "logs" / "message-log.json"),
    }


@app.get("/api/status")
def api_status():
    """System status overview."""
    projects = project_mgr.list_projects()
    board = kanban.get_board_summary()

    # Count unread messages
    unread = 0
    mailboxes_dir = BASE_DIR / "mailboxes"
    if mailboxes_dir.exists():
        for agent_dir in mailboxes_dir.iterdir():
            inbox = agent_dir / "inbox"
            if inbox.exists():
                unread += len(list(inbox.glob("*.json")))

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "projects_count": len(projects),
        "projects": [{"name": p.get("name"), "phase": p.get("phase")} for p in projects],
        "board": board.get("metadata", {}),
        "unread_messages": unread,
    }


# ── MAIN DASHBOARD HTML ─────────────────────────────────────────

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Council of Agents — Dashboard</title>
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #0d1117; color: #c9d1d9; }

  .header {
    background: #161b22; border-bottom: 1px solid #30363d;
    padding: 16px 24px; display: flex; justify-content: space-between; align-items: center;
  }
  .header h1 { color: #58a6ff; font-size: 20px; }
  .header .status { color: #8b949e; font-size: 13px; }

  .nav {
    background: #161b22; border-bottom: 1px solid #30363d;
    padding: 0 24px; display: flex; gap: 4px;
  }
  .nav button {
    background: none; border: none; color: #8b949e; padding: 12px 16px;
    cursor: pointer; font-size: 14px; border-bottom: 2px solid transparent;
  }
  .nav button:hover { color: #c9d1d9; }
  .nav button.active { color: #58a6ff; border-bottom-color: #58a6ff; }

  .content { padding: 24px; }

  /* Kanban Board */
  .kanban { display: flex; gap: 16px; overflow-x: auto; }
  .kanban-col {
    min-width: 260px; background: #161b22; border: 1px solid #30363d;
    border-radius: 8px; padding: 12px;
  }
  .kanban-col h3 { color: #8b949e; font-size: 13px; text-transform: uppercase; margin-bottom: 12px; }
  .kanban-col h3 span { color: #58a6ff; margin-left: 4px; }
  .kanban-col.drag-over { border-color: #58a6ff !important; background: #1c2333; }
  .task-card {
    background: #0d1117; border: 1px solid #30363d; border-radius: 6px;
    padding: 10px 12px; margin-bottom: 8px; cursor: grab;
  }
  .task-card:hover { border-color: #58a6ff; cursor: grab; }
  .task-card:active { cursor: grabbing; }
  .task-card .title { font-size: 14px; margin-bottom: 4px; }
  .task-card .meta { font-size: 11px; color: #8b949e; display: flex; justify-content: space-between; }
  .task-card .priority {
    display: inline-block; padding: 1px 6px; border-radius: 10px; font-size: 10px; font-weight: bold;
  }
  .priority-critical { background: #f85149; color: white; }
  .priority-high { background: #d29922; color: white; }
  .priority-medium { background: #3fb950; color: white; }
  .priority-low { background: #8b949e; color: white; }

  /* Projects Table */
  .projects-table { width: 100%; border-collapse: collapse; }
  .projects-table th, .projects-table td {
    text-align: left; padding: 10px 12px; border-bottom: 1px solid #21262d; font-size: 14px;
  }
  .projects-table th { color: #8b949e; font-weight: 600; font-size: 12px; text-transform: uppercase; }
  .phase-badge {
    display: inline-block; padding: 2px 8px; border-radius: 12px; font-size: 11px; font-weight: 600;
    background: #1f6feb; color: white;
  }

  /* Activity Log */
  .activity-log { list-style: none; }
  .activity-item {
    padding: 8px 0; border-bottom: 1px solid #21262d; font-size: 13px;
    display: flex; gap: 12px;
  }
  .activity-item .time { color: #484f58; min-width: 80px; }
  .activity-item .agent { color: #58a6ff; min-width: 120px; }
  .activity-item .action { color: #c9d1d9; }

  /* Status Cards */
  .stats { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 24px; }
  .stat-card {
    background: #161b22; border: 1px solid #30363d; border-radius: 8px; padding: 16px;
    text-align: center;
  }
  .stat-card .value { font-size: 28px; font-weight: bold; color: #58a6ff; }
  .stat-card .label { font-size: 12px; color: #8b949e; margin-top: 4px; }

  .home-projects {
    margin: 20px 24px 0;
    padding: 16px;
    background: #11161d;
    border: 1px solid #30363d;
    border-radius: 10px;
  }
  .home-projects-title {
    font-size: 13px;
    text-transform: uppercase;
    letter-spacing: .06em;
    color: #8b949e;
    margin-bottom: 12px;
  }
  .home-projects-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 12px;
  }
  .home-project-card {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 14px;
  }
  .home-project-card .name { color: #58a6ff; font-weight: 700; margin-bottom: 6px; }
  .home-project-card .meta { color: #8b949e; font-size: 12px; line-height: 1.5; }

  .hidden { display: none; }
  .add-task-btn {
    background: #238636; color: white; border: none; padding: 6px 12px;
    border-radius: 4px; cursor: pointer; font-size: 12px; margin-top: 8px;
  }
  .add-task-btn:hover { background: #2ea043; }

  /* Scrollbar */
  ::-webkit-scrollbar { width: 8px; height: 8px; }
  ::-webkit-scrollbar-track { background: #0d1117; }
  ::-webkit-scrollbar-thumb { background: #30363d; border-radius: 4px; }
</style>
</head>
<body>

<div class="header">
  <h1>COUNCIL OF AGENTS</h1>
  <div class="status" id="header-status">Loading...</div>
</div>

<div class="home-projects" id="home-projects">
  <div class="home-projects-title">Projects at a glance</div>
  <div class="home-projects-grid" id="home-projects-grid">
    <div class="home-project-card">Loading projects...</div>
  </div>
</div>

<div class="nav">
  <button onclick="showTab('kanban')">Kanban Board</button>
  <button class="active" onclick="showTab('projects')">Projects</button>
  <button onclick="showTab('activity')">Agent Activity</button>
  <button onclick="showTab('overview')">System Overview</button>
</div>

<div class="content">

  <!-- KANBAN TAB -->
  <div id="tab-kanban">
    <div class="kanban" id="kanban-board">
      <div class="kanban-col"><h3>Loading...</h3></div>
    </div>
  </div>

  <!-- PROJECTS TAB -->
  <div id="tab-projects" class="hidden">
    <table class="projects-table" id="projects-table">
      <thead><tr><th>Project</th><th>Client</th><th>Phase</th><th>Status</th><th>Deadline</th></tr></thead>
      <tbody></tbody>
    </table>
  </div>

  <!-- ACTIVITY TAB -->
  <div id="tab-activity" class="hidden">
    <h2 style="margin-bottom: 16px; color: #c9d1d9;">Agent Activity Log</h2>
    <ul class="activity-log" id="activity-log"><li class="activity-item">Loading...</li></ul>
  </div>

  <!-- OVERVIEW TAB -->
  <div id="tab-overview" class="hidden">
    <div class="stats" id="stats"></div>
    <h3 style="margin-bottom: 12px; color: #8b949e; font-size: 13px;">PROJECTS</h3>
    <div id="overview-projects"></div>
  </div>

</div>

<script>
function showTab(name) {
  document.querySelectorAll('[id^="tab-"]').forEach(el => el.classList.add('hidden'));
  document.getElementById('tab-' + name).classList.remove('hidden');
  document.querySelectorAll('.nav button').forEach(b => b.classList.remove('active'));
  event.target.classList.add('active');
  if (name === 'kanban') loadKanban();
  if (name === 'projects') loadProjects();
  if (name === 'activity') loadActivity();
  if (name === 'overview') loadOverview();
}

// ── DRAG AND DROP ────────────────────────────────────────────
let draggedTaskId = null;

function enableDragAndDrop() {
  // Make cards draggable
  document.querySelectorAll('.task-card').forEach(card => {
    card.addEventListener('dragstart', function(e) {
      draggedTaskId = this.dataset.id;
      this.style.opacity = '0.5';
      e.dataTransfer.effectAllowed = 'move';
    });
    card.addEventListener('dragend', function() {
      this.style.opacity = '1';
      draggedTaskId = null;
    });
  });

  // Make columns drop targets
  document.querySelectorAll('.kanban-col').forEach(col => {
    col.addEventListener('dragover', function(e) {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'move';
      this.classList.add('drag-over');
    });
    col.addEventListener('dragleave', function() {
      this.classList.remove('drag-over');
    });
    col.addEventListener('drop', async function(e) {
      e.preventDefault();
      this.classList.remove('drag-over');
      if (!draggedTaskId) return;
      // Find which column we dropped on
      const columnHeadings = { 'TO DO': 'to-do', 'IN PROGRESS': 'in-progress', 'REVIEW': 'review', 'DONE': 'done' };
      const h3 = this.querySelector('h3');
      if (!h3) return;
      const label = h3.childNodes[0].textContent.trim();
      const targetCol = columnHeadings[label];
      if (targetCol) {
        await moveTask(draggedTaskId, targetCol);
      }
    });
  });
}

async function moveTask(taskId, newColumn) {
  try {
    await fetch('/api/kanban/move?task_id=' + encodeURIComponent(taskId) + '&column=' + encodeURIComponent(newColumn));
    loadKanban();
  } catch(e) {
    console.error('Move failed:', e);
  }
}

async function loadKanban() {
  try {
    const data = await (await fetch('/api/kanban')).json();
    const cols = ['to-do', 'in-progress', 'review', 'done'];
    const labels = ['TO DO', 'IN PROGRESS', 'REVIEW', 'DONE'];
    let html = '';
    cols.forEach((col, i) => {
      const tasks = data.columns[col] || [];
      html += `<div class="kanban-col" data-column="${col}"><h3>${labels[i]} <span>(${tasks.length})</span></h3>`;
      tasks.forEach(t => {
        html += `<div class="task-card" draggable="true" data-id="${t.id}">
          <div class="title">${t.title}</div>
          <div class="meta">
            <span class="priority priority-${t.priority || 'medium'}">${t.priority || 'medium'}</span>
            <span>${t.assigned_to || 'unassigned'}</span>
          </div>
        </div>`;
      });
      html += `<button class="add-task-btn" onclick="addTask('${col}')">+ Add Task</button>`;
      html += '</div>';
    });
    document.getElementById('kanban-board').innerHTML = html;
    enableDragAndDrop();
  } catch(e) {
    document.getElementById('kanban-board').innerHTML = '<p>Could not load kanban board.</p>';
  }
}

async function loadProjects() {
  try {
    const projects = await (await fetch('/api/projects')).json();
    const tbody = document.querySelector('#projects-table tbody');
    if (!projects.length) { tbody.innerHTML = '<tr><td colspan="5">No projects yet.</td></tr>'; return; }
    tbody.innerHTML = projects.map(p => `<tr>
      <td style="color:#58a6ff;font-weight:600">${p.name || '?'}</td>
      <td>${p.client || '?'}</td>
      <td><span class="phase-badge">${p.phase || 'none'}</span></td>
      <td>${p.status || '?'}</td>
      <td>${p.deadline || 'Not set'}</td>
    </tr>`).join('');
  } catch(e) {
    document.querySelector('#projects-table tbody').innerHTML = '<tr><td colspan="5">Error loading projects.</td></tr>';
  }
}

async function loadActivity() {
  try {
    const msgs = await (await fetch('/api/messages')).json();
    const unread = await (await fetch('/api/messages/inbox')).json();
    const list = document.getElementById('activity-log');
    if (!msgs.length && !unread.length) { list.innerHTML = '<li class="activity-item">No messages yet.</li>'; return; }
    const merged = [...unread.map(m => ({...m, _unread: true})), ...msgs.map(m => ({...m, _unread: false}))]
      .filter((m, idx, arr) => arr.findIndex(x => x.id === m.id) === idx)
      .sort((a, b) => (b.timestamp || '').localeCompare(a.timestamp || ''));
    list.innerHTML = merged.slice(0, 60).map(m => {
      const time = m.timestamp ? m.timestamp.split('T')[1]?.slice(0,8) : '';
      const badge = m._unread ? ' <span style="color:#ff7b72">[unread]</span>' : '';
      const short = m.content?.message || m.content?.from_founder || m.content?.project_name || '';
      const preview = short ? ` — ${String(short).slice(0, 60)}` : '';
      return `<li class="activity-item" style="cursor:pointer" onclick="openMessage('${m.id}')">
        <span class="time">${time || '?'}</span>
        <span class="agent">${m.from || '?'}</span>
        <span class="action">${m.type || '?'} &rarr; ${m.to || '?'}${badge}${preview}</span>
      </li>`;
    }).join('');
  } catch(e) {
    document.getElementById('activity-log').innerHTML = '<li class="activity-item">Error loading activity.</li>';
  }
}

async function openMessage(messageId) {
  try {
    const msg = await (await fetch('/api/messages/' + encodeURIComponent(messageId))).json();
    alert(JSON.stringify(msg, null, 2));
    await fetch('/api/messages/' + encodeURIComponent(messageId) + '/mark-read', { method: 'POST' });
    loadActivity();
    loadLiveStatus();
  } catch(e) {
    alert('Could not open message: ' + e.message);
  }
}

function renderHomeProjects(projects) {
  const el = document.getElementById('home-projects-grid');
  if (!el) return;
  if (!projects || !projects.length) {
    el.innerHTML = '<div class="home-project-card">No projects yet.</div>';
    return;
  }
  el.innerHTML = projects.slice(0, 6).map(p => `
    <div class="home-project-card">
      <div class="name">${p.name || '?'}</div>
      <div class="meta">Client: ${p.client || '?'}<br>Phase: ${p.phase || 'none'}<br>Status: ${p.status || '?'}</div>
    </div>
  `).join('');
}

async function loadCanonicalChecks() {
  try {
    const checks = await (await fetch('/api/canonical-checks')).json();
    const header = document.getElementById('header-status');
    if (header) {
      header.textContent = `Projects: ${checks.project_count} | Canonical log: ${checks.message_log_exists ? 'OK' : 'MISSING'}`;
      header.title = `Projects store: ${checks.canonical_project_store}\nMessage log: ${checks.canonical_message_log}`;
    }
  } catch(e) {
    console.error('Canonical check failed:', e);
  }
}

async function loadOverview() {
  try {
    const status = await (await fetch('/api/status')).json();
    document.getElementById('header-status').textContent =
      `Projects: ${status.projects_count} | Unread: ${status.unread_messages} | ${status.timestamp?.slice(0,19) || ''}`;

    document.getElementById('stats').innerHTML = `
      <div class="stat-card"><div class="value">${status.projects_count}</div><div class="label">Projects</div></div>
      <div class="stat-card"><div class="value">${status.board?.total_tasks || 0}</div><div class="label">Total Tasks</div></div>
      <div class="stat-card"><div class="value">${status.board?.completed_tasks || 0}</div><div class="label">Completed</div></div>
      <div class="stat-card"><div class="value">${status.unread_messages}</div><div class="label">Unread Messages</div></div>
    `;

    const projHtml = status.projects.length ? status.projects.map(p =>
      `<div style="padding:8px 0;border-bottom:1px solid #21262d;font-size:14px;">
        <span style="color:#58a6ff;font-weight:600">${p.name}</span>
        <span class="phase-badge" style="margin-left:8px">${p.phase || 'none'}</span>
      </div>`
    ).join('') : '<p style="color:#8b949e">No projects yet.</p>';
    document.getElementById('overview-projects').innerHTML = projHtml;
    renderHomeProjects(status.projects || []);
  } catch(e) {
    document.getElementById('stats').innerHTML = '<p>Error loading status.</p>';
  }
}

async function loadLiveStatus() {
  try {
    const status = await (await fetch('/api/status')).json();
    const unread = await (await fetch('/api/messages/inbox')).json();
    const header = document.getElementById('header-status');
    if (header) {
      header.textContent = `Projects: ${status.projects_count} | Unread: ${unread.length} | ${status.timestamp?.slice(0,19) || ''}`;
    }
  } catch(e) {
    console.error('Live status failed:', e);
  }
}

function addTask(column) {
  const title = prompt('Task title:');
  if (!title) return;
  fetch('/api/kanban/add?title=' + encodeURIComponent(title) + '&column=' + column)
    .then(() => loadKanban());
}

// Auto-refresh every 30 seconds
loadCanonicalChecks();
loadKanban();
loadOverview();
setInterval(() => {
  const active = document.querySelector('.nav button.active');
  if (active && active.textContent.includes('Kanban')) loadKanban();
  if (active && active.textContent.includes('Activity')) loadActivity();
  loadCanonicalChecks();
  loadLiveStatus();
}, 5000);
</script>
</body>
</html>
"""


@app.get("/", response_class=HTMLResponse)
def dashboard():
    """Serve the main dashboard page."""
    return DASHBOARD_HTML


if __name__ == "__main__":
    import uvicorn
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"\n  Council of Agents Dashboard")
    print(f"  Listening on http://0.0.0.0:{port}")
    print(f"  Access via your Tailscale IP or localhost\n")
    uvicorn.run(app, host="0.0.0.0", port=port)
