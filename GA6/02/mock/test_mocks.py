"""Run the extractor and parser on every mock chart and compare with the true values.

    python mock/make_mocks.py                  # once, to build the pages
    python mock/test_mocks.py [page ...] [--headed] [--budget 120]

Serves mock/ on localhost, captures each page exactly as solve.py would, and prints how many
values the top candidate gets right, plus whether the assignment ID was found.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import extract  # noqa: E402
import parse  # noqa: E402


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve() -> socketserver.TCPServer:
    handler = functools.partial(Quiet, directory=str(HERE))
    httpd = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pages", nargs="*")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--budget", type=float, default=120)
    args = ap.parse_args()
    expected = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    pages = args.pages or list(expected)
    httpd = serve()
    port = httpd.server_address[1]
    summary = []
    for page in pages:
        exp = expected[page]
        out = HERE / "_out" / page.replace(".html", "")
        t0 = time.monotonic()
        cap = extract.capture(f"http://127.0.0.1:{port}/{page}", out, headless=not args.headed, budget=args.budget)
        res = parse.build(cap, out)
        (out / "candidates.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        best = res["candidates"][0]["values"] if res["candidates"] else {}
        correct = sum(1 for k, v in exp["values"].items() if best.get(k) == v)
        extra = sorted(set(best) - set(exp["values"]))
        any_full = [c["name"] for c in res["candidates"] if all(c["values"].get(k) == v for k, v in exp["values"].items())]
        assign_ok = bool(res["assignments"]) and res["assignments"][0] == exp["assignment"]
        line = (
            f"{page:15s} top candidate {correct}/{len(exp['values'])} correct ({res['candidates'][0]['name'][:40] if res['candidates'] else '-'})"
            f"{', extra ' + str(extra) if extra else ''}; assignment {'OK' if assign_ok else 'WRONG ' + str(res['assignments'][:3])}; "
            f"a full candidate at rank {[c['name'] for c in res['candidates']].index(any_full[0]) + 1 if any_full else 'none'}; {time.monotonic() - t0:.0f}s"
        )
        print(line, flush=True)
        summary.append(line)
    httpd.shutdown()
    print("\n".join(["", "SUMMARY", *summary]))


if __name__ == "__main__":
    main()
