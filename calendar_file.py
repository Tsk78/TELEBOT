"""Build a .ics calendar file for an accepted event (the event itself plus each deadline)."""
from datetime import timedelta, timezone

from event_store import now_utc, parse_iso


def _escape(text):
    return (str(text or "").replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\n", "\\n"))


def _fold(line):
    """Calendar lines must be at most 75 bytes; continue longer ones on the next line."""
    out, current = [], ""
    for char in line:
        if len((current + char).encode("utf-8")) > 75:
            out.append(current)
            current = " " + char
        else:
            current += char
    out.append(current)
    return "\r\n".join(out)


def _stamp(dt):
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _vevent(uid, summary, start, end, description="", location="", url=""):
    lines = ["BEGIN:VEVENT", f"UID:{uid}@telebot", f"DTSTAMP:{_stamp(now_utc())}",
             f"DTSTART:{_stamp(start)}", f"DTEND:{_stamp(end)}", f"SUMMARY:{_escape(summary)}"]
    if description:
        lines.append(f"DESCRIPTION:{_escape(description)}")
    if location:
        lines.append(f"LOCATION:{_escape(location)}")
    if url:
        lines.append(f"URL:{url}")
    for trigger in ("-P1D", "-PT1H"):
        lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{_escape(summary)}",
                  f"TRIGGER:{trigger}", "END:VALARM"]
    lines.append("END:VEVENT")
    return lines


def build_ics(event):
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TELEBOT//Events//EN",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]

    start = parse_iso(event.get("start"))
    if start:
        end = parse_iso(event.get("end")) or start + timedelta(hours=1)
        lines += _vevent(event["id"], event["name"], start, end,
                         event.get("description", ""), event.get("location", ""))

    for i, step in enumerate(event.get("steps", [])):
        deadline = parse_iso(step.get("deadline"))
        if deadline:
            lines += _vevent(f"{event['id']}-{i}", f"Deadline: {step['step']} ({event['name']})",
                             deadline - timedelta(minutes=15), deadline,
                             step.get("link") or "", url=step.get("link") or "")

    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
