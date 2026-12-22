# TDS – Tools in Data Science (IIT Madras BS, Sep 2026)

Scripts, servers and configs I used for the graded assignments of the IIT Madras BS course *Tools in Data
Science*, cleaned up so classmates can follow along. Every student gets different data, so this repo holds
**methods and code only**, with no answers. The few data files in here are ones a script or deployment needs.

> **Course policy:** You may use Large Language Models (LLMs). You may collaborate on assignments. Every student's data differs, so run the scripts on your own files.
>
> This is my personal repo and it's **not affiliated with or endorsed by IIT Madras**.

## Progress

| Assignment | Status | Notes |
|---|---|---|
| [GA0](GA0/README.md) | Done | Scripts + one Vercel endpoint |
| [GA1](GA1/README.md) | Done | Scripts + two Vercel apps |
| [GA2](GA2/README.md) | Done | One Vercel app for all live-server questions |
| [GA3](GA3/README.md) | Done | Two Render agents + face GLB, morph video, ranking |
| GA4 | Done | Peer review of GA3 faces and a live team game, both on the exam page, so there's no code here |
| [GA5](GA5/README.md) | Done | One Vercel app (RAG + safety router), Ollama/FAISS ranking, ball tracker, poster peer review |
| ROE | Done | A timed maze game with the questions inside it, played on the exam page, so there's no code |
| [GA6](GA6/README.md) | Done | Unattended night-chart agent; HTML ad, data poster and animation prompt; audio and peer reviews on the exam page |
| [GA7](GA7/README.md) | Done | Cloudflare Workers + page, Hugging Face Spaces, fixed notes API, offline JWT/CVSS/MCP/Juice Shop answers |
| [Project 2](PROJECT2/README.md) | Done | Telegram bot: attendance tool, always-on overnight agent (incl. Agent Relay), participation guesses, group games |

## What's deployed where

| Assignment | Q | What | Platform | Root Directory |
|---|---|---|---|---|
| GA0 | 25 | `POST /api/latency` | Vercel | `GA0/tds-latency` |
| GA1 | 6 | `GET /effective-config` (12-factor config) | Vercel | `GA1/config-service` |
| GA1 | 13 | termlog `submission.tar.gz` | Raw GitHub URL | `GA1/13` |
| GA1 | 15 | `POST /answer` (ledger agent) | Vercel | `GA1/leader-agent` |
| GA2 | 3, 7, 9, 11 | `/stats`, `/analytics`, `/v1/chat/completions`, `/orders` | Vercel | `GA2/ga2-api` |
| GA3 | 2 | A2A invoice agent | Render (Docker + PostgreSQL) | `GA3/01/ga3_invoice_agent/ga3_invoice_agent` |
| GA3 | 4 | Incident triage agent | Render (Docker + PostgreSQL) | `GA3/04` |
| GA3 | 6, 7 | `zapata_face.glb`, `morph.mp4` | Raw GitHub URL | `GA3/06`, `GA3/07` |
| GA5 | 1 | `POST /query` (RAG over the 50-passage knowledge base) | Vercel | `GA5/ga5-api` |
| GA5 | 4 | `POST /classify` (agent-harness safety router) | Vercel | `GA5/ga5-api` |
| GA6 | 2 | Night chart watcher (laptop + GitHub Actions backup) publishing `report.json` permalinks | [tds-ga6-night-chart](https://github.com/aryasm13/tds-ga6-night-chart) | `GA6/02` |
| GA7 | 2, 3, 7 | Mean API, `tds-code` page, fixed notes API | Cloudflare Workers | `GA7/02`, `GA7/03`, `GA7/07` |
| GA7 | 4 | Static Space + Gradio `calc` Space | Hugging Face Spaces | `GA7/04` |
| P2 | Agent tasks | Telegram agent in chained ~5.5 h runs | GitHub Actions ([tds-p2-agent](https://github.com/aryasm13/tds-p2-agent)) | `PROJECT2/agent` |

Each assignment's README has the exact deploy steps and the environment variables it needs.

## Folder layout

```text
.
├── email.json                        GA0 Q24 Use GitHub (graded file)
├── .github/workflows/test.yml        GA0 Q13 GitHub Action (graded: a step named with the email)
├── GA0/                              Q4–Q22 scripts, tds-latency/ (Q25 Vercel), _private/ (git-ignored)
├── GA1/
│   ├── config-service/               Q6  12-factor config service (Vercel)
│   ├── 07/ 08/ 10/ 11/ 13/           Q7 reorganize, Q8 data, Q10 git forensics, Q11 cosine similarity, Q13 termlog
│   └── leader-agent/                 Q15 LLM ledger agent (Vercel)
├── GA2/
│   └── ga2-api/                      Q3, Q7, Q9, Q11 in one FastAPI app (Vercel)
├── GA3/
│   ├── 01/ga3_invoice_agent/…        Q2  A2A invoice agent (Render)
│   ├── 04/                           Q4  incident triage agent (Render)
│   ├── 06/ 07/                       Q6  face GLB, Q7 face morph video
│   └── 08/                           Q8  morph ranking PDF
├── GA5/
│   ├── 02/ 03/                       Q2  Ollama + FAISS ranking, Q3 ball tracker
│   ├── 04/                           Q4  offline tools to replay graded cases
│   └── ga5-api/                      Q1 /query and Q4 /classify in one FastAPI app (Vercel)
├── GA6/
│   ├── 02/                           Q2  night chart agent: watcher, Playwright capture, parser, publisher, mocks
│   ├── 03/ 04/                       Q3  CSS-only HTML ad, Q4 SHRUG pollution poster + DuckDB check
│   └── 05/                           Q5  < 1 KB prompt for a canvas animation
├── GA7/
│   ├── 02/ 03/ 07/                   Q2 mean API, Q3 page, Q7 fixed notes API (Cloudflare)
│   ├── 04/                           Q4  static + Gradio Spaces
│   └── tools/                        Q1, 6, 8, 9, 11: print your questions offline and solve them
└── PROJECT2/
    ├── README.md                     bot setup, answering rules, participation guesses, group games
    ├── attendance.py                 Attendance: students in 15+ of 20 Meet sessions (reports stay in _private/)
    └── agent/                        overnight Telegram agent (Telethon + AI Pipe), runs on GitHub Actions
```

If you fork this repo, replace my values with yours:
- your email in `email.json`, `.github/workflows/test.yml` and `GA0/q18_ngrok_policy.yml`
- your own `q-vercel-latency.json` in `GA0/tds-latency/`
- your `.env` values in `GA1/config-service/`
- the assigned values at the top of `GA2/ga2-api/api/index.py`
- your knowledge base in `GA5/ga5-api/api/`: rebuild `passages.json` and `kb.npy` with `GA5/ga5-api/build_kb.py`
- your own verified answers in the `KNOWN_ANSWERS` env var on Vercel (GA5 Q1), never in a file
- your own exam sign-in in `GA6/02/_private/config.json` (git-ignored), with `report_repo` set to your repo

## Running the scripts

Install [uv](https://docs.astral.sh/uv/), `cd` into the assignment folder, then pass the path to **your**
downloaded file, e.g.

```bash
uv run q04_calculate_variance.py _private/q-calculate-variance.json
```

The docstring at the top of each script shows its run command. Scripts that need input files print it when
run without arguments. If `uv` is not on your PATH, use `python -m uv run ...` instead.

## Setting AIPIPE_TOKEN

GA0 Q5/Q11, GA1 Q15, GA2 Q9, the GA3 agents, GA5 Q1 and the Project 2 agent call an LLM through [AI Pipe](https://aipipe.org/). They read
the token **only** from an environment variable (`AIPIPE_TOKEN`, or `AI_API_KEY` for the GA3 agents), so never
paste it into code or commit it. On Vercel and Render, add it under the project's **Environment Variables**;
on GitHub Actions, add it as a repository secret.

Windows PowerShell (current terminal session):

```powershell
$env:AIPIPE_TOKEN = "YOUR_AIPIPE_TOKEN"
```

Linux / macOS / Git Bash:

```bash
export AIPIPE_TOKEN="YOUR_AIPIPE_TOKEN"
```
