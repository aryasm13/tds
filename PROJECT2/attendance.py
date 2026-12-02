# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""Project 2 Attendance: emails of students who stayed at least 5 minutes in at least 15 sessions.

Download each session's Google Meet attendance report (CSV or XLSX) into one folder, then:

    uv run attendance.py _private/attendance/              # the answer, one email per line
    uv run attendance.py _private/attendance/ --report     # plus per-session and near-threshold counts
    uv run attendance.py _private/attendance/ --since 2026-10-01 --until 2026-12-01 --match "workshop|ideation"

A file is one session, unless it has a meeting-code / session column; then its rows are grouped by that.
A student's time in a session is the union of their join-leave intervals, capped by the sum of their
Duration cells when the report has both (Meet's one-row-per-person reports span first join to last exit,
gaps included, so the span alone overstates). Only emails at the student domains (--domains) count, so
instructors, TAs and guests drop out.
"""
import argparse
import csv
import hashlib
import io
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
STUDENT_DOMAINS = "ds.study.iitm.ac.in,es.study.iitm.ac.in"
SESSION_COLS = ("meeting code", "conference id", "meeting id", "session id", "session", "meeting title",
                "meeting name", "meeting", "event title", "title")
STAMP_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S",
                 "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%b %d, %Y, %I:%M:%S %p", "%b %d, %Y, %I:%M %p",
                 "%d %b %Y %H:%M:%S", "%d %b %Y %H:%M")
CLOCK_FORMATS = ("%I:%M:%S %p", "%I:%M %p", "%H:%M:%S", "%H:%M")
DATE_PATTERNS = ((r"\d{4}-\d{2}-\d{2}", ("%Y-%m-%d",)), (r"(?<!\d)20\d{6}(?!\d)", ("%Y%m%d",)),
                 (r"[A-Z][a-z]{2,8}\.? \d{1,2}, \d{4}", ("%b %d, %Y", "%B %d, %Y")),
                 (r"\d{1,2} [A-Z][a-z]{2,8} \d{4}", ("%d %b %Y", "%d %B %Y")),
                 (r"\d{1,2}/\d{1,2}/\d{4}", ("%d/%m/%Y", "%m/%d/%Y")))
warnings = []


def norm(s):
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip().lower()


def find_cols(header):
    """Map the columns we need to indexes, by header text."""
    h = [norm(c) for c in header]

    def first(*keys):
        return next((i for i, c in enumerate(h) if any(k in c for k in keys)), None)

    unit = None
    if (d := first("duration", "time in call", "time attended", "attended for", "minutes")) is not None:
        unit = "m" if "min" in h[d] else "h" if re.search(r"\b(hours?|hrs?)\b", h[d]) else "s"
    return {"email": first("email", "e-mail", "participant identifier"),
            "dur": d, "unit": unit,
            "join": first("joined", "join time", "first seen", "start time", "first join"),
            "leave": first("left", "exit", "leave time", "last seen", "end time"),
            "date": next((i for i, c in enumerate(h) if re.fullmatch(r"(meeting |session |start )?date( \(\w+\))?", c)), None),
            "session": next((i for k in SESSION_COLS for i, c in enumerate(h) if c == k), None)}


def table(rows):
    """Find the header row in a sheet; return (columns, data rows, text above the header) or None."""
    for n, row in enumerate(rows[:40]):
        cols = find_cols(row)
        if cols["email"] is not None and (cols["dur"] is not None or None not in (cols["join"], cols["leave"])):
            meta = " ".join(str(c) for r in rows[:n] for c in r if c not in (None, ""))
            return cols, rows[n + 1:], meta
    return None


def read_csv(path):
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeError:
            continue
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",\t;")
    except csv.Error:
        dialect = csv.excel
    return [list(r) for r in csv.reader(io.StringIO(text), dialect)]


def read_tables(path):
    """All candidate tables in a file: one per CSV, one per worksheet."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        sheets = [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
    else:
        sheets = [read_csv(path)]
    return [t for t in map(table, sheets) if t]


def minutes(v, unit):
    """'1 hr 2 min', '52 min', '0:52:10', 3125 (seconds by default), timedelta, time -> minutes."""
    if v is None or v == "":
        return None
    if isinstance(v, timedelta):
        return v.total_seconds() / 60
    if isinstance(v, time):
        return v.hour * 60 + v.minute + v.second / 60
    if isinstance(v, (int, float)):
        return float(v) * {"h": 60, "m": 1, "s": 1 / 60}[unit or "s"]
    s = norm(v)
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return minutes(float(s), unit)
    if m := re.fullmatch(r"(\d+):(\d{1,2}):(\d{1,2})(\.\d+)?", s):
        h, mi, se = map(int, m.groups()[:3])
        return h * 60 + mi + se / 60
    if m := re.fullmatch(r"(\d+):(\d{1,2})", s):
        warnings.append(f"read '{v}' as minutes:seconds")
        return int(m[1]) + int(m[2]) / 60
    parts = re.findall(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b", s)
    if parts:
        return sum(float(n) * (60 if u[0] == "h" else 1 if u[0] == "m" else 1 / 60) for n, u in parts)
    return None


def stamp(v, day):
    """Parse a join/leave cell to a naive datetime (UTC if the cell had a zone)."""
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).replace(tzinfo=None) if v.tzinfo else v
    if isinstance(v, time):
        return datetime.combine(day or date(2000, 1, 1), v)
    s = str(v if v is not None else "").strip()
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d.astimezone(timezone.utc).replace(tzinfo=None) if d.tzinfo else d
    except ValueError:
        pass
    s = re.sub(r"\s+(GMT|UTC|IST)([+-]\d{1,2}(:?\d{2})?)?$", "", s)
    for f in STAMP_FORMATS:
        try:
            return datetime.strptime(s, f)
        except ValueError:
            pass
    for f in CLOCK_FORMATS:
        try:
            return datetime.combine(day or date(2000, 1, 1), datetime.strptime(s.upper(), f).time())
        except ValueError:
            pass
    return None


def find_date(text):
    for pattern, formats in DATE_PATTERNS:
        for m in re.finditer(pattern, text):
            for f in formats:
                try:
                    return datetime.strptime(m[0].replace(".", ""), f).date()
                except ValueError:
                    pass
    return None


def day_of(v):
    """A date column's cell -> datetime, whether it holds a timestamp or just a date."""
    if (t := stamp(v, None)) and t.year > 2000:
        return t
    return datetime.combine(d, time()) if (d := find_date(str(v or ""))) else None


def load(paths):
    """{session label: {"day", "text", "rows": {email: [(minutes, start, end)]}}}"""
    files, seen = [], set()
    for p in map(Path, paths):
        found = sorted(f for f in p.rglob("*") if f.suffix.lower() in (".csv", ".tsv", ".txt", ".xlsx", ".xlsm")) \
            if p.is_dir() else [p]
        for f in found:
            digest = hashlib.sha256(f.read_bytes()).hexdigest()
            if digest in seen:
                warnings.append(f"skipped {f.name}: same content as an earlier file")
                continue
            seen.add(digest)
            files.append(f)

    sessions = {}
    for f in files:
        tables = read_tables(f)
        if not tables:
            warnings.append(f"skipped {f.name}: no header with an email column and a duration or join/leave times")
            continue
        # Prefer a table with join and leave times, then one with durations; ties go to the longer table.
        cols, rows, meta = max(tables, key=lambda t: (None not in (t[0]["join"], t[0]["leave"]), len(t[1])))
        for row in rows:
            cell = lambda k: row[cols[k]] if cols[k] is not None and cols[k] < len(row) else None  # noqa: E731
            m = EMAIL.search(str(cell("email") or ""))
            if not m:
                continue
            key = str(cell("session") or "").strip()
            label = f"{f.stem} | {key}" if key else f.stem
            # A one-session file is dated by its name or the text above the header. Sessions grouped out of a
            # combined file are dated by their own rows, not by the file name they share.
            s = sessions.setdefault(label, {"text": f"{f.stem} {meta} {key}", "rows": defaultdict(list), "seen": [],
                                            "day": find_date(key) if key else find_date(f.stem) or find_date(meta)})
            start, end = stamp(cell("join"), s["day"]), stamp(cell("leave"), s["day"])
            if start and end and end < start:
                end += timedelta(days=1)                  # clock-only times that cross midnight
            s["seen"] += [t for t in (day_of(cell("date")), start) if t and t.year > 2000]
            s["rows"][m[0].lower()].append((minutes(cell("dur"), cols["unit"]), start, end))
    for s in sessions.values():
        if s["day"] is None and s["seen"]:
            s["day"] = min(s["seen"]).date()
    return sessions


def time_in(rows):
    """Minutes in one session: union of intervals, capped by summed durations when both exist."""
    durs = [d for d, _, _ in rows if d is not None]
    spans = sorted((a, b) for _, a, b in rows if a and b)
    union, cur = 0.0, None
    for a, b in spans:
        if cur and a <= cur[1]:
            cur[1] = max(cur[1], b)
        else:
            union += (cur[1] - cur[0]).total_seconds() / 60 if cur else 0
            cur = [a, b]
    union += (cur[1] - cur[0]).total_seconds() / 60 if cur else 0
    if durs and spans:
        return min(sum(durs), union)
    return sum(durs) if durs else union if spans else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+", help="attendance report files, or folders of them")
    ap.add_argument("--min-sessions", type=int, default=15)
    ap.add_argument("--min-minutes", type=float, default=5)
    ap.add_argument("--domains", default=STUDENT_DOMAINS, help="student email domains, comma separated; '' = all")
    ap.add_argument("--since", type=date.fromisoformat, help="first session date to count (inclusive)")
    ap.add_argument("--until", type=date.fromisoformat, help="last session date to count (inclusive)")
    ap.add_argument("--match", help="regex the session's file name, title or meeting code must match")
    ap.add_argument("--expect", type=int, default=20, help="warn if the session count differs")
    ap.add_argument("--sep", default="\n", help="separator between emails in the answer")
    ap.add_argument("--report", action="store_true", help="print per-session and near-threshold counts")
    args = ap.parse_args()

    domains = {d.strip().lower() for d in args.domains.split(",") if d.strip()}
    sessions = load(args.paths)
    for label in list(sessions):
        s = sessions[label]
        if args.match and not re.search(args.match, s["text"], re.I):
            del sessions[label]
        elif (args.since or args.until) and s["day"] is None:
            warnings.append(f"kept '{label}': no date found, so --since/--until couldn't check it")
        elif (args.since and s["day"] < args.since) or (args.until and s["day"] > args.until):
            del sessions[label]

    counts, unknown = Counter(), 0
    for label, s in sorted(sessions.items(), key=lambda kv: (str(kv[1]["day"]), kv[0])):
        present = stayed = 0
        for email, rows in s["rows"].items():
            if domains and email.split("@")[1] not in domains:
                continue
            present += 1
            t = time_in(rows)
            if t is None:
                unknown += 1
            elif t >= args.min_minutes - 1e-9:
                stayed += 1
                counts[email] += 1
        if args.report:
            print(f"{s['day'] or '????-??-??'}  {present:4} students, {stayed:4} stayed >= {args.min_minutes:g} min  {label}",
                  file=sys.stderr)

    if len(sessions) != args.expect:
        warnings.append(f"found {len(sessions)} sessions, expected {args.expect}")
    days = Counter(s["day"] for s in sessions.values() if s["day"])
    warnings.extend(f"{n} sessions on {d}: a restarted meeting or a duplicate download?" for d, n in days.items() if n > 1)
    if unknown:
        warnings.append(f"{unknown} student-session rows had no readable duration or join/leave times")

    answer = sorted(e for e, n in counts.items() if n >= args.min_sessions)
    if args.report:
        near = sorted((n, e) for e, n in counts.items() if abs(n - args.min_sessions) <= 2)
        print(f"\n{len(answer)} students in >= {args.min_sessions} of {len(sessions)} sessions. Near the cut-off:",
              file=sys.stderr)
        for n, e in near:
            print(f"  {n:3}  {e}", file=sys.stderr)
    for w in dict.fromkeys(warnings):
        print(f"WARNING: {w}", file=sys.stderr)
    print(args.sep.replace("\\n", "\n").join(answer))


if __name__ == "__main__":
    main()
