"""Local HTTP application. Worker lifecycle belongs to the launched server."""
import asyncio
from contextlib import asynccontextmanager, suppress
import json
from pathlib import Path
from urllib.parse import urlparse
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, FileResponse, Response
from core.service import CouncilService
from core.project_manager import ProjectManager
from core.kanban import KanbanBoard
from core.message_bus import MessageBus
from core.runtime_paths import CouncilError
from core.background_workers import Runtime, get_manager_poller_status
from core.deliverables import download
from receptionist import api as desk_api
from receptionist.service import Receptionist


def create_app(source, run_worker=True):
    source = Path(source).resolve()
    components = {}

    def services():
        if not components:
            service = CouncilService(source)
            components.update(service=service, state=service.state, projects=ProjectManager(source),
                              board=KanbanBoard(source/"projects/master"), bus=MessageBus(source),
                              desk=Receptionist(service.state.paths.root / "receptionist"))
        return components

    @asynccontextmanager
    async def lifespan(app):
        services()
        runtime = Runtime(source).start() if run_worker else None
        archive = asyncio.create_task(desk_api.archive_reports(services()["desk"])) if run_worker else None
        try:
            yield
        finally:
            if archive:
                archive.cancel()
                with suppress(asyncio.CancelledError):
                    await archive
            if runtime:
                runtime.close()

    app = FastAPI(title="Council of Agents", lifespan=lifespan)
    desk_api.install(app, lambda: services()["desk"])

    @app.middleware("http")
    async def local_only(request, call_next):
        if request.url.hostname not in ("127.0.0.1", "localhost", "::1", "testserver"):
            return JSONResponse({"error":"Invalid host"}, status_code=400)
        origin = request.headers.get("origin")
        if request.method != "GET" and origin and urlparse(origin).netloc != request.url.netloc:
            return JSONResponse({"error":"Cross-origin mutation rejected"}, status_code=403)
        response = await call_next(request)
        # A local restart can replace the HTML, script and API together.
        # Avoid mixing old forms with a newer server or caching personal data.
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(CouncilError)
    async def council_error(request, exc):
        return JSONResponse({"error":str(exc)}, status_code=404 if "not found" in str(exc).lower() else 409)

    async def data(request):
        result = dict(request.query_params)
        if request.headers.get("content-type", "").startswith("application/json"):
            try:
                body = await request.json()
                if not isinstance(body, dict):
                    raise ValueError()
                result.update(body)
            except (ValueError, json.JSONDecodeError):
                raise CouncilError("JSON object required") from None
        return result

    @app.get("/", response_class=HTMLResponse)
    def home():
        return (Path(__file__).parent/"index.html").read_text(encoding="utf-8")

    @app.get("/assets/dashboard.js")
    def javascript():
        return FileResponse(Path(__file__).parent/"dashboard.js", media_type="text/javascript")

    @app.get("/assets/council.css")
    def styles():
        return FileResponse(Path(__file__).parent/"council.css", media_type="text/css")

    @app.get("/api/kanban")
    def board():
        b = services()["board"]
        summary = b.get_board_summary()
        return {"columns":{c:summary[c]["tasks"] for c in b.COLUMNS}, "metadata":summary["metadata"]}

    @app.get("/api/kanban/{column}")
    def column(column):
        if column in ("move", "add"):
            return JSONResponse({"error":"Use POST for this operation"}, status_code=405)
        if column not in KanbanBoard.COLUMNS:
            raise CouncilError("Column not found")
        return services()["board"].get_column(column)

    @app.post("/api/kanban/add")
    async def add(request: Request):
        d = await data(request)
        return services()["board"].add_task(d.get("title", ""), column=d.get("column", "to-do"),
                    priority=d.get("priority", "medium"), description=d.get("description", ""),
                    assigned_to=d.get("assigned_to"), project=d.get("project"))

    @app.post("/api/kanban/move")
    async def move(request: Request):
        d = await data(request)
        return services()["board"].move_task(d.get("task_id"), d.get("column"))

    @app.get("/api/projects")
    def projects():
        return services()["projects"].list_projects()

    @app.post("/api/projects")
    async def create_project(request: Request):
        d = await data(request)
        ok, message = services()["projects"].create_project(d.get("name"), d.get("client", "Founder"), d.get("requirements", ""))
        if not ok:
            raise CouncilError(message)
        return services()["projects"].get_project(d["name"])

    @app.get("/api/projects/{name}")
    def project(name):
        record = services()["projects"].get_project(name)
        if not record:
            raise CouncilError("Project not found")
        return record

    @app.get("/api/messages")
    def messages():
        return services()["bus"].message_log[-200:]

    @app.get("/api/messages/inbox")
    def inbox():
        return [m for m in services()["bus"].message_log if not m.get("processed") and not m.get("founder_read")]

    @app.get("/api/messages/{message_id}")
    def message(message_id):
        value = services()["state"].get("message", message_id)
        if not value:
            raise CouncilError("Message not found")
        return value

    @app.post("/api/messages/{message_id}/mark-read")
    def seen(message_id):
        return services()["bus"].mark_seen(message_id)

    @app.get("/api/jobs")
    def jobs():
        return services()["state"].jobs()

    @app.post("/api/chat")
    async def chat(request: Request):
        d = await data(request)
        if not isinstance(d.get("message"), str) or not d["message"].strip():
            raise CouncilError("A chat message is required")
        def respond():
            if d.get("agent", "chief-of-staff") == "chief-of-staff":
                from agents.cos.chief_of_staff import ChiefOfStaff
                return ChiefOfStaff(source, source/"config").process_message(d.get("message", ""))
            from core.agent_runner import AgentRunner
            runner = AgentRunner(source/"config")
            if not isinstance(d["agent"], str) or not runner.get_agent_config(d["agent"]):
                raise CouncilError("Unknown agent")
            return {"message":runner.run_agent(d["agent"], d["message"])}
        return await asyncio.to_thread(respond)

    @app.post("/api/jobs")
    async def submit(request: Request):
        d = await data(request)
        if d.get("source") not in (None, "council"):
            raise CouncilError("Unknown task source")
        return await asyncio.to_thread(services()["service"].submit, d.get("project"), d.get("brief", ""),
                                       d.get("operation_id"), source=source if d.get("source") == "council" else None,
                                       mode=d.get("mode", "standard"), base_job_id=d.get("base_job_id"))

    @app.get("/api/jobs/{job_id}")
    def job(job_id):
        return services()["state"].job(job_id)

    @app.get("/api/jobs/{job_id}/download")
    def deliverable(job_id):
        package = download(services()["state"], job_id)
        return Response(package, media_type="application/zip", headers={
            "Content-Disposition": f'attachment; filename="council-{job_id}.zip"',
            "Cache-Control": "no-store",
        })

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel(job_id):
        return services()["state"].cancel(job_id)

    @app.post("/api/jobs/{job_id}/accept")
    def accept(job_id):
        return services()["service"].accept(job_id)

    @app.post("/api/jobs/{job_id}/revise")
    async def revise(job_id, request: Request):
        d = await data(request)
        return services()["service"].revise(job_id, d.get("brief", ""))

    @app.post("/api/jobs/{job_id}/resume")
    def resume(job_id):
        return services()["service"].resume(job_id)

    @app.get("/api/blockers")
    def blockers():
        return [b for b in services()["state"].items("blocker") if b["status"] == "open"]

    @app.post("/api/blockers/{blocker_id}/resolve")
    async def resolve(blocker_id, request: Request):
        d = await data(request)
        return services()["state"].resolve_blocker(blocker_id, d.get("note", ""))

    @app.get("/api/approvals")
    def approvals():
        return [a for a in services()["state"].items("approval") if a.get("status")=="pending"]

    @app.post("/api/approvals/{approval_id}/resolve")
    async def decide_approval(approval_id, request: Request):
        d=await data(request)
        return services()["service"].decide_approval(approval_id,d.get("decision"),d.get("note",""))

    @app.get("/api/daily-summary")
    def daily():
        c = services()
        tasks = [t for t in c["board"].get_all_tasks() if t["column"] != "done"]
        tasks.sort(key=lambda t: -t["priority_value"])
        return {"today":tasks[:6], "blockers":blockers(), "approvals":approvals(), "recent_activity":messages()[-8:],
                "worker":get_manager_poller_status(source), "usage":c["state"].monthly_usage()}

    @app.get("/api/status")
    def status():
        c = services()
        return {"projects_count":len(projects()), "projects":projects(),
                "board":c["board"].get_board_summary()["metadata"], "unread_messages":len(inbox()),
                "worker":get_manager_poller_status(source), "usage":c["state"].monthly_usage()}

    @app.get("/api/canonical-checks")
    def checks():
        c = services()
        with c["state"].connect() as db:
            integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        return {"project_count":len(projects()), "integrity":integrity,
                "canonical_database":str(c["state"].paths.database)}

    @app.get("/api/updates")
    def updates(request: Request):
        async def events():
            previous = -1
            while not getattr(app.state, "stopping", False) and not await request.is_disconnected():
                with services()["state"].connect() as db:
                    current = db.execute("SELECT COALESCE(MAX(seq),0) FROM events").fetchone()[0]
                if current != previous:
                    yield "event: update\ndata: {}\n\n"
                    previous = current
                else:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(2)
        return StreamingResponse(events(), media_type="text/event-stream")
    return app
