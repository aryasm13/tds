"""Publish one report and grade it: the only way the fallback agent (or you) should submit.

    python submit_report.py REPORT_JSON [--run RUN_DIR] [--note "how the values were found"]

REPORT_JSON is {"assignment": "ID", "values": {"D01": 12345, ...}}. The script commits it to the
public report repo, submits the commit permalink, prints {"correct", "total", "score"} and appends
the attempt to RUN_DIR/submissions.json. It never prints your email or quizSign.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys

from common import AuthError, PRIVATE, load_config, log, set_log_config, stamp, submit
from publish import publish


def record(run_dir: pathlib.Path, entry: dict) -> None:
    path = run_dir / "submissions.json"
    history = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    history.append(entry)
    path.write_text(json.dumps(history, indent=2), encoding="utf-8")


def publish_and_grade(cfg: dict, report: dict, run_dir: pathlib.Path, note: str) -> dict:
    values = {str(k): int(round(float(v))) for k, v in report["values"].items()}
    entry = {"time": stamp(), "assignment": report["assignment"], "n": len(values), "note": note}
    try:
        permalink = publish(cfg, report["assignment"], values, note)
        entry["permalink"] = permalink
        result = submit(cfg, permalink)
        entry["result"] = result
        log(f"graded {permalink.rsplit('/blob/', 1)[-1][:12]}: {result}")
    except AuthError:
        raise
    except Exception as exc:
        entry["error"] = str(exc)
        log(f"submission error: {exc}")
    record(run_dir, entry)
    return entry


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("report", type=pathlib.Path)
    ap.add_argument("--run", type=pathlib.Path, default=PRIVATE / "manual")
    ap.add_argument("--note", default="manual submission")
    args = ap.parse_args()
    cfg = load_config()
    set_log_config(cfg)
    report = json.loads(args.report.read_text(encoding="utf-8"))
    if not report.get("assignment") or not isinstance(report.get("values"), dict) or not report["values"]:
        sys.exit('REPORT_JSON must look like {"assignment": "ID", "values": {"D01": 12345}}')
    args.run.mkdir(parents=True, exist_ok=True)
    entry = publish_and_grade(cfg, report, args.run, args.note)
    print(json.dumps({k: v for k, v in entry.items() if k in ("result", "error", "permalink")}, indent=2))


if __name__ == "__main__":
    main()
