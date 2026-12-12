"""Solve one open chart window: capture, derive values, publish, submit; then fall back to an AI agent.

    python solve.py [--deadline ISO] [--url URL] [--dry-run] [--no-agent] [--headed]

watch.py runs this when a chart opens. For testing on a mock chart use --url and --dry-run, which
stops before publishing or submitting anything.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys

from common import HERE, IST, RUNS, chart_url, find_claude, load_config, log, now_ist, redact, seconds_left, set_log_config, write_json

import extract
import parse

MAX_AUTO_SUBMITS = 6


def is_perfect(entry: dict) -> bool:
    r = entry.get("result") or {}
    return bool(r.get("total")) and r.get("correct") == r.get("total") or float(r.get("score") or 0) >= 1


def best_text(subs: list[dict]) -> str:
    graded = [s for s in subs if s.get("result")]
    if not graded:
        return "nothing graded yet" + (f" (last error: {subs[-1].get('error')})" if subs else "")
    best = max(graded, key=lambda s: (s["result"].get("correct") or 0))
    r = best["result"]
    return f"{r.get('correct')}/{r.get('total')} correct, score {r.get('score')}, assignment {best['assignment']} ({best.get('note')})"


def run_agent(cfg: dict, run_dir, deadline: dt.datetime, best: str) -> None:
    exe = find_claude()
    left = seconds_left(deadline)
    if not exe:
        log("no Claude Code binary found; skipping the agent")
        return
    if left < 240:
        log(f"only {left:.0f}s left; skipping the agent")
        return
    (run_dir / "agent").mkdir(exist_ok=True)
    prompt = (HERE / "agent_prompt.md").read_text(encoding="utf-8")
    for key, value in {
        "DEADLINE": deadline.strftime("%Y-%m-%d %H:%M:%S IST"),
        "SECONDS_LEFT": str(int(left)),
        "TOOLS": str(HERE),
        "RUN": str(run_dir),
        "BEST": best,
    }.items():
        prompt = prompt.replace("{{" + key + "}}", value)
    cmd = [
        exe, "-p",
        "--output-format", "json",
        "--no-session-persistence",
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Bash,Read,Write,Edit,Glob,Grep",
        "--max-budget-usd", os.environ.get("NIGHT_CHART_AGENT_BUDGET", "8"),
        "--add-dir", str(HERE),
    ]
    log(f"starting the Claude Code agent with {left:.0f}s left")
    try:
        res = subprocess.run(cmd, input=prompt, cwd=run_dir, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(60, left - 30))
        (run_dir / "agent_output.json").write_text(redact(res.stdout or "", cfg) + "\n" + redact(res.stderr or "", cfg), encoding="utf-8")
        try:
            summary = json.loads(res.stdout).get("result", "")[:300]
        except ValueError:
            summary = (res.stdout or res.stderr)[-300:]
        log(f"agent finished (exit {res.returncode}): {summary}")
    except subprocess.TimeoutExpired:
        log("agent timed out at the deadline")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deadline", help="ISO time the window closes (from /night-chart-status)")
    ap.add_argument("--url", help="chart URL to use instead of your questionData link (testing)")
    ap.add_argument("--dry-run", action="store_true", help="capture and parse only; publish nothing")
    ap.add_argument("--no-agent", action="store_true", help="skip the Claude Code fallback")
    ap.add_argument("--headed", action="store_true", help="show the browser")
    ap.add_argument("--budget", type=float, help="capture seconds (default: fits the deadline)")
    args = ap.parse_args()

    cfg = None if (args.dry_run and args.url) else load_config()
    if cfg:
        set_log_config(cfg)
    if args.deadline:
        deadline = dt.datetime.fromisoformat(args.deadline.replace("Z", "+00:00")).astimezone(IST)
    else:
        deadline = now_ist() + dt.timedelta(minutes=20)
    run_dir = RUNS / now_ist().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    url = args.url or chart_url(cfg)
    (run_dir / "chart_url.txt").write_text(url, encoding="utf-8")

    budget = args.budget or max(60.0, min(240.0, seconds_left(deadline) - 150))
    log(f"run {run_dir.name}: capturing (budget {budget:.0f}s, {seconds_left(deadline):.0f}s to the deadline)")
    try:
        cap = extract.capture(url, run_dir, headless=not args.headed, budget=budget)
        result = parse.build(cap, run_dir)
    except Exception as exc:
        log(f"capture/parse failed: {exc!r}")
        result = {"codes": [], "assignments": [], "candidates": [], "error": repr(exc)}
    write_json(run_dir / "candidates.json", result)
    log(
        f"parsed: pattern {result.get('code_pattern')}, {len(result['codes'])} codes, "
        f"assignment guesses {result['assignments'][:3]}, candidates {[c['name'][:40] for c in result['candidates']]}"
    )
    if args.dry_run:
        best = result["candidates"][0] if result["candidates"] else None
        print(json.dumps({"assignment": (result["assignments"] or [None])[0], "values": best["values"] if best else {}}, indent=2))
        return

    from submit_report import publish_and_grade

    subs: list[dict] = []
    done = False
    if not result["assignments"]:
        log("no assignment ID found; leaving it to the agent")
    else:
        for cand in result["candidates"]:
            for idx, assignment in enumerate(result["assignments"][:3]):
                if len(subs) >= MAX_AUTO_SUBMITS or seconds_left(deadline) < 45:
                    break
                entry = publish_and_grade(cfg, {"assignment": assignment, "values": cand["values"]}, run_dir, f"automatic, {cand['name'][:60]}")
                subs.append(entry)
                if is_perfect(entry):
                    done = True
                    break
                r = entry.get("result") or {}
                wrong_id = ("assign" in (entry.get("error") or "").lower()) or (r and r.get("correct") == 0)
                if not wrong_id:
                    break  # the ID is fine; try the next value set
            if done or len(subs) >= MAX_AUTO_SUBMITS or seconds_left(deadline) < 45:
                break
    log(f"automatic result: {best_text(subs)}")
    if not done and not args.no_agent:
        run_agent(cfg, run_dir, deadline, best_text(subs))
    history = run_dir / "submissions.json"
    all_subs = json.loads(history.read_text(encoding="utf-8")) if history.exists() else subs
    log(f"run {run_dir.name} finished: {best_text(all_subs)}")


if __name__ == "__main__":
    sys.exit(main())
