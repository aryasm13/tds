"""Offline checks for agent.py. Run: uv run --with pytest --with telethon --with httpx pytest PROJECT2/agent -q"""
import asyncio
import copy
import importlib.util
import json as jsonlib
import os
import subprocess
import types
from datetime import datetime, timedelta, timezone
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


# ---------- Agent Relay (made-up fragments) ----------
ME, BOT, GROUP = 1, 2, -100
SLUG = "relay-0a1b2c3d4e"
F1, F2, F3, BAD = "AB12CD34EF56", "1122334455AA", "FFEEDDCCBBA9", "0F0F0F0F0F0F"
GROUP_COPY = ("Agent Relay (1 mark)\n\nEach of the three members must open this question in a private chat with me, "
              "share their own numbered fragment with their P2 group, then each submit all three fragments in numerical "
              f"order here. Format: 1st-2nd-3rd.\n/open@tdsiitmbot {SLUG}")


def relay_text(n=1, token=F1):
    dl = (datetime.now(agent.IST) + timedelta(hours=2)).strftime("%d %b, %I:%M %p")
    return (GROUP_COPY.split("\n/open")[0] + f"\n\nYour fragment {n}: {token}. Share it with your group, not your "
            f"sign-in details.\nDeadline: {dl} IST\nIn your P2 group: /open@tdsiitmbot {SLUG}\n"
            f"/answer@tdsiitmbot {SLUG} FRAGMENTS")


class Msg(types.SimpleNamespace):
    def __init__(self, id, text, sender, minutes_ago=0, reply_to=None):
        super().__init__(id=id, raw_text=text, sender_id=sender, out=sender == ME, reply_to_msg_id=reply_to,
                         date=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago), entities=None, buttons=None, media=None)


class RelayTG:
    """A fake Telegram with the private chat with the bot (chat id = the bot's id) and my P2 group. `verdicts` are the
    bot's answers to my submissions; `later` holds one group message (sender, text) or None per look at the group."""
    def __init__(self, private, group, verdicts=(), later=(), on_open=None):
        self.chats = {BOT: list(private), GROUP: list(group)}
        self.verdicts, self.later, self.on_open, self.sent, self.next = list(verdicts), list(later), on_open, [], 1000

    def add(self, chat, text, sender, reply_to=None):
        self.next += 1
        self.chats.setdefault(chat, []).append(m := Msg(self.next, text, sender, reply_to=reply_to))
        return m

    async def iter_messages(self, chat, limit=None, min_id=0, reverse=False, search=None, **kw):
        chat = getattr(chat, "id", chat)
        if chat == GROUP and not min_id and self.later and (new := self.later.pop(0)):
            self.add(GROUP, new[1], new[0])
        for m in sorted(self.chats.get(chat, []), key=lambda m: m.id, reverse=not reverse):
            if m.id > min_id and (search is None or search in m.raw_text):
                yield m

    async def send_message(self, chat, text, reply_to=None, parse_mode=None):
        chat = getattr(chat, "id", chat)
        self.sent.append((chat, text, reply_to))
        m = self.add(chat, text, ME, reply_to)
        if chat == BOT and text.startswith("/open") and self.on_open:
            self.add(BOT, self.on_open, BOT)
        elif chat == BOT and (reply_to or text.startswith("/answer")) and self.verdicts:
            self.add(BOT, self.verdicts.pop(0), BOT)
        return m

    async def iter_dialogs(self, limit=None):
        for id, group, count in ((-200, True, 900), (-300, False, None), (-400, True, 3), (GROUP, True, None)):
            yield types.SimpleNamespace(id=id, is_group=group, entity=types.SimpleNamespace(id=id, participants_count=count))

    async def iter_participants(self, entity, limit=None):
        for uid in {-400: (ME, 7, 8), GROUP: (ME, 5, 6, BOT)}[getattr(entity, "id", entity)]:
            yield types.SimpleNamespace(id=uid)


def relay_agent(tg, dry_run=False):
    return agent.Agent(tg, types.SimpleNamespace(id=ME, first_name="A"), types.SimpleNamespace(id=BOT), dry_run=dry_run)


def posts(tg):
    """What was sent to the group and the bot (not my Saved Messages)."""
    return [s for s in tg.sent if s[0] != "me"]


def test_relay_task_is_recognised():
    a = relay_agent(None)
    text = relay_text()
    assert a.slug_of(Msg(10, text, BOT)) == SLUG and a.slug_of(Msg(10, GROUP_COPY, BOT)) == SLUG
    assert a.slug_of(Msg(10, text + f"\n\nReply to this message to submit to {SLUG}. [x]", BOT)) == SLUG
    assert a.slug_of(Msg(10, text, 5)) is None  # only the bot sets tasks
    assert agent.is_relay(text, SLUG) and not agent.is_relay(TASK, "awake-995b75d7df")
    assert agent.MY_FRAGMENT.search(text).groups() == ("1", F1) and agent.fragments_needed(text) == 3
    for other in (f"Your fragment #2 is {F2}.", f"Your fragment 2 (of 3): {F2}", f"your fragment 2 - {F2}"):
        assert agent.MY_FRAGMENT.search(other).groups() == ("2", F2)
    assert not agent.MY_FRAGMENT.search("Your fragment 1: Share it")
    assert not any(s in SLUG for s in agent.SKIP)
    sent = datetime(2026, 12, 17, 3, 9, tzinfo=agent.IST)
    assert agent.task_deadline("Deadline: 17 Dec, 06:00 IST", sent) == datetime(2026, 12, 17, 6, 0, tzinfo=agent.IST)
    assert agent.deadline_of(Msg(10, text, BOT)) > datetime.now(agent.IST)


def test_fragments_are_read_from_the_group_in_the_usual_forms():
    def known(*texts):  # teammates 5 and 6 take turns
        return agent.relay_fragments([(5 + i % 2, False, False, t) for i, t in enumerate(texts)], SLUG, 1, F1, 3)
    everything = {1: F1, 2: F2, 3: F3}
    assert known(f"{SLUG} fragment 2: {F2}", f"3rd: {F3.lower()}") == everything
    assert known(f"Your fragment 2: {F2}. Share it with your group", f"{F3} (fragment 3)") == everything
    assert known(f"Fragment 2 is {F2}", f"#3 - {F3}") == everything
    assert known(f"{F1}-{F2}-{F3}") == everything                       # the whole answer
    assert known(f"{F2}-{F1}-{F3}") == {1: F1}                          # mine in the wrong place: not trusted
    assert known(f"relay-9999999999 fragment 2: {F2}") == {1: F1}       # another round
    assert known(f"fragment 1: {F3}") == {1: F1}                        # my number: mine wins
    assert known(f"fragment 2: {BAD}", f"no, fragment 2: {F2}") == {1: F1, 2: F2}  # a later message corrects
    assert known(f"{F3}, fragment 2: {F2}") == {1: F1, 2: F2}          # not "F3 is fragment 2"
    assert known(f"fragment 2: {F2}", F3) == everything                 # a lone fragment for the one number left
    assert known(F2, F3) == {1: F1}                                     # two lone ones: which is which?
    rows = [(5, False, False, f"fragment 2: {F2}"), (5, False, False, F3)]
    assert agent.relay_fragments(rows, SLUG, 1, F1, 3) == {1: F1, 2: F2}  # the lone one is from the same teammate


def test_relay_posts_mine_collects_theirs_and_submits(monkeypatch):
    fast_sleep(monkeypatch)
    task = Msg(10, relay_text(), BOT, minutes_ago=30)
    group = [Msg(5, f"relay-0000000000 fragment 3: {BAD}", 6, minutes_ago=60 * 24),  # yesterday's round
             Msg(11, f"{SLUG} fragment 2: {F2}", 5, minutes_ago=20), Msg(12, f"mine is 3: {F3}", 6, minutes_ago=10)]
    tg = RelayTG([task], group, verdicts=["Correct. You finished Agent Relay."])
    a = relay_agent(tg)
    asyncio.run(a.handle(BOT, task, SLUG))
    answer = f"{F1}-{F2}-{F3}"
    assert a.group == GROUP  # the small group with the bot in it
    assert posts(tg)[:2] == [(GROUP, f"{SLUG} fragment 1: {F1}", None), (BOT, answer, 10)]  # a reply to the task
    assert posts(tg)[2][0] == GROUP and answer in posts(tg)[2][1] and len(posts(tg)) == 3
    assert any(c == "me" and "CORRECT" in t for c, t, _ in tg.sent)
    asyncio.run(a.handle(BOT, task, SLUG))  # done: nothing more is sent
    assert len(posts(tg)) == 3


def test_relay_waits_for_teammates_and_never_sends_the_same_answer_twice(monkeypatch):
    fast_sleep(monkeypatch)
    monkeypatch.setattr(agent, "RELAY_POLL", 0.01)
    task = Msg(10, relay_text(), BOT, minutes_ago=30)
    tg = RelayTG([task], [Msg(11, f"fragment 2: {F2}", 5, minutes_ago=20)],
                 verdicts=["Incorrect. 1 try left today.", "Correct. You finished Agent Relay."],
                 later=[None, (6, f"3: {BAD}"), None, None, (6, f"sorry, typo. fragment 3: {F3}")])
    result = asyncio.run(relay_agent(tg).relay(BOT, task, SLUG))
    assert [t for c, t, _ in tg.sent if c == BOT] == [f"{F1}-{F2}-{BAD}", f"{F1}-{F2}-{F3}"]
    assert result.startswith("CORRECT")
    assert sum(1 for c, t, _ in tg.sent if c == GROUP and "fragment 1" in t) == 1  # posted once


def test_relay_stops_after_its_tries_and_leaves_one(monkeypatch):
    fast_sleep(monkeypatch)
    monkeypatch.setattr(agent, "RELAY_POLL", 0.01)
    task = Msg(10, relay_text(), BOT, minutes_ago=30)
    tg = RelayTG([task], [Msg(11, f"2: {F2}", 5), Msg(12, f"3: {BAD}", 6)], verdicts=["Incorrect."] * 3,
                 later=[None, (6, f"3: {F3.replace('A', 'B')}")])
    result = asyncio.run(relay_agent(tg).relay(BOT, task, SLUG))
    assert len([1 for c, *_ in tg.sent if c == BOT]) == agent.RELAY_TRIES == 2 and result.startswith("wrong after 2")


def test_relay_falls_back_to_answer_when_the_reply_is_not_taken(monkeypatch):
    fast_sleep(monkeypatch)
    task = Msg(10, relay_text(), BOT, minutes_ago=30)
    tg = RelayTG([task], [Msg(11, f"2: {F2}", 5), Msg(12, f"3: {F3}", 6)],
                 verdicts=["Use /answer <question> <answer> to answer.", "Correct."])
    result = asyncio.run(relay_agent(tg).relay(BOT, task, SLUG))
    answer = f"{F1}-{F2}-{F3}"
    assert [(t, r) for c, t, r in tg.sent if c == BOT] == [(answer, 10), (f"/answer {SLUG} {answer}", None)]
    assert result.startswith("CORRECT")


def test_relay_opens_the_task_privately_when_only_the_group_copy_came(monkeypatch):
    fast_sleep(monkeypatch)
    in_group = Msg(20, GROUP_COPY, BOT, minutes_ago=5)
    tg = RelayTG([], [in_group, Msg(21, f"2: {F2}", 5), Msg(22, f"3: {F3}", 6)], verdicts=["Correct."],
                 on_open=relay_text())
    result = asyncio.run(relay_agent(tg).relay(GROUP, in_group, SLUG))
    assert posts(tg)[0] == (BOT, f"/open {SLUG}", None) and result.startswith("CORRECT")
    assert (BOT, f"{F1}-{F2}-{F3}", tg.chats[BOT][1].id) in posts(tg)  # a reply to the private copy


def test_relay_dry_run_sends_nothing_and_a_run_end_stops_the_watch(monkeypatch):
    task = Msg(10, relay_text(), BOT, minutes_ago=30)
    tg = RelayTG([task], [Msg(11, f"fragment 2: {F2}", 5, minutes_ago=20)])
    dry = relay_agent(tg, dry_run=True)
    dry.wait = False
    result = asyncio.run(dry.relay(BOT, task, SLUG))
    assert tg.sent == [] and result.startswith("waiting: fragment(s) 3 missing")
    live = relay_agent(tg)
    live.closing.set()
    result = asyncio.run(live.relay(BOT, task, SLUG))
    assert posts(tg) == [(GROUP, f"{SLUG} fragment 1: {F1}", None)] and result.startswith("waiting: the run is ending")


def test_relay_tasks_skip_the_model_and_share_one_slot():
    a = relay_agent(None)
    calls = []

    async def relay(chat, task, slug):
        calls.append(chat)
        await asyncio.sleep(0.05)
        return "waiting: x"

    async def solve(*args):
        raise AssertionError("the model must not get relay tasks")
    a.relay, a.solve = relay, solve

    async def run():  # the private copy and the group copy arrive together
        await asyncio.gather(a.handle(BOT, Msg(10, relay_text(), BOT), SLUG), a.handle(GROUP, Msg(20, GROUP_COPY, BOT), SLUG))
    asyncio.run(run())
    assert calls == [BOT]


def test_relay_reminds_teammates_once_per_step():
    tg = RelayTG([], [])
    a = relay_agent(tg)
    start = datetime.now(timezone.utc) - timedelta(minutes=45)  # past the 10 and 40 minute steps
    dl = datetime.now(agent.IST) + timedelta(hours=2)
    for _ in range(3):
        rows = [(ME, True, False, t) for c, t, _ in tg.sent if c == GROUP]
        asyncio.run(a.relay_nudge(GROUP, rows, SLUG, [2, 3], start, dl))
    sent = [t for c, t, _ in tg.sent if c == GROUP]
    assert len(sent) == 2 and all("reminder" in t and "fragment(s) 2, 3" in t for t in sent)
    assert "tg://user?id=5" in sent[0] and "tg://user?id=6" in sent[0] and f"id={BOT}" not in sent[0]
    assert agent.relay_fragments([(ME, True, False, sent[0])], SLUG, 1, F1, 3) == {1: F1}  # not read as fragments
