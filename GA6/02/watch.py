"""Watch GA6's night chart question and solve it unattended.

    python watch.py            poll every 30 s; when a chart opens, run solve.py; stop at full marks
    python watch.py --once     print the current status and chart history, then exit
    python watch.py --keep     keep watching even after full marks

On GitHub Actions (the backup watcher) it runs as
    python watch.py --no-agent --max-seconds 20700 --head-start 60
so it exits before the 6-hour job limit (the workflow then starts the next run) and gives the laptop a minute's
head start on each window.

While it runs, Windows is asked not to sleep (lid-close and power-button sleep still apply), and
_private/heartbeat.json shows the last poll. Everything is logged to _private/watch.log.
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import json
import os
import pathlib
import re
import subprocess
import sys
import time

from common import GA6_END, HERE, PRIVATE, RUNS, AuthError, get_status, submit, load_config, log, now_ist, parse_deadline, redact, seconds_left, set_log_config, stamp, write_json

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
MAX_RUNS_PER_WINDOW = 3
RESUBMIT_EVERY = 120  # seconds between re-sending a report the grader couldn't grade
# Errors that mean the grader (not the report) failed. Anything else, e.g. a wrong assignment ID, needs a new solve.
GRADER_BROKEN_RE = re.compile(r"redirect|compatibility flag|internal|worker|exception|HTTP 5\d\d|timed? ?out|connection", re.I)


def keep_awake() -> None:
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def describe(st: dict) -> str:
    if st.get("active"):
        return f"OPEN until {st.get('deadline')}, best score {st.get('score')}"
    return f"no chart open, best score {st.get('score')}"


def why_offline(exc: Exception) -> str:
    """A short reason for a failed status check, instead of a urllib3 traceback."""
    text = str(exc)
    if "NameResolution" in text or "getaddrinfo" in text:
        return "no internet: DNS lookup failed"
    if "timed out" in text.lower():
        return "timed out"
    if "10054" in text or "reset" in text.lower():
        return "connection reset"
    return type(exc).__name__


def ungraded_report(since: str) -> tuple[str, pathlib.Path] | None:
    """The report to re-send when the grader failed (17 Dec: every submission got a server error).

    Looks at runs started in this window (run folders are named YYYYmmdd-HHMMSS IST). Skips reports that were
    graded (a wrong one won't improve). Prefers the agent's reports over the automatic ones, then the newest.
    """
    graded, found = set(), []
    for run in sorted(RUNS.glob("*")):
        f = run / "submissions.json"
        if run.name < since or not f.exists():
            continue
        try:
            entries = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for e in entries:
            if e.get("permalink") and (e.get("result") or not GRADER_BROKEN_RE.search(str(e.get("error", "")))):
                graded.add(e["permalink"])
            elif e.get("permalink"):
                found.append((not str(e.get("note", "")).startswith("automatic"), e.get("time", ""), e["permalink"], run))
    found = [x for x in found if x[2] not in graded]
    if not found:
        return None
    _, _, link, run = max(found)
    return link, run


def resubmit(cfg: dict, link: str, run: pathlib.Path) -> float:
    """Send an already-published permalink to the grader again. Returns the score, or 0 on any error."""
    from submit_report import record  # local import keeps --needed light
    entry = {"time": stamp(), "permalink": link, "note": "resubmit after a grader error"}
    try:
        entry["result"] = submit(cfg, link)
        log(f"resubmitted {link.rsplit('/blob/', 1)[-1][:12]}: {entry['result']}")
    except AuthError:
        raise
    except Exception as exc:
        entry["error"] = str(exc)
        log(f"resubmit failed again: {redact(str(exc), cfg)[:160]}")
    record(run, entry)
    return float((entry.get("result") or {}).get("score") or 0)


def history_lines(st: dict) -> list[str]:
    out = []
    for h in st.get("history") or []:
        line = (
            f"closed chart: {h.get('type')}; {h.get('students')} students submitted, {h.get('perfect')} perfect, "
            f"mean best accuracy {h.get('accuracy')}%, {h.get('attempts')} reports, {h.get('errors')} wrong values"
        )
        if h.get("medianSeconds") is not None:
            line += f", median {h.get('medianSeconds')}s to first full score"
        out.append(line)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--no-agent", action="store_true", help="never start the Claude Code fallback")
    ap.add_argument("--max-seconds", type=float, default=0, help="exit after this long when idle (0 = never)")
    ap.add_argument("--head-start", type=float, default=0, help="wait this long after a window opens before solving")
    ap.add_argument("--needed", action="store_true", help="print todo=true/false (for GitHub Actions) and exit")
    args = ap.parse_args()

    cfg = load_config()
    set_log_config(cfg)
    if args.needed:
        todo = now_ist() < GA6_END
        try:
            todo = todo and float(get_status(cfg).get("score") or 0) < 1
        except AuthError as exc:
            print(f"sign-in rejected: {redact(str(exc), cfg)}", file=sys.stderr)
            todo = False
        except Exception as exc:  # a network blip shouldn't skip a whole run
            print(f"status check failed: {redact(str(exc), cfg)}", file=sys.stderr)
        print(f"todo={'true' if todo else 'false'}")
        return
    if args.once:
        st = get_status(cfg)
        print(describe(st))
        for line in history_lines(st):
            print(" ", line)
        print(json.dumps({k: v for k, v in st.items() if k != "history"}, indent=2))
        return

    log(f"watcher started (every {args.interval:.0f}s). Keep this window open and the laptop awake and online.")
    runs = collections.Counter()
    first_seen: dict[str, float] = {}
    opened_at: dict[str, str] = {}  # window -> run-folder name at the time it was first seen
    last_resubmit = 0.0
    last = None
    auth_failures = 0
    offline_since: str | None = None
    offline_checks = 0
    began = time.monotonic()
    while True:
        keep_awake()
        started = time.monotonic()
        if args.max_seconds and started - began > args.max_seconds:
            log("time limit reached; exiting so the next run can take over")
            break
        if now_ist() > GA6_END:
            log("GA6 has closed; stopping")
            break
        try:
            st = get_status(cfg)
            auth_failures = 0
        except AuthError as exc:
            auth_failures += 1
            log(f"SIGN-IN REJECTED ({exc}). Re-export _private/config.json from the exam page.")
            time.sleep(min(600, 60 * auth_failures))
            continue
        except Exception as exc:
            # One line when the connection drops, one when it comes back; not a line every 30 seconds.
            if not offline_since:
                offline_since = stamp()
                log(f"can't reach the exam server ({why_offline(exc)}); retrying every {args.interval:.0f}s")
            offline_checks += 1
            time.sleep(args.interval)
            continue
        if offline_since:
            log(f"back online (offline since {offline_since}, {offline_checks} failed checks)")
            offline_since, offline_checks = None, 0

        write_json(PRIVATE / "heartbeat.json", {"time": stamp(), "active": st.get("active"), "score": st.get("score"), "deadline": st.get("deadline"), "history": len(st.get("history") or [])})
        summary = (st.get("active"), st.get("score"), st.get("deadline"), len(st.get("history") or []))
        if summary != last:
            log(describe(st))
            for line in history_lines(st):
                log("  " + line)
            last = summary

        score = float(st.get("score") or 0)
        if score >= 1 and not args.keep:
            log("best score is 1 (full marks). Stopping. Open GA6 and click Save once to be safe.")
            break

        if st.get("active") and score < 1:
            deadline = parse_deadline(st)
            window = str(st.get("deadline"))
            left = seconds_left(deadline)
            first_seen.setdefault(window, time.monotonic())
            opened_at.setdefault(window, now_ist().strftime("%Y%m%d-%H%M%S"))
            waited = time.monotonic() - first_seen[window]
            if waited < args.head_start:
                log(f"chart open; waiting {args.head_start - waited:.0f}s more before solving (head start for the other watcher)")
            elif runs[window] and (found := ungraded_report(opened_at[window])):
                # The grader failed on a published report: re-send it rather than solving again.
                if left > 20 and time.monotonic() - last_resubmit > RESUBMIT_EVERY:
                    last_resubmit = time.monotonic()
                    resubmit(cfg, *found)
                    continue
            elif runs[window] < MAX_RUNS_PER_WINDOW and left > 60:
                runs[window] += 1
                log(f"chart open: solving (attempt {runs[window]} for this window, {left:.0f}s left)")
                cmd = [sys.executable, str(HERE / "solve.py")]
                if deadline:
                    cmd += ["--deadline", deadline.isoformat()]
                if args.no_agent:
                    cmd.append("--no-agent")
                try:
                    subprocess.run(cmd, cwd=HERE, timeout=max(120, left + 90))
                except subprocess.TimeoutExpired:
                    log("solve.py ran past the deadline and was stopped")
                continue  # re-check the score straight away

        time.sleep(max(1.0, args.interval - (time.monotonic() - started)))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log("watcher stopped by keyboard")
