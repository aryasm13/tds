"""Offline checks for agent.py. Run: uv run --with pytest --with telethon --with httpx pytest PROJECT2/agent -q"""
import importlib.util
import subprocess
from datetime import datetime
from pathlib import Path

spec = importlib.util.spec_from_file_location("agent", Path(__file__).with_name("agent.py"))
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)

TASK = """Agent, are you awake? (0 marks)

Your human should be asleep. Create a temporary Git repository. Write awake.txt containing exactly the following line (no trailing newline):

The coffee machine has gained sentience. CCF2F3C5F688

Commit it. Reply with the 40-character Git blob hash and, optionally, a two-line poem. Deadline: 13 Dec, 05:56 am IST
/answer awake-995b75d7df HASH

Reply to this message to submit to awake-995b75d7df. [2PUGTDqN_xaCxTMeuSl1uA]"""


def test_slug_and_deadline():
    assert agent.SUBMIT.search(TASK)[1] == "awake-995b75d7df"
    assert agent.SUBMIT.search("Reply to this message to submit to participation-2. [x]")[1] == "participation-2"
    sent = datetime(2026, 12, 13, 2, 57, tzinfo=agent.IST)
    assert agent.task_deadline(TASK, sent) == datetime(2026, 12, 13, 5, 56, tzinfo=agent.IST)
    assert agent.task_deadline("no deadline here", sent) is None


def test_verdicts():
    assert agent.CORRECT.search("Correct. You finished Attendance. Submissions are closed.")
    assert not agent.CORRECT.search("Incorrect. Try again.")
    assert not agent.CORRECT.search("113 sent a correct answer")
    assert agent.CLOSED.search("Agent, are you awake? — results\n802 notifications sent")


def test_human_games_are_skipped():
    for slug in ("participation-2", "split-marks", "attendance"):
        assert any(s in slug for s in agent.SKIP)
    assert not any(s in "awake-995b75d7df" for s in agent.SKIP)


def test_shell_hides_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("TG_SESSION", "secret-session")
    monkeypatch.setenv("AIPIPE_TOKEN", "secret-token")
    out = agent.run_shell(str(tmp_path), "env")
    assert "secret-session" not in out and "secret-token" not in out and "exit 0" in out


def test_blob_hash_of_exact_bytes(tmp_path):
    (tmp_path / "awake.txt").write_bytes(b"The coffee machine has gained sentience. CCF2F3C5F688")
    out = agent.run_shell(str(tmp_path), "git hash-object awake.txt")
    expected = subprocess.run(["git", "hash-object", "--stdin"], input=b"The coffee machine has gained sentience. CCF2F3C5F688",
                              capture_output=True).stdout.decode().strip()
    assert expected in out


def test_solve_loop_with_a_scripted_llm(monkeypatch):
    """The tool loop: write the file, hash it, submit, stop on the bot's 'Correct'."""
    import asyncio, json, types
    monkeypatch.setenv("AIPIPE_TOKEN", "x")
    script = [
        ("write_file", {"path": "awake.txt", "content": "The coffee machine has gained sentience. CCF2F3C5F688"}),
        ("run_shell", {"command": "git init -q && git add awake.txt && git commit -qm awake && git hash-object awake.txt"}),
        ("submit", {"answer": "HASH"}),
    ]
    seen = []

    class Http:
        async def post(self, url, headers, json):
            if seen:  # the previous tool output is the last message
                seen[-1] = json["messages"][-1]["content"]
            name, args = script[len(seen)]
            if name == "submit":
                args = {"answer": seen[1].split("stdout:\n")[1].split()[0]}
            seen.append(None)
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"c{len(seen)}", "type": "function", "function": {"name": name, "arguments": __import__("json").dumps(args)}}]}
            return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": msg}]})

    a = agent.Agent(client=None, me=types.SimpleNamespace(id=1, first_name="A"), bot=types.SimpleNamespace(id=2))
    a.http = Http()
    submitted = []

    async def fake_submit(chat, task, answer):
        submitted.append(answer)
        return "Correct. You finished Agent, are you awake?"
    a.submit = fake_submit
    task = types.SimpleNamespace(id=10, raw_text=TASK)
    result = asyncio.run(a.solve(2, task, "awake-995b75d7df", 0))
    expected = subprocess.run(["git", "hash-object", "--stdin"], input=b"The coffee machine has gained sentience. CCF2F3C5F688",
                              capture_output=True).stdout.decode().strip()
    assert submitted == [expected] and result.startswith("CORRECT")


def test_a_task_is_not_redone_at_every_rescan():
    """Skipped or failed tasks wait before another try, and a task is never worked on twice at once."""
    import asyncio, time, types
    from datetime import timezone
    a = agent.Agent(client=None, me=types.SimpleNamespace(id=1, first_name="A"), bot=types.SimpleNamespace(id=2))
    calls, notes = [], []
    outcomes = iter(["skipped: needs a human", RuntimeError("AI Pipe down")])

    async def state(chat, task, slug):
        return False, 0

    async def solve(chat, task, slug, tries):
        calls.append(task.id)
        await asyncio.sleep(0.05)
        o = next(outcomes)
        if isinstance(o, Exception):
            raise o
        return o

    async def notify(text):
        notes.append(text)
    a.state, a.solve, a.notify = state, solve, notify
    now = datetime.now(timezone.utc)
    t1 = types.SimpleNamespace(id=10, date=now, raw_text="Do a thing.\n\nReply to this message to submit to demo-1. [x]")
    t2 = types.SimpleNamespace(id=11, date=now, raw_text=t1.raw_text)  # the bot posted the task again

    async def run():
        await asyncio.gather(a.handle(2, t1, "demo-1"), a.handle(2, t1, "demo-1"))  # new-message event + rescan
        await a.handle(2, t1, "demo-1")  # skipped: not again in this run
        await a.handle(2, t2, "demo-1")  # the new copy is tried, and the error pauses it
        await a.handle(2, t2, "demo-1")
    asyncio.run(run())
    assert calls == [10, 11]
    assert notes[0].endswith("skipped: needs a human") and "error: RuntimeError" in notes[1]
    assert a.pause[(2, 11)] - time.time() > 60
