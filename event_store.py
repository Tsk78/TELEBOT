"""events.json: events found in your chats and what you decided about each one.

Event statuses:
  new       found, not yet sent to you
  pending   sent to you, waiting for Accept / Reject / Snooze
  snoozed   will be sent again at snooze_until
  accepted  you're going; reminders are scheduled
  rejected  not interested
"""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

from config import data_path

STORE_PATH = data_path("events.json")
REMINDER_OFFSETS = [timedelta(days=1), timedelta(hours=1)]


def now_utc():
    return datetime.now(timezone.utc)


def parse_iso(text):
    """Parse an ISO 8601 time; returns an aware datetime or None."""
    if not text:
        return None
    try:
        value = datetime.fromisoformat(text)
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def load_store(path=STORE_PATH):
    if not os.path.exists(path):
        return {"processed": {}, "events": []}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_store(store, path=STORE_PATH):
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=4)
    os.replace(tmp_path, path)


def make_event_id(name, start):
    key = f"{name.strip().casefold()}|{(start or '')[:10]}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]


def find_event(store, event_id):
    return next((e for e in store["events"] if e["id"] == event_id), None)


def last_relevant_time(event):
    """The latest time this event still matters: its end, start, or last deadline."""
    times = [parse_iso(event.get("end")), parse_iso(event.get("start"))]
    times += [parse_iso(s.get("deadline")) for s in event.get("steps", [])]
    times = [t for t in times if t]
    return max(times) if times else None


def add_events(store, events, now=None):
    """Add newly extracted events, skipping duplicates and ones already over. Returns those added."""
    now = now or now_utc()
    added = []
    for event in events:
        event["id"] = make_event_id(event["name"], event.get("start"))
        if find_event(store, event["id"]):
            continue
        last = last_relevant_time(event)
        if last and last < now:
            continue
        event.update(status="new", snooze_until=None, reminders=[], found_at=now.isoformat())
        store["events"].append(event)
        added.append(event)
    return added


def due_for_notification(store, now=None):
    now = now or now_utc()
    due = []
    for event in store["events"]:
        if event["status"] == "new":
            due.append(event)
        elif event["status"] == "snoozed" and parse_iso(event["snooze_until"]) <= now:
            due.append(event)
    return due


def build_reminders(event, now=None):
    """Reminders 1 day and 1 hour before each step deadline and before the event starts."""
    now = now or now_utc()
    targets = [(parse_iso(s.get("deadline")), f"⏰ Deadline: {s['step']} — {event['name']}",
                s.get("link")) for s in event.get("steps", [])]
    targets.append((parse_iso(event.get("start")), f"📅 Starting: {event['name']}",
                    event.get("location")))

    reminders = []
    for when, text, extra in targets:
        if not when:
            continue
        for offset in REMINDER_OFFSETS:
            at = when - offset
            if at > now:
                reminders.append({"at": at.isoformat(), "due": when.isoformat(), "text": text,
                                  "extra": extra, "sent": False})
    reminders.sort(key=lambda r: r["at"])
    return reminders


def set_status(store, event_id, status, now=None, snooze_for=None):
    now = now or now_utc()
    event = find_event(store, event_id)
    if event is None:
        return None
    event["status"] = status
    event["decided_at"] = now.isoformat()
    event["snooze_until"] = (now + snooze_for).isoformat() if status == "snoozed" else None
    event["reminders"] = build_reminders(event, now) if status == "accepted" else []
    return event


def due_reminders(store, now=None):
    now = now or now_utc()
    return [(event, r) for event in store["events"] if event["status"] == "accepted"
            for r in event["reminders"] if not r["sent"] and parse_iso(r["at"]) <= now]
