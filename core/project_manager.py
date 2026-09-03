"""
Council of Agents — Project Manager
Manages project lifecycle, phases, and workspace.
"""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import yaml


class ProjectManager:
    """Manages project creation, lifecycle, and workspace."""

    def __init__(self, base_dir):
        self.base_dir = Path(base_dir)
        self.projects_dir = self.base_dir / "projects" / "master"
        self.workspace_dir = self.base_dir / "workspace"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.workspace_dir.mkdir(parents=True, exist_ok=True)

    def create_project(self, project_name, client_name, requirements,
                       deadline=None):
        """Create a new project with the standard folder structure."""
        project_dir = self.projects_dir / project_name
        workspace_project = self.workspace_dir / project_name

        if project_dir.exists():
            return False, f"Project '{project_name}' already exists"

        # Create project memory structure
        folders = [
            "memory/development/approaches",
            "memory/development/decisions",
            "memory/development/standups",
            "memory/development/disputes",
            "memory/verification/reports",
            "memory/verification/lessons",
            "memory/qa/test-reports",
            "memory/qa/bugs",
            "memory/qa/lessons",
            "memory/operations/deployments",
            "memory/operations/monitoring",
            "memory/operations/lessons",
            "memory/global/judge-reports",
            "memory/global/consensus-log",
            "skills"
        ]

        for folder in folders:
            (project_dir / folder).mkdir(parents=True, exist_ok=True)

        # Create workspace structure
        workspace_folders = ["src", "tests", "docs", "staging"]
        for folder in workspace_folders:
            (workspace_project / folder).mkdir(parents=True, exist_ok=True)

        # Create project overview
        overview = {
            "name": project_name,
            "client": client_name,
            "status": "created",
            "phase": "created",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "deadline": deadline,
            "requirements": requirements,
            "agents_involved": [],
            "decisions": [],
            "lessons_learned": []
        }

        with open(project_dir / "project-overview.yaml", "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        # Create requirements file
        with open(project_dir / "requirements.md", "w") as f:
            f.write(f"# Requirements: {project_name}\n\n")
            f.write(f"Client: {client_name}\n\n")
            f.write(f"## Overview\n\n{requirements}\n")

        # Initialize Git repo in workspace
        try:
            subprocess.run(
                ["git", "init"],
                cwd=str(workspace_project),
                capture_output=True
            )
            # Create .gitignore
            gitignore = workspace_project / ".gitignore"
            gitignore.write_text(
                "__pycache__/\n*.pyc\n.env\nvenv/\n*.egg-info/\n"
                ".pytest_cache/\n__pycache__/\n"
            )
            subprocess.run(
                ["git", "add", "."],
                cwd=str(workspace_project),
                capture_output=True
            )
            subprocess.run(
                ["git", "commit", "-m", "Initial project setup"],
                cwd=str(workspace_project),
                capture_output=True
            )
        except Exception as e:
            print(f"Warning: Git init failed: {e}")

        return True, f"Project '{project_name}' created successfully"

    def get_project(self, project_name):
        """Get project overview."""
        project_dir = self.projects_dir / project_name
        overview_path = project_dir / "project-overview.yaml"

        if not overview_path.exists():
            return None

        with open(overview_path) as f:
            return yaml.safe_load(f)

    def update_project_phase(self, project_name, phase):
        """Update the current phase of a project."""
        project_dir = self.projects_dir / project_name
        overview_path = project_dir / "project-overview.yaml"

        if not overview_path.exists():
            return False

        with open(overview_path) as f:
            overview = yaml.safe_load(f)

        overview["phase"] = phase
        overview["last_updated"] = datetime.now(timezone.utc).isoformat()

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        return True

    def add_decision(self, project_name, phase, decision, agent, reasoning):
        """Record a decision in the project memory."""
        project_dir = self.projects_dir / project_name
        overview_path = project_dir / "project-overview.yaml"

        with open(overview_path) as f:
            overview = yaml.safe_load(f)

        decision_entry = {
            "phase": phase,
            "decision": decision,
            "agent": agent,
            "reasoning": reasoning,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

        overview["decisions"].append(decision_entry)

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        # Also write to phase-specific decisions file
        decisions_file = project_dir / "memory" / phase / "decisions"
        decisions_file.mkdir(parents=True, exist_ok=True)
        decision_path = decisions_file / f"decision-{len(overview['decisions'])}.json"
        with open(decision_path, "w") as f:
            json.dump(decision_entry, f, indent=2)

    def add_lesson(self, project_name, phase, lesson, agent):
        """Record a lesson learned."""
        project_dir = self.projects_dir / project_name
        overview_path = project_dir / "project-overview.yaml"

        with open(overview_path) as f:
            overview = yaml.safe_load(f)

        lesson_entry = {
            "phase": phase,
            "lesson": lesson,
            "agent": agent,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }

        overview["lessons_learned"].append(lesson_entry)

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        # Write to phase-specific lessons file
        lessons_dir = project_dir / "memory" / phase / "lessons"
        lessons_dir.mkdir(parents=True, exist_ok=True)
        lesson_path = lessons_dir / f"lesson-{len(overview['lessons_learned'])}.json"
        with open(lesson_path, "w") as f:
            json.dump(lesson_entry, f, indent=2)

    def list_projects(self):
        """List all projects."""
        projects = []
        if self.projects_dir.exists():
            for p in sorted(self.projects_dir.iterdir()):
                if p.is_dir():
                    overview_path = p / "project-overview.yaml"
                    if overview_path.exists():
                        with open(overview_path) as f:
                            overview = yaml.safe_load(f)
                            projects.append(overview)
                    else:
                        projects.append({"name": p.name, "status": "no overview"})
        return projects

    def delete_project(self, project_name):
        """Delete a project and its workspace."""
        project_dir = self.projects_dir / project_name
        workspace_project = self.workspace_dir / project_name

        if not project_dir.exists() and not workspace_project.exists():
            return False, f"Project '{project_name}' not found"

        try:
            if project_dir.exists():
                import shutil
                shutil.rmtree(project_dir)
            if workspace_project.exists():
                import shutil
                shutil.rmtree(workspace_project)
            return True, f"Project '{project_name}' deleted successfully"
        except Exception as e:
            return False, f"Failed to delete project '{project_name}': {e}"

    def update_project(self, project_name, **updates):
        """Update project metadata and optionally rename the project."""
        project_dir = self.projects_dir / project_name
        overview_path = project_dir / "project-overview.yaml"

        if not overview_path.exists():
            return False, f"Project '{project_name}' not found"

        with open(overview_path) as f:
            overview = yaml.safe_load(f) or {}

        new_name = updates.get("name") or project_name
        new_name = str(new_name).strip() if new_name else project_name
        if new_name and new_name != project_name:
            new_project_dir = self.projects_dir / new_name
            new_workspace_dir = self.workspace_dir / new_name
            if new_project_dir.exists() or new_workspace_dir.exists():
                return False, f"Cannot rename project to '{new_name}' because that name already exists"
            project_dir.rename(new_project_dir)
            if (self.workspace_dir / project_name).exists():
                (self.workspace_dir / project_name).rename(new_workspace_dir)
            project_dir = new_project_dir
            overview_path = project_dir / "project-overview.yaml"
            overview["name"] = new_name

        for key in ["client", "status", "phase", "deadline", "requirements"]:
            if key in updates and updates[key] is not None:
                overview[key] = updates[key]

        overview["updated_at"] = datetime.now(timezone.utc).isoformat()

        with open(overview_path, "w") as f:
            yaml.dump(overview, f, default_flow_style=False)

        requirements = updates.get("requirements")
        if requirements is not None:
            requirements_path = project_dir / "requirements.md"
            client_name = overview.get("client", "Founder")
            with open(requirements_path, "w") as f:
                f.write(f"# Requirements: {overview.get('name', project_name)}\n\n")
                f.write(f"Client: {client_name}\n\n")
                f.write(f"## Overview\n\n{requirements}\n")

        return True, f"Project '{overview.get('name', project_name)}' updated successfully"

    def get_workspace_path(self, project_name):
        """Get the workspace path for a project."""
        return self.workspace_dir / project_name

    def get_project_path(self, project_name):
        """Get the project memory path."""
        return self.projects_dir / project_name
