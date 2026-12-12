"""Shared helpers for the GA6 night chart agent: config, exam API calls and logging.

The exam page (exam.sanand.workers.dev, question q-night-chart-server) uses three endpoints:
  GET  /night-chart-status?email&quizSign&questionId  -> {active, deadline, score, history}
  GET  /questionData?email&quizSign&questionId         -> the interactive chart page
  POST /night-chart-submit {email, quizSign, url}      -> {correct, total, score}

Your email and quizSign live only in _private/config.json (git-ignored). Nothing here prints them.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import pathlib
import re
import shutil
import sys
import urllib.parse

import requests

HERE = pathlib.Path(__file__).resolve().parent
PRIVATE = HERE / "_private"
CONFIG_PATH = PRIVATE / "config.json"
LOG_PATH = PRIVATE / "watch.log"
RUNS = PRIVATE / "runs"

BASE = "https://exam.sanand.workers.dev"
QUESTION_ID = "q-night-chart-server"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))

DEFAULT_REPORT_REPO = "aryasm13/tds-ga6-night-chart"
GA6_END = dt.datetime(2026, 12, 21, 0, 0, tzinfo=IST)  # GA6 closes Sun 20 Dec 2026, 23:59:59 IST


class AuthError(RuntimeError):
    """The exam server rejected the quizSign ("Sign in again.")."""


def load_config() -> dict:
    """_private/config.json, or the NIGHT_CHART_EMAIL / NIGHT_CHART_QUIZSIGN env vars (GitHub Actions secrets)."""
    if os.environ.get("NIGHT_CHART_EMAIL") and os.environ.get("NIGHT_CHART_QUIZSIGN"):
        return {
            "email": os.environ["NIGHT_CHART_EMAIL"].strip(),
            "quizSign": os.environ["NIGHT_CHART_QUIZSIGN"].strip(),
            "report_repo": os.environ.get("NIGHT_CHART_REPORT_REPO") or DEFAULT_REPORT_REPO,
        }
    if not CONFIG_PATH.exists():
        sys.exit(f"Missing {CONFIG_PATH}. Export it from the exam page first (see README.md).")
    cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    for key in ("email", "quizSign"):
        if not cfg.get(key):
            sys.exit(f"{CONFIG_PATH} has no {key!r}.")
    cfg.setdefault("report_repo", DEFAULT_REPORT_REPO)
    return cfg


def secrets(cfg: dict) -> list[str]:
    """Strings that must never be printed, committed or published."""
    out = [cfg["email"], cfg["quizSign"], urllib.parse.quote(cfg["email"]), urllib.parse.quote(cfg["quizSign"], safe="")]
    return sorted({s for s in out if s and len(s) >= 6}, key=len, reverse=True)


def redact(text: str, cfg: dict | None) -> str:
    if not isinstance(text, str):
        return text
    text = re.sub(r"(email|quizSign)=[^&\s'\"]*", r"\1=<redacted>", text)  # even partial or truncated ones
    for s in secrets(cfg) if cfg else []:
        text = text.replace(s, "<redacted>")
    return text


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def stamp() -> str:
    return now_ist().strftime("%Y-%m-%d %H:%M:%S IST")


_CFG_FOR_LOG: dict | None = None


def set_log_config(cfg: dict) -> None:
    global _CFG_FOR_LOG
    _CFG_FOR_LOG = cfg


def log(msg: str) -> None:
    line = f"[{stamp()}] {redact(str(msg), _CFG_FOR_LOG)}"
    print(line, flush=True)
    try:
        PRIVATE.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def auth_params(cfg: dict) -> dict:
    return {"email": cfg["email"], "quizSign": cfg.get("quizSign") or "", "questionId": QUESTION_ID}


def chart_url(cfg: dict) -> str:
    """The "Open your chart" link. It signs you in, so it must never be published."""
    return f"{BASE}/questionData?{urllib.parse.urlencode(auth_params(cfg))}"


def _json(resp: requests.Response) -> dict:
    try:
        return resp.json()
    except ValueError:
        return {"error": resp.text[:300]}


def get_status(cfg: dict) -> dict:
    resp = requests.get(
        f"{BASE}/night-chart-status",
        params=auth_params(cfg),
        headers={"User-Agent": UA, "Cache-Control": "no-store"},
        timeout=20,
    )
    data = _json(resp)
    if resp.status_code in (401, 403):
        raise AuthError(data.get("error") or f"HTTP {resp.status_code}")
    if not resp.ok:
        raise RuntimeError(f"status HTTP {resp.status_code}: {data}")
    return data


def submit(cfg: dict, permalink: str) -> dict:
    """Grade a report permalink. Returns {correct, total, score} or raises with the server's message."""
    resp = requests.post(
        f"{BASE}/night-chart-submit",
        json={"email": cfg["email"], "quizSign": cfg["quizSign"], "url": permalink},
        headers={"User-Agent": UA, "Content-Type": "application/json"},
        timeout=90,
    )
    data = _json(resp)
    if resp.status_code in (401, 403) and "sign in" in str(data.get("error", "")).lower():
        raise AuthError(data.get("error"))
    if not resp.ok:
        raise RuntimeError(data.get("error") or f"submit HTTP {resp.status_code}")
    return data


def parse_deadline(status: dict) -> dt.datetime | None:
    raw = status.get("deadline")
    if not raw:
        return None
    try:
        if isinstance(raw, (int, float)):
            return dt.datetime.fromtimestamp(raw / (1000 if raw > 1e11 else 1), IST)
        return dt.datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(IST)
    except ValueError:
        return None


def seconds_left(deadline: dt.datetime | None) -> float:
    if deadline is None:
        return 15 * 60.0  # unknown deadline: assume a short window
    return (deadline - now_ist()).total_seconds()


def find_claude() -> str | None:
    """Newest Claude Code binary: $CLAUDE_EXE, the VS Code extension's copy, the npm copy, or PATH."""
    if os.environ.get("CLAUDE_EXE") and pathlib.Path(os.environ["CLAUDE_EXE"]).exists():
        return os.environ["CLAUDE_EXE"]
    home = pathlib.Path.home()
    candidates = sorted(
        home.glob(".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe"),
        key=lambda p: [int(x) if x.isdigit() else 0 for x in p.parts[-4].split("-")[2].split(".")],
        reverse=True,
    )
    npm = pathlib.Path(os.environ.get("APPDATA", "")) / "npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    for path in [*candidates, npm]:
        if path.exists():
            return str(path)
    return shutil.which("claude")


def write_json(path: pathlib.Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
