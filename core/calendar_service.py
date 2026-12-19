"""
Council of Agents — Google Calendar Integration
Handles authentication, event CRUD, conflict detection, and free/busy queries.
"""

import os
import json
from datetime import datetime, timedelta, timezone
from core.local_time import local_now, local_zone, local_datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


class GoogleCalendar:
    """Google Calendar API wrapper for the Chief of Staff."""

    SCOPES = ["https://www.googleapis.com/auth/calendar"]

    def __init__(self, credentials_path, token_path, calendar_id="primary"):
        self.credentials_path = Path(credentials_path).expanduser()
        self.token_path = Path(token_path).expanduser()
        self.calendar_id = calendar_id
        self.service = None
        self._authenticate()

    def _authenticate(self):
        """Authenticate with Google Calendar API using OAuth2.
        Supports headless VPS via console-based OAuth flow.
        """
        creds = None

        # Load existing token
        if self.token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(
                    str(self.token_path), self.SCOPES
                )
            except Exception:
                creds = None

        # If no valid credentials, run OAuth flow
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception:
                    creds = None

            if not creds:
                if not self.credentials_path.exists():
                    raise FileNotFoundError(
                        f"Google credentials file not found: {self.credentials_path}\n"
                        "Run 'python3 google_auth.py' to set up Google Calendar."
                    )

                # Use console-based auth (works on headless VPS)
                creds = self._console_auth()

            # Save token for next time
            self.token_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.token_path, "w") as f:
                f.write(creds.to_json())

        self.service = build("calendar", "v3", credentials=creds)

    def _console_auth(self):
        """Manual console-based OAuth flow for headless environments."""
        import json
        import urllib.request
        import urllib.parse

        with open(self.credentials_path) as f:
            creds_data = json.load(f)

        client_id = creds_data.get("installed", creds_data.get("web", {})).get("client_id", "")
        client_secret = creds_data.get("installed", creds_data.get("web", {})).get("client_secret", "")
        redirect_uri = "urn:ietf:wg:oauth:2.0:oob"

        auth_url = (
            f"https://accounts.google.com/o/oauth2/v2/auth"
            f"?client_id={client_id}"
            f"&redirect_uri={redirect_uri}"
            f"&response_type=code"
            f"&scope={' '.join(self.SCOPES)}"
            f"&access_type=offline"
            f"&prompt=consent"
        )

        print(f"\n  Google Calendar Authentication Required")
        print(f"  " + "=" * 50)
        print(f"\n  Open this URL in any browser:")
        print(f"  {auth_url}")
        print(f"\n  Log in, grant permission, then paste the code below.\n")

        auth_code = input("  Authorization code: ").strip()
        if not auth_code:
            raise RuntimeError("No authorization code entered.")

        # Exchange code for token
        token_url = "https://oauth2.googleapis.com/token"
        data = urllib.parse.urlencode({
            "code": auth_code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode()

        req = urllib.request.Request(token_url, data=data, method="POST")
        with urllib.request.urlopen(req) as response:
            token_data = json.loads(response.read().decode())

        if "error" in token_data:
            raise RuntimeError(f"Token exchange failed: {token_data['error_description']}")

        from google.oauth2.credentials import Credentials
        return Credentials(
            token=token_data["access_token"],
            refresh_token=token_data.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=self.SCOPES,
        )

    def list_events(self, days_ahead=7, max_results=50):
        """List upcoming events for the next N days."""
        now = local_now().isoformat()
        time_max = (datetime.now(timezone.utc) + timedelta(days=days_ahead)).isoformat()

        try:
            result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=now,
                timeMax=time_max,
                maxResults=max_results,
                singleEvents=True,
                orderBy="startTime"
            ).execute()

            events = result.get("items", [])
            return [self._format_event(e) for e in events]
        except HttpError as e:
            return [{"error": str(e)}]

    def get_today_events(self):
        """Get all events for today."""
        now = local_now()
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)

        try:
            result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                maxResults=50,
                singleEvents=True,
                orderBy="startTime"
            ).execute()

            events = result.get("items", [])
            return [self._format_event(e) for e in events]
        except HttpError as e:
            return [{"error": str(e)}]

    def create_event(self, summary, start_time, end_time=None,
                     description="", location="", attendees=None,
                     color_id=None, reminders=None):
        """
        Create a calendar event.

        Args:
            summary: Event title
            start_time: ISO format datetime string
            end_time: ISO format datetime string (defaults to 1 hour after start)
            description: Event description
            location: Event location
            attendees: List of email addresses
            color_id: Google Calendar color ID (1-11)
            reminders: List of reminder minutes before event

        Returns:
            Created event dict or error dict
        """
        start_time = local_datetime(start_time).astimezone(timezone.utc).isoformat()
        if end_time:
            end_time = local_datetime(end_time).astimezone(timezone.utc).isoformat()
        if not end_time:
            start_dt = datetime.fromisoformat(start_time.replace("Z", "+00:00"))
            end_dt = start_dt + timedelta(hours=1)
            end_time = end_dt.isoformat()

        event_body = {
            "summary": summary,
            "start": {"dateTime": start_time, "timeZone": "Asia/Kolkata"},
            "end": {"dateTime": end_time, "timeZone": "Asia/Kolkata"},
        }

        if description:
            event_body["description"] = description
        if location:
            event_body["location"] = location
        if attendees:
            event_body["attendees"] = [{"email": e} for e in attendees]
        if color_id:
            event_body["colorId"] = str(color_id)
        if reminders:
            event_body["reminders"] = {
                "useDefault": False,
                "overrides": [{"method": "popup", "minutes": m} for m in reminders]
            }

        try:
            event = self.service.events().insert(
                calendarId=self.calendar_id,
                body=event_body
            ).execute()
            return self._format_event(event)
        except HttpError as e:
            return {"error": str(e)}

    def update_event(self, event_id, **kwargs):
        """Update an existing event."""
        try:
            # Get existing event
            event = self.service.events().get(
                calendarId=self.calendar_id,
                eventId=event_id
            ).execute()

            # Update fields
            if "summary" in kwargs:
                event["summary"] = kwargs["summary"]
            if "start_time" in kwargs:
                event["start"]["dateTime"] = local_datetime(kwargs["start_time"]).astimezone(timezone.utc).isoformat()
            if "end_time" in kwargs:
                event["end"]["dateTime"] = local_datetime(kwargs["end_time"]).astimezone(timezone.utc).isoformat()
            if "description" in kwargs:
                event["description"] = kwargs["description"]
            if "location" in kwargs:
                event["location"] = kwargs["location"]

            updated = self.service.events().update(
                calendarId=self.calendar_id,
                eventId=event_id,
                body=event
            ).execute()
            return self._format_event(updated)
        except HttpError as e:
            return {"error": str(e)}

    def delete_event(self, event_id):
        """Delete an event."""
        try:
            self.service.events().delete(
                calendarId=self.calendar_id,
                eventId=event_id
            ).execute()
            return {"status": "deleted", "event_id": event_id}
        except HttpError as e:
            return {"error": str(e)}

    def check_conflicts(self, start_time, end_time, exclude_event_id=None):
        """
        Check for scheduling conflicts in a time range.

        Returns:
            List of conflicting events
        """
        try:
            result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=start_time,
                timeMax=end_time,
                maxResults=50,
                singleEvents=True
            ).execute()

            conflicts = []
            for event in result.get("items", []):
                if exclude_event_id and event.get("id") == exclude_event_id:
                    continue
                conflicts.append(self._format_event(event))

            return conflicts
        except HttpError as e:
            return [{"error": str(e)}]

    def find_free_slots(self, date_str, work_start=9, work_end=17,
                        duration_minutes=60):
        """
        Find free time slots on a given date.

        Args:
            date_str: Date in YYYY-MM-DD format
            work_start: Work day start hour (24h)
            work_end: Work day end hour (24h)
            duration_minutes: Minimum slot duration

        Returns:
            List of free slots as (start, end) tuples
        """
        date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=local_zone())
        day_start = date.replace(hour=work_start, minute=0, second=0)
        day_end = date.replace(hour=work_end, minute=0, second=0)

        try:
            result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=day_start.isoformat(),
                timeMax=day_end.isoformat(),
                maxResults=50,
                singleEvents=True,
                orderBy="startTime"
            ).execute()

            events = result.get("items", [])
            busy_slots = []
            for e in events:
                start = e["start"].get("dateTime", e["start"].get("date"))
                end = e["end"].get("dateTime", e["end"].get("date"))
                busy_slots.append(
                    (local_datetime(start),
                     local_datetime(end))
                )

            # Find free gaps
            free_slots = []
            current = day_start
            for busy_start, busy_end in sorted(busy_slots):
                busy_start, busy_end = max(day_start, busy_start), min(day_end, busy_end)
                if current < busy_start:
                    gap_minutes = (busy_start - current).total_seconds() / 60
                    if gap_minutes >= duration_minutes:
                        free_slots.append((current, busy_start))
                current = min(day_end, max(current, busy_end))

            if current < day_end:
                gap_minutes = (day_end - current).total_seconds() / 60
                if gap_minutes >= duration_minutes:
                    free_slots.append((current, day_end))

            return [{
                "start": s.isoformat(),
                "end": e.isoformat(),
                "duration_minutes": (e - s).total_seconds() / 60
            } for s, e in free_slots]

        except HttpError as e:
            return [{"error": str(e)}]

    def get_week_overview(self, date_str=None):
        """Get a full week view of events."""
        if date_str:
            date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=local_zone())
        else:
            date = local_now()

        # Get Monday of this week
        monday = date - timedelta(days=date.weekday())
        events_by_day = {}

        for i in range(7):
            day = monday + timedelta(days=i)
            day_str = day.strftime("%Y-%m-%d")
            day_events = self._get_events_for_day(day)
            events_by_day[day_str] = {
                "day_name": day.strftime("%A"),
                "date": day_str,
                "events": day_events
            }

        return events_by_day

    def _get_events_for_day(self, day):
        """Get events for a specific day."""
        start = day.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(days=1)

        try:
            result = self.service.events().list(
                calendarId=self.calendar_id,
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                maxResults=50,
                singleEvents=True,
                orderBy="startTime"
            ).execute()
            return [self._format_event(e) for e in result.get("items", [])]
        except HttpError:
            return []

    def _format_event(self, event):
        """Format a Google Calendar event into a clean dict."""
        start = event["start"]
        end = event["end"]

        return {
            "id": event.get("id"),
            "summary": event.get("summary", "No title"),
            "start": start.get("dateTime", start.get("date")),
            "end": end.get("dateTime", end.get("date")),
            "description": event.get("description", ""),
            "location": event.get("location", ""),
            "status": event.get("status", "confirmed"),
            "html_link": event.get("htmlLink", ""),
            "color_id": event.get("colorId", ""),
            "creator": event.get("creator", {}).get("email", ""),
            "attendees": [a.get("email") for a in event.get("attendees", [])]
        }
