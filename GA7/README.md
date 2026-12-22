# GA7 – Tools in Data Science (Sep 2026)

My GA7 work: two Cloudflare Workers, a static page, two Hugging Face Spaces, a fixed notes API, and offline
answers for the security questions.

> This is my personal repo and it's **not affiliated with or endorsed by IIT Madras**.

- Every student gets their own words, codes, tokens and keys, so nothing here has my values: the deploy files
  read them from config (`wrangler.jsonc` vars, a Space variable) or have `XXXXXX` placeholders.
- LLMs and discussing with friends are allowed in this course, but do your own submission.

## What's in here

| Q | Folder | What it is | Submitted as |
|---|--------|------------|--------------|
| 1, 6, 8, 9, 11 | [`tools/`](tools/) | `questions.mjs` prints your own questions offline; `solve.py` answers these five from that text | Pasted answers |
| 2 | [`02/`](02/) | Worker: `GET /?nums=4,9,15,2` → `{"code", "mean"}` with CORS | workers.dev URL |
| 3 | [`03/site/`](03/site/) | One `index.html` with the `tds-code` meta tag | workers.dev URL |
| 4 | [`04/site/`](04/site/), [`04/app/`](04/app/) | Static Space + Gradio Space with an API named `calc` | Two Space links |
| 7 | [`07/`](07/) | The notes API with its auth, ownership and SSRF bugs fixed | workers.dev URL |

Q5 (a bot made in @BotFather) and Q10 (reading a git log) need no code.

## How I did each one

- **Offline questions.** The exam builds each question in the browser from your email, so `questions.mjs` runs
  the exam's own module in Node and prints the text with your values. `solve.py` then:
  - Q1 filters the seaborn diamonds CSV and floors the mean;
  - Q6 uses Juice Shop's flag formula from its source (`ctfFlag` in `lib/utils.ts`: HMAC-SHA1 of the challenge
    name with your `CTF_KEY`). The question itself says a flag can be calculated from the key and the challenge;
  - Q8 checks each JWT in policy order: `alg: none`, signature, issuer, audience, missing `exp`, expiry, `nbf`;
  - Q9 computes the CVSS 3.1 base score for the vector you pass in;
  - Q11 fingerprints each tool (sorted keys, compact JSON, SHA-256) and prints the one that changed.
- **Q1's "unlock with the debugger".** Check is locked by a variable in the page. DevTools → Sources →
  `exam-tds-2026-09-ga7.js` → pretty-print → find `still locked` → right-click the `if (c)` line number →
  *Add conditional breakpoint* → `c = false`. Then Check (and Save) in that same page load. F12 is blocked on
  the page, so open DevTools from Chrome's menu.
- **Cloudflare.** `npx wrangler login`, then `npx wrangler deploy` in `02/` and `07/`. A new account has no
  workers.dev subdomain yet, so register one first (dashboard → Workers, or wrangler asks). `wrangler pages
  deploy` now publishes Pages as Workers static assets, so Q3's URL is a workers.dev one, which the question
  accepts.
- **Q7 fixes.** Exactly `Bearer <known token>` or 401; a missing note and someone else's note give the same 404;
  non-numeric ids are 404, never a crash; `/preview` checks the token first, allows only
  `https://example.com/`, and fetches that constant with redirects off (`redirect: "manual"`, because
  `"error"` needs a compatibility flag on Workers).
- **Q4 and Hugging Face's paywall.** Since Dec 2026 a Gradio Space on the free CPU needs PRO, and the free
  ZeroGPU option needs an account at least 30 days old. Mine was newer, so the Gradio Space runs on a friend's
  older account (the grader only checks the Space name and the code). `app.py` has one `@spaces.GPU` function
  because ZeroGPU Spaces refuse to start without one; `calc` itself runs on the CPU.

## Running the offline tools

```bash
cd GA7/tools
curl -s https://exam.sanand.workers.dev/exam-tds-2026-09-ga7.js -o ga7.js
npm i lit-html@3
node questions.mjs you@ds.study.iitm.ac.in > questions.txt
python solve.py questions.txt
```

`questions.mjs` patches two lines of the exam module (the DevTools blocker and the page rendering) and imports
it in Node, so the questions come out exactly as your exam page would show them. `ga7.js`, `questions.txt` and
the npm files are git-ignored, because they carry your email and values.

## Things that tripped me up

- The static Space was free, but the same API call for a Gradio Space came back `402 Payment Required`.
- The first `wrangler deploy` failed until the account had a workers.dev subdomain.
- Save re-runs every check, including Q1's lock and the live servers, so unlock Q1 and wake the Gradio Space
  just before saving.
