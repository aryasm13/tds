"""Publish report.json, README.md and extract.txt to the public report repo; return a commit permalink.

The grader wants "a public GitHub permalink to report.json at a commit, not a branch", with
README.md and extract.txt in the same commit. Each publish rewrites all three files (README.md
records the run, extract.txt carries the extraction code), commits as the configured git user,
pushes, waits until raw.githubusercontent.com serves that commit, and returns
https://github.com/OWNER/REPO/blob/SHA/report.json

The repo is created with `gh` on first use and cloned into _private/report-repo (git-ignored).
"""

from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import time

import requests

from common import HERE, PRIVATE, UA, log, secrets, stamp

# On GitHub Actions the workflow checks the report repo out itself and points REPORT_REPO_DIR at it.
REPO_DIR = pathlib.Path(os.environ["REPORT_REPO_DIR"]) if os.environ.get("REPORT_REPO_DIR") else PRIVATE / "report-repo"
EXTRACT_FILES = ["agent_prompt.md", "watch.py", "solve.py", "extract.py", "hooks.js", "introspect.js", "parse.py", "publish.py", "submit_report.py", "common.py"]
TOKEN_RE = re.compile(r"quizSign=[A-Za-z0-9._~%+/=-]{12,}")


def _run(cmd: list[str], cwd: pathlib.Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and res.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {(res.stderr or res.stdout).strip()[:600]}")
    return res


def git(*args: str, check: bool = True) -> str:
    return _run(["git", *args], cwd=REPO_DIR, check=check).stdout.strip()


def natural_key(code: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", code)]


def ensure_repo(slug: str) -> None:
    if (REPO_DIR / ".git").exists():
        return  # publish() syncs with origin itself; a pull --rebase here once left the clone stuck mid-rebase
    if _run(["gh", "repo", "view", slug, "--json", "name"], check=False).returncode != 0:
        log(f"creating public repo {slug}")
        _run(["gh", "repo", "create", slug, "--public", "--description", "TDS GA6: exact revenue extracted from an interactive chart (report.json)"])
    REPO_DIR.parent.mkdir(parents=True, exist_ok=True)
    _run(["git", "clone", "--quiet", f"https://github.com/{slug}.git", str(REPO_DIR)])
    if not git("rev-parse", "--verify", "--quiet", "HEAD", check=False):  # empty repo: start on main
        git("symbolic-ref", "HEAD", "refs/heads/main")


def readme(report: dict | None, note: str) -> str:
    lines = [
        "# GA6: the chart without a CSV",
        "",
        "TDS (IIT Madras, Sep 2026) GA6 asks for the exact daily revenue behind an interactive chart that opens",
        "at odd hours for a short time. There is no CSV, so an agent on my laptop does it unattended:",
        "",
        "1. `watch.py` checks the question's status every 30 seconds.",
        "2. When a chart opens, `extract.py` loads it in headless Chromium with `hooks.js` injected first. The hooks",
        "   record text drawn on canvases, tooltip text added to the DOM, and data the page decodes at runtime.",
        "3. The browser sweeps the mouse across the chart, down through every x-axis label, over every mark, then",
        "   tries the keyboard and any pager controls, so every day's tooltip appears at least once.",
        "4. `parse.py` pairs each date code with its revenue. Tooltip text (what a person sees) outweighs chart-library",
        "   data, network JSON, and DOM labels or tables, which can be decoys.",
        "5. `publish.py` commits `report.json` here and the permalink is submitted. If a value is still wrong, a",
        "   Claude Code agent takes over with the captures and the grader's feedback (`agent_prompt.md`).",
        "",
        "In case the laptop is asleep, `.github/workflows/watch.yml` runs the same watcher on GitHub Actions",
        "(without the AI fallback) and gives the laptop a one-minute head start on each window.",
        "",
        "`extract.txt` holds the full extraction code and the agent instructions for this commit. The code lives",
        "in [aryasm13/tds](https://github.com/aryasm13/tds/tree/main/GA6/02).",
        "",
    ]
    if report:
        lines += [
            "## This commit",
            "",
            f"- Assignment: `{report['assignment']}`",
            f"- Values: {len(report['values'])} date codes, whole dollars",
            f"- Generated: {stamp()}",
            f"- Method: {note}",
            "",
        ]
    return "\n".join(lines)


def extract_txt(note: str) -> str:
    parts = [
        "EXTRACTION SCRIPT AND AGENT INSTRUCTIONS",
        f"Generated {stamp()} for: {note}",
        "",
        "Reproduce: put your exam email and quizSign in _private/config.json, then run",
        "    python watch.py            # polls every 30 s and solves when a chart opens",
        "    python solve.py --url URL  # or run the extraction once on a chart URL",
        "Requirements: Python 3.11+, `pip install playwright requests`, `python -m playwright install chromium`,",
        "and the GitHub CLI signed in. The fallback agent is Claude Code (`claude -p`) given agent_prompt.md.",
        "",
    ]
    for name in EXTRACT_FILES:
        path = HERE / name
        if path.exists():
            parts += [f"===== {name} =====", path.read_text(encoding="utf-8"), ""]
    return "\n".join(parts)


def check_no_secrets(cfg: dict, texts: list[str]) -> None:
    for text in texts:
        for s in secrets(cfg):
            if s in text:
                raise RuntimeError("refusing to publish: a file contains your email or quizSign")
        if TOKEN_RE.search(text):
            raise RuntimeError("refusing to publish: a file contains a quizSign=... link")


def wait_until_served(slug: str, sha: str, timeout: float = 90) -> None:
    url = f"https://raw.githubusercontent.com/{slug}/{sha}/report.json"
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            if requests.get(url, headers={"User-Agent": UA}, timeout=15).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(2)
    log(f"warning: {url} not served after {timeout}s; submitting anyway")


def sync_to_remote(branch: str) -> None:
    """Drop any half-finished rebase or merge and point the local branch at origin's latest commit."""
    for cmd in (("rebase", "--abort"), ("merge", "--abort"), ("cherry-pick", "--abort")):
        git(*cmd, check=False)
    git("fetch", "--quiet", "origin", check=False)
    if git("rev-parse", "--verify", "--quiet", f"origin/{branch}", check=False):
        git("checkout", "--quiet", "-B", branch, f"origin/{branch}", check=False)
        git("reset", "--quiet", "--hard", f"origin/{branch}", check=False)


def publish(cfg: dict, assignment: str, values: dict, note: str) -> str:
    slug = cfg["report_repo"]
    ensure_repo(slug)
    report = {"assignment": str(assignment), "values": {k: int(values[k]) for k in sorted(values, key=natural_key)}}
    files = {
        "report.json": json.dumps(report, indent=2) + "\n",
        "README.md": readme(report, note),
        "extract.txt": extract_txt(note),
    }
    check_no_secrets(cfg, list(files.values()))
    branch = git("symbolic-ref", "--short", "HEAD", check=False) or "main"
    message = f"Report {report['assignment']}: {len(report['values'])} values ({note[:60]})"
    # The laptop and the GitHub Actions backup both publish here, so never merge: start each attempt from
    # the latest remote commit, rewrite the three files and push. Our files replace theirs wholesale.
    for attempt in range(5):
        sync_to_remote(branch)
        for name, text in files.items():
            (REPO_DIR / name).write_text(text, encoding="utf-8", newline="\n")
        git("add", *files)
        if git("status", "--porcelain"):
            git("commit", "--quiet", "-m", message)
        res = _run(["git", "push", "--quiet", "-u", "origin", branch], cwd=REPO_DIR, check=False)
        if res.returncode == 0:
            break
        log(f"push rejected (attempt {attempt + 1}); syncing with GitHub and retrying")
        time.sleep(1 + attempt * 2)
    else:
        raise RuntimeError("git push failed five times")
    sha = git("rev-parse", "HEAD")
    wait_until_served(slug, sha)
    return f"https://github.com/{slug}/blob/{sha}/report.json"


def init_repo(cfg: dict) -> str:
    """Create the repo with README.md and extract.txt (no report yet). Returns the repo URL."""
    slug = cfg["report_repo"]
    ensure_repo(slug)
    files = {"README.md": readme(None, "setup"), "extract.txt": extract_txt("initial setup, before any chart opened")}
    check_no_secrets(cfg, list(files.values()))
    sync_to_remote(git("symbolic-ref", "--short", "HEAD", check=False) or "main")
    for name, text in files.items():
        (REPO_DIR / name).write_text(text, encoding="utf-8", newline="\n")
    git("add", *files)
    first = not git("rev-parse", "--verify", "--quiet", "HEAD", check=False)
    if git("status", "--porcelain"):
        git("commit", "--quiet", "-m", "Explain the night chart agent and add the extraction code" if first else "Refresh the README and extraction code")
    branch = git("symbolic-ref", "--short", "HEAD", check=False) or "main"
    _run(["git", "push", "--quiet", "-u", "origin", branch], cwd=REPO_DIR)
    return f"https://github.com/{slug}"


if __name__ == "__main__":
    from common import load_config

    print(init_repo(load_config()))
