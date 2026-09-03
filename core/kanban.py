"""
Council of Agents — Kanban Board
File-based task management with To Do → In Progress → Review → Done columns.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
import uuid


class KanbanBoard:
    """File-based Kanban board for task management."""

    COLUMNS = ["to-do", "in-progress", "review", "done"]

    # Priority levels
    PRIORITIES = {
        "critical": 4,
        "high": 3,
        "medium": 2,
        "low": 1
    }

    def __init__(self, board_path):
        self.board_path = Path(board_path)
        self.board_file = self.board_path / "kanban.json"
        self.board_path.mkdir(parents=True, exist_ok=True)
        self._ensure_board()

    def _ensure_board(self):
        """Create board file if it doesn't exist."""
        if not self.board_file.exists():
            board = {
                "created": datetime.now(timezone.utc).isoformat(),
                "columns": {col: [] for col in self.COLUMNS},
                "metadata": {
                    "total_tasks": 0,
                    "completed_tasks": 0
                }
            }
            self._save_board(board)

    def _load_board(self):
        """Load board from file."""
        with open(self.board_file) as f:
            return json.load(f)

    def _save_board(self, board):
        """Save board to file."""
        board["metadata"]["total_tasks"] = sum(
            len(tasks) for tasks in board["columns"].values()
        )
        board["metadata"]["completed_tasks"] = len(board["columns"]["done"])
        with open(self.board_file, "w") as f:
            json.dump(board, f, indent=2)

    def add_task(self, title, column="to-do", priority="medium",
                 description="", assigned_to=None, project=None,
                 due_date=None, tags=None):
        """
        Add a new task to the board.

        Args:
            title: Task title
            column: Column to add to (to-do, in-progress, review, done)
            priority: critical, high, medium, low
            description: Task description
            assigned_to: Agent or person assigned
            project: Associated project name
            due_date: Due date (ISO format)
            tags: List of tags

        Returns:
            The created task dict
        """
        if column not in self.COLUMNS:
            return {"error": f"Invalid column: {column}"}

        task = {
            "id": str(uuid.uuid4())[:8],
            "title": title,
            "description": description,
            "column": column,
            "priority": priority,
            "priority_value": self.PRIORITIES.get(priority, 2),
            "assigned_to": assigned_to,
            "project": project,
            "due_date": due_date,
            "tags": tags or [],
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "moved_at": None
        }

        board = self._load_board()
        board["columns"][column].append(task)
        self._save_board(board)
        return task

    def move_task(self, task_id, new_column):
        """Move a task to a different column."""
        if new_column not in self.COLUMNS:
            return {"error": f"Invalid column: {new_column}"}

        board = self._load_board()

        # Find and remove task from current column
        task = None
        for col in self.COLUMNS:
            for t in board["columns"][col]:
                if t["id"] == task_id:
                    task = t
                    board["columns"][col].remove(t)
                    break
            if task:
                break

        if not task:
            return {"error": f"Task {task_id} not found"}

        # Update and add to new column
        task["column"] = new_column
        task["moved_at"] = datetime.now(timezone.utc).isoformat()
        task["updated_at"] = datetime.now(timezone.utc).isoformat()
        board["columns"][new_column].append(task)
        self._save_board(board)
        return task

    def update_task(self, task_id, **kwargs):
        """Update task fields."""
        board = self._load_board()

        for col in self.COLUMNS:
            for task in board["columns"][col]:
                if task["id"] == task_id:
                    for key, value in kwargs.items():
                        if key in task and key != "id":
                            task[key] = value
                    task["updated_at"] = datetime.now(timezone.utc).isoformat()
                    self._save_board(board)
                    return task

        return {"error": f"Task {task_id} not found"}

    def delete_task(self, task_id):
        """Delete a task."""
        board = self._load_board()

        for col in self.COLUMNS:
            for task in board["columns"][col]:
                if task["id"] == task_id:
                    board["columns"][col].remove(task)
                    self._save_board(board)
                    return {"status": "deleted", "task_id": task_id}

        return {"error": f"Task {task_id} not found"}

    def get_column(self, column):
        """Get all tasks in a column, sorted by priority."""
        board = self._load_board()
        tasks = board["columns"].get(column, [])
        return sorted(tasks, key=lambda t: t.get("priority_value", 2), reverse=True)

    def get_all_tasks(self):
        """Get all tasks across all columns."""
        board = self._load_board()
        all_tasks = []
        for col in self.COLUMNS:
            all_tasks.extend(board["columns"][col])
        return all_tasks

    def get_tasks_by_agent(self, agent_id):
        """Get all tasks assigned to a specific agent."""
        board = self._load_board()
        tasks = []
        for col in self.COLUMNS:
            for task in board["columns"][col]:
                if task.get("assigned_to") == agent_id:
                    tasks.append(task)
        return tasks

    def get_tasks_by_project(self, project_name):
        """Get all tasks for a specific project."""
        board = self._load_board()
        tasks = []
        for col in self.COLUMNS:
            for task in board["columns"][col]:
                if task.get("project") == project_name:
                    tasks.append(task)
        return tasks

    def get_board_summary(self):
        """Get a summary of the board state."""
        board = self._load_board()
        summary = {}
        for col in self.COLUMNS:
            tasks = board["columns"][col]
            summary[col] = {
                "count": len(tasks),
                "critical": len([t for t in tasks if t.get("priority") == "critical"]),
                "high": len([t for t in tasks if t.get("priority") == "high"]),
                "tasks": [{"id": t["id"], "title": t["title"],
                           "priority": t.get("priority", "medium"),
                           "assigned_to": t.get("assigned_to")}
                          for t in tasks]
            }
        summary["metadata"] = board["metadata"]
        return summary

    def get_overdue_tasks(self):
        """Get tasks past their due date."""
        now = datetime.now(timezone.utc)
        overdue = []
        for col in self.COLUMNS:
            if col == "done":
                continue
            for task in self.get_column(col):
                if task.get("due_date"):
                    due = datetime.fromisoformat(task["due_date"].replace("Z", "+00:00"))
                    if due < now:
                        overdue.append(task)
        return overdue

    def search_tasks(self, query):
        """Search tasks by title or description."""
        query_lower = query.lower()
        results = []
        for task in self.get_all_tasks():
            if (query_lower in task["title"].lower() or
                query_lower in task.get("description", "").lower()):
                results.append(task)
        return results

    def clear_done(self):
        """Clear all done tasks (archive them)."""
        board = self._load_board()
        done_tasks = board["columns"]["done"]

        # Archive done tasks
        archive_dir = self.board_path / "archive"
        archive_dir.mkdir(exist_ok=True)
        archive_file = archive_dir / f"done-{datetime.now().strftime('%Y-%m-%d')}.json"
        with open(archive_file, "w") as f:
            json.dump(done_tasks, f, indent=2)

        board["columns"]["done"] = []
        self._save_board(board)
        return {"archived": len(done_tasks), "file": str(archive_file)}
