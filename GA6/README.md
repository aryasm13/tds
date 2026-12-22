# GA6 – Tools in Data Science (Sep 2026)

My GA6 work: an unattended agent for "The chart without a CSV", the question that opens at odd hours for a
short time and wants the exact revenue behind an interactive chart, plus three creative entries that
classmates judged: an HTML ad, a data poster and a prompt for an animation.

> This is my personal repo and it's **not affiliated with or endorsed by IIT Madras**.

- Your chart, assignment ID and values differ from mine, so use this to understand the approach and run it
  with your own sign-in. None of my answers are in this repo.
- LLMs and discussing with friends are allowed in this course, but do your own submission.

## What's in here

| Q | Folder | What it is | Submitted as |
|---|--------|------------|--------------|
| 1 | – | Funny Singing Review: pick the funnier ROE recording in 8 pairs, on the exam page | Synced automatically |
| 2 | [`02/`](02/) | Watcher + browser extraction + publisher for the night chart, with a Claude Code fallback | GitHub permalink to `report.json` |
| 3 | [`03/`](03/) | 10-second silent HTML ad for a ₹349, 700 ml, three-compartment lunch box (CSS animation, no JS) | HTML upload, < 100 KB |
| 4 | [`04/`](04/) | SHRUG poster: one finding, a static SVG poster built by `make_poster.py`, and a DuckDB query that checks it | HTML + sentence + SQL |
| 5 | [`05/`](05/) | A < 1 KB prompt for the Pi coding agent (GPT-6 Luna) to write a 10-second canvas animation | Prompt text |
| 6 | – | Judge classmates' work: 8 ads, 8 posters, 8 animations, 19–20 Dec | On the exam page |

Folders 3–5 were creative entries judged by classmates, so I kept them out of the repo until the peer review
closed on 20 Dec.

The reports themselves go to a separate public repo, [aryasm13/tds-ga6-night-chart](https://github.com/aryasm13/tds-ga6-night-chart),
because the grader wants `report.json`, `README.md` and `extract.txt` together at one commit.

```text
GA6/02/
├── watch.py           polls the question every 30 s; runs solve.py when a chart opens; keeps Windows awake
├── start_watch.bat    double-click to start the watcher (runs setup.py the first time)
├── setup.py           moves the downloaded sign-in into _private/, checks it, sets the Actions secrets
├── solve.py           one open window: capture -> candidates -> publish -> grade -> Claude Code fallback
├── extract.py         Playwright capture: hover sweeps, slow pass, keyboard, pager/select controls
├── hooks.js           injected before the page's scripts: logs canvas text, tooltip DOM changes, decoded data
├── introspect.js      DOM (shadow roots too), visible text, Chart.js/ECharts/Plotly/Highcharts/D3/React data
├── parse.py           pairs date codes with revenue and votes across sources
├── publish.py         commits report.json + README.md + extract.txt and returns the commit permalink
├── submit_report.py   publish one report and grade it (the fallback agent uses this too)
├── agent_prompt.md    instructions for the Claude Code fallback agent
├── common.py          config, exam endpoints, logging that hides the email and token
└── mock/              four adversarial mock charts and a test runner
```

## How the question works

The exam page's code (`exam-tds-2026-09-ga6.js`) shows three endpoints, all signed with your email and the
`quizSign` the exam site keeps in `localStorage`:

| Endpoint | What it does |
|---|---|
| `GET /night-chart-status` | `{active, deadline, score, history}`. The page polls it every 30 s. |
| `GET /questionData?...&questionId=q-night-chart-server` | The interactive chart (the "Open your chart" link) |
| `POST /night-chart-submit {email, quizSign, url}` | Grades a permalink: `{correct, total, score}`. Your best score is kept. |

The report is `{"assignment": "ID on the chart", "values": {"D01": 12345, ...}}` with whole-dollar revenue per
date code. Missing or wrong dates score zero, and you can resubmit while the window is open.

## Setting it up

1. **Export your sign-in.** Open GA6 in Chrome, press F12 → Console (type `allow pasting` if Chrome asks),
   paste this and press Enter:

   ```js
   (()=>{const u=JSON.parse(localStorage.getItem('user'));const b=new Blob([JSON.stringify({email:u.email,quizSign:u.quizSign},null,2)],{type:'application/json'});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='ga6-night-chart-config.json';a.click()})()
   ```

   It downloads `ga6-night-chart-config.json`. The file signs you in, so never commit or share it.
2. **Install** Playwright and sign in to GitHub (once):

   ```bash
   pip install playwright requests
   python -m playwright install chromium   # optional: it falls back to Edge
   gh auth login
   ```

3. **Double-click `start_watch.bat`.** The first time, it runs `setup.py`, which:
   - moves the download to `_private/config.json` (git-ignored)
   - checks the sign-in against the exam server and prints any past chart windows
   - stores the sign-in as Actions secrets on the report repo and starts the backup watcher there

   Then it starts watching. Leave the window open. It stops by itself once your best score is 1.
   If you fork this, set `"report_repo": "you/your-repo"` in the config and copy the workflow below.
4. `python watch.py --once` shows the current status and past windows at any time.

### The GitHub Actions backup

[`.github/workflows/watch.yml`](https://github.com/aryasm13/tds-ga6-night-chart/blob/main/.github/workflows/watch.yml)
in the report repo runs the same watcher on GitHub's servers in case the laptop sleeps. It uses the secrets
`NIGHT_CHART_EMAIL` and `NIGHT_CHART_QUIZSIGN` and skips the AI fallback. Each run lasts about 5h45m and then
starts the next run itself with `gh workflow run`. I first relied on an every-30-minutes cron to keep a run queued, but
GitHub skipped it for hours at a time (the backup was off from 22:00 to past midnight on 14 Dec), so the cron
is now only a fallback for when a run dies. It gives the laptop a one-minute head start on each window
and stops once the best score is 1 or GA6 closes. Every logged URL has its `email=` and `quizSign=` stripped,
because Actions logs on a public repo are public.

### Before you sleep

- Plug the laptop in and keep it online. Leave the lid open, or set "When I close the lid" to **Do nothing**.
- The watcher keeps Windows from idle sleep while it runs, but it can't stop lid-close or Start-menu sleep.
- Check `_private/watch.log` in the morning. When it's done, open GA6 and click **Save** once to be safe.

## How the agent finds exact values

1. `hooks.js` is injected into every frame before the page's own scripts. It wraps `fillText`/`strokeText`
   (canvas tooltips), watches DOM changes including closed shadow roots (forced open), and records what
   the page decodes at runtime (`JSON.parse`, `atob`, `TextDecoder`, `crypto.subtle.decrypt`, `fetch`
   bodies, worker messages). Each entry carries a counter of mouse events, so text that appears after one
   mouse position is grouped together.
2. `extract.py` sweeps each chart:
   - a row just above the x axis (it crosses every bar), then a few more rows
   - vertical passes through every axis label (catches points at any height)
   - a hover on every mark's centre
   - a slow, dwelling pass for any date code still missing, then the keyboard (Tab and arrow keys)
   - a click through pager, select and range controls, re-sweeping after each one

   It stops early once every code in the numbered range (D01…Dnn) has a value.
3. `parse.py` pairs each date code with the revenue figure in its tooltip, preferring the line that says
   *revenue* over cost, orders or percentages. It also mines chart-library data, D3/React bound data,
   network bodies and DOM labels, then votes per date code. Tooltips weigh most because they're what a
   person reading the chart sees, and hidden tables or JSON can be decoys.
4. `solve.py` publishes the best candidate and grades it. If it's not perfect it tries the other candidates
   (and the next assignment-ID guess if the first scores zero). If it's still not perfect, it hands the
   captures and the grader's feedback to Claude Code (`claude -p` with `agent_prompt.md`, capped at $8).

## Testing on mock charts

```bash
cd GA6/02
python mock/make_mocks.py
python mock/test_mocks.py
```

The four mocks: Chart.js with canvas tooltips and a decoy table, D3 with an HTML tooltip, a hand-drawn canvas
in a closed shadow root, and paged SVG bars with native `<title>` tooltips plus a decoy JSON block. All four
come out exact, with the right assignment ID.

## The creative entries (Q3–Q5)

- **Q3 ad** ([`03/ad.html`](03/ad.html), about 9 KB): one HTML file, CSS keyframes only, no JavaScript, no images
  and no external fonts, so it plays the same everywhere and stays far under the 100 KB limit. Every scene is
  timed against one 10-second loop.
- **Q4 poster** ([`04/`](04/)): one finding from the SHRUG district pollution data, that estimated PM2.5 rose in
  almost every district between 1998 and 2020. `make_poster.py` reads `districts.csv` and `pollution.csv` and
  writes `poster.html`, a static page with inline SVG and no scripts. `query.sql` is the DuckDB query that checks
  the finding (`finding.txt`) over the `pollution` table:

  ```bash
  cd GA6/04
  python make_poster.py
  uv run --with duckdb python -c "import duckdb; duckdb.sql(\"CREATE VIEW pollution AS SELECT * FROM 'pollution.csv'\"); print(duckdb.sql(open('query.sql').read()))"
  ```

- **Q5 prompt** ([`05/prompt.txt`](05/prompt.txt), under 1 KB): the coding agent gets one shot, so the prompt
  fixes everything that can go wrong. It asks for a single write with no follow-up edits, vanilla JS on one
  full-window canvas, timing from `performance.now()` (so it looks the same at any frame rate) and a
  strong first frame, then spends the remaining bytes describing the animation.

## Things that tripped me up

- **18 Dec window (01:43): solved by the fallback.** The chart had a "Week" dropdown that switched between
  D01–D06 and D07–D12, and the automatic pass read only the first week. The grader's feedback sent it to the
  Claude Code fallback, which switched weeks, read the digit images in both weeks' tooltips, checked them
  against the bars and published a full report about five minutes after the window opened. The publish retry
  added after 17 Dec also worked: the first push was rejected and the resync went through.

- **17 Dec window (03:00–06:00): right values, never graded.** The agent read all 12 values from per-point
  tooltip PNGs within 3 minutes, but every one of my submissions failed with a server error while 17 other
  students got full marks. My `extract.txt` was the whole source code, which says `quizSign` 21 times, so a
  leak check most likely flagged it. `extract.txt` is now short instructions plus `hooks.js`, and
  `publish.py` refuses to publish anything that looks like a credential. The laptop and Actions watchers
  also jammed the report repo with a rebase conflict, so each publish now starts from GitHub's latest commit.
- **The browser delivers only ~60 mouse events a second.** Chrome lines trusted input up with frames
  (16.6 ms per move with or without my hooks, and no flag changed it). Brute-force grids took minutes, so the
  sweep goes where tooltips are (axis row, label columns, mark centres) and stops when the series is complete.
- **My own probe looked like a tooltip.** `introspect.js` briefly adds a hidden iframe to compare globals, and
  the mutation hook logged the whole page's text as a "tooltip". Page-level (`HTML`/`BODY`) changes are
  ignored now.
- **Decoy IDs.** A hidden JSON block with an `assignment` key outscored the ID printed on the page. Visible
  text now dominates, and JSON keys only break ties.
- **Codes inside IDs.** `D3` inside `NC-D3-7781` was read as date code D3 with revenue −7781. Codes must
  stand alone now, and negative numbers are never revenue.
- **"Next ›"** didn't match a whole-label regex for pager buttons. It matches words and arrows now.
