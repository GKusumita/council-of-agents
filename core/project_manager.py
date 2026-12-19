"""Stable project identities and guarded lifecycle compatibility API."""
from core.state import State, now, uid
from core.runtime_paths import CouncilError, identifier, contained

PHASES = ["created", "briefed", "development", "verification", "qa", "operations", "review", "done"]

class ProjectManager:
    def __init__(self, base_dir):
        self.state = State(base_dir)
        self.state.ready()
        self.base_dir = self.state.paths.source
        self.projects_dir = self.state.paths.artifacts
        self.workspace_dir = self.state.paths.executions

    def create_project(self, project_name, client_name, requirements, deadline=None):
        if not isinstance(project_name, str) or not isinstance(client_name, str) or not isinstance(requirements, str):
            raise CouncilError("Project name, client and requirements must be text")
        identifier(project_name)
        with self.state.transaction() as db:
            if self.state.project(project_name, db):
                return False, "Project already exists"
            p = dict(id=uid(), name=project_name, client=client_name, requirements=requirements,
                     deadline=deadline, phase="created", status="created", created_at=now(),
                     agents_involved=[], decisions=[], lessons_learned=[])
            # A failed workspace allocation must not publish an unusable project.
            contained(self.workspace_dir, p["id"]).mkdir()
            contained(self.projects_dir, p["id"]).mkdir()
            self.state.put("project", p, db)
        return True, f"Project '{project_name}' created successfully"

    def get_project(self, project_name):
        p = self.state.project(project_name)
        if p:
            p["decisions"] = self.state.items("decision", p["id"])
            p["lessons_learned"] = self.state.items("lesson", p["id"])
        return p

    def update_project_phase(self, project_name, phase, evidence=None):
        with self.state.transaction() as db:
            p = self.state.require_project(project_name, db)
            if phase == p["phase"]:
                return True
            if p["phase"] not in PHASES or phase not in PHASES or PHASES.index(phase) != PHASES.index(p["phase"])+1:
                raise CouncilError("Illegal phase transition")
            if phase not in ("briefed", "development"):
                raise CouncilError("Phase advancement is owned by verified execution")
            p.update(phase=phase, status=phase, updated_at=now())
            self.state.put("project", p, db)
        return True

    def _note(self, kind, project_name, phase, text, agent, reasoning=""):
        with self.state.transaction() as db:
            p = self.state.require_project(project_name, db)
            return self.state.put(kind, dict(id=uid(), project_id=p["id"], phase=phase,
                                  **{kind: text}, agent=agent, reasoning=reasoning, timestamp=now(),
                                  accepted=agent == "founder", provenance="explicit-record"), db)

    def add_decision(self, project_name, phase, decision, agent, reasoning):
        return self._note("decision", project_name, phase, decision, agent, reasoning)

    def add_lesson(self, project_name, phase, lesson, agent):
        return self._note("lesson", project_name, phase, lesson, agent)

    def list_projects(self):
        return [p for p in self.state.items("project") if not p.get("deleted")]

    def delete_project(self, project_name):
        identifier(project_name)
        with self.state.transaction() as db:
            p = self.state.require_project(project_name, db)
            if db.execute("SELECT 1 FROM jobs WHERE project_id=? AND state IN ('queued','running','review','blocked')", (p["id"],)).fetchone():
                raise CouncilError("Resolve or cancel project work before archiving it")
            p.update(deleted=True, updated_at=now())
            self.state.put("project", p, db)
        return True, "Project archived; files and audit history retained"

    def update_project(self, project_name, **updates):
        if set(updates) - {"name", "client", "requirements", "deadline"}:
            raise CouncilError("Lifecycle state cannot be edited directly")
        with self.state.transaction() as db:
            p = self.state.require_project(project_name, db)
            if "name" in updates:
                identifier(updates["name"])
                existing = self.state.project(updates["name"], db)
                if existing and existing["id"] != p["id"]:
                    raise CouncilError("Project name already exists")
            p.update(updates, updated_at=now())
            self.state.put("project", p, db)
        return True, f"Project '{p['name']}' updated successfully"

    def get_workspace_path(self, project_name):
        return contained(self.workspace_dir, self.state.require_project(project_name)["id"])

    def get_project_path(self, project_name):
        return contained(self.projects_dir, self.state.require_project(project_name)["id"])
