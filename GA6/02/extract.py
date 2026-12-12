"""Open the chart in a real browser, hover over every part of it, and save everything that appeared.

    python extract.py URL OUT_DIR [--headed] [--budget 180]

Writes into OUT_DIR:
    capture.json   frames (DOM, visible text, chart-library data, globals), hook logs, sweep stats
    network/       every response body the page loaded, with network.json as the index
    initial.png / final.png   full-page screenshots
    page.html      the main frame's HTML after loading

The hover sweeps work for SVG, canvas and HTML charts alike:
  1. horizontal passes across each chart at several heights (index-mode tooltips, bars)
  2. vertical passes through every x-axis label (point tooltips at any height)
  3. a hover on the centre of every mark (rect, circle, symbol, data-* element)
  4. a slow pass for labels that still have no tooltip, then keyboard focus (accessible charts)
  5. pager / select / "next" controls, re-sweeping after each one
hooks.js records the tooltip text (DOM or canvas) for every mouse position.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import re
import sys
import time
import urllib.parse

from playwright.async_api import async_playwright

HERE = pathlib.Path(__file__).resolve().parent
HOOKS_JS = (HERE / "hooks.js").read_text(encoding="utf-8")
INTROSPECT_JS = (HERE / "introspect.js").read_text(encoding="utf-8")

sys.path.insert(0, str(HERE))
import parse  # noqa: E402  (tooltip parsing, shared with solve.py)

# Category labels on an x axis: D01, W3, 2026-12-01, 12/01, Dec 1, 1 Dec, Day 4 ...
LABEL_RE = (
    r"^(?:[A-Z]{1,4}[-_ ]?\d{1,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? ?\d{1,2}"
    r"|\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*|Day ?\d{1,3})$"
)

REGIONS_JS = r"""
() => {
  const out = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('canvas, svg, img, object, embed, [role=img], [class*=chart i], [id*=chart i], [class*=plot i], [class*=graph i]')) {
      const r = el.getBoundingClientRect();
      if (r.width * r.height < 15000) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      out.push({ tag: el.tagName.toLowerCase(), id: el.id || '', x: r.x + scrollX, y: r.y + scrollY, w: r.width, h: r.height });
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) walk(el.shadowRoot);
  };
  walk(document);
  // Drop regions nested inside another region of the same kind (inner svgs, wrappers around a canvas).
  const inside = (a, b) => a !== b && a.x >= b.x - 1 && a.y >= b.y - 1 && a.x + a.w <= b.x + b.w + 1 && a.y + a.h <= b.y + b.h + 1;
  const drawn = out.filter((r) => r.tag === 'canvas' || r.tag === 'svg' || r.tag === 'img' || r.tag === 'object' || r.tag === 'embed');
  const keep = drawn.filter((r) => !drawn.some((o) => o.tag === r.tag && inside(r, o)));
  if (!keep.length) {
    const boxes = out.filter((r) => !out.some((o) => inside(r, o)));
    return boxes.slice(0, 6);
  }
  return keep.slice(0, 12);
}
"""

LABELS_JS = r"""
(rx) => {
  const re = new RegExp(rx);
  const out = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('*')) {
      let own = '';
      for (const n of el.childNodes) if (n.nodeType === 3) own += n.nodeValue;
      own = own.replace(/\s+/g, ' ').trim();
      if (own && own.length <= 24 && re.test(own)) {
        const r = el.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) out.push({ s: own, x: r.x + r.width / 2, y: r.y + r.height / 2, src: 'dom' });
      }
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(document);
  const st = window.__nc;
  if (st && st.canvasEls) {
    const last = new Map();
    for (const e of st.log) {
      if (e.k !== 'ct') continue;
      const s = (e.s || '').trim();
      if (s.length > 24 || !re.test(s)) continue;
      last.set(s + '|' + e.cid, e);
    }
    for (const e of last.values()) {
      const c = st.canvasEls.get(e.cid);
      if (!c || !c.getBoundingClientRect) continue;
      const r = c.getBoundingClientRect();
      out.push({ s: e.s.trim(), x: r.x + e.x, y: r.y + e.y, src: 'canvas' });
    }
  }
  return out;
}
"""

MARKS_JS = r"""
(region) => {
  const out = [];
  const sel = 'rect, circle, ellipse, path, polygon, polyline, use, image, [data-value], [data-index], [data-date], [data-day], [data-code], [tabindex], [role=graphics-symbol], [role=listitem], [class*=bar i], [class*=point i], [class*=dot i], [class*=mark i], [class*=cell i], [class*=column i]';
  const area = region.w * region.h;
  const walk = (root) => {
    for (const el of root.querySelectorAll(sel)) {
      const r = el.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) continue;
      if (r.width * r.height > 0.25 * area) continue;
      if (el.tagName.toLowerCase() === 'path' && r.width * r.height > 0.02 * area) continue;
      const x = r.x + r.width / 2;
      const y = r.y + r.height / 2;
      if (x < region.x || x > region.x + region.w || y < region.y || y > region.y + region.h) continue;
      out.push({ x, y, w: r.width, h: r.height });
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) walk(el.shadowRoot);
  };
  walk(document);
  const seen = new Set();
  return out.filter((m) => { const k = Math.round(m.x) + ',' + Math.round(m.y); if (seen.has(k)) return false; seen.add(k); return true; }).slice(0, 2500);
}
"""

TITLES_JS = r"""
() => {
  // Native tooltips (SVG <title>, title="...") and tooltip-like attributes, plus a signature of what is shown.
  const texts = [];
  const sig = [];
  const walk = (root) => {
    for (const el of root.querySelectorAll('title, [title], [data-tooltip], [data-tip], [aria-label]')) {
      const tag = el.tagName.toLowerCase();
      if (tag === 'title' && el.parentElement && el.parentElement.tagName.toLowerCase() === 'head') continue;
      const t = tag === 'title' ? el.textContent : (el.getAttribute('title') || el.getAttribute('data-tooltip') || el.getAttribute('data-tip') || el.getAttribute('aria-label') || '');
      if (t && t.length < 300) texts.push(t);
    }
    for (const el of root.querySelectorAll('text, td, th, li, span, div')) {
      if (el.children.length) continue;
      const t = (el.textContent || '').trim();
      if (t && t.length < 40) sig.push(t);
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) walk(el.shadowRoot);
  };
  walk(document);
  return { texts, sig: sig.join('|').slice(0, 200000) + '#' + texts.join('|').slice(0, 200000) };
}
"""

START_JS = r"""
() => {
  // Buttons that reveal the chart in the first place ("Load chart", "Start", "Show data").
  const RX = /\b(start|begin|load|show|reveal|play|view|open|generate|render|display|unlock|continue)\b/i;
  const AVOID = /(submit|logout|log out|sign|delete|remove|reset|download|export|copy|share|print|close|cancel)/i;
  const out = [];
  let idx = 0;
  const walk = (root) => {
    for (const el of root.querySelectorAll('button, [role=button], input[type=button], a:not([href]), a[href^="#"], summary')) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const label = ((el.innerText || el.value || '') + ' ' + (el.getAttribute('aria-label') || '')).replace(/\s+/g, ' ').trim();
      if (!RX.test(label) || AVOID.test(label)) continue;
      el.setAttribute('data-nc-start', String(idx));
      out.push({ idx: idx++, label: label.slice(0, 60) });
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) walk(el.shadowRoot);
  };
  walk(document);
  return out.slice(0, 6);
}
"""

CONTROLS_JS = r"""
() => {
  const NEXT = /\b(?:next|more|load|show|see all|older|newer|later|earlier|previous|prev|forward|back|page|week|part|day|range|start|begin|reveal|play|expand|details|data)\b|^\s*\d{1,2}\s*$|[›»→>▶⟩❯‹«←<◀]/i;
  const AVOID = /(submit|logout|log out|sign|delete|remove|reset|download|export|copy|share|print|close|cancel)/i;
  const out = [];
  let idx = 0;
  const walk = (root) => {
    for (const el of root.querySelectorAll('button, [role=button], a[href^="#"], a:not([href]), [role=tab], select, input[type=range], input[type=radio], input[type=checkbox]')) {
      const r = el.getBoundingClientRect();
      if (!r.width || !r.height) continue;
      const label = ((el.innerText || el.value || '') + ' ' + (el.getAttribute('aria-label') || '') + ' ' + (el.title || '')).replace(/\s+/g, ' ').trim();
      if (AVOID.test(label)) continue;
      const tag = el.tagName.toLowerCase();
      const kind = tag === 'select' ? 'select' : (el.type === 'range' ? 'range' : (el.type === 'radio' || el.type === 'checkbox' || el.getAttribute('role') === 'tab') ? 'toggle' : 'button');
      if (kind === 'button' && !NEXT.test(label)) continue;
      el.setAttribute('data-nc-control', String(idx));
      out.push({ idx: idx++, kind, label: label.slice(0, 60), options: tag === 'select' ? [...el.options].map((o) => o.value) : null, min: el.min, max: el.max, step: el.step });
    }
    for (const el of root.querySelectorAll('*')) if (el.shadowRoot) walk(el.shadowRoot);
  };
  walk(document);
  return out.slice(0, 40);
}
"""


def column_positions(labels: list[dict], codes: list[str]) -> list[float]:
    """x positions for the given codes: their own axis label, or interpolated from numbered labels
    (axes often skip labels, e.g. only D01, D04, D07 are drawn)."""
    by_code = {lab["s"]: lab["x"] for lab in labels}
    numbered = [(int(m.group(2)), lab["x"]) for lab in labels if (m := re.fullmatch(r"([A-Za-z_-]*?)(\d+)", lab["s"]))]
    fit = None
    if len(numbered) >= 2:
        n = len(numbered)
        mx = sum(a for a, _ in numbered) / n
        my = sum(b for _, b in numbered) / n
        var = sum((a - mx) ** 2 for a, _ in numbered)
        if var:
            slope = sum((a - mx) * (b - my) for a, b in numbered) / var
            fit = (my - slope * mx, slope)
    out = []
    for code in codes:
        if code in by_code:
            out.append(by_code[code])
        elif fit and (m := re.fullmatch(r"([A-Za-z_-]*?)(\d+)", code)):
            out.append(fit[0] + fit[1] * int(m.group(2)))
    return out


def safe_name(url: str) -> str:
    path = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1] or "index"
    return re.sub(r"[^A-Za-z0-9._-]+", "_", path)[:60]


async def launch(p, headless: bool):
    errors = []
    for kw in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
        try:
            return await p.chromium.launch(headless=headless, **kw)
        except Exception as exc:  # browser missing: try the next one
            errors.append(f"{kw.get('channel', 'bundled')}: {str(exc).splitlines()[0]}")
    raise RuntimeError("No browser could start: " + " | ".join(errors))


class Capture:
    def __init__(self, url: str, out: pathlib.Path, headless: bool, budget: float):
        self.url = url
        self.out = out
        self.headless = headless
        self.budget = budget
        self.t0 = time.monotonic()
        self.responses: list[dict] = []
        self.pending: list[asyncio.Task] = []
        self.ws: list[dict] = []
        self.console: list[dict] = []
        self.events: list[str] = []
        self.snapshots: list[dict] = []
        self.needs_clicks = False
        self.moves = 0

    def left(self) -> float:
        return self.budget - (time.monotonic() - self.t0)

    def note(self, msg: str) -> None:
        msg = re.sub(r"\?[^\s'\"]*", "?...", msg)  # URLs carry the email and quizSign in their query
        self.events.append(f"{time.monotonic() - self.t0:6.1f}s {msg}")
        print(f"  [capture {time.monotonic() - self.t0:5.1f}s] {msg}", flush=True)

    # ---------- network ----------
    async def _save_response(self, resp) -> None:
        rec = {"url": resp.url, "status": resp.status, "method": resp.request.method, "resource": resp.request.resource_type}
        try:
            rec["type"] = resp.headers.get("content-type", "")
            if rec["resource"] in ("image", "font", "media") and "svg" not in rec["type"]:
                rec["skipped"] = True
            elif 300 <= resp.status < 400:
                rec["redirect"] = resp.headers.get("location", "")
            else:
                body = await resp.body()
                rec["size"] = len(body)
                if len(body) <= 10_000_000:
                    name = f"{len(self.responses):03d}_{safe_name(resp.url)}"
                    (self.out / "network" / name).write_bytes(body)
                    rec["file"] = name
        except Exception as exc:
            rec["error"] = str(exc)[:200]
        self.responses.append(rec)

    def on_response(self, resp) -> None:
        self.pending.append(asyncio.ensure_future(self._save_response(resp)))

    def on_websocket(self, ws) -> None:
        def frame(direction):
            def handler(payload):
                data = payload if isinstance(payload, str) else payload.decode("utf-8", "replace")
                self.ws.append({"url": ws.url, "dir": direction, "data": data[:500_000]})
            return handler

        ws.on("framereceived", frame("in"))
        ws.on("framesent", frame("out"))

    # ---------- page helpers ----------
    async def each_frame(self, script: str, arg=None, default=None):
        results = []
        for frame in self.page.frames:
            try:
                res = await frame.evaluate(script, arg) if arg is not None else await frame.evaluate(script)
            except Exception as exc:
                res = default if default is not None else {"error": str(exc)[:300]}
            results.append((frame, res))
        return results

    async def frame_offset(self, frame) -> tuple[float, float]:
        if frame == self.page.main_frame:
            return 0.0, 0.0
        try:
            el = await frame.frame_element()
            box = await el.bounding_box()
            if box:
                return box["x"], box["y"]
        except Exception:
            pass
        return 0.0, 0.0

    async def set_phase(self, phase: str) -> None:
        await self.each_frame("(p) => { if (window.__nc) window.__nc.phase = p; }", phase, default=None)

    async def logs(self) -> list[dict]:
        out = []
        for frame, res in await self.each_frame("() => (window.__nc ? window.__nc.log : [])", default=[]):
            if isinstance(res, list):
                for e in res:
                    e["frame"] = frame.url[:200]
                out.extend(res)
        return out

    async def move(self, x: float, y: float, steps: int = 1) -> None:
        await self.page.mouse.move(x, y, steps=max(1, steps))
        self.moves += max(1, steps)

    def viewport(self) -> dict:
        return self.page.viewport_size or {"width": 1600, "height": 1200}

    # ---------- regions ----------
    async def regions(self) -> list[dict]:
        found = []
        for frame, res in await self.each_frame(REGIONS_JS, default=[]):
            if not isinstance(res, list):
                continue
            for r in res:
                r["frame"] = frame
                found.append(r)
        if not found:  # no canvas/svg/chart container: sweep the visible page
            vp = self.viewport()
            found.append({"tag": "page", "id": "", "x": 0, "y": 0, "w": vp["width"], "h": vp["height"], "frame": self.page.main_frame})
        return found

    async def bring_into_view(self, region: dict) -> dict:
        """Scroll so the region is visible; return its box in viewport coordinates."""
        frame = region["frame"]
        vp = self.viewport()
        try:
            await frame.evaluate("([x, y, w, h]) => window.scrollTo({left: Math.max(0, x - 20), top: Math.max(0, y - Math.max(20, (innerHeight - h) / 2)), behavior: 'instant'})", [region["x"], region["y"], region["w"], region["h"]])
            await self.page.wait_for_timeout(250)
            sx, sy = await frame.evaluate("() => [scrollX, scrollY]")
        except Exception:
            sx, sy = 0, 0
        ox, oy = await self.frame_offset(frame)
        x = region["x"] - sx + ox
        y = region["y"] - sy + oy
        box = {"x": max(0, x), "y": max(0, y)}
        box["w"] = max(1, min(region["w"] - (box["x"] - x), vp["width"] - box["x"]))
        box["h"] = max(1, min(region["h"] - (box["y"] - y), vp["height"] - box["y"]))
        return box

    async def label_positions(self) -> list[dict]:
        out = []
        for frame, res in await self.each_frame(LABELS_JS, LABEL_RE, default=[]):
            if not isinstance(res, list):
                continue
            ox, oy = await self.frame_offset(frame)
            for lab in res:
                lab["x"] += ox
                lab["y"] += oy
                out.append(lab)
        return out

    async def marks(self, box: dict) -> list[dict]:
        out = []
        for frame, res in await self.each_frame(MARKS_JS, box, default=[]):
            if isinstance(res, list):
                ox, oy = await self.frame_offset(frame)
                out.extend({**m, "x": m["x"] + ox, "y": m["y"] + oy} for m in res)
        return out

    # ---------- sweeps ----------
    # Chrome delivers about 60 trusted mouse events a second, so each phase is planned to be cheap
    # and the sweep stops as soon as every date code in the range has a value.
    async def sweep_region(self, box: dict, labels: list[dict], *, quick: bool = False) -> None:
        x0, y0, w, h = box["x"], box["y"], box["w"], box["h"]
        inside = [lab for lab in labels if x0 - 2 <= lab["x"] <= x0 + w + 2 and y0 - 2 <= lab["y"] <= y0 + h + 30]
        xs = sorted({round(lab["x"]) for lab in inside})
        # Bars start at the x axis, so a row just above the axis labels crosses every bar.
        axis_rows = []
        if inside:
            label_y = sorted(lab["y"] for lab in inside)[len(inside) // 2]
            for dy in (14, 24):
                if y0 < label_y - dy < y0 + h:
                    axis_rows.append((label_y - dy - y0) / h)

        async def rows(fracs):
            for frac in fracs:
                if self.left() < 20:
                    return
                y = y0 + h * frac
                await self.move(x0 + 1, y)
                await self.move(x0 + w - 1, y, steps=max(10, int(w / 4)))

        async def verticals(columns, step=4):
            for x in columns:
                if self.left() < 20:
                    return
                await self.move(x, y0 + 1)
                await self.move(x, y0 + h - 1, steps=max(10, int(h / step)))

        async def marks():
            for m in await self.marks(box):
                if self.left() < 25:
                    return
                await self.move(m["x"], m["y"])

        phases = [lambda: rows([*axis_rows, 0.5]), lambda: rows([0.92, 0.75]), lambda: verticals(xs), marks, lambda: rows([0.3, 0.97, 0.15, 0.6, 0.85, 0.4, 0.05])]
        if not xs:
            phases.append(lambda: verticals(range(int(x0 + 3), int(x0 + w - 2), 8)))
        if quick:
            phases = phases[:3]
        for i, phase in enumerate(phases):
            if self.left() < 20:
                break
            await phase()
            await self.page.wait_for_timeout(120)
            found, axis = await self.found_codes()
            expected = parse.expected_codes(found | axis)
            if found and expected is not None and expected <= found:
                self.note("every date code in range has a value")
                break
            if i >= 3 and not found and not quick:
                self.note("hovering shows no values here; moving on")
                break
        await self.move(1, 1)
        await self.page.wait_for_timeout(150)

    async def slow_pass(self, box: dict, xs: list[float]) -> None:
        """For labels still without a value: dwell at each point so delayed tooltips can appear."""
        y0, h = box["y"], box["h"]
        for x in xs:
            for i in range(1, 30):
                if self.left() < 25:
                    return
                await self.move(x, y0 + h * i / 30)
                await self.page.wait_for_timeout(110)
        await self.move(1, 1)

    async def press_start_buttons(self) -> bool:
        """If no chart is showing yet, press buttons like "Load chart" or "Start" once each."""
        pressed = False
        for frame, res in await self.each_frame(START_JS, default=[]):
            for b in res if isinstance(res, list) else []:
                try:
                    loc = frame.locator(f"[data-nc-start='{b['idx']}']")
                    if await loc.count() and await loc.first.is_visible():
                        await loc.first.click(timeout=3000)
                        self.note(f"pressed {b['label']!r}")
                        pressed = True
                        await self.page.wait_for_timeout(1200)
                except Exception as exc:
                    self.note(f"start button {b['label']!r} failed: {str(exc).splitlines()[0][:100]}")
        if pressed:
            try:
                await self.page.wait_for_load_state("networkidle", timeout=8000)
            except Exception:
                pass
        return pressed

    async def click_pass(self, box: dict, labels: list[dict]) -> None:
        """Some charts show a value only on click: click each mark, then each label column at a few heights."""
        targets = [(m["x"], m["y"]) for m in (await self.marks(box))[:200]]
        x0, y0, w, h = box["x"], box["y"], box["w"], box["h"]
        for lab in labels:
            if x0 <= lab["x"] <= x0 + w:
                targets += [(lab["x"], y0 + h * f) for f in (0.85, 0.65, 0.45, 0.25)]
        url = self.page.url
        for x, y in targets:
            if self.left() < 30:
                return
            try:
                await self.page.mouse.click(x, y)
                await self.page.wait_for_timeout(120)
                await self.page.keyboard.press("Escape")
                if self.page.url != url:  # a click navigated away: come back
                    await self.page.go_back(wait_until="domcontentloaded")
                    await self.page.wait_for_timeout(800)
            except Exception:
                pass

    async def keyboard_pass(self, presses: int = 120) -> None:
        try:
            await self.page.mouse.click(2, 2)
        except Exception:
            pass
        for _ in range(presses):
            if self.left() < 25:
                return
            await self.page.keyboard.press("Tab")
            await self.page.wait_for_timeout(60)
        for key in ["ArrowRight"] * 80:
            if self.left() < 25:
                return
            await self.page.keyboard.press(key)
            await self.page.wait_for_timeout(50)

    async def titles(self) -> tuple[list[str], str]:
        texts, sigs = [], []
        for _frame, res in await self.each_frame(TITLES_JS, default={}):
            if isinstance(res, dict):
                texts.extend(res.get("texts") or [])
                sigs.append(res.get("sig") or "")
        return texts, "\n".join(sigs)

    async def found_codes(self) -> tuple[set[str], set[str]]:
        """(codes that have a value so far from tooltips or native titles, label codes seen on axes)."""
        logs = await self.logs()
        blobs = [t for _, t in parse.tooltip_blobs(logs)]
        texts, _sig = await self.titles()
        _name, code_re = parse.choose_code_re(blobs + texts)
        found = set(parse.tooltip_pairs(logs, code_re))
        for t in texts:
            found |= {code for code, _v, approx in parse.pairs_in_text(t, code_re) if not approx}
        labels = {lab["s"] for lab in await self.label_positions()}
        return found, labels

    async def snapshot(self, why: str) -> None:
        """Keep the DOM/library state after a control change (pagers replace the previous page's marks)."""
        for frame, data in await self.each_frame(INTROSPECT_JS):
            self.snapshots.append({"url": frame.url[:300], "why": why, "data": data})

    async def explore_controls(self, sweep) -> None:
        """Click pager/next buttons, step through selects/ranges/tabs, sweeping after each change."""
        controls = []
        for frame, res in await self.each_frame(CONTROLS_JS, default=[]):
            if isinstance(res, list):
                controls.extend((frame, c) for c in res)
        if not controls:
            return
        self.note(f"controls: {[c['label'] or c['kind'] for _, c in controls]}")

        async def changed(before_sig: str, why: str) -> bool:
            _texts, sig = await self.titles()
            if sig == before_sig:
                return False
            await sweep(quick=True)
            await self.snapshot(why)
            return True

        for frame, c in controls:
            if self.left() < 40:
                return
            loc = frame.locator(f"[data-nc-control='{c['idx']}']")
            try:
                if c["kind"] == "select":
                    # By index: a plain string matches option labels too, so "1" can pick value "0".
                    for index in range(min(len(c["options"] or []), 24)):
                        if self.left() < 40:
                            return
                        _t, sig = await self.titles()
                        await loc.select_option(index=index, timeout=3000)
                        await self.page.wait_for_timeout(700)
                        await changed(sig, f"select {c['label']} #{index}")
                elif c["kind"] == "range":
                    lo, hi = float(c.get("min") or 0), float(c.get("max") or 100)
                    for k in range(6):
                        if self.left() < 40:
                            return
                        _t, sig = await self.titles()
                        await loc.fill(str(lo + (hi - lo) * k / 5), timeout=3000)
                        await self.page.wait_for_timeout(600)
                        await changed(sig, f"range {c['label']}={k}/5")
                else:
                    repeats = 20 if re.search(r"next|more|›|»|→|>|▶|⟩|❯|forward|later|newer|older|earlier|prev|back", c["label"], re.I) else 1
                    for _ in range(repeats):
                        if self.left() < 40:
                            return
                        if not await loc.is_visible() or not await loc.is_enabled():
                            break
                        _t, sig = await self.titles()
                        await loc.click(timeout=3000)
                        await self.page.wait_for_timeout(700)
                        if not await changed(sig, f"click {c['label']}"):
                            break
            except Exception as exc:
                self.note(f"control {c['label']!r} failed: {str(exc).splitlines()[0][:120]}")

    # ---------- main ----------
    async def run(self) -> dict:
        (self.out / "network").mkdir(parents=True, exist_ok=True)
        async with async_playwright() as p:
            browser = await launch(p, self.headless)
            ctx = await browser.new_context(viewport={"width": 1600, "height": 1200}, device_scale_factor=1, locale="en-US", timezone_id="Asia/Kolkata")
            await ctx.add_init_script(script=HOOKS_JS)
            page = await ctx.new_page()
            self.page = page
            page.on("response", self.on_response)
            page.on("websocket", self.on_websocket)
            page.on("console", lambda m: self.console.append({"type": m.type, "text": m.text[:2000]}))
            page.on("pageerror", lambda e: self.console.append({"type": "pageerror", "text": str(e)[:2000]}))

            resp = await page.goto(self.url, wait_until="domcontentloaded", timeout=60000)
            self.note(f"loaded HTTP {resp.status if resp else '?'} {urllib.parse.urlparse(page.url).path}")
            ctype = (resp.headers.get("content-type", "") if resp else "")
            if resp and "json" in ctype:
                try:
                    data = await resp.json()
                except Exception:
                    data = {}
                link = next((data.get(k) for k in ("launch_url", "url", "chart_url", "href", "link") if isinstance(data.get(k), str)), None)
                if link:
                    self.note("JSON response with a link: following it")
                    resp = await page.goto(urllib.parse.urljoin(page.url, link), wait_until="domcontentloaded", timeout=60000)
            try:
                await page.wait_for_load_state("networkidle", timeout=15000)
            except Exception:
                pass
            # Wait for something chart-like to render.
            for _ in range(12):
                regs = await page.evaluate("() => [...document.querySelectorAll('canvas, svg')].filter(e => { const r = e.getBoundingClientRect(); return r.width * r.height > 15000; }).length")
                if regs:
                    break
                await page.wait_for_timeout(500)
            await page.wait_for_timeout(1500)
            # Lazy content: scroll down and back.
            try:
                height = await page.evaluate("() => document.documentElement.scrollHeight")
                for y in range(0, int(height) + 1, 600):
                    await page.evaluate(f"() => window.scrollTo(0, {y})")
                    await page.wait_for_timeout(120)
                await page.evaluate("() => window.scrollTo(0, 0)")
                await page.wait_for_timeout(400)
            except Exception:
                pass
            await page.screenshot(path=str(self.out / "initial.png"), full_page=True)
            (self.out / "page.html").write_text(await page.content(), encoding="utf-8")
            pre = [{"url": f.url[:300], "data": d} for f, d in await self.each_frame(INTROSPECT_JS)]
            self.note(f"introspected {len(pre)} frame(s)")

            regions = await self.regions()
            drawn = [r for r in regions if r["tag"] in ("canvas", "svg", "img", "object", "embed")]
            if not drawn or not await self.label_positions():
                await self.set_phase("start")
                if await self.press_start_buttons():
                    await page.wait_for_timeout(800)
                    await page.screenshot(path=str(self.out / "after_start.png"), full_page=True)
                    pre += [{"url": f.url[:300], "data": d} for f, d in await self.each_frame(INTROSPECT_JS)]
                    regions = await self.regions()
            self.note(f"regions: {[(r['tag'], round(r['w']), round(r['h'])) for r in regions]}")

            await self.set_phase("sweep")
            boxes = []
            for region in regions:
                if self.left() < 30:
                    break
                box = await self.bring_into_view(region)
                labels = await self.label_positions()
                boxes.append({"region": {k: v for k, v in region.items() if k != "frame"}, "box": box, "labels": len(labels)})
                await self.sweep_region(box, labels)
            got, axis = await self.found_codes()
            expected = parse.expected_codes(got | axis)
            done = bool(got) and expected is not None and expected <= got
            self.note(f"after sweeps: {len(got)} codes with values, {len(axis)} axis labels, complete={done}")

            clicked = False
            if not got and self.left() > 40:
                # Hovering showed nothing at all: values may appear on click instead.
                await self.set_phase("clicks")
                for region in regions:
                    box = await self.bring_into_view(region)
                    await self.click_pass(box, await self.label_positions())
                clicked = True
                got, axis = await self.found_codes()
                expected = parse.expected_codes(got | axis)
                done = bool(got) and expected is not None and expected <= got
                self.needs_clicks = bool(got)
                self.note(f"after click pass: {len(got)} codes with values (click-driven: {self.needs_clicks})")

            # Slow pass for axis labels (or gaps in a numbered series) that never produced a value.
            missing = sorted((axis | (expected or set())) - got)
            if missing and not done and not self.needs_clicks and self.left() > 60:
                await self.set_phase("slow")
                for region in regions:
                    box = await self.bring_into_view(region)
                    positions = column_positions(await self.label_positions(), missing)
                    xs = sorted({round(x) for x in positions if box["x"] - 2 <= x <= box["x"] + box["w"] + 2})
                    if xs:
                        await self.slow_pass(box, xs)
                got, axis = await self.found_codes()
                expected = parse.expected_codes(got | axis)
                done = bool(got) and expected is not None and expected <= got
                self.note(f"after slow pass: {len(got)} codes with values, complete={done}")

            if not done and not self.needs_clicks and len(got) < max(3, len(axis)) and self.left() > 60:
                await self.set_phase("keys")
                await self.keyboard_pass()
                got, axis = await self.found_codes()
                expected = parse.expected_codes(got | axis)
                done = bool(got) and expected is not None and expected <= got
                self.note(f"after keyboard pass: {len(got)} codes with values")

            if not done and not clicked and len(got) < max(3, len(axis)) and self.left() > 40:
                await self.set_phase("clicks")
                before = len(got)
                for region in regions:
                    box = await self.bring_into_view(region)
                    await self.click_pass(box, await self.label_positions())
                got, axis = await self.found_codes()
                self.needs_clicks = len(got) > before
                self.note(f"after click pass: {len(got)} codes with values (click-driven: {self.needs_clicks})")

            if self.left() > 60:
                await self.set_phase("controls")

                async def quick_sweep(quick=True):
                    for region in await self.regions():
                        if self.left() < 40:
                            return
                        box = await self.bring_into_view(region)
                        await self.sweep_region(box, await self.label_positions(), quick=quick)
                        if self.needs_clicks:
                            await self.click_pass(box, await self.label_positions())

                await self.explore_controls(quick_sweep)
                got, axis = await self.found_codes()
                self.note(f"after controls: {len(got)} codes with values")

            await page.wait_for_timeout(300)
            await page.screenshot(path=str(self.out / "final.png"), full_page=True)
            post = [{"url": f.url[:300], "data": d} for f, d in await self.each_frame(INTROSPECT_JS)]
            logs = await self.logs()
            if self.pending:
                await asyncio.gather(*self.pending, return_exceptions=True)
            final_url = page.url
            await browser.close()

        capture = {
            "final_url": final_url,
            "frames_pre": pre,
            "frames_post": post,
            "frames_extra": self.snapshots,
            "logs": logs,
            "network": self.responses,
            "websocket": self.ws,
            "console": self.console,
            "sweeps": boxes,
            "moves": self.moves,
            "events": self.events,
            "seconds": round(time.monotonic() - self.t0, 1),
        }
        (self.out / "network.json").write_text(json.dumps(self.responses, indent=1), encoding="utf-8")
        (self.out / "capture.json").write_text(json.dumps(capture, ensure_ascii=False), encoding="utf-8")
        self.note(f"saved capture: {len(logs)} log entries, {len(self.responses)} responses, {self.moves} mouse events")
        return capture


def capture(url: str, out: pathlib.Path, *, headless: bool = True, budget: float = 180.0) -> dict:
    return asyncio.run(Capture(url, pathlib.Path(out), headless, budget).run())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--headed", action="store_true", help="show the browser window")
    ap.add_argument("--budget", type=float, default=180.0, help="seconds to spend (default 180)")
    args = ap.parse_args()
    capture(args.url, pathlib.Path(args.out), headless=not args.headed, budget=args.budget)


if __name__ == "__main__":
    main()
