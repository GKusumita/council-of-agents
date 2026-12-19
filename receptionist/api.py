"""HTTP transport for the on-device simulator. No WhatsApp credentials or network calls."""
import asyncio
import logging
from pathlib import Path
from typing import Literal

from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from receptionist.service import today

HERE = Path(__file__).parent


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["call", "message", "resolve"]
    event_id: str = Field(min_length=1, max_length=128)
    phone: str = Field(default="", max_length=30)
    direction: Literal["incoming", "outgoing"] = "incoming"
    outcome: Literal["missed", "answered"] = "missed"
    lead_id: str = Field(default="", max_length=128)
    text: str = Field(default="", max_length=500)


def install(app, get_desk):
    @app.get("/receptionist")
    def simulator():
        return FileResponse(HERE / "index.html")

    @app.get("/assets/receptionist.js")
    def javascript():
        return FileResponse(HERE / "app.js", media_type="text/javascript")

    @app.get("/api/receptionist")
    def overview():
        desk = get_desk()
        return {"today": today(), "conversations": desk.conversations(), "playbook": desk.book}

    @app.post("/api/receptionist/events")
    def event(payload: Event):
        return get_desk().handle(payload.model_dump())

    @app.get("/api/receptionist/reports/{day}.pdf")
    def pdf(day: str):
        from receptionist.report import daily_pdf
        content = daily_pdf(get_desk().report(day))
        return Response(content, media_type="application/pdf", headers={
            "Content-Disposition": f'attachment; filename="receptionist-{day}.pdf"',
            "Cache-Control": "no-store",
        })

    @app.get("/api/receptionist/reports/{day}")
    def report(day: str):
        return get_desk().report(day)


async def archive_reports(desk):
    while True:
        try:
            await asyncio.to_thread(desk.close_days)
        except Exception:
            logging.getLogger(__name__).exception("Daily receptionist report failed. Will retry.")
        await asyncio.sleep(60)
