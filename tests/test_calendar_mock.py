from datetime import datetime
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, patch
from core.local_time import local_zone

class CalendarTests(unittest.TestCase):
    def calendar(self):
        names=("google", "google.auth", "google.auth.transport", "google.auth.transport.requests",
               "google.oauth2", "google.oauth2.credentials", "google_auth_oauthlib", "google_auth_oauthlib.flow",
               "googleapiclient", "googleapiclient.discovery", "googleapiclient.errors")
        modules={name:MagicMock() for name in names}
        modules["googleapiclient.errors"].HttpError=type("MockHttpError",(Exception,),{})
        spec=importlib.util.spec_from_file_location("calendar_subject",Path(__file__).resolve().parents[1]/"core/calendar_service.py")
        module=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,modules):
            spec.loader.exec_module(module)
        calendar=module.GoogleCalendar.__new__(module.GoogleCalendar)
        calendar.calendar_id="fixture"
        calendar.service=MagicMock()
        return module,calendar

    def test_local_midnight_query_uses_ist_day(self):
        module,calendar=self.calendar()
        calendar.service.events().list().execute.return_value={"items":[]}
        with patch.object(module,"local_now",return_value=datetime(2026,9,21,0,15,tzinfo=local_zone())):
            self.assertEqual([],calendar.get_today_events())
        args=calendar.service.events().list.call_args.kwargs
        self.assertEqual("2026-09-21T00:00:00+05:30",args["timeMin"])
        self.assertEqual("2026-09-22T00:00:00+05:30",args["timeMax"])

    def test_naive_schedule_is_ist_and_stored_as_utc(self):
        module,calendar=self.calendar()
        calendar._format_event=lambda value:value
        calendar.create_event("test","2026-09-21T00:15:00")
        body=calendar.service.events().insert.call_args.kwargs["body"]
        self.assertEqual("2026-09-20T18:45:00+00:00",body["start"]["dateTime"])
        self.assertEqual("2026-09-20T19:45:00+00:00",body["end"]["dateTime"])
