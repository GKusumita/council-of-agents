"""Legacy agent entrypoints delegate to canonical execution and its evidence."""
import json
from pathlib import Path
from core.service import CouncilService
from core.project_manager import ProjectManager
from core.kanban import KanbanBoard
from core.state import uid, now, valid_evidence
from core.deliverables import verify_files
from core.runtime_paths import CouncilError

class AgentFacade:
    agent_id = "manager"
    def __init__(self, base_dir, config_dir=None, **kwargs):
        self.service = CouncilService(base_dir)
        self.state = self.service.state
        self.project_manager = ProjectManager(base_dir)
        self.base_dir = self.state.paths.source
        self.config_dir = Path(config_dir) if config_dir else self.base_dir/"config"

    def handle_task(self, task_brief, context=None):
        context = context or {}
        project = context.get("project") or task_brief.get("project")
        if not project:
            raise CouncilError("An explicit project is required")
        brief = task_brief.get("founder_request") or task_brief.get("requirements") or task_brief.get("brief_text")
        return self.service.submit(project, brief, context.get("operation_id") or uid())

    def evidence(self, project_name, role=None):
        project = self.state.require_project(project_name)
        jobs = [j for j in self.state.jobs() if j["project_id"] == project["id"]]
        if not jobs or jobs[0]["state"] not in ("review", "done"):
            return {"overall_result":"FAIL", "status":"missing-evidence", "project":project_name}
        result = jobs[0]["result"]
        if not valid_evidence(result) or (role and role not in result["reports"]):
            return {"overall_result":"FAIL", "status":"invalid-evidence"}
        try:
            verify_files(self.state, jobs[0])
        except CouncilError:
            return {"overall_result":"FAIL", "status":"stale-evidence"}
        return {"overall_result":"PASS", "status":"verified", "job_id":jobs[0]["id"],
                "artifact_hash":result["artifact_hash"], "report":result["reports"].get(role) if role else result}

    def submit_solution(self, project_name, solution_text, artifacts=None):
        raise CouncilError("Submit solutions through the controlled task workflow; text is not completion evidence")

    def participate_in_standup(self, project_name, context=None):
        p = self.state.require_project(project_name)
        return {"agent":self.agent_id, "project":p["name"],
                "jobs":[j for j in self.state.jobs() if j["project_id"] == p["id"]]}

    def handle_refactoring_request(self, project_name, feedback):
        p = self.state.require_project(project_name)
        jobs=[j for j in self.state.jobs() if j["project_id"] == p["id"]]
        if not jobs:
            raise CouncilError("No candidate to revise")
        return self.service.revise(jobs[0]["id"],feedback)

class ManagerFacade(AgentFacade):
    def __init__(self, base_dir, config_dir=None, scribe=None):
        super().__init__(base_dir,config_dir)
        self.scribe=scribe
    def create_task_brief(self, project_name, founder_request, requirements=None):
        p=self.state.require_project(project_name)
        return {"project":p["id"],"founder_request":founder_request,"requirements":requirements or p.get("requirements"),
                "brief_text":founder_request,"created_at":now()}
    def route_from_cos(self, founder_message, project_name=None):
        if not project_name:
            raise CouncilError("Specify a project before assigning work")
        return self.service.submit(project_name,founder_message,uid())
    def route_to_agent(self, from_agent, to_agent, task_brief, context=None):
        return self.handle_task(task_brief,context)
    def advance_phase(self, project_name, current_phase_output=None):
        raise CouncilError("Only verified execution can advance a project")
    def check_inbox(self):
        return self.service.drain_messages()
    def get_status(self):
        return {"projects":self.project_manager.list_projects(),"jobs":self.state.jobs()}
    def run_standup(self, project_name, agents=None):
        return self.participate_in_standup(project_name)
    def resolve_dispute(self, project_name, *args, **kwargs):
        p=self.state.require_project(project_name)
        return self.state.put("blocker",dict(id=uid(),project_id=p["id"],status="open",
                              message="Dispute requires explicit evidence review",created_at=now()))

class ScribeFacade(AgentFacade):
    agent_id = "scribe"

    def __init__(self, base_dir, config_dir=None, kanban=None):
        super().__init__(base_dir,config_dir)
        self.kanban=kanban or KanbanBoard(self.base_dir/"projects/master")
    def create_work_task(self, title, assigned_to, project_name="general",priority="medium",description=""):
        return self.kanban.add_task(title,assigned_to=assigned_to,project=project_name,priority=priority,description=description)
    def update_task_phase(self, task_id, new_column):
        return self.kanban.move_task(task_id,new_column)
    def sync_project_tasks(self, project_name, agents, phase="development"):
        existing=self.kanban.get_tasks_by_project(project_name)
        return existing  # Durable workflow owns assignment creation and deduplication.
    def record_decision(self, project_name, phase, decision, agent, reasoning=""):
        return self.project_manager.add_decision(project_name,phase,decision,agent,reasoning)
    def record_lesson(self, project_name, phase, lesson, agent):
        return self.project_manager.add_lesson(project_name,phase,lesson,agent)
    def record_phase_transition(self, project_name, from_phase, to_phase, agent="scribe"):
        p=self.state.require_project(project_name)
        with self.state.transaction() as db:
            self.state.event(db,"reported-transition",p["id"],dict(from_phase=from_phase,to_phase=to_phase,agent=agent))
        return {"recorded":True,"advanced":False}
    def generate_standup_summary(self, project_name, standup_data):
        p=self.state.require_project(project_name)
        return self.state.put("standup",dict(id=uid(),project_id=p["id"],data=standup_data,at=now()))
    def write_reflection_log(self, project_name, phase, reflections):
        return self.record_lesson(project_name,phase,json.dumps(reflections),"scribe")
    def detect_skill_patterns(self, project_name):
        self.state.require_project(project_name)
        return []
    def update_master_file(self, project_name, updates):
        return self.project_manager.update_project(project_name,**updates)
    def get_project_summary(self, project_name):
        return {"project":project_name,"overview":self.project_manager.get_project(project_name)}
    def generate_project_report(self, project_name):
        return json.dumps(self.get_project_summary(project_name),indent=2)
