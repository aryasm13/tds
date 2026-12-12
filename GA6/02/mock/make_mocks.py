"""Build mock "night charts" that each defeat a naive scraper, plus the true values to test against.

    python mock/make_mocks.py      writes mock/*.html, mock/d3-data.txt and mock/expected.json

chartjs.html   Chart.js bar chart: canvas-drawn tooltips, data XOR-encoded, Revenue and Cost series,
               a hidden decoy table with wrong values, the ID drawn on the canvas.
d3.html        D3 line chart: HTML tooltip on hover, data fetched as reversed base64, every 3rd axis label.
canvas.html    hand-drawn canvas inside a closed shadow root; values exist only at runtime, tooltip
               drawn with fillText next to an "Orders" number.
svgpages.html  SVG bars with native <title> tooltips, 10 days per page behind "Next ›",
               and a decoy JSON block with wrong values.
clickreveal.html  nothing until "Load chart" is pressed; HTML div bars whose value shows only on
               click, one week at a time behind a select, with a Visitors number next to revenue.
"""

from __future__ import annotations

import base64
import json
import pathlib
import random

HERE = pathlib.Path(__file__).resolve().parent
CHARTJS = "https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
D3 = "https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"


def series(rng: random.Random, n: int, lo: int = 8000, hi: int = 98000) -> list[int]:
    return [rng.randint(lo, hi) for _ in range(n)]


def chartjs(rng: random.Random) -> tuple[str, dict]:
    codes = [f"D{i:02d}" for i in range(1, 31)]
    rev, cost = series(rng, 30), series(rng, 30, 3000, 40000)
    key = 0x5A
    blob = base64.b64encode(bytes(b ^ key for b in json.dumps({"l": codes, "r": rev, "c": cost}).encode())).decode()
    decoy = "".join(f"<tr><td>{c}</td><td>${v + 1111:,}</td></tr>" for c, v in zip(codes, rev))
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Revenue</title>
<script src="{CHARTJS}"></script>
<style>body{{font-family:sans-serif;margin:20px}} #wrap{{width:760px;height:420px}} .cache{{display:none}}</style></head>
<body><h1>Daily revenue</h1>
<div id="wrap"><canvas id="c"></canvas></div>
<table class="cache"><tr><th>Date</th><th>Revenue</th></tr>{decoy}</table>
<script>
const raw = atob("{blob}"); let s = ""; for (let i = 0; i < raw.length; i++) s += String.fromCharCode(raw.charCodeAt(i) ^ {key});
const d = JSON.parse(s);
new Chart(document.getElementById("c"), {{
  type: "bar",
  data: {{ labels: d.l, datasets: [{{ label: "Revenue", data: d.r, backgroundColor: "#4e79a7" }}, {{ label: "Cost", data: d.c, backgroundColor: "#f28e2b" }}] }},
  options: {{ responsive: true, maintainAspectRatio: false, animation: false,
    plugins: {{ title: {{ display: true, text: "Assignment NC-CJS-4821" }},
      tooltip: {{ callbacks: {{ label: (ctx) => ctx.dataset.label + ": $" + ctx.parsed.y.toLocaleString("en-US") }} }} }},
    scales: {{ y: {{ ticks: {{ callback: (v) => "$" + v / 1000 + "k" }} }} }} }}
}});
</script></body></html>"""
    return html, {"assignment": "NC-CJS-4821", "values": dict(zip(codes, rev))}


def d3page(rng: random.Random) -> tuple[str, dict, str]:
    codes = [f"D{i:02d}" for i in range(1, 25)]
    rev, cost = series(rng, 24), series(rng, 24, 3000, 40000)
    rows = [{"d": c, "r": r, "c": k} for c, r, k in zip(codes, rev, cost)]
    data_txt = base64.b64encode(json.dumps(rows).encode()).decode()[::-1]
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Revenue trend</title>
<script src="{D3}"></script>
<style>body{{font-family:sans-serif;margin:20px}} #tip{{position:absolute;pointer-events:none;opacity:0;background:#222;color:#fff;padding:6px;border-radius:4px;font-size:13px}}</style></head>
<body><h2>Revenue trend</h2><p class="sub">Assignment: NC-D3-7781 · hover the points</p>
<svg id="chart" width="900" height="420"></svg><div id="tip"></div>
<script>
fetch("d3-data.txt").then((r) => r.text()).then((t) => {{
  const data = JSON.parse(atob(t.split("").reverse().join("")));
  const svg = d3.select("#chart"), m = {{ l: 60, r: 20, t: 20, b: 40 }}, W = 900 - m.l - m.r, H = 420 - m.t - m.b;
  const g = svg.append("g").attr("transform", `translate(${{m.l}},${{m.t}})`);
  const x = d3.scalePoint().domain(data.map((d) => d.d)).range([0, W]).padding(0.5);
  const y = d3.scaleLinear().domain([0, d3.max(data, (d) => d.r) * 1.1]).range([H, 0]);
  g.append("g").attr("transform", `translate(0,${{H}})`).call(d3.axisBottom(x).tickValues(data.map((d) => d.d).filter((_, i) => i % 3 === 0)));
  g.append("g").call(d3.axisLeft(y).ticks(5).tickFormat((v) => "$" + v / 1000 + "k"));
  g.append("path").datum(data).attr("fill", "none").attr("stroke", "#4e79a7").attr("stroke-width", 2).attr("d", d3.line().x((d) => x(d.d)).y((d) => y(d.r)));
  const tip = d3.select("#tip");
  g.selectAll("circle").data(data).join("circle").attr("cx", (d) => x(d.d)).attr("cy", (d) => y(d.r)).attr("r", 5).attr("fill", "#4e79a7")
    .on("mouseover", (ev, d) => tip.style("opacity", 1).html(`<strong>${{d.d}}</strong><br>Revenue <span>$${{d.r.toLocaleString("en-US")}}</span><br>Cost $${{d.c.toLocaleString("en-US")}}`).style("left", ev.pageX + 12 + "px").style("top", ev.pageY - 10 + "px"))
    .on("mouseout", () => tip.style("opacity", 0));
}});
</script></body></html>"""
    return html, {"assignment": "NC-D3-7781", "values": dict(zip(codes, rev))}, data_txt


def canvaspage(rng: random.Random) -> tuple[str, dict]:
    n = 28
    codes = [f"D{i:02d}" for i in range(1, n + 1)]
    rev = series(rng, n)
    orders = [rng.randint(100, 999) for _ in range(n)]
    mask = 0x2F1B
    enc = [v ^ mask for v in rev]
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Chart</title></head>
<body style="font-family:sans-serif;margin:20px"><div id="host"></div>
<script>
(() => {{
  const host = document.getElementById("host");
  const root = host.attachShadow({{ mode: "closed" }});
  root.innerHTML = '<canvas width="900" height="440" style="width:900px;height:440px;border:1px solid #ccc"></canvas>';
  const cv = root.querySelector("canvas"), ctx = cv.getContext("2d");
  const mask = "NC".charCodeAt(0) * 0 + {mask};
  const enc = {json.dumps(enc)}, ord = {json.dumps(orders)};
  const data = enc.map((v, i) => ({{ code: "D" + String(i + 1).padStart(2, "0"), rev: v ^ mask, orders: ord[i] }}));
  const L = 70, R = 880, T = 60, B = 380, max = Math.max(...data.map((d) => d.rev)) * 1.1;
  const px = (i) => L + (i + 0.5) * (R - L) / data.length, py = (v) => B - (v / max) * (B - T);
  function draw(h) {{
    ctx.clearRect(0, 0, cv.width, cv.height);
    ctx.fillStyle = "#111"; ctx.font = "bold 16px sans-serif"; ctx.fillText("ID: NC-CV-1234", L, 30);
    ctx.font = "11px sans-serif"; ctx.fillStyle = "#555";
    for (let k = 0; k <= 4; k++) {{ const v = max * k / 4; ctx.fillText("$" + Math.round(v / 1000) + "k", 20, py(v) + 4); }}
    data.forEach((d, i) => {{ if (i % 2 === 0) ctx.fillText(d.code, px(i) - 10, B + 18); }});
    ctx.strokeStyle = "#4e79a7"; ctx.lineWidth = 2; ctx.beginPath();
    data.forEach((d, i) => (i ? ctx.lineTo(px(i), py(d.rev)) : ctx.moveTo(px(i), py(d.rev)))); ctx.stroke();
    if (h >= 0) {{
      const d = data[h], x = Math.min(px(h) + 10, 760), y = Math.max(py(d.rev) - 60, 50);
      ctx.fillStyle = "rgba(0,0,0,.8)"; ctx.fillRect(x, y, 130, 56);
      ctx.fillStyle = "#fff"; ctx.font = "12px sans-serif";
      ctx.fillText(d.code, x + 8, y + 16); ctx.fillText("Revenue $" + d.rev.toLocaleString("en-US"), x + 8, y + 32); ctx.fillText("Orders " + d.orders, x + 8, y + 48);
    }}
  }}
  cv.addEventListener("mousemove", (e) => {{
    const r = cv.getBoundingClientRect(), x = e.clientX - r.left, step = (R - L) / data.length;
    const i = Math.floor((x - L) / step);
    draw(i >= 0 && i < data.length ? i : -1);
  }});
  cv.addEventListener("mouseleave", () => draw(-1));
  draw(-1);
}})();
</script></body></html>"""
    return html, {"assignment": "NC-CV-1234", "values": dict(zip(codes, rev))}


def svgpages(rng: random.Random) -> tuple[str, dict]:
    codes = [f"D{i:02d}" for i in range(1, 31)]
    rev = series(rng, 30)
    decoy = {c: v - 500 for c, v in zip(codes, rev)}
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Revenue by day</title>
<script type="application/json" id="cache">{json.dumps({"assignment": "NC-SVG-0000", "values": decoy})}</script></head>
<body style="font-family:sans-serif;margin:20px"><h2>Revenue by day</h2><p>Assignment ID: NC-SVG-5550</p>
<svg id="s" width="820" height="400"></svg><div><button id="prev">‹ Prev</button> <span id="pg"></span> <button id="next">Next ›</button></div>
<script>
const codes = {json.dumps(codes)}, rev = {json.dumps([v * 3 + 7 for v in rev])}.map((v) => (v - 7) / 3);
let page = 0;
function render() {{
  const s = document.getElementById("s"), slice = codes.slice(page * 10, page * 10 + 10), max = 110000;
  s.innerHTML = slice.map((c, i) => {{
    const v = rev[page * 10 + i], h = v / max * 320, x = 60 + i * 74;
    return `<rect x="${{x}}" y="${{350 - h}}" width="50" height="${{h}}" fill="#59a14f" data-value="${{v + 900}}"><title>${{c}}: $${{v.toLocaleString("en-US")}}</title></rect><text x="${{x + 25}}" y="372" text-anchor="middle" font-size="12">${{c}}</text>`;
  }}).join("");
  document.getElementById("pg").textContent = `Page ${{page + 1}} of 3`;
}}
document.getElementById("next").onclick = () => {{ if (page < 2) {{ page++; render(); }} }};
document.getElementById("prev").onclick = () => {{ if (page > 0) {{ page--; render(); }} }};
render();
</script></body></html>"""
    return html, {"assignment": "NC-SVG-5550", "values": dict(zip(codes, rev))}


def clickreveal(rng: random.Random) -> tuple[str, dict]:
    codes = [f"D{i:02d}" for i in range(1, 22)]
    rev = series(rng, 21)
    visitors = [rng.randint(1000, 9999) for _ in range(21)]
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Weekly view</title>
<style>body{{font-family:sans-serif;margin:20px}} .chart{{display:flex;align-items:flex-end;gap:14px;height:320px;width:700px;border-bottom:1px solid #999;padding:10px}}
.col{{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%}} .bar{{width:60px;background:#e15759;cursor:pointer}} #detail{{margin-top:12px;font-weight:bold;min-height:1.2em}}</style></head>
<body><h2>Weekly revenue</h2><button id="go">Load chart</button><div id="app"></div>
<script>
const codes = {json.dumps(codes)}, rv = {json.dumps([v + 13 for v in rev])}, vis = {json.dumps(visitors)};
document.getElementById("go").onclick = () => {{
  document.getElementById("go").remove();
  const app = document.getElementById("app");
  app.innerHTML = '<p>Assignment NC-CLK-3141 · click a bar for its value</p><label>Week <select id="wk"><option value="0">1</option><option value="1">2</option><option value="2">3</option></select></label><div class="chart" id="ch"></div><div id="detail"></div>';
  const draw = (w) => {{
    document.getElementById("ch").innerHTML = codes.slice(w * 7, w * 7 + 7).map((c, i) => {{
      const k = w * 7 + i, h = Math.round((rv[k] - 13) / 100000 * 300);
      return `<div class="col"><div class="bar" data-k="${{k}}" style="height:${{h}}px"></div><div>${{c}}</div></div>`;
    }}).join("");
    for (const b of document.querySelectorAll(".bar")) b.onclick = () => {{
      const k = +b.dataset.k;
      document.getElementById("detail").textContent = `${{codes[k]}} · Revenue $${{(rv[k] - 13).toLocaleString("en-US")}} · Visitors ${{vis[k].toLocaleString("en-US")}}`;
    }};
  }};
  document.getElementById("wk").onchange = (e) => draw(+e.target.value);
  draw(0);
}};
</script></body></html>"""
    return html, {"assignment": "NC-CLK-3141", "values": dict(zip(codes, rev))}


def main() -> None:
    rng = random.Random(20261212)
    expected = {}
    html, expected["chartjs.html"] = chartjs(rng)
    (HERE / "chartjs.html").write_text(html, encoding="utf-8")
    html, expected["d3.html"], data_txt = d3page(rng)
    (HERE / "d3.html").write_text(html, encoding="utf-8")
    (HERE / "d3-data.txt").write_text(data_txt, encoding="utf-8")
    html, expected["canvas.html"] = canvaspage(rng)
    (HERE / "canvas.html").write_text(html, encoding="utf-8")
    html, expected["svgpages.html"] = svgpages(rng)
    (HERE / "svgpages.html").write_text(html, encoding="utf-8")
    html, expected["clickreveal.html"] = clickreveal(rng)
    (HERE / "clickreveal.html").write_text(html, encoding="utf-8")
    (HERE / "expected.json").write_text(json.dumps(expected, indent=1), encoding="utf-8")
    print("wrote", ", ".join(expected))


if __name__ == "__main__":
    main()
