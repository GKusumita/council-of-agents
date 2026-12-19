# Local receptionist demo

The fictional Mango Tree Studio handles missed-call enquiries in Bengaluru. The simulator uses the local Council server. It never sends a WhatsApp message, contacts a customer, reads a phone, or charges a model provider.

## Walkthrough

Start Council with `.\scripts\Start-Local.ps1` from the repository root. Open [Front desk](http://127.0.0.1:8080/receptionist). Use the sample number or fictional data.

| Step | Expected result |
|---|---|
| Select **Simulate missed call** | The conversation opens with a greeting asking for the caller's name. |
| Choose **Nisha** and **Family portraits** | The name and service appear in the enquiry details. The lead is qualified. |
| Ask “How much does it cost?” | The receptionist quotes the portrait package and shows the playbook topic. |
| Ask “Please send me the map pin” | The studio address comes from the playbook. |
| Ask “Can I book a slot?” | An owner self-message appears in **Owner inbox**. No appointment is booked automatically. |
| Add another message | It is attached to the existing handoff. |
| Select **Reply & resolve** in the owner inbox | The conversation shows the owner's reply and the enquiry is marked resolved. |
| Open **Daily report** | The missed call appears in the selected day's table. Choose **Download PDF** for a copy. |

A call can count toward several totals. A resolved enquiry can also have qualified and reached the owner. Each call contributes at most one to each total. The report shows the latest question and owner reply for an enquiry. The inbox retains previous handoffs.

## Change the business

Edit [playbook.json](playbook.json) and restart the server. Change the name, service question, qualification reply, service phrases and suggested replies. Each FAQ has a topic, keywords, example questions and an approved answer.

The receptionist checks owner-request phrases first. Otherwise, it matches whole words or phrases to FAQ topics. If there is no keyword match, it compares the question with the playbook examples using weighted word overlap and cosine similarity. The examples and scores stay local. Ambiguous or unfamiliar questions go to the owner. The classifier can misinterpret new wording. Check representative enquiries when changing the playbook.

## Local event interface

The browser sends the simulator's own JSON event format to `POST /api/receptionist/events`. Use a unique `event_id` per new action. Repeating identical input with the same ID returns the original `lead_id` and `duplicate: true`. Reusing an ID with different content is rejected. Only incoming missed calls start a conversation.

```json
{"event_id":"sample-1","kind":"call","phone":"+91 90000 00001","direction":"incoming","outcome":"missed"}
```

Use the returned lead ID to send a customer reply. Use `"kind":"resolve"` for an owner reply to a pending handoff.

```json
{"event_id":"sample-2","kind":"message","lead_id":"REPLACE_WITH_LEAD_ID","text":"Nisha"}
```

`GET /api/receptionist` returns the conversations and playbook. `GET /api/receptionist/reports/YYYY-MM-DD` returns the selected day as JSON. Append `.pdf` to download the report.

## Data and recovery

The call date is set in Indian Standard Time. The report page shows the current status of calls from that date. Once a minute the running server looks for previous days with missed calls and writes any missing PDF snapshots. If the laptop was off, the next startup catches up using the information available then. Previously saved snapshots stay unchanged.

Run `.\.venv\Scripts\python.exe scripts/preflight.py --paths` to find the Council data root. The simulator keeps `receptionist/inbox.sqlite3` and date-named PDFs there. For a backup, stop Council and copy that directory along with the Council state. The standalone Council database export excludes this directory. Restore it with Council stopped. The simulator stores contact details locally in plain text. Use fictional contacts.

The demo runs while the local server is active. A live service would need a verified messaging integration, delivery tracking, a managed host and monitored backups. No external accounts or server deployment were used here.
