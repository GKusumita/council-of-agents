"""Local missed-call intake, grounded FAQ replies and an owner self-message inbox."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
import sqlite3

from core.runtime_paths import CouncilError, identifier
from core.state import ClosingConnection, uid
from receptionist.matcher import Matcher

IST = timezone(timedelta(hours=5, minutes=30))
PLAYBOOK = Path(__file__).with_name("playbook.json")


def today():
    return datetime.now(IST).date().isoformat()


def normalize_phone(value):
    number = re.sub(r"[\s()\-]", "", value)
    if not re.fullmatch(r"(?:\+?91)?[6-9]\d{9}", number, re.ASCII):
        raise CouncilError("Use a 10-digit Indian mobile number with optional +91.")
    return "+91" + number[-10:]


def words(text):
    return " " + " ".join(re.findall(r"\w+", text.casefold())) + " "


def matches(text, phrases):
    return any(words(phrase) in text for phrase in phrases)


class Receptionist:
    def __init__(self, root, playbook=PLAYBOOK):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.book = json.loads(Path(playbook).read_text(encoding="utf-8"))
        self.matcher = Matcher(self.book["faqs"])
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS leads (
                    id TEXT PRIMARY KEY, phone TEXT NOT NULL, day TEXT NOT NULL, data TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS by_day ON leads(day);
                CREATE TABLE IF NOT EXISTS events (
                    id TEXT PRIMARY KEY, request TEXT NOT NULL, lead_id TEXT REFERENCES leads(id));
            """)

    def connect(self):
        db = sqlite3.connect(self.root / "inbox.sqlite3", timeout=10, factory=ClosingConnection)
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def handle(self, event, at=None):
        """Process a normalized local event exactly once, including its replies."""
        timestamp = (at or datetime.now(IST)).astimezone(IST)
        kind, key = event["kind"], identifier(event["event_id"])
        request = json.dumps(event, sort_keys=True)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT request,lead_id FROM events WHERE id=?", (key,)).fetchone()
            if prior:
                if prior[0] != request:
                    raise CouncilError("Event ID already belongs to a different action.")
                return {"lead_id": prior[1], "duplicate": True}
            lead = None
            if kind == "call":
                phone = normalize_phone(event["phone"])
                if event["direction"] == "incoming" and event["outcome"] == "missed":
                    lead = dict(id=uid(), phone=phone, name="", need="", question="", resolution="",
                                status="Awaiting name", day=timestamp.date().isoformat(),
                                time=timestamp.strftime("%H:%M"), messages=[], alerts=[])
                    self._say(lead, timestamp, "receptionist",
                              f"Hi, thanks for calling {self.book['business']}! Sorry we missed you. "
                              "May I have your name?")
            elif kind in ("message", "resolve"):
                row = db.execute("SELECT data FROM leads WHERE id=?", (identifier(event["lead_id"]),)).fetchone()
                if not row:
                    raise CouncilError("Conversation not found")
                lead = json.loads(row[0])
                text = event["text"].strip()
                if not text or len(text) > 500:
                    raise CouncilError("Enter a message between 1 and 500 characters.")
                if kind == "resolve":
                    if lead["status"] != "Owner needed":
                        raise CouncilError("This conversation is not waiting for the owner.")
                    self._say(lead, timestamp, "owner", text)
                    lead.update(status="Resolved", resolution=text)
                    lead["alerts"][-1].update(resolution=text, resolved_at=timestamp.isoformat())
                else:
                    self._say(lead, timestamp, "customer", text)
                    self._reply(lead, text, timestamp)
            else:
                raise CouncilError("Unsupported receptionist event.")
            lead_id = lead["id"] if lead else None
            if lead:
                db.execute("""INSERT INTO leads VALUES (?,?,?,?)
                              ON CONFLICT(id) DO UPDATE SET data=excluded.data""",
                           (lead_id, lead["phone"], lead["day"], json.dumps(lead)))
            db.execute("INSERT INTO events VALUES (?,?,?)", (key, request, lead_id))
        return {"lead_id": lead_id, "duplicate": False}

    @staticmethod
    def _say(lead, timestamp, sender, text, topic=None):
        lead["messages"].append(dict(sender=sender, text=text, at=timestamp.isoformat(), topic=topic))

    def _reply(self, lead, text, timestamp):
        def say(message, topic=None):
            self._say(lead, timestamp, "receptionist", message, topic)

        query = words(text)
        if lead["status"] == "Owner needed":
            lead["alerts"][-1]["updates"].append(text)
            say("I've added that to your note for the owner.")
            return
        if query.strip() in ("ok", "thanks", "thank you", "great", "okay", "hello", "hi", "hey", "namaste"):
            if not lead["name"]:
                say("May I have your name for the enquiry?")
            elif not lead["need"]:
                say(self.book["service_question"])
            else:
                say("Let me know if you need anything else.")
            return
        handoff = matches(query, self.book["handoff"])
        faqs = [item for item in self.book["faqs"] if matches(query, item["keywords"])]
        if not handoff and not faqs:
            index = self.matcher.predict(text)
            if index is not None:
                faqs = [self.book["faqs"][index]]
        asks = "?" in text or bool(re.match(r"^(who|why|can|could|do|does|is|are|would|how|when|what|will)\b", text, re.I))
        service = matches(query, self.book["services"])
        if not lead["name"] and not handoff and not faqs and not asks and not service:
            if len(text) > 70:
                say("Please share just your name so we can follow up.")
                return
            name = re.sub(r"^(?:my name is|i am|i'm|this is)\s+", "", text, flags=re.I).strip()
            if not any(c.isalpha() for c in name):
                say("What name should I use for your enquiry?")
                return
            if lead["need"]:
                lead.update(name=name, status="Qualified")
                say(f"Thanks, {name}. I've noted your request. What else would you like to know?")
            else:
                lead.update(name=name, status="Awaiting request")
                say(f"Thanks, {name}! " + self.book["service_question"])
            return
        if faqs and not handoff:
            for item in faqs:
                say(item["answer"], item["topic"])
            if not lead["name"]:
                say("May I have your name for the enquiry?")
            elif not lead["need"]:
                say(self.book["service_question"])
            return
        if not handoff and not asks and service:
            lead.update(need=text, status="Qualified" if lead["name"] else "Awaiting name")
            if lead["name"]:
                say(self.book["qualified_reply"])
            else:
                say("I've noted the service. May I have your name?")
            return
        # Requests beyond the playbook always go to the owner, including early questions.
        lead.update(status="Owner needed", question=text, resolution="")
        lead["alerts"].append(dict(at=timestamp.isoformat(), question=text, updates=[], resolution=""))
        say("I've passed your message to the owner for a personal reply here.")

    def conversations(self, day=None):
        sql = "SELECT data FROM leads"
        args = ()
        if day:
            sql += " WHERE day=?"
            args = (day,)
        with self.connect() as db:
            return [json.loads(r[0]) for r in db.execute(sql + " ORDER BY rowid DESC", args)]

    def report(self, day):
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError()
        except ValueError:
            raise CouncilError("Choose a valid date in YYYY-MM-DD format.") from None
        leads = self.conversations(day)
        return dict(day=day, business=self.book["business"], calls=len(leads),
                    qualified=sum(bool(l["name"] and l["need"]) for l in leads),
                    escalated=sum(bool(l["alerts"]) for l in leads),
                    resolved=sum(l["status"] == "Resolved" for l in leads),
                    rows=[{k: lead[k] for k in ("time", "phone", "name", "need", "status", "question", "resolution")}
                          for lead in leads])

    def close_days(self):
        """Create each past day's first end-of-day snapshot, also after an offline interval."""
        from receptionist.report import daily_pdf
        with self.connect() as db:
            days = db.execute("SELECT DISTINCT day FROM leads WHERE day < ?", (today(),)).fetchall()
        for (day,) in days:
            path = self.root / f"{day}.pdf"
            if not path.exists():
                tmp = path.with_suffix(".pending")
                tmp.write_bytes(daily_pdf(self.report(day)))
                tmp.replace(path)
