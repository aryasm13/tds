"""Build poster.html (static, inline SVG, < 200 KB) from districts.csv and pollution.csv.

    python make_poster.py

Finding: estimated PM2.5 was higher in 2020 than in 1998 in 637 of 640 districts.
"""

from __future__ import annotations

import csv
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parent
BETTER, WORSE = "#257de0", "#f47230"
INK, INK2, GRID = "#191919", "#666666", "#e4e4e4"


def load():
    rows = list(csv.DictReader(open(HERE / "districts.csv", encoding="utf-8")))
    pts = [(r["district"], r["state"], float(r["pm25_mean_1998_ug_m3"]), float(r["pm25_mean_2020_ug_m3"])) for r in rows]
    by_year: dict[int, list[float]] = {}
    for r in csv.DictReader(open(HERE / "pollution.csv", encoding="utf-8")):
        by_year.setdefault(int(r["year"]), []).append(float(r["pm25_mean_ug_m3"]))
    return pts, {y: statistics.median(v) for y, v in sorted(by_year.items())}


def scatter(pts) -> str:
    W, H, L, T, S = 560, 560, 58, 16, 480  # plot is S x S px, 0..130 on both axes
    vmax = 130
    X = lambda v: L + v / vmax * S
    Y = lambda v: T + S - v / vmax * S
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Scatter of 640 districts, PM2.5 in 1998 against 2020">']
    for t in range(0, vmax + 1, 20):
        o.append(f'<line x1="{X(t):.1f}" y1="{T}" x2="{X(t):.1f}" y2="{T+S}" stroke="{GRID}"/>')
        o.append(f'<line x1="{L}" y1="{Y(t):.1f}" x2="{L+S}" y2="{Y(t):.1f}" stroke="{GRID}"/>')
        o.append(f'<text x="{X(t):.1f}" y="{T+S+16}" class="tick" text-anchor="middle">{t}</text>')
        o.append(f'<text x="{L-8}" y="{Y(t)+4:.1f}" class="tick" text-anchor="end">{t}</text>')
    o.append(f'<text x="{L+S/2}" y="{T+S+38}" class="axis" text-anchor="middle">PM2.5 in 1998 (µg/m³)</text>')
    o.append(f'<text transform="translate(16 {T+S/2}) rotate(-90)" class="axis" text-anchor="middle">PM2.5 in 2020 (µg/m³)</text>')
    # the no-change line and the "dirtier" half
    o.append(f'<path d="M{X(0)},{Y(0)} L{X(vmax)},{Y(vmax)} L{X(0)},{Y(vmax)} Z" fill="{WORSE}" opacity="0.06"/>')
    o.append(f'<line x1="{X(0)}" y1="{Y(0)}" x2="{X(vmax)}" y2="{Y(vmax)}" stroke="{INK2}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    o.append(f'<text x="{X(98)}" y="{Y(98)+16}" class="note" transform="rotate(-45 {X(98)} {Y(98)+16})" text-anchor="middle">same in both years</text>')
    o.append(f'<text x="{X(6)}" y="{Y(122)}" class="zone" fill="#b4501c">Above the line: dirtier in 2020</text>')
    o.append(f'<text x="{X(6)}" y="{Y(122)+17}" class="note">637 districts</text>')
    for d, s, a, b in pts:
        if b >= a:
            o.append(f'<circle cx="{X(a):.1f}" cy="{Y(b):.1f}" r="3" fill="{WORSE}" fill-opacity="0.55"/>')
    # Delhi label
    o.append(f'<text x="{X(91)}" y="{Y(119)}" class="lab">Delhi (9 districts)</text>')
    o.append(f'<text x="{X(91)}" y="{Y(119)+14}" class="note">about 80 → 112</text>')
    # inset: zoom on 0..35 where the 3 cleaner districts sit, drawn in the empty lower-right half
    ix, iy, iS, imax = X(66), Y(58), 200, 35
    IX = lambda v: ix + v / imax * iS
    IY = lambda v: iy + iS - v / imax * iS
    o.append(f'<rect x="{X(0)}" y="{Y(35)}" width="{X(35)-X(0):.1f}" height="{Y(0)-Y(35):.1f}" fill="none" stroke="{INK2}" stroke-width="1"/>')
    o.append(f'<line x1="{X(35):.1f}" y1="{Y(0):.1f}" x2="{ix:.1f}" y2="{iy+iS:.1f}" stroke="{INK2}" stroke-width="0.8" stroke-dasharray="2 3"/>')
    o.append(f'<rect x="{ix}" y="{iy}" width="{iS}" height="{iS}" fill="#fff" stroke="{INK2}"/>')
    o.append(f'<text x="{ix}" y="{iy-6}" class="note">Zoom: 0–35 µg/m³</text>')
    o.append(f'<path d="M{IX(0)},{IY(0)} L{IX(imax)},{IY(imax)} L{IX(0)},{IY(imax)} Z" fill="{WORSE}" opacity="0.06"/>')
    o.append(f'<line x1="{IX(0)}" y1="{IY(0)}" x2="{IX(imax)}" y2="{IY(imax)}" stroke="{INK2}" stroke-width="1.2" stroke-dasharray="5 4"/>')
    for d, s, a, b in pts:
        if a <= imax and b <= imax and b >= a:
            o.append(f'<circle cx="{IX(a):.1f}" cy="{IY(b):.1f}" r="2.6" fill="{WORSE}" fill-opacity="0.5"/>')
    labels = {"Leh(Ladakh)": ("Leh (Ladakh) 5.6 → 5.2", 10, -8, "start"),
              "Kiphire": ("Kiphire 23.7 → 21.5", None, 34, "end"),
              "Tuensang": ("Tuensang 23.3 → 21.9", None, 20, "end")}
    for d, s, a, b in pts:
        if b < a:
            o.append(f'<circle cx="{IX(a):.1f}" cy="{IY(b):.1f}" r="5" fill="{BETTER}" stroke="#fff" stroke-width="2"/>')
            o.append(f'<circle cx="{X(a):.1f}" cy="{Y(b):.1f}" r="4.5" fill="{BETTER}" stroke="#fff" stroke-width="1.5"/>')
            text, dx, dy, anchor = labels[d]
            tx = ix + iS - 6 if dx is None else IX(a) + dx
            o.append(f'<text x="{tx:.1f}" y="{IY(b)+dy:.1f}" class="lab blue" text-anchor="{anchor}">{text}</text>')
    o.append(f'<text x="{ix+iS}" y="{iy+iS+16}" class="zone blue" text-anchor="end">Below the line: cleaner — only 3</text>')
    o.append("</svg>")
    return "\n".join(o)


def trend(med: dict[int, float]) -> str:
    W, H, L, T, PW, PH = 330, 210, 36, 14, 280, 160
    years = list(med)
    X = lambda y: L + (y - years[0]) / (years[-1] - years[0]) * PW
    Y = lambda v: T + PH - v / 60 * PH
    o = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Median district PM2.5 by year, 1998 to 2020">']
    for t in (0, 20, 40, 60):
        o.append(f'<line x1="{L}" y1="{Y(t):.1f}" x2="{L+PW}" y2="{Y(t):.1f}" stroke="{GRID}"/>')
        o.append(f'<text x="{L-6}" y="{Y(t)+4:.1f}" class="tick" text-anchor="end">{t}</text>')
    for y in (1998, 2004, 2010, 2016, 2020):
        o.append(f'<text x="{X(y):.1f}" y="{T+PH+16}" class="tick" text-anchor="middle">{y}</text>')
    o.append(f'<line x1="{L}" y1="{Y(40):.1f}" x2="{L+PW}" y2="{Y(40):.1f}" stroke="{INK2}" stroke-dasharray="4 3"/>')
    o.append(f'<text x="{L+PW}" y="{Y(40)+15:.1f}" class="note" text-anchor="end">India\'s annual standard: 40</text>')
    path = " ".join(f"{'M' if i == 0 else 'L'}{X(y):.1f},{Y(v):.1f}" for i, (y, v) in enumerate(med.items()))
    o.append(f'<path d="{path}" fill="none" stroke="{WORSE}" stroke-width="2.5" stroke-linejoin="round"/>')
    for y in (1998, 2020):
        o.append(f'<circle cx="{X(y):.1f}" cy="{Y(med[y]):.1f}" r="4" fill="{WORSE}" stroke="#fff" stroke-width="2"/>')
    o.append(f'<text x="{X(1998)+6:.1f}" y="{Y(med[1998])+18:.1f}" class="lab">{med[1998]:.1f}</text>')
    o.append(f'<text x="{X(2020):.1f}" y="{Y(med[2020])-10:.1f}" class="lab" text-anchor="end">{med[2020]:.1f}</text>')
    o.append("</svg>")
    return "\n".join(o)


def main() -> None:
    pts, med = load()
    worse = sum(b > a for _, _, a, b in pts)
    better = [p for p in pts if p[3] < p[2]]
    within_98 = sum(a <= 40 for _, _, a, _ in pts)
    within_20 = sum(b <= 40 for _, _, _, b in pts)
    assert (len(pts), worse, len(better)) == (640, 637, 3), (len(pts), worse, len(better))
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>The air got dirtier in 637 of India's 640 districts</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#f6f3ee;color:{INK};font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}}
.poster{{max-width:980px;margin:0 auto;padding:28px 32px 22px;background:#fff}}
.kicker{{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#b4501c;font-weight:700;margin:0}}
h1{{font-size:36px;line-height:1.12;margin:6px 0 10px;letter-spacing:-.01em}}
h1 b{{color:#c2561d}}
.dek{{font-size:17px;color:#333;margin:0 0 18px;max-width:860px}}
.dek b.blue{{color:#1a64b8}}
.stats{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:16px}}
.stat{{border-left:4px solid {WORSE};padding:4px 12px}}
.stat.blue{{border-color:{BETTER}}}
.stat .n{{font-size:30px;font-weight:800;line-height:1.1}}
.stat .t{{font-size:13px;color:{INK2}}}
.grid{{display:grid;grid-template-columns:560fr 340fr;gap:20px;align-items:start}}
h2{{font-size:15px;margin:0 0 4px}}
.cap{{font-size:12.5px;color:{INK2};margin:2px 0 0}}
svg{{width:100%;height:auto;display:block}}
svg text{{font-family:inherit}}
.tick{{font-size:11px;fill:{INK2}}} .axis{{font-size:12.5px;fill:{INK}}}
.note{{font-size:11.5px;fill:{INK2}}} .lab{{font-size:12px;font-weight:600;fill:{INK}}}
.zone{{font-size:13px;font-weight:700}} .blue{{fill:#1a64b8}}
.side p{{margin:0 0 12px;font-size:14px}}
.foot{{margin-top:14px;padding-top:10px;border-top:1px solid #ddd;font-size:11.5px;color:{INK2}}}
</style></head><body><div class="poster">
<p class="kicker">India's air, 1998 → 2020 · SHRUG data</p>
<h1>The air got dirtier in <b>637 of India's 640 districts</b> between 1998 and 2020</h1>
<p class="dek">Estimated annual mean PM2.5 (fine-particle pollution, µg/m³) was higher in 2020 than in 1998 almost everywhere.
Only <b class="blue">3 districts got cleaner</b> — Leh (Ladakh) and Kiphire and Tuensang in Nagaland — and each by at most 2.2 µg/m³.</p>
<div class="stats">
<div class="stat"><div class="n">637 / 640</div><div class="t">districts with higher PM2.5 in 2020 than in 1998</div></div>
<div class="stat"><div class="n">{med[1998]:.1f} → {med[2020]:.1f}</div><div class="t">median district PM2.5, µg/m³ (+{(med[2020]/med[1998]-1)*100:.0f}%)</div></div>
<div class="stat"><div class="n">{within_98} → {within_20}</div><div class="t">districts at or below India's 40 µg/m³ annual standard</div></div>
</div>
<div class="grid">
<div><h2>Each dot is a district: 1998 level across, 2020 level up</h2>
{scatter(pts)}
<p class="cap">Dots above the dashed line had dirtier air in 2020 than in 1998. The 3 blue dots below it are the only districts that improved.</p></div>
<div class="side"><h2>The typical district got worse year after year</h2>
{trend(med)}
<p class="cap">Median of 640 districts' annual mean PM2.5, 1998–2020.</p>
<p style="margin-top:14px">It isn't only the north. Delhi's districts were already the worst in 1998 and rose by about 39%, but
<b>Kerala's Malappuram more than doubled</b> (8.3 → 19.2) and Odisha's Debagarh rose from 23.8 to 52.9.</p>
<p>No district met the WHO's 2021 guideline of 5 µg/m³ in any year.</p>
</div></div>
<p class="foot"><b>Source:</b> SHRUG v2.2, Development Data Lab (Asher, Lunt, Matsuura &amp; Novosad, 2021), using satellite-based PM2.5 model
estimates by van Donkelaar et al. (2021); CC BY-NC-SA 4.0. Values are modelled annual means averaged over each district's area (not
population-weighted, not ground monitors). Districts use 2011 Census boundaries (Andhra Pradesh includes today's Telangana; Leh is
in 2011's Jammu and Kashmir). Compares the years 1998 and 2020 only.</p>
</div></body></html>
"""
    out = HERE / "poster.html"
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out.name}: {len(html.encode()):,} bytes; {worse} worse, {len(better)} better, median {med[1998]:.1f} -> {med[2020]:.1f}")


if __name__ == "__main__":
    main()
