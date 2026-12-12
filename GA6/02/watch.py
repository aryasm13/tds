"""Watch GA6's night chart question and solve it unattended.

    python watch.py            poll every 30 s; when a chart opens, run solve.py; stop at full marks
    python watch.py --once     print the current status and chart history, then exit
    python watch.py --keep     keep watching even after full marks

While it runs, Windows is asked not to sleep (lid-close and power-button sleep still apply), and
_private/heartbeat.json shows the last poll. Everything is logged to _private/watch.log.
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import json
import os
import subprocess
import sys
import time

from common import HERE, PRIVATE, AuthError, get_status, load_config, log, parse_deadline, seconds_left, set_log_config, stamp, write_json

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
MAX_RUNS_PER_WINDOW = 3


def keep_awake() -> None:
    if os.name == "nt":
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)


def describe(st: dict) -> str:
    if st.get("active"):
        return f"OPEN until {st.get('deadline')}, best score {st.get('score')}"
    return f"no chart open, best score {st.get('score')}"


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
    args = ap.parse_args()

    cfg = load_config()
    set_log_config(cfg)
    if args.once:
        st = get_status(cfg)
        print(describe(st))
        for line in history_lines(st):
            print(" ", line)
        print(json.dumps({k: v for k, v in st.items() if k != "history"}, indent=2))
        return

    log(f"watcher started (every {args.interval:.0f}s). Keep this window open and the laptop awake and online.")
    runs = collections.Counter()
    last = None
    auth_failures = 0
    while True:
        keep_awake()
        started = time.monotonic()
        try:
            st = get_status(cfg)
            auth_failures = 0
        except AuthError as exc:
            auth_failures += 1
            log(f"SIGN-IN REJECTED ({exc}). Re-export _private/config.json from the exam page.")
            time.sleep(min(600, 60 * auth_failures))
            continue
        except Exception as exc:
            log(f"status check failed: {exc}")
            time.sleep(args.interval)
            continue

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
            if runs[window] < MAX_RUNS_PER_WINDOW and left > 60:
                runs[window] += 1
                log(f"chart open: solving (attempt {runs[window]} for this window, {left:.0f}s left)")
                cmd = [sys.executable, str(HERE / "solve.py")]
                if deadline:
                    cmd += ["--deadline", deadline.isoformat()]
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
