# /// script
# requires-python = ">=3.11"
# dependencies = ["telethon>=1.36"]
# ///
"""One-time setup for the Project 2 agent (start_agent.bat runs this).

1. Signs in to Telegram (api_id/api_hash from my.telegram.org, then phone, login code, 2FA password).
2. Creates the private repo REPO (if missing) and pushes agent.py + the workflow to it.
3. Stores TG_API_ID, TG_API_HASH, TG_SESSION and AIPIPE_TOKEN as that repo's Actions secrets, piped
   straight to `gh` so the session never touches the disk or the screen.
4. Starts the first run.

Run it again any time to refresh the code or replace a revoked session.
"""
import asyncio
import getpass
import os
import shutil
import subprocess
import sys
from pathlib import Path

from telethon import TelegramClient
from telethon.sessions import StringSession

REPO = os.environ.get("P2_AGENT_REPO", "aryasm13/tds-p2-agent")
HERE = Path(__file__).resolve().parent
CLONE = HERE.parent / "_private" / "agent-repo"
AUTHOR = ["-c", "user.name=Arya Mulay", "-c", "user.email=aryasmulay@gmail.com"]


def sh(*cmd, input=None, check=True, cwd=None):
    p = subprocess.run(cmd, input=input, text=True, capture_output=True, cwd=cwd)
    if check and p.returncode:
        sys.exit(f"failed: {' '.join(cmd[:4])}\n{p.stderr.strip()}")
    return p


async def telegram_session(api_id, api_hash):
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.start(phone=lambda: input("Telegram phone number (with +91): ").strip(),
                       code_callback=lambda: input("Login code Telegram just sent you: ").strip(),
                       password=lambda: getpass.getpass("Telegram 2-step password (blank if none): "))
    me = await client.get_me()
    session = client.session.save()
    await client.disconnect()
    print(f"Signed in to Telegram as {me.first_name}.")
    return session


def push_code():
    if sh("gh", "repo", "view", REPO, check=False).returncode:
        sh("gh", "repo", "create", REPO, "--public", "--description", "My TDS Project 2 Telegram agent")
        print(f"Created private repo {REPO}.")
    if not (CLONE / ".git").exists():
        CLONE.parent.mkdir(parents=True, exist_ok=True)
        sh("gh", "repo", "clone", REPO, str(CLONE))
    sh("git", "pull", "--ff-only", check=False, cwd=CLONE)
    (CLONE / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    shutil.copy2(HERE / "agent.py", CLONE / "agent.py")
    shutil.copy2(HERE / "agent.yml", CLONE / ".github" / "workflows" / "agent.yml")
    shutil.copy2(HERE / "sandbox-check.yml", CLONE / ".github" / "workflows" / "sandbox-check.yml")
    (CLONE / "README.md").write_text("My TDS Project 2 Telegram agent. Source and notes live in "
                                     "aryasm13/tds under PROJECT2/agent/.\n", encoding="utf-8")
    sh("git", "add", "-A", cwd=CLONE)
    if sh("git", "diff", "--cached", "--quiet", check=False, cwd=CLONE).returncode:
        sh("git", *AUTHOR, "commit", "-m", "Agent code and always-on workflow", cwd=CLONE)
        sh("git", "push", "-u", "origin", "HEAD", cwd=CLONE)
    print("Agent code is on GitHub.")


def main():
    if not shutil.which("gh") or sh("gh", "auth", "status", check=False).returncode:
        sys.exit("Install the GitHub CLI and run `gh auth login` first.")
    print("Get api_id and api_hash at https://my.telegram.org -> API development tools.")
    api_id = input("api_id: ").strip()
    api_hash = getpass.getpass("api_hash (hidden): ").strip()
    token = os.environ.get("AIPIPE_TOKEN") or getpass.getpass("AI Pipe token (hidden): ").strip()
    if not (api_id.isdigit() and api_hash and token):
        sys.exit("api_id must be a number, and api_hash and the AI Pipe token can't be blank.")
    session = asyncio.run(telegram_session(int(api_id), api_hash))
    push_code()
    for name, value in (("TG_API_ID", api_id), ("TG_API_HASH", api_hash), ("TG_SESSION", session), ("AIPIPE_TOKEN", token)):
        sh("gh", "secret", "set", name, "-R", REPO, input=value)
    print("Secrets stored.")
    sh("gh", "workflow", "enable", "agent.yml", "-R", REPO, check=False)
    sh("gh", "workflow", "run", "agent.yml", "-R", REPO, check=False)
    print(f"\nDone. The agent runs every 10 minutes: https://github.com/{REPO}/actions\n"
          "Now send /test_agent to @tdsiitmbot. Within ~10 minutes a report appears in your Saved Messages.")


if __name__ == "__main__":
    main()
