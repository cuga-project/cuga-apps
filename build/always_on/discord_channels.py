"""Create the Always-On Discord channels with the bot's own token. Never prints the token.

  guilds                       list the servers the bot is in (id, name)
  setup GUILD_ID [OUT_FILE]    create (or reuse, by name) the category "Always-On" and its six
                               channels, read-only for people; write their ids to OUT_FILE
                               (default .channels.env next to this file) as LABS_CHANNEL_ID=... lines

Existing channels with other names are never touched. Read-only means a permission overwrite on
@everyone that denies Send Messages (and threads), plus an allow for the bot. The bot needs Manage
Channels and Manage Roles in the server.

Token: DISCORD_BOT_TOKEN in the env (deploy.sh writes it to a mode-600 file and sources it).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "github_demo"))
import discord_channels as dc  # noqa: E402  (shares _call and the permission bits)

CATEGORY = "Always-On"
CHANNELS = [  # (env var for automations.yaml, channel name, topic)
    ("LABS_CHANNEL_ID", "ai-labs-cuga-watcher",
     "New posts from Anthropic, OpenAI, Google DeepMind, Mistral, Hugging Face, and AI-agent stories on Hacker News."),
    ("PAPERS_CHANNEL_ID", "papers-cuga-watcher",
     "New papers on agentic AI, LLMs and LLM benchmarking from Hugging Face Daily Papers and arXiv, plus a paper of the day."),
    ("REPOS_CHANNEL_ID", "repos-cuga-watcher",
     "New AI repos taking off on GitHub, with what each one does. Top 10 every Monday."),
    ("LIFE_CHANNEL_ID", "daily-life-cuga-watcher",
     "Morning weather and what to wear, the weekend plan, holidays coming up."),
    ("MARKETS_CHANNEL_ID", "markets-cuga-watcher",
     "Bitcoin, IBM and NVIDIA moves of 3% or more, with the likely reason. Closing bell on weekdays."),
    ("BRIEF_CHANNEL_ID", "daily-brief-cuga-watcher",
     "The morning brief at 9 am ET and the week in agentic AI on Fridays."),
]


def cmd_setup(guild: str, out: str = "") -> None:
    out_path = Path(out) if out else Path(__file__).resolve().parent / ".channels.env"
    bot_id = dc._call("GET", "/users/@me")["id"]
    chans = dc._call("GET", f"/guilds/{guild}/channels")
    cat = next((c for c in chans if c.get("type") == 4 and c.get("name") == CATEGORY), None)
    if cat is None:
        cat = dc._call("POST", f"/guilds/{guild}/channels", {"name": CATEGORY, "type": 4})
        print(f"category {CATEGORY}: {cat['id']} (created)")
    else:
        print(f"category {CATEGORY}: {cat['id']} (exists)")
    existing = {c["name"]: c for c in chans if c.get("type") == 0}
    deny = dc.SEND | dc.SEND_IN_THREADS | dc.CREATE_PUBLIC_THREADS | dc.CREATE_PRIVATE_THREADS
    overwrites = [
        {"id": bot_id, "type": 1, "allow": str(dc.VIEW | dc.SEND | dc.EMBED | dc.READ_HISTORY), "deny": "0"},
        {"id": guild, "type": 0, "allow": str(dc.VIEW | dc.READ_HISTORY | dc.ADD_REACTIONS), "deny": str(deny)},
    ]
    lines = []
    for var, name, topic in CHANNELS:
        body = {"topic": topic, "permission_overwrites": overwrites, "parent_id": cat["id"]}
        if name in existing:
            ch = dc._call("PATCH", f"/channels/{existing[name]['id']}", body)
            how = "updated"
        else:
            ch = dc._call("POST", f"/guilds/{guild}/channels", {"name": name, "type": 0, **body})
            how = "created"
        print(f"#{name}: {ch['id']} ({how}, read-only for people)")
        lines.append(f"{var}={ch['id']}")
    fd = os.open(out_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("\n".join(lines) + "\n")
    print(f"channel ids → {out_path}")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["-h"]
    fns = {"guilds": dc.cmd_guilds, "setup": cmd_setup}
    if cmd not in fns:
        print(__doc__)
        sys.exit(2)
    fns[cmd](*args)
