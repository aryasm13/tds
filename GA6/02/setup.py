"""One-time setup from the config file the exam-page console snippet downloads.

    python setup.py [PATH]     default: the newest ga6-night-chart-config*.json in your Downloads

1. moves the file to _private/config.json (git-ignored) and deletes the download
2. checks the sign-in against the exam server and prints any past chart windows
3. stores the sign-in as GitHub Actions secrets on the report repo and starts the backup watcher there
start_watch.bat runs this automatically when _private/config.json doesn't exist yet.
"""

from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
import sys

from common import CONFIG_PATH, DEFAULT_REPORT_REPO, PRIVATE, AuthError, get_status


def newest_download() -> pathlib.Path | None:
    """The newest exported config in Downloads or next to this script (where Chrome may have saved it)."""
    here = pathlib.Path(__file__).resolve().parent
    found = [p for d in (pathlib.Path.home() / "Downloads", here) for p in d.glob("ga6-night-chart-config*.json")]
    found.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return found[0] if found else None


def main() -> None:
    src = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else newest_download()
    if src is None or not src.exists():
        sys.exit(
            "No config found. On the GA6 exam page press F12 -> Console and run the snippet from GA6/README.md;\n"
            "it downloads ga6-night-chart-config.json into your Downloads folder. Then run this again."
        )
    cfg = json.loads(src.read_text(encoding="utf-8"))
    if not cfg.get("email") or not cfg.get("quizSign"):
        sys.exit(f"{src.name} has no email/quizSign. Are you signed in on the exam page?")
    cfg.setdefault("report_repo", DEFAULT_REPORT_REPO)

    try:
        st = get_status(cfg)
    except AuthError as exc:
        sys.exit(f"The exam server rejected this sign-in ({exc}). Sign in again on the exam page and re-export.")
    print(f"Sign-in OK. {'A chart is OPEN now!' if st.get('active') else 'No chart open right now.'} Best score: {st.get('score')}")
    for h in st.get("history") or []:
        print(f"  past window: {h}")

    PRIVATE.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    if src.resolve() != CONFIG_PATH.resolve():
        src.unlink()
    print(f"Saved {CONFIG_PATH} (git-ignored) and removed the download.")

    if shutil.which("gh"):
        repo = cfg["report_repo"]
        for name, value in (("NIGHT_CHART_EMAIL", cfg["email"]), ("NIGHT_CHART_QUIZSIGN", cfg["quizSign"])):
            res = subprocess.run(["gh", "secret", "set", name, "-R", repo], input=value, capture_output=True, text=True)
            print(f"GitHub secret {name}: {'set' if res.returncode == 0 else 'FAILED ' + res.stderr.strip()[:200]}")
        res = subprocess.run(["gh", "workflow", "run", "watch.yml", "-R", repo], capture_output=True, text=True)
        print(f"Backup watcher on GitHub Actions: {'started' if res.returncode == 0 else 'not started ' + res.stderr.strip()[:200]}")
    else:
        print("GitHub CLI not found: skipping the GitHub Actions backup.")


if __name__ == "__main__":
    main()
