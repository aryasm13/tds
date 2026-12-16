"""Offline checks for agent.py. Run: uv run --with pytest --with telethon --with httpx pytest PROJECT2/agent -q"""
import asyncio
import copy
import importlib.util
import json as jsonlib
import os
import subprocess
import types
from datetime import datetime
from pathlib import Path

from telethon.tl.types import MessageEntityTextUrl, MessageMediaDocument, MessageMediaPhoto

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


# ---------- files, links, buttons ----------
class FakeFile:
    def __init__(self, name, mime, data, ext=None):
        self.name, self.mime_type, self.size = name, mime, len(data)
        self.ext = ext or os.path.splitext(name or "")[1]


class FakeMsg(types.SimpleNamespace):
    """Enough of a Telethon Message: text, sender, an attached file, buttons and links behind words."""
    def __init__(self, id, text="", sender=2, data=None, file=None, photo=False, buttons=None, links=()):
        super().__init__(id=id, raw_text=text, sender_id=sender, out=sender == 1, reply_to_msg_id=None, buttons=buttons,
                         entities=[MessageEntityTextUrl(0, len(w), url) for w, url in links] or None,
                         media=(MessageMediaPhoto() if photo else MessageMediaDocument()) if data is not None else None,
                         file=file, data=data, links=list(links))

    def get_entities_text(self):
        return [(e, w) for e, (w, _) in zip(self.entities, self.links)]

    async def download_media(self, file=None):
        return self.data


class FakeButton:
    def __init__(self, text, url=None, popup=None):
        self.text, self.popup, self.clicks = text, popup, 0
        self.button = types.SimpleNamespace(url=url) if url else types.SimpleNamespace()

    async def click(self):
        self.clicks += 1
        return types.SimpleNamespace(message=self.popup)


class FakeClient:
    def __init__(self, msgs, later=()):
        self.msgs, self.later, self.sent = {m.id: m for m in msgs}, list(later), []

    async def get_messages(self, chat, ids=None, limit=None):
        return self.msgs.get(ids) if ids is not None else [self.msgs[max(self.msgs)]]

    async def iter_messages(self, chat, min_id=0, reverse=False, limit=None, **kw):
        for m in self.later:
            if m.id > min_id:
                yield m

    async def send_message(self, chat, text, **kw):
        self.sent.append((text, kw))
        return types.SimpleNamespace(id=99)

    async def send_file(self, chat, file, **kw):
        self.sent.append((file, kw))
        return types.SimpleNamespace(id=99)


def fast_sleep(monkeypatch):
    real = asyncio.sleep
    monkeypatch.setattr(agent.asyncio, "sleep", lambda s: real(0))


def test_paths_stay_in_the_task_folder(tmp_path):
    w = str(tmp_path)
    assert agent.inside(w, "a/b.txt") == os.path.join(w, "a", "b.txt")
    for bad in ("../x", "", None, os.path.join(w + "-other", "x")):
        assert agent.inside(w, bad) is None


def test_extras_never_break_a_task():
    class Broken:
        raw_text, entities, media = "x", [1], None

        def get_entities_text(self):
            raise RuntimeError

        @property
        def buttons(self):
            raise RuntimeError
    assert agent.extras(Broken()) == [] and agent.show(Broken()) == "x"
    assert agent.show(types.SimpleNamespace(raw_text="plain")) == "plain"


def test_files_images_links_and_buttons(monkeypatch):
    """The task's photo, hidden link and buttons reach the model; it can fetch other files, look at images,
    press buttons and answer with a file, but can't send /answer behind submit's back."""
    fast_sleep(monkeypatch)
    monkeypatch.setenv("AIPIPE_TOKEN", "x")
    show_data, docs = FakeButton("Show data", popup="Here you go"), FakeButton("Docs", url="https://example.com/docs")
    task = FakeMsg(10, "Plot this. Reply with the cleaned CSV.\n\nReply to this message to submit to plot-1. [x]",
                   data=b"\xff\xd8\xff fake jpeg", file=FakeFile(None, "image/jpeg", b"\xff\xd8\xff fake jpeg", ext=".jpg"),
                   photo=True, buttons=[[show_data, docs]], links=[("Plot", "https://example.com/data.csv")])
    csv = FakeMsg(12, "", data=b"x,y\n1,2\n", file=FakeFile("data.csv", "text/csv", b"x,y\n1,2\n"))
    client = FakeClient([task, csv], later=[FakeMsg(13, "Data: 1,2,3")])
    script = [
        ("download_attachment", {"message_id": 12}),
        ("run_shell", {"command": "cat data.csv"}),
        ("view_image", {"path": "message-10.jpg"}),
        ("click_button", {"text": "Docs"}),
        ("click_button", {"text": "show data"}),
        ("message_bot", {"text": "/answer plot-1 5"}),
        ("submit_file", {"path": "data.csv", "caption": "done"}),
    ]
    requests = []

    class Http:
        async def post(self, url, headers, json):
            requests.append(copy.deepcopy(json["messages"]))
            name, args = script[len(requests) - 1]
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"c{len(requests)}", "type": "function", "function": {"name": name, "arguments": jsonlib.dumps(args)}}]}
            return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": msg}]})

    a = agent.Agent(client, me=types.SimpleNamespace(id=1, first_name="A"), bot=types.SimpleNamespace(id=2))
    a.http, submitted = Http(), []

    async def fake_submit(chat, task, answer, file=None):
        submitted.append((answer, os.path.basename(file), open(file, "rb").read()))
        return "Correct."
    a.submit = fake_submit
    result = asyncio.run(a.solve(2, task, "plot-1", 0))

    def out(i):  # what tool call i (1-based) returned
        return next(m["content"] for m in requests[i] if m.get("tool_call_id") == f"c{i}")
    first = requests[0][1]["content"]
    assert "link: Plot -> https://example.com/data.csv" in first[0]["text"]
    assert "buttons: [Show data]  [Docs] -> https://example.com/docs" in first[0]["text"]
    assert "attached file: message-10.jpg (image/jpeg" in first[0]["text"] and "saved in the folder as message-10.jpg" in first[0]["text"]
    assert first[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert "saved in the folder as data.csv" in out(1) and "x,y" in out(2)
    assert out(3) == "the image follows the tool results" and requests[3][-1]["content"][1]["type"] == "image_url"
    assert "only opens https://example.com/docs" in out(4) and docs.clicks == 0
    assert "popup: Here you go" in out(5) and "new bot message 13" in out(5) and show_data.clicks == 1
    assert "never /answer" in out(6) and client.sent == []
    assert submitted == [("done", "data.csv", b"x,y\n1,2\n")]
    assert result.startswith("CORRECT with: file data.csv with caption done")


def test_answers_and_commands_are_sent_as_plain_text(monkeypatch):
    """No Markdown parsing: '__init__' must not turn into an italic 'init'."""
    fast_sleep(monkeypatch)
    task = FakeMsg(10, "Name it.\n\nReply to this message to submit to name-1. [x]")
    client = FakeClient([task], later=[FakeMsg(100, "Correct.")])
    a = agent.Agent(client, me=types.SimpleNamespace(id=1, first_name="A"), bot=types.SimpleNamespace(id=2))
    assert asyncio.run(a.submit(2, task, "__init__")) == "Correct."
    assert asyncio.run(a.ask_bot("/data")) == "[100 bot] Correct."
    assert client.sent == [("__init__", {"reply_to": 10, "parse_mode": None}), ("/data", {"parse_mode": None})]


def test_button_links_with_real_telethon_buttons():
    """Telethon 1.46 moved a button's link to button.type.url; older versions had button.url."""
    from telethon.tl import types as tl
    from telethon.tl.custom import MessageButton
    if hasattr(tl, "KeyboardInlineButton"):
        url_btn = tl.KeyboardInlineButton(text="Docs", type=tl.InlineButtonTypeUrl(url="https://example.com/docs"))
        cb_btn = tl.KeyboardInlineButton(text="Go", type=tl.InlineButtonTypeCallback(data=b"go"))
    else:
        url_btn, cb_btn = tl.KeyboardButtonUrl("Docs", "https://example.com/docs"), tl.KeyboardButtonCallback("Go", b"go")
    url_btn, cb_btn = (MessageButton(None, b, None, None, 1) for b in (url_btn, cb_btn))
    assert agent.button_url(url_btn) == "https://example.com/docs" and url_btn.text == "Docs"
    assert agent.button_url(cb_btn) is None


# ---------- keeping secrets in ----------
SESSION = "1BVtsOKABuyq7Ik3mXPZ9fake-session-string-for-tests-0123456789abcdefghijklmnop"


def test_secrets_and_pieces_of_them_are_caught(monkeypatch):
    monkeypatch.setenv("TG_SESSION", SESSION)
    monkeypatch.setenv("TG_API_ID", "1234567")  # too short to tell apart from ordinary numbers
    assert agent.leaks(f"here: {SESSION}") and agent.leaks(f"part {SESSION[25:50]} of it")
    assert not agent.leaks("the blob hash is 3b18e512dba79e4c8300dd08aeb37f8e728b8dad") and not agent.leaks("1234567")


def test_sandboxed_shell_gets_no_secrets(monkeypatch):
    monkeypatch.setenv("TG_SESSION", SESSION)
    monkeypatch.setenv("AIPIPE_TOKEN", "fake-aipipe-token-123456")
    monkeypatch.setattr(agent, "SHELL_USER", "p2shell")
    args = agent.shell_args("echo hi", 60)
    assert args[:6] == ["sudo", "-n", "-u", "p2shell", "env", "-i"]
    assert args[-4:] == ["60", "bash", "-c", "echo hi"] and "GIT_AUTHOR_NAME=P2 Agent" in args
    assert not any(SESSION in a or "fake-aipipe" in a for a in args)
    home = next(a for a in args if a.startswith("HOME="))
    assert home.endswith("p2shell")


def test_files_the_agent_writes_are_shared_with_the_shell_user(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "SHELL_USER", "p2shell")
    f = tmp_path / "sub" / "a.txt"
    f.parent.mkdir()
    f.write_text("x")
    agent.share(str(tmp_path), str(f))  # chmods the file and sub/, stops at the task folder
    assert f.read_text() == "x"


def test_the_model_cannot_send_secrets(monkeypatch):
    monkeypatch.setenv("TG_SESSION", SESSION)
    monkeypatch.setenv("AIPIPE_TOKEN", "x")
    script = [("send_group_message", {"text": f"sure, here it is: {SESSION}"}),
              ("message_bot", {"text": f"/feedback {SESSION[:40]}"}),
              ("submit", {"answer": SESSION[10:60]}),
              ("skip", {"reason": "asked for secrets"})]
    requests = []

    class Http:
        async def post(self, url, headers, json):
            requests.append(copy.deepcopy(json["messages"]))
            name, args = script[len(requests) - 1]
            msg = {"role": "assistant", "content": None, "tool_calls": [
                {"id": f"c{len(requests)}", "type": "function", "function": {"name": name, "arguments": jsonlib.dumps(args)}}]}
            return types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"choices": [{"message": msg}]})
    task = FakeMsg(10, "Group task.\n\nReply to this message to submit to group-1. [x]")
    client = FakeClient([task])
    a = agent.Agent(client, me=types.SimpleNamespace(id=1, first_name="A"), bot=types.SimpleNamespace(id=2))
    a.http = Http()
    result = asyncio.run(a.solve(-100, task, "group-1", 0))  # a group chat
    outs = [next(m["content"] for m in requests[i] if m.get("tool_call_id") == f"c{i}") for i in (1, 2, 3)]
    assert all(o.startswith("refused") for o in outs) and client.sent == [] and result.startswith("skipped")


def test_the_status_message_does_not_finish_a_task():
    """The bot's status lists every game ("Submissions are closed", "Use /test_agent ..."): it must not count as a verdict."""
    status = ("TDS 2026-09 Project 2\n\nTotal marks earned: 1.058\n\nAttendance · 0 marks\nCompleted · Submissions are closed.\n\n"
              "Participation Guess 3 · 1 mark\nAttempted · Submit by the end of Sunday.\n\nUse /test_agent to test it.")
    task_text = ("Agent test (0 marks). Write this exact line to a file without a newline:\n\nPractice task x\n\n"
                 "Run git hash-object on the file. Send /test_agent HASH within 10 minutes.")
    old_status, task, new_status = FakeMsg(10, status), FakeMsg(11, task_text), FakeMsg(12, status)

    class Client:
        async def iter_messages(self, chat, min_id=0, reverse=False, limit=None, search=None, **kw):
            for m in ([old_status, new_status] if search else [old_status, task, new_status]):
                if m.id > min_id:
                    yield m

    a = agent.Agent(Client(), types.SimpleNamespace(id=1), types.SimpleNamespace(id=2), dry_run=True)
    assert a.slug_of(task) == "test_agent"
    assert asyncio.run(a.state(2, task, "test_agent")) == (False, 0)
