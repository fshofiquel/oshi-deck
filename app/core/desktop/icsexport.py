"""Calendar export (.ics, RFC 5545) for the Calendar page's "Export" button: upcoming streams (all followed,
your oshi's, big events / karaoke) and birthdays / anniversaries as all-day events.

Each event has a stable UID (the stream's / date's key), so importing a newer export again updates the same
events in calendar apps that honour UIDs instead of adding copies.
"""
import time

PRODID = "-//Streamlink YouTube GUI//Calendar export//EN"
DEFAULT_LEN = 2 * 3600          # a stream's length when it isn't known


def _esc(text):
    return (str(text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n"))


def _fold(line):
    """Lines longer than 75 octets are folded (continuation lines start with a space)."""
    b = line.encode("utf-8")
    if len(b) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        e = ch.encode("utf-8")
        if len(cur) + len(e) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += e
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def _utc(ts):
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(ts))


def stream_event(s, stamp):
    start = int(s.get("scheduled_at") or 0)
    if not start:
        return None
    end = start + int(s.get("duration") or DEFAULT_LEN)
    who = s.get("channel") or s.get("handle") or ""
    title = s.get("title") or "Stream"
    tags = s.get("_labels") or []
    summary = (f"[{', '.join(tags)}] " if tags else "") + f"{who}: {title}"
    lines = ["BEGIN:VEVENT", f"UID:{_esc(s.get('key') or start)}@streamlink-youtube-gui", f"DTSTAMP:{stamp}",
             f"DTSTART:{_utc(start)}", f"DTEND:{_utc(end)}", f"SUMMARY:{_esc(summary)}"]
    if s.get("url"):
        lines += [f"URL:{_esc(s['url'])}", f"DESCRIPTION:{_esc(s['url'])}"]
    lines.append("END:VEVENT")
    return lines


def date_event(d, stamp):
    """{key, name, kind, date: YYYY-MM-DD, years} -> an all-day event."""
    day = (d.get("date") or "").replace("-", "")
    if len(day) != 8:
        return None
    y, m, dd = int(day[:4]), int(day[4:6]), int(day[6:8])
    nxt = time.strftime("%Y%m%d", time.gmtime(time.mktime((y, m, dd, 12, 0, 0, 0, 0, 0)) + 86400))
    what = {"birthday": "Birthday", "anniversary": f"{d.get('years') or ''} year anniversary".strip(), "debut": "Debut"}.get(d.get("kind"), "Date")
    return ["BEGIN:VEVENT", f"UID:{_esc((d.get('key') or '') + '-' + (d.get('kind') or '') + '-' + day)}@streamlink-youtube-gui",
            f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{nxt}",
            f"SUMMARY:{_esc((d.get('name') or '') + ': ' + what)}", "TRANSP:TRANSPARENT", "END:VEVENT"]


def build(streams, dates, name="VTuber streams"):
    """-> the .ics text (CRLF line endings, as the format wants)."""
    stamp = _utc(time.time())
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", f"PRODID:{PRODID}", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             f"X-WR-CALNAME:{_esc(name)}"]
    for s in streams or []:
        ev = stream_event(s, stamp)
        if ev:
            lines += ev
    for d in dates or []:
        ev = date_event(d, stamp)
        if ev:
            lines += ev
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"
