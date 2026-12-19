"""Transactional task board with the original public interface."""
from pathlib import Path
from datetime import datetime, timezone
from core.state import State, now, uid
from core.runtime_paths import CouncilError

class KanbanBoard:
    COLUMNS = ["to-do", "in-progress", "review", "done"]
    PRIORITIES = {"critical": 4, "high": 3, "medium": 2, "low": 1}

    def __init__(self, board_path):
        self.board_path = Path(board_path)
        self.state = State(self.board_path.parent.parent if self.board_path.name == "master" else self.board_path)
        self.state.ready()

    def _display(self, task, projects=None):
        task = dict(task)
        task["priority_value"] = self.PRIORITIES[task.get("priority", "medium")]
        project_id = task.get("project_id")
        p = projects.get(project_id) if projects is not None else None
        if projects is None and project_id:
            p = self.state.get("project", project_id)
        task["project"] = p["name"] if p else task.get("legacy_project")
        return task

    def add_task(self, title, column="to-do", priority="medium", description="", assigned_to=None,
                 project=None, due_date=None, tags=None):
        if (column not in self.COLUMNS or not isinstance(priority, str) or priority not in self.PRIORITIES
                or not isinstance(title, str) or not title.strip() or not isinstance(description, str)):
            raise CouncilError("Invalid task title, column or priority")
        with self.state.transaction() as db:
            p = self.state.require_project(project, db) if project and project != "general" else None
            task = dict(id=uid(), title=title, column=column, priority=priority, description=description,
                        assigned_to=assigned_to, project_id=p["id"] if p else None, due_date=due_date,
                        tags=tags or [], created_at=now(), updated_at=now())
            self.state.put("task", task, db)
        return self._display(task)

    def move_task(self, task_id, new_column):
        if new_column not in self.COLUMNS:
            raise CouncilError("Invalid column")
        with self.state.transaction() as db:
            task = self.state.get("task", task_id, db)
            if not task:
                raise CouncilError("Task not found")
            if task.get("archived"):
                raise CouncilError("Archived tasks cannot be moved")
            if task.get("job_id"):
                job = self.state.job(task["job_id"], db)
                if new_column == "done" and job["state"] != "done":
                    raise CouncilError("Accept verified work before marking it done")
                if new_column != task["column"]:
                    raise CouncilError("Managed tasks move automatically. Use Runs to change their state.")
            else:
                task.update(column=new_column, updated_at=now(), moved_at=now())
                self.state.put("task", task, db)
        return self._display(task)

    def update_task(self, task_id, **kwargs):
        if set(kwargs) - {"title", "description", "priority", "assigned_to", "due_date", "tags"}:
            raise CouncilError("Use dedicated move and project operations")
        if "priority" in kwargs and (not isinstance(kwargs["priority"], str) or kwargs["priority"] not in self.PRIORITIES):
            raise CouncilError("Invalid priority")
        if "title" in kwargs and (not isinstance(kwargs["title"], str) or not kwargs["title"].strip()):
            raise CouncilError("Invalid task title")
        if "description" in kwargs and not isinstance(kwargs["description"], str):
            raise CouncilError("Invalid task description")
        with self.state.transaction() as db:
            task = self.state.get("task", task_id, db)
            if not task:
                raise CouncilError("Task not found")
            if task.get("job_id") and set(kwargs) & {"title", "description", "assigned_to"}:
                raise CouncilError("The Manager owns the task brief and assignment")
            task.update(kwargs, updated_at=now())
            self.state.put("task", task, db)
        return self._display(task)

    def delete_task(self, task_id):
        with self.state.transaction() as db:
            task = self.state.get("task", task_id, db)
            if not task:
                raise CouncilError("Task not found")
            if task.get("job_id"):
                raise CouncilError("Cancel managed work; do not delete its audit trail")
            db.execute("DELETE FROM records WHERE kind='task' AND id=?", (task_id,))
            self.state.event(db, "task_deleted", task_id, {})
        return {"status": "deleted", "task_id": task_id}

    def get_all_tasks(self):
        # Use a single read snapshot even when several runs change columns.
        with self.state.connect() as db:
            db.execute("BEGIN")
            projects = {p["id"]: p for p in self.state.items("project", db=db)}
            return [self._display(t, projects) for t in self.state.items("task", db=db) if not t.get("archived")]

    @staticmethod
    def _order(task):
        return -task["priority_value"], task.get("created_at") or ""

    def get_column(self, column):
        return sorted((t for t in self.get_all_tasks() if t["column"] == column), key=self._order)

    def get_tasks_by_agent(self, agent_id):
        return [t for t in self.get_all_tasks() if t.get("assigned_to") == agent_id]

    def get_tasks_by_project(self, project_name):
        p = self.state.require_project(project_name)
        return [t for t in self.get_all_tasks() if t.get("project_id") == p["id"]]

    def get_board_summary(self):
        result = {}
        columns = {col: [] for col in self.COLUMNS}
        for task in self.get_all_tasks():
            columns[task["column"]].append(task)
        for col in self.COLUMNS:
            tasks = sorted(columns[col], key=self._order)
            result[col] = dict(count=len(tasks), tasks=tasks,
                               critical=sum(t["priority"] == "critical" for t in tasks),
                               high=sum(t["priority"] == "high" for t in tasks))
        result["metadata"] = dict(total_tasks=sum(result[c]["count"] for c in self.COLUMNS),
                                  completed_tasks=result["done"]["count"])
        return result

    def search_tasks(self, query):
        return [t for t in self.get_all_tasks() if query.lower() in (t["title"]+" "+t.get("description", "")).lower()]

    def get_overdue_tasks(self):
        from core.local_time import local_datetime
        return [t for t in self.get_all_tasks() if t["column"] != "done" and t.get("due_date")
                and local_datetime(t["due_date"]) < datetime.now(timezone.utc)]

    def clear_done(self):
        with self.state.transaction() as db:
            tasks = [t for t in self.state.items("task", db=db) if t["column"] == "done" and not t.get("archived")]
            for task in tasks:
                task["archived"] = now()
                self.state.put("task", task, db)
            return {"archived": len(tasks), "file": str(self.state.paths.database)}
