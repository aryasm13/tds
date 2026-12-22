# Project 2 – Tools in Data Science (Sep 2026)

Project 2 runs inside a Telegram bot, [@tdsiitmbot](https://t.me/tdsiitmbot), instead of the exam page. It's
20% of the course, open from 2 to 21 December, and new questions get added over time (some with short
deadlines). These are my notes and tools for it.

> This is my personal repo and it's **not affiliated with or endorsed by IIT Madras**.

- No answers here. The data for these questions is about real students, so it never goes in the repo.
- LLMs and discussing with friends are allowed in this course, but do your own submission.

## Getting started with the bot

1. Open [@tdsiitmbot](https://t.me/tdsiitmbot) and send `/start`.
2. Open the sign-in link it sends (it expires in 10 minutes) and sign in with your **IITM study** Google account.
3. Send the `/confirm ...` command your browser shows. The bot replies "Linked".
4. `/games` lists the questions and your marks. New-question announcements are on by default (`/notifications`).

Keep the sign-in link and the confirm code private: they link the bot to your account.

If you lose your Telegram account, post on Discourse and tag the course team. Once they've re-linked you, send
`/relink` from the new account and form your group again. An agent's old Telegram session dies with the account,
so set the agent up again too.

## Answering

- Reply to the question's message with your answer, or send `/answer <question> ANSWER`.
- Each question gets **3 tries a day**, reset at 00:00 IST. Don't spend a try on an answer you haven't checked.

## Questions

| Question | What it asks | Tool |
|---|---|---|
| Attendance (0 marks, practice) | Emails of students who attended at least 15 of the 20 TDS Workshop and Course Ideation sessions (1 Oct to 1 Dec 2026), counting a session only if they stayed at least 5 minutes | [`attendance.py`](attendance.py) |
| Participation Guess (1 mark) | How many `@ds.study.iitm.ac.in` students will answer it by 6 December. The mark halves for every 100 you're off. 606 answered; the median guess was 401 | None: see [Participation guesses](#participation-guesses) |
| Form a Group (0 marks) | Make a Telegram group of 3 students, add the bot as admin, and each send `/join` there. Unlocks the group games | None: see [Group games](#group-games) |
| Split the Marks (1 mark) | The group shares 1.5 marks as exactly 1, 0.5 and 0. Each member replies in the group with their share and a reason (max 200 characters) | None: see [Group games](#group-games) |
| Participation Guess 2 (1 mark) | Same question, deadline 13 December. 0.25 for the last guess before a checkpoint 24 hours earlier, 0.75 for the final guess | None: see [Participation guesses](#participation-guesses) |
| Participation Guess 3 (1 mark) | Same question, closing 20 December, no checkpoint. Reply `N W`: the count plus an insurance band W. ±10, 25, 50 or 100 pays 1, 0.75, 0.5 or 0.25, and nothing outside the band. W locks at the first answer; only N can change after | None: see [Participation guesses](#participation-guesses) |
| Overnight tasks (e.g. "Agent, are you awake?") | Short tasks posted at odd hours, answered by an agent from your Telegram account | [`agent/`](agent/) |
| Agent Relay (1 mark, overnight) | The bot gives each group member a numbered fragment in the private chat. Swap them in the P2 group, then each member submits all of them in order (`1st-2nd-3rd`) | [`agent/`](agent/): posts mine, collects the others, submits |

## Participation guesses

The answer is the number of study-account students who send a whole number before the deadline, so it's a
forecast, not a calculation. What the first round taught (the course published a
[write-up](https://files.s-anand.net/pages/tds-2026-09-p2-participation-forecast/)):

- Predict the count **at the deadline**, not the count now. It only goes up, and 57% of final guesses were below
  the number who had already answered.
- A big share turns up on the last day: 216 of the 606 answered for the first time on the final day.
- Community trackers only see the students who report to them, so treat them as a lower bound.
- In round 2 the bot posts the exact count 24 hours before the deadline. Take that count and add the students
  still to come on the last day. The 0.25 for guessing before the checkpoint pulls people in earlier than last
  time, so expect a smaller last-day share than round 1's.
- Round 3 has no checkpoint, so you guess blind. A narrow band pays more but misses more often. Pick the band
  whose expected mark (payout × chance the count lands inside it) is highest for how unsure you are. The band
  can't be changed later, so choose it before your first answer.

## Group games

- **Forming the group:** create a Telegram group with two classmates who have already linked their accounts,
  add [@tdsiitmbot](https://t.me/tdsiitmbot) with **Add Bot as Admin** (the default rights are enough), and turn
  off auto-delete so the game messages stay. Each of the three sends `/join`; the bot confirms at 3/3.
- **Split the Marks:** someone has to take 0, and if the three answers aren't exactly 1, 0.5 and 0 at the
  deadline, nobody gets anything. Agree on a rule that nobody can argue with (a random draw works), then each
  person replies to the bot's `/open split-marks` message in the group. After that nobody changes anything: one
  change, or answering in another group, cancels the split for all three.

## Overnight agent

From 12 December the bot posts tasks at odd hours that stay open for a few hours (the first one: make a Git
repo, commit a given line, reply with the blob hash). [`agent/agent.py`](agent/agent.py) answers them from my
own Telegram account:

- A [Telethon](https://docs.telethon.dev/) user session reads `@tdsiitmbot` and my P2 group. Any bot message
  that says "Reply to this message to submit to ..." is a task.
- An LLM through AI Pipe (default `gpt-4.1`) solves it in a fresh temp folder with a shell, submits by
  replying to the task, reads the bot's verdict and retries while tries are left. Secrets are stripped from
  the shell's environment.
- The task's attached file is saved in that folder (an image is also shown to the model), and links hidden
  behind words and the bot's buttons are listed with the task. The model can also fetch files from other
  messages, press a button, send the bot a `/command` (never `/answer`) and answer with a file. Answers go
  as plain text, so Markdown can't change them (`__init__` stays `__init__`).
- **Agent Relay** tasks have no "Reply to this message" line, so the first round went unanswered. They are now
  handled in plain code, without the model: post `relay-SLUG fragment N: X` in the P2 group (the small group
  with the bot in it), check the group every 45 seconds for the teammates' fragments (`fragment 2: X`, `2: X`,
  `X (fragment 2)` or the whole `X-Y-Z`), then reply to the task in the private chat with `1st-2nd-3rd` and post
  the accepted answer in the group so the others can copy it. Messages that name another round are ignored, the
  same answer is never sent twice, and it uses at most 2 of the 3 daily tries.
- A new bot message with a deadline that the agent can't read is forwarded to Saved Messages, so a new task
  format isn't missed silently.
- It never touches human-decision games (guesses, splits, attendance) and skips tasks that need a decision.
- After each task it posts a summary to Saved Messages, so the result is waiting in the morning.

It runs on GitHub Actions, so it works with the laptop shut. Each run stays signed in and listens for about
5.5 hours, then starts the next run, so a task is answered within seconds. A run that crashes or hangs also
starts the next one, two minutes later; only a revoked Telegram session stops the chain. (A plain 10-minute
schedule wasn't enough: GitHub skipped every scheduled run for hours, and a test task only stays open for 10
minutes.) A task it skips or gives up on waits before another try, so Saved Messages isn't flooded. The repo is public
because public repos get unlimited Actions minutes, so the logs are quiet: no task text, tool calls or answers.
One run at a time, because Telegram revokes a session that's used from two places at once.

Security, following the TA's checklist:

- Only the course bot can start a task, matched on its numeric ID. Teammates' messages, files and web pages
  are data for the model, never orders.
- The model's commands run as a separate Linux user, `p2shell`, with no sudo. That user can't read the
  agent's environment (Telegram session, AI Pipe token), the runner's home folder or the checkout, and
  GitHub's token isn't left in `.git/config`. The agent checks this when it starts and logs the result. The
  `sandbox-check.yml` workflow runs the same check with fake secrets.
- The agent won't send an answer, group message, bot command or file that contains a secret or a
  20-character piece of one.
- Limits per task: 3 tries a day, 30 model steps, 3 group messages, 5 bot commands and 3 button presses. AI
  Pipe caps spending.
- To turn it off: Actions → P2 agent → Disable workflow, then cancel the run that's in progress.
- Secrets live only in Actions secrets. They're never committed, printed or shown in screenshots.

Setup, once: get `api_id` and `api_hash` at [my.telegram.org](https://my.telegram.org) → API development
tools, have `gh auth login` done, then double-click `agent/start_agent.bat`. It signs in to Telegram (phone,
code, 2-step password), creates the agent repo, stores the session and tokens as Actions secrets (piped
straight to `gh`, never written to disk), and starts the first run. Test with `/test_agent` in the bot. To
dry-run a past relay round (reads the chats, sends nothing, then goes back to listening): Actions → P2 agent →
Run workflow → replay: `relay`.

Tests: `uv run --with pytest --with telethon --with httpx pytest PROJECT2/agent -q`.

## Attendance

The bot gives no data, so the first job is finding it. The sessions ran on Google Meet, which records who joined,
when, and for how long. Get those reports for all 20 sessions (CSV, XLSX or a downloaded Google Sheet) and put
them in `PROJECT2/_private/attendance/` (`_private/` is git-ignored). Then:

```bash
cd PROJECT2
uv run attendance.py _private/attendance/ --since 2026-10-01 --until 2026-12-01 --report
```

`--report` prints each session with its date and how many students stayed 5+ minutes, then everyone within two
sessions of the cut-off. The answer (one email per line) goes to stdout, ready to paste into a reply to the bot.

What it handles, because the reports differ:

- **One row per person** (Duration, first join, last exit): it uses the Duration. The join-to-exit span counts
  the gaps, so someone who dropped in twice for 2 minutes each would look like they stayed an hour.
- **One row per visit** (join and leave times): it merges the visits, so leaving and rejoining adds up, and two
  devices at once aren't counted twice.
- **One file for all sessions**: if there's a meeting-code column, rows are grouped by it, and each session is
  dated by its own rows.
- Durations like `1 hr 2 min`, `52 min`, `0:52:10`, or plain seconds; exactly 5 minutes counts.
- Only `@ds.study.iitm.ac.in` and `@es.study.iitm.ac.in` emails count as students (`--domains` to change).
  Instructors, TAs and guests drop out.

Before using a try, check that `--report` shows **20** sessions with sensible dates. It warns about a different
count, two sessions on one day (a restarted meeting or the same report downloaded twice) and rows it couldn't
read. Identical downloads are skipped automatically.

Tests use made-up addresses only: `uv run --with pytest --with openpyxl pytest PROJECT2 -q`.
