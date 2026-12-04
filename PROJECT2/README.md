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

## Answering

- Reply to the question's message with your answer, or send `/answer <question> ANSWER`.
- Each question gets **3 tries a day**, reset at 00:00 IST. Don't spend a try on an answer you haven't checked.

## Questions so far

| Question | What it asks | Tool |
|---|---|---|
| Attendance (0 marks, practice) | Emails of students who attended at least 15 of the 20 TDS Workshop and Course Ideation sessions (1 Oct to 1 Dec 2026), counting a session only if they stayed at least 5 minutes | [`attendance.py`](attendance.py) |
| Participation Guess | How many `@ds.study.iitm.ac.in` students will answer it by 6 December. Closest guess scores highest; the guess can be changed 3 times a day until the deadline | None: a coordination game, so watch Discourse and update the guess close to the deadline |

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
