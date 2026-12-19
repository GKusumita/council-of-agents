import concurrent.futures
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from core.runtime_paths import CouncilError
from core.state import uid
from receptionist.service import Receptionist


class ReceptionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.desk = Receptionist(self.root)
        self.at = datetime(2026, 12, 14, 18, 30, tzinfo=timezone.utc)
        self.call = dict(kind="call", outcome="missed", direction="incoming",
                         phone="+91 90000 00001", event_id=uid())
        self.lead = self.desk.handle(self.call, self.at)["lead_id"]

    def send(self, text, kind="message"):
        self.desk.handle(dict(kind=kind, lead_id=self.lead, text=text, event_id=uid()))
        return self.desk.conversations()[0]

    def test_event_replay_ignored_and_only_incoming_missed_triggers(self):
        for change in [dict(direction="outgoing"), dict(outcome="answered")]:
            self.assertIsNone(self.desk.handle({**self.call, **change, "event_id": uid()})["lead_id"])
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertTrue(all(r["duplicate"] for r in pool.map(self.desk.handle, [self.call]*5)))
        self.assertEqual(1, len(self.desk.conversations()))
        self.assertEqual(1, len(self.desk.conversations()[0]["messages"]))
        with self.assertRaises(CouncilError):
            self.desk.handle(dict(self.call, outcome="answered"))
        with self.assertRaises(CouncilError):
            self.desk.handle(dict(self.call, event_id=uid(), phone="bad"))

    def test_qualification_grounding_and_owner_handoff_persist_after_restart(self):
        self.assertEqual("Awaiting request", self.send("Nisha")["status"])
        self.assertEqual("Qualified", self.send("Family portraits")["status"])
        answer = self.send("How much does it cost?")["messages"][-1]
        self.assertIn("2,500", answer["text"])
        self.assertEqual("Portrait packages", answer["topic"])
        self.assertEqual("Owner needed", self.send("Can you bring a dog trainer?")["status"])
        self.assertEqual(["Tomorrow"], self.send("Tomorrow")["alerts"][0]["updates"])
        self.desk = Receptionist(self.root)
        self.assertEqual("Owner needed", self.desk.conversations()[0]["status"])
        self.assertEqual("Resolved", self.send("Please call us to plan this.", "resolve")["status"])
        with self.assertRaises(CouncilError):
            self.send("Again", "resolve")
        report = self.desk.report("2026-12-15")
        for field in ("calls", "qualified", "escalated", "resolved"):
            self.assertEqual(1, report[field])
        self.assertEqual("00:00", report["rows"][0]["time"])
        self.assertEqual("Nisha", report["rows"][0]["name"])
        self.assertEqual(0, self.desk.report("2026-12-14")["calls"])

    def test_early_faq_does_not_become_customer_name_and_booking_needs_owner(self):
        lead = self.send("Where are you located?")
        self.assertEqual("", lead["name"])
        self.assertIn("Indiranagar", lead["messages"][-2]["text"])
        self.assertEqual("", self.send("Thanks!")["name"])
        self.assertEqual("Owner needed", self.send("Can I book a slot on Sunday?")["status"])

    def test_report_snapshots_after_midnight_once(self):
        with patch("receptionist.service.today", return_value="2026-12-15"):
            self.desk.close_days()
            self.assertFalse(list(self.root.glob("*.pdf")))
        with patch("receptionist.service.today", return_value="2026-12-16"):
            self.desk.close_days()
            pdf = self.root / "2026-12-15.pdf"
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
            stamp = pdf.stat().st_mtime_ns
            self.desk.close_days()
            self.assertEqual(stamp, pdf.stat().st_mtime_ns)

    def test_paraphrased_questions_and_service_before_name(self):
        self.assertEqual("Awaiting name", self.send("Family portraits")["status"])
        self.assertEqual("Qualified", self.send("Kiran")["status"])
        lead = self.send("Please send me the map pin")
        self.assertEqual("Studio address", lead["messages"][-1]["topic"])
        lead = self.send("When are my photos ready?")
        self.assertEqual("Photo delivery", lead["messages"][-1]["topic"])
        self.assertEqual("Owner needed", self.send("Can I get a refund for my photos?")["status"])

    def test_simulator_api_without_ai_or_live_whatsapp(self):
        from fastapi.testclient import TestClient
        from dashboard.api import create_app
        with patch.dict("os.environ", {"COUNCIL_STATE_ROOT": str(self.root/"runtime")}):
            with TestClient(create_app(self.root, run_worker=False)) as client:
                url = "/api/receptionist"
                self.assertEqual(200, client.get("/receptionist").status_code)
                self.assertEqual(200, client.post(url+"/events", json=self.call).status_code)
                current = client.get(url).json()
                self.assertEqual(1, len(current["conversations"]))
                self.assertEqual(409, client.get(url+"/reports/invalid").status_code)
                summary = url+"/reports/"+current["today"]
                self.assertEqual(1, client.get(summary).json()["calls"])
                self.assertTrue(client.get(summary+".pdf").content.startswith(b"%PDF"))
                self.assertEqual([], client.get("/api/jobs").json())
