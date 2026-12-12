"""Turn a capture (capture.json from extract.py) into candidate report values.

    python parse.py RUN_DIR      writes RUN_DIR/candidates.json and prints a summary

Evidence, strongest first (weights in SOURCE_WEIGHT):
  tooltip   text that appeared while the mouse hovered (DOM tooltips or canvas-drawn ones)
  library   data held by Chart.js / ECharts / Plotly / Highcharts / D3 / React props
  runtime   JSON the page parsed, base64 it decoded, data it decrypted, worker messages
  network   response bodies (JSON, CSV, JSON embedded in HTML/JS)
  labels    value labels drawn next to x-axis labels (pairs by x position)
  dom       titles, aria-labels, data-* attributes, table rows, page text
Each date code gets the value with the most weighted votes. Tooltips count most because they
are what a person reading the chart sees; hidden tables and stray JSON can be decoys.
"""

from __future__ import annotations

import collections
import csv
import io
import json
import pathlib
import re
import sys

MONTHS = "Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec"
CODE_PATTERNS = [
    ("D-number", r"D\d{1,3}"),
    ("ISO date", r"\d{4}-\d{2}-\d{2}"),
    ("prefix-number", r"[A-Z]{1,4}[-_]?\d{1,4}"),
    ("Month day", rf"(?:{MONTHS})[a-z]*\.? \d{{1,2}}"),
    ("day Month", rf"\d{{1,2}} (?:{MONTHS})[a-z]*"),
    ("Day n", r"Day ?\d{1,3}"),
    ("m/d", r"\d{1,2}/\d{1,2}(?:/\d{2,4})?"),
]


def code_regex(body: str) -> re.Pattern:
    # Not part of a longer token: "NC-D3-7781" is an ID, not date code D3.
    return re.compile(rf"(?<![A-Za-z0-9-]){body}(?![A-Za-z0-9]|-[A-Za-z0-9])")


CODE_RES = [(name, code_regex(body)) for name, body in CODE_PATTERNS]

SOURCE_WEIGHT = {"tooltip": 5.0, "dom-title": 4.0, "library": 3.0, "element-data": 3.0, "runtime": 2.0, "network": 2.0, "globals": 2.0, "labels": 2.0, "websocket": 2.0, "dom-attr": 1.5, "dom-table": 1.0, "dom-text": 0.7}

REV_RE = re.compile(r"rev|sales|income|turnover|earning|gmv|takings", re.I)
OTHER_RE = re.compile(
    r"cost|expense|spend|profit|margin|target|goal|forecast|budget|plan|units?\b|orders?\b|qty|quantit|visit|user|session|click|view|count|"
    r"rate|pct|percent|%|avg|average|mean|median|change|delta|growth|diff|\bvs\b|index|rank|share|total|cumul|running|ytd|mtd|refund|return",
    re.I,
)
NUM_RE = re.compile(
    r"(?P<cur>US\$|\$|USD|₹|Rs\.?|INR|€|£)?\s?(?P<num>[-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-−]?\d+(?:\.\d+)?)"
    r"(?P<suf>\s?(?:[kKmM]|bn|BN|B)(?![A-Za-z]))?(?P<cur2>\s?(?:USD|dollars))?(?P<pct>\s?%)?"
)
ZERO_WIDTH = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)


def normalize(text: str) -> str:
    text = str(text).translate(ZERO_WIDTH)
    text = re.sub(r"(?<=\d)[     ](?=\d{3}(?!\d))", ",", text)
    text = text.replace(" ", " ").replace(" ", " ").replace(" ", " ").replace("−", "-")
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    return re.sub(r"<[^>]{1,200}>", " ", text)


def segments(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[\n\r]+|\s[|·•;]\s|\s[–—-]\s|\t", text) if s.strip()]


def _scale(num: float, suffix: str | None) -> float:
    s = (suffix or "").strip().lower()
    return num * {"k": 1e3, "m": 1e6, "b": 1e9, "bn": 1e9}.get(s, 1)


def pick_value(text: str, code_re: re.Pattern) -> tuple[int, bool] | None:
    """The revenue value in one tooltip: (whole dollars, approximate?)."""
    stripped = code_re.sub(" ", text)
    cands = []
    for seg in segments(stripped):
        rev = bool(REV_RE.search(seg))
        other = bool(OTHER_RE.search(seg)) and not rev
        for m in NUM_RE.finditer(seg):
            if m.group("pct"):
                continue
            raw = m.group("num").replace(",", "").replace("−", "-")
            if raw.startswith("-"):
                continue  # revenue is never negative; "-7781" is usually the tail of an ID
            try:
                num = float(raw)
            except ValueError:
                continue
            cur = bool(m.group("cur") or m.group("cur2"))
            digits = len(re.sub(r"\D", "", raw.split(".")[0]))
            if not cur and digits < 3:
                continue
            cands.append({"value": _scale(num, m.group("suf")), "cur": cur, "suf": bool((m.group("suf") or "").strip()), "rev": rev, "other": other})
    if not cands:
        return None
    revs = [c for c in cands if c["rev"]]
    pool = revs or [c for c in cands if not c["other"]]
    if not pool:
        return None
    pool = [c for c in pool if c["cur"]] or pool
    if len({round(c["value"]) for c in pool}) > 1 and not revs:
        return None  # several unlabelled numbers: ambiguous
    best = pool[0]
    return round(best["value"]), best["suf"]


def pairs_in_text(text: str, code_re: re.Pattern) -> list[tuple[str, int, bool]]:
    if not text:
        return []
    text = normalize(text)
    codes = list(dict.fromkeys(m.group(0) for m in code_re.finditer(text)))
    if not codes:
        return []
    if len(codes) == 1:
        v = pick_value(text, code_re)
        return [(codes[0], *v)] if v else []
    out = []
    for seg in segments(text):
        seg_codes = list(dict.fromkeys(m.group(0) for m in code_re.finditer(seg)))
        if len(seg_codes) == 1:
            v = pick_value(seg, code_re)
            if v:
                out.append((seg_codes[0], *v))
    return out


# ---------------------------------------------------------------- tooltips
def tooltip_blobs(logs: list[dict]) -> list[tuple[str, str]]:
    """Texts that appeared while hovering, one per tooltip or per mouse position."""
    blobs: list[tuple[str, str]] = []
    groups: dict[tuple, list[str]] = collections.defaultdict(list)
    for e in logs:
        if e.get("k") != "mut" or e.get("p") == "load" or e.get("tag") in ("HTML", "BODY", "HEAD"):
            continue
        s, ps = e.get("s") or "", e.get("ps") or ""
        if len(s) > 600:
            continue  # a whole panel re-rendered, not a tooltip
        blobs.append(("mut", ps or s))
        if ps and s and s != ps:
            blobs.append(("mut", s))
        groups[(e.get("frame"), e.get("m"))].append(s)
    for texts in groups.values():
        joined = "\n".join(dict.fromkeys(t for t in texts if t))
        if joined:
            blobs.append(("mut-group", joined))

    ct = [e for e in logs if e.get("k") == "ct"]

    def sig(e):
        return (e.get("s"), round(e.get("x", 0)), round(e.get("y", 0)), e.get("cid"))

    draw_groups: dict[tuple, list[dict]] = collections.defaultdict(list)
    for e in ct:
        if e.get("p") != "load":
            draw_groups[(e.get("frame"), e.get("cid"), e.get("m"), e.get("f"))].append(e)
    freq: collections.Counter = collections.Counter()
    for g in draw_groups.values():
        for s in {sig(e) for e in g}:
            freq[s] += 1
    n = len(draw_groups)
    static = {s for s, c in freq.items() if c > 0.5 * n} if n >= 4 else {sig(e) for e in ct if e.get("p") == "load"}
    for g in draw_groups.values():
        new = [e for e in sorted(g, key=lambda e: e.get("i", 0)) if sig(e) not in static]
        if new:
            blobs.append(("canvas", "\n".join(dict.fromkeys(e.get("s", "") for e in new))))
    return blobs


def choose_code_re(texts: list[str]) -> tuple[str, re.Pattern]:
    best = (0, CODE_PATTERNS[0][0], CODE_RES[0][1])
    for idx, (name, rx) in enumerate(CODE_RES):
        found = set()
        for t in texts:
            for code, _v, approx in pairs_in_text(t, rx):
                if not approx:
                    found.add(code)
        if len(found) > best[0]:
            best = (len(found), name, rx)
    return best[1], best[2]


def tooltip_votes(logs: list[dict], code_re: re.Pattern | None = None):
    blobs = tooltip_blobs(logs)
    if code_re is None:
        _, code_re = choose_code_re([t for _, t in blobs])
    votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    approx: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for _kind, text in blobs:
        for code, value, is_approx in pairs_in_text(text, code_re):
            (approx if is_approx else votes)[code][value] += 1
    return votes, approx


def tooltip_pairs(logs: list[dict], code_re: re.Pattern | None = None) -> dict[str, int]:
    votes, _ = tooltip_votes(logs, code_re)
    return {code: c.most_common(1)[0][0] for code, c in votes.items() if c}


# ---------------------------------------------------------------- data mining
def as_number(v) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        s = normalize(v).strip()
        m = re.fullmatch(r"(?:US\$|\$|USD\s?)?\s?([-−]?\d{1,3}(?:,\d{3})+(?:\.\d+)?|[-−]?\d+(?:\.\d+)?)\s?(?:USD)?", s)
        if m:
            return float(m.group(1).replace(",", "").replace("−", "-"))
    return None


def field_score(name: str | None) -> float:
    n = (name or "").lower()
    if REV_RE.search(n):
        return 1.0
    if OTHER_RE.search(n):
        return -1.5
    if n in ("y", "value", "v", "val", "amount", "usd", "dollars", "data", "1"):
        return 0.3
    return 0.0


class Miner:
    """Finds code -> number tables anywhere inside JSON-like data."""

    def __init__(self, code_re: re.Pattern):
        self.code_re = code_re
        self.tables: list[dict] = []

    def is_code(self, v) -> bool:
        return isinstance(v, str) and len(v) <= 24 and bool(self.code_re.fullmatch(v.strip()))

    def add(self, origin: str, path: str, field: str | None, values: dict) -> None:
        clean = {k.strip(): v for k, v in values.items() if v is not None}
        if len(clean) >= 3:
            self.tables.append({"origin": origin, "path": path, "field": field, "values": clean})

    def mine(self, obj, origin: str, path: str = "$", depth: int = 0, parent_name: str | None = None) -> None:
        if depth > 14:
            return
        if isinstance(obj, dict):
            coded = {k: as_number(v) for k, v in obj.items() if self.is_code(k)}
            if len([v for v in coded.values() if v is not None]) >= 3:
                self.add(origin, path, parent_name, coded)
            name = next((obj[k] for k in ("label", "name", "key", "id", "series", "title") if isinstance(obj.get(k), str)), None)
            self._parallel(obj, origin, path)
            for k, v in list(obj.items())[:2000]:
                self.mine(v, origin, f"{path}.{k}", depth + 1, name or k)
        elif isinstance(obj, list):
            items = obj[:5000]
            dicts = [x for x in items if isinstance(x, dict)]
            if len(items) >= 3 and len(dicts) >= 0.8 * len(items):
                keys = collections.Counter(k for d in dicts for k in d)
                code_fields = [k for k, c in keys.items() if c >= 0.8 * len(dicts) and sum(self.is_code(d.get(k)) for d in dicts) >= 0.8 * len(dicts)]
                num_fields = [k for k, c in keys.items() if c >= 0.8 * len(dicts) and sum(as_number(d.get(k)) is not None for d in dicts) >= 0.8 * len(dicts)]
                for cf in code_fields:
                    for nf in num_fields:
                        if nf != cf:
                            self.add(origin, path, nf, {str(d.get(cf)): as_number(d.get(nf)) for d in dicts if self.is_code(d.get(cf))})
            lists = [x for x in items if isinstance(x, list) and len(x) >= 2]
            if len(items) >= 3 and len(lists) >= 0.8 * len(items):
                for ci in range(min(len(lists[0]), 4)):
                    if sum(self.is_code(x[ci]) for x in lists if len(x) > ci) >= 0.8 * len(lists):
                        for ni in range(min(len(lists[0]), 6)):
                            if ni != ci and sum(as_number(x[ni]) is not None for x in lists if len(x) > ni) >= 0.8 * len(lists):
                                self.add(origin, path, f"{parent_name or ''}[{ni}]", {str(x[ci]): as_number(x[ni]) for x in lists if len(x) > max(ci, ni) and self.is_code(x[ci])})
            for i, v in enumerate(items):
                self.mine(v, origin, f"{path}[{i}]", depth + 1, parent_name)
        elif isinstance(obj, str):
            s = obj.strip()
            if len(s) > 20 and s[:1] in "[{":
                try:
                    self.mine(json.loads(s), origin, path + "<json>", depth + 1, parent_name)
                except ValueError:
                    pass

    def _parallel(self, obj: dict, origin: str, path: str) -> None:
        """labels: [codes] next to data arrays of the same length anywhere below (Chart.js, ECharts, Plotly)."""
        code_arrays, num_arrays = [], []

        def collect(o, p, d, name):
            if d > 4:
                return
            if isinstance(o, list) and len(o) >= 3:
                if sum(self.is_code(x) for x in o) >= 0.9 * len(o):
                    code_arrays.append((p, o))
                elif sum(as_number(x) is not None for x in o) >= 0.9 * len(o):
                    num_arrays.append((p, o, name))
                elif all(isinstance(x, dict) for x in o):
                    for i, x in enumerate(o[:50]):
                        collect(x, f"{p}[{i}]", d + 1, name)
            elif isinstance(o, dict):
                nm = next((o[k] for k in ("label", "name", "key", "id", "series", "title") if isinstance(o.get(k), str)), name)
                for k, v in o.items():
                    collect(v, f"{p}.{k}", d + 1, nm if nm != name else k)

        collect(obj, path, 0, None)
        for cp, codes in code_arrays:
            for np_, nums, name in num_arrays:
                if len(nums) == len(codes):
                    self.add(origin, np_, name, {str(c): as_number(v) for c, v in zip(codes, nums)})


def json_blobs_in_text(text: str, limit: int = 400) -> list:
    """JSON (or simple JS object literals) embedded in HTML/JS text."""
    out = []
    if not text or len(text) > 5_000_000:
        return out
    for m in re.finditer(r"<script[^>]*type=[\"']application/(?:ld\+)?json[\"'][^>]*>(.*?)</script>", text, re.S | re.I):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    starts = [m.start() for m in re.finditer(r"[\[{]\s*[\[{\"'A-Za-z_]", text)][:4000]
    taken_until = -1
    for st in starts:
        if st < taken_until or len(out) >= limit:
            continue
        depth, i, in_str, quote = 0, st, False, ""
        while i < len(text) and i - st < 2_000_000:
            ch = text[i]
            if in_str:
                if ch == "\\":
                    i += 2
                    continue
                if ch == quote:
                    in_str = False
            elif ch in "\"'":
                in_str, quote = True, ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        chunk = text[st : i + 1]
        if len(chunk) < 30:
            continue
        for attempt in (chunk, _js_to_json(chunk)):
            try:
                out.append(json.loads(attempt))
                taken_until = i
                break
            except ValueError:
                continue
    return out


def _js_to_json(s: str) -> str:
    s = re.sub(r"([{,]\s*)([A-Za-z_$][\w$]*)\s*:", r'\1"\2":', s)
    s = re.sub(r"'([^'\\]*)'", r'"\1"', s)
    return re.sub(r",\s*([}\]])", r"\1", s)


def csv_rows(text: str) -> list:
    try:
        sample = text[:5000]
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        rows = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error:
        return []
    if len(rows) < 3:
        return []
    header = rows[0]
    if all(as_number(h) is None for h in header):
        return [dict(zip(header, r)) for r in rows[1:]]
    return rows


# ---------------------------------------------------------------- assignment ID
ASSIGN_RES = [
    (5, re.compile(r"assignment(?:[\s_-]*id)?\s*[:#=]\s*[\"'“”‘’`]?([A-Za-z0-9][A-Za-z0-9._:/-]{2,80})", re.I)),
    (4, re.compile(r"assignment(?:[\s_-]*id)?\s+(?:is\s+)?[\"'“”‘’`]?([A-Za-z0-9][A-Za-z0-9._:/-]{2,80})", re.I)),
    (3, re.compile(r"(?:chart|report|task|puzzle|dataset|challenge)[\s_-]*(?:id|code)\s*[:#=]\s*[\"'“”‘’`]?([A-Za-z0-9][A-Za-z0-9._:/-]{2,80})", re.I)),
    (2, re.compile(r"\bID\s*[:#=]\s*[\"'“”‘’`]?([A-Za-z0-9][A-Za-z0-9._:/-]{2,80})")),
]
ASSIGN_KEY = re.compile(r"^(?:assignment(?:_?id)?|assignmentId|chart_?id|chartId|report_?id|reportId)$", re.I)
STOP = {"the", "and", "with", "your", "this", "that", "shown", "from", "for", "id", "ids", "values", "value", "json", "object", "date", "dates"}


def plausible_id(tok: str) -> str | None:
    tok = tok.strip().rstrip(".:,;-_/)")
    if tok.lower() in STOP or len(tok) < 3:
        return None
    if re.search(r"\d", tok) or ("-" in tok and len(tok) >= 5) or (tok.isupper() and len(tok) >= 5):
        return tok
    return None


def find_assignments(text_sources: list[tuple[str, str]], json_sources: list) -> list[str]:
    """Rank assignment-ID guesses. The ID is "shown on your chart", so visible text (page or canvas)
    dominates; hidden attributes count a little and a JSON "assignment" key only breaks ties
    (hidden JSON is where a decoy would live)."""
    best: dict[str, dict[str, float]] = collections.defaultdict(lambda: {"visible": 0.0, "hidden": 0.0, "json": 0.0, "hits": 0.0})
    for kind, text in text_sources:
        if not text:
            continue
        text = normalize(text)
        for score, rx in ASSIGN_RES:
            for m in rx.finditer(text):
                tok = plausible_id(m.group(1))
                if tok:
                    rec = best[tok]
                    rec[kind] = max(rec[kind], score)
                    rec["hits"] += 1 if kind == "visible" else 0

    def walk(o, depth=0):
        if depth > 10:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if ASSIGN_KEY.match(str(k)) and isinstance(v, (str, int)):
                    tok = plausible_id(str(v))
                    if tok:
                        best[tok]["json"] = 1.0
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:2000]:
                walk(v, depth + 1)

    for j in json_sources:
        walk(j)
    ranked = sorted(best.items(), key=lambda kv: -(3 * kv[1]["visible"] + 0.5 * kv[1]["hidden"] + 2 * kv[1]["json"] + 0.01 * min(kv[1]["hits"], 50)))
    return [tok for tok, _ in ranked]


# ---------------------------------------------------------------- build
def expected_codes(codes: set[str]) -> set[str] | None:
    """For codes like D01..D30 (one prefix, numbered): every code from the lowest to the highest.
    Returns None when the codes are not a numbered series, so completeness can't be judged."""
    parts = [re.fullmatch(r"([A-Za-z_-]*?)(\d+)", c) for c in codes]
    if len(codes) < 3 or not all(parts):
        return None
    prefixes = {m.group(1) for m in parts}
    widths = {len(m.group(2)) for m in parts if m.group(2).startswith("0")} or {0}
    if len(prefixes) != 1 or len(widths) != 1:
        return None
    prefix, width = prefixes.pop(), widths.pop()
    nums = [int(m.group(2)) for m in parts]
    if max(nums) - min(nums) > 400:
        return None
    return {f"{prefix}{n:0{width}d}" if width else f"{prefix}{n}" for n in range(min(nums), max(nums) + 1)}


def natural_key(code: str):
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", code)]


def to_int_values(values: dict) -> dict[str, int]:
    out = {}
    for k, v in values.items():
        if isinstance(v, (int, float)):
            out[k] = int(round(v))
    return out


def build(cap: dict, run_dir: pathlib.Path | None = None) -> dict:
    logs = cap.get("logs", [])
    frames = [f.get("data") or {} for f in (cap.get("frames_post") or []) + (cap.get("frames_extra") or []) + (cap.get("frames_pre") or [])]
    frames = [f for f in frames if isinstance(f, dict) and "error" not in f]

    blobs = tooltip_blobs(logs)
    code_name, code_re = choose_code_re([t for _, t in blobs])
    tip_votes, tip_approx = tooltip_votes(logs, code_re)

    # Collect JSON-ish data with its origin.
    data_sources: list[tuple[str, str, object]] = []  # (kind, label, data)
    for i, fr in enumerate(frames):
        for name, lib in (fr.get("libs") or {}).items():
            if not name.endswith("_error"):
                data_sources.append(("library", f"frame{i}:{name}", lib))
        el_data = [el["data"] for el in fr.get("elements", []) if "data" in el]
        if el_data:
            data_sources.append(("element-data", f"frame{i}:__data__", el_data))
        react = [el["react"] for el in fr.get("elements", []) if "react" in el]
        if react:
            data_sources.append(("element-data", f"frame{i}:react", react))
        if fr.get("globals"):
            data_sources.append(("globals", f"frame{i}:globals", fr["globals"]))
        for el in fr.get("elements", []):
            if el.get("tag") == "script" and el.get("own"):
                for j in json_blobs_in_text(el["own"]):
                    data_sources.append(("network", f"frame{i}:inline-script", j))
    for e in logs:
        if e.get("k") in ("json", "atob", "decode", "decrypt", "resp", "worker"):
            s = (e.get("s") or "").strip()
            if s[:1] in "[{":
                try:
                    data_sources.append(("runtime", f"log:{e['k']}", json.loads(s)))
                    continue
                except ValueError:
                    pass
            rows = csv_rows(s) if "\n" in s else []
            if rows:
                data_sources.append(("runtime", f"log:{e['k']}:csv", rows))
    for w in cap.get("websocket", []):
        try:
            data_sources.append(("websocket", "ws", json.loads(w.get("data", ""))))
        except ValueError:
            pass
    if run_dir is not None:
        for rec in cap.get("network", []):
            if not rec.get("file"):
                continue
            path = run_dir / "network" / rec["file"]
            try:
                text = path.read_bytes().decode("utf-8", "replace")
            except OSError:
                continue
            ctype = (rec.get("type") or "").lower()
            stripped = text.strip()
            if "json" in ctype or stripped[:1] in "[{":
                try:
                    data_sources.append(("network", rec["file"], json.loads(stripped)))
                    continue
                except ValueError:
                    pass
            if "csv" in ctype or rec["file"].lower().endswith(".csv"):
                rows = csv_rows(text)
                if rows:
                    data_sources.append(("network", rec["file"] + ":csv", rows))
                    continue
            if any(t in ctype for t in ("html", "javascript", "text")):
                for j in json_blobs_in_text(text):
                    data_sources.append(("network", rec["file"] + ":embedded", j))

    # If tooltips gave nothing, pick the code pattern from the data instead.
    if not tip_votes:
        best = (0, code_name, code_re)
        for name, rx in CODE_RES:
            m = Miner(rx)
            for _kind, label, data in data_sources:
                m.mine(data, label)
            n = max((len(t["values"]) for t in m.tables), default=0)
            if n > best[0]:
                best = (n, name, rx)
        code_name, code_re = best[1], best[2]

    miner = Miner(code_re)
    kinds: dict[str, str] = {}
    for kind, label, data in data_sources:
        before = len(miner.tables)
        miner.mine(data, label)
        for t in miner.tables[before:]:
            kinds[id(t)] = kind

    sources: list[dict] = []
    if tip_votes:
        sources.append({"name": "tooltip", "kind": "tooltip", "weight": SOURCE_WEIGHT["tooltip"], "values": {c: v.most_common(1)[0][0] for c, v in tip_votes.items()}})
    seen_tables = set()
    for t in miner.tables:
        values = to_int_values(t["values"])
        key = json.dumps(values, sort_keys=True)
        kind = kinds.get(id(t), "network")
        if key in seen_tables:
            continue
        seen_tables.add(key)
        fractional = sum(1 for v in t["values"].values() if isinstance(v, float) and abs(v - round(v)) > 1e-6)
        weight = SOURCE_WEIGHT.get(kind, 1.0) + field_score(t["field"]) - (1.0 if fractional > len(values) / 2 else 0)
        sources.append({"name": f"{kind}:{t['origin']}:{t['path']}:{t['field']}", "kind": kind, "weight": max(0.2, weight), "values": values})

    # DOM evidence: native tooltips (<title>, title=), attributes, table rows, value labels by axis label.
    title_votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    attr_votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    table_votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    text_votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    axis_codes: set[str] = set()
    for fr in frames:
        els = fr.get("elements", [])
        for el in els:
            own = el.get("own") or ""
            if el.get("tag") == "script":
                continue
            if own and code_re.fullmatch(own.strip()) and el.get("vis"):
                axis_codes.add(own.strip())
            attrs = el.get("attrs") or {}
            if attrs.get("title"):
                for code, value, approx in pairs_in_text(attrs["title"], code_re):
                    if not approx:
                        title_votes[code][value] += 1
            for attr in ("aria-label", "data-tooltip", "data-tip", "data-title", "data-label", "alt"):
                if attrs.get(attr):
                    for code, value, approx in pairs_in_text(attrs[attr], code_re):
                        if not approx:
                            (title_votes if attr in ("data-tooltip", "data-tip") else attr_votes)[code][value] += 1
            if el.get("tag") in ("title", "desc") and own:
                for code, value, approx in pairs_in_text(own, code_re):
                    if not approx:
                        title_votes[code][value] += 1
            for pseudo in ("before", "after"):
                if el.get(pseudo):
                    for code, value, approx in pairs_in_text(el[pseudo].strip('"'), code_re):
                        if not approx:
                            attr_votes[code][value] += 1
        # table rows: consecutive td/th own texts on the same y
        rows = collections.defaultdict(list)
        for el in els:
            if el.get("tag") in ("td", "th") and el.get("own"):
                rows[(round(el.get("y", 0)), el.get("depth"))].append(el)
        for cells in rows.values():
            line = " | ".join(c["own"] for c in sorted(cells, key=lambda c: c.get("x", 0)))
            for code, value, approx in pairs_in_text(line, code_re):
                if not approx:
                    table_votes[code][value] += 1
        for line in (fr.get("text") or "").splitlines():
            for code, value, approx in pairs_in_text(line, code_re):
                if not approx:
                    text_votes[code][value] += 1
    # canvas static texts: axis codes and value labels by x position
    canvas_labels = collections.defaultdict(list)
    for e in logs:
        if e.get("k") == "ct" and e.get("p") == "load":
            canvas_labels[e.get("cid")].append(e)
    label_votes: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for entries in canvas_labels.values():
        last = {}
        for e in entries:
            last[(e.get("s"), e.get("cid"))] = e
        texts = list(last.values())
        for e in texts:
            if code_re.fullmatch((e.get("s") or "").strip()):
                axis_codes.add(e["s"].strip())
        _align(texts, code_re, label_votes)
    for fr in frames:
        els = [el for el in fr.get("elements", []) if el.get("own") and el.get("vis")]
        _align([{"s": el["own"], "x": el["x"] + el["w"] / 2, "y": el["y"] + el["h"] / 2} for el in els], code_re, label_votes)

    for name, votes in (("dom-title", title_votes), ("dom-attr", attr_votes), ("dom-table", table_votes), ("dom-text", text_votes), ("labels", label_votes)):
        if len(votes) >= 3:
            sources.append({"name": name, "kind": name, "weight": SOURCE_WEIGHT[name], "values": {c: v.most_common(1)[0][0] for c, v in votes.items()}})

    # Reference codes: what the chart itself shows (tooltips, chart-library data, axis labels).
    ref: set[str] = set()
    for s in sources:
        if s["kind"] in ("tooltip", "dom-title", "library", "element-data"):
            ref |= set(s["values"])
    if not ref:
        ref = set(axis_codes)
    if not ref:
        strongest = max(sources, key=lambda s: (s["weight"], len(s["values"])), default=None)
        ref = set(strongest["values"]) if strongest else set()
    if axis_codes and ref and len(axis_codes - ref) and len(axis_codes & ref) >= 0.8 * len(axis_codes):
        ref |= {c for c in axis_codes if any(c in s["values"] for s in sources)}
    codes = sorted(ref, key=natural_key)

    # Weighted vote per code.
    consensus, confidence = {}, {}
    for code in codes:
        tally: collections.Counter = collections.Counter()
        for s in sources:
            if code in s["values"]:
                tally[s["values"][code]] += s["weight"]
        if tally:
            (value, w), *rest = tally.most_common()
            consensus[code] = value
            confidence[code] = round(w / sum(tally.values()), 3)

    candidates = []

    def add(name, values):
        filled = {c: values.get(c, consensus.get(c)) for c in codes}
        filled = {c: v for c, v in filled.items() if v is not None}
        if not filled:
            return
        key = json.dumps(filled, sort_keys=True)
        if any(json.dumps(c["values"], sort_keys=True) == key for c in candidates):
            return
        candidates.append({"name": name, "values": filled, "coverage": round(len(filled) / max(1, len(codes)), 3)})

    add("consensus", consensus)
    for s in sorted(sources, key=lambda s: -s["weight"]):
        if s["weight"] >= 1.0 and len(set(s["values"]) & set(codes)) >= 0.8 * max(1, len(codes)):
            add(s["name"], s["values"])

    # Assignment ID
    text_sources: list[tuple[str, str]] = []
    for fr in frames:
        text_sources.append(("visible", fr.get("text", "")))
        text_sources.append(("visible", fr.get("title", "")))
        for el in fr.get("elements", []):
            if el.get("tag") == "script":
                continue
            for v in (el.get("attrs") or {}).values():
                text_sources.append(("hidden", v))
            if el.get("own"):
                text_sources.append(("visible" if el.get("vis") else "hidden", el["own"]))
    text_sources.append(("visible", "\n".join(dict.fromkeys(e.get("s", "") for e in logs if e.get("k") == "ct"))))
    assignments = find_assignments(text_sources, [d for _k, _l, d in data_sources])

    return {
        "code_pattern": code_name,
        "codes": codes,
        "axis_codes": sorted(axis_codes, key=natural_key),
        "assignments": assignments[:10],
        "candidates": candidates[:8],
        "confidence": confidence,
        "tooltip_conflicts": {c: dict(v) for c, v in tip_votes.items() if len(v) > 1},
        "tooltip_approx_only": sorted(set(tip_approx) - set(tip_votes), key=natural_key),
        "sources": [{k: v for k, v in s.items() if k != "values"} | {"n": len(s["values"])} for s in sources],
    }


def _align(texts: list[dict], code_re: re.Pattern, votes) -> None:
    """Value labels (e.g. "$12,345" above a bar) paired with the x-axis label in the same column."""
    codes = [t for t in texts if code_re.fullmatch((t.get("s") or "").strip())]
    if len(codes) < 3:
        return
    xs = sorted(t["x"] for t in codes)
    gaps = [b - a for a, b in zip(xs, xs[1:]) if b - a > 0.5]
    if not gaps:
        return
    half = sorted(gaps)[len(gaps) // 2] / 2
    nums = []
    for t in texts:
        s = normalize(t.get("s") or "").strip()
        m = re.fullmatch(r"(?:US\$|\$)\s?([-]?\d{1,3}(?:,\d{3})+|\d{3,})(?:\.\d+)?", s)
        if m:
            nums.append((t, float(m.group(1).replace(",", ""))))
    if len(nums) < 3:
        return
    for t, value in nums:
        near = [c for c in codes if abs(c["x"] - t["x"]) < half * 0.8]
        if len(near) == 1:
            votes[near[0]["s"].strip()][round(value)] += 1


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: python parse.py RUN_DIR")
    run_dir = pathlib.Path(sys.argv[1])
    cap = json.loads((run_dir / "capture.json").read_text(encoding="utf-8"))
    result = build(cap, run_dir)
    (run_dir / "candidates.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"code pattern: {result['code_pattern']}, {len(result['codes'])} codes, assignments: {result['assignments'][:3]}")
    for c in result["candidates"]:
        print(f"  {c['name'][:80]:80s} coverage {c['coverage']}")
    for s in result["sources"]:
        print(f"  source {s['name'][:70]:70s} weight {s['weight']:.1f} n={s['n']}")


if __name__ == "__main__":
    main()
