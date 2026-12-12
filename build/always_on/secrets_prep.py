"""Secrets and database for build/always_on. Never prints a secret value.

  prepare      write the deployment's three secrets into the CURRENT CE project (DST), and create
               database DB_NAME on the source Postgres:
                 always-on-core-secrets    CUGA: LLM, gateway, database (copied from Nightwatch)
                 always-on-events-secrets  the same + DISCORD_BOT_TOKEN (the always-on bot only)
                 always-on-tools-secrets   the tools only, mounted as files: GITHUB_TOKEN,
                                           TAVILY_API_KEY, ALPHA_VANTAGE_API_KEY
               No Slack, Telegram or WhatsApp token is copied: a second deployment holding the same
               bot tokens would steal the other deployment's messages (Telegram allows one poller).
               Create-only: an existing secret is kept unless --force.
  local-env PATH   write EVENTS_DB, EVENTS_DB_CA_B64, DISCORD_BOT_TOKEN, GATEWAY_TOKEN to PATH, mode 600
  keys NAME    list a secret's key names in the current project

Sources (env overrides):
  Nightwatch core/events   SRC_PROJECT/SRC_REGION/SRC_RG (ce-project-routing, us-east, routing),
                           SRC_CORE (oncall-core-secrets), SRC_EVENTS (oncall-events-secrets)
  Tavily + Alpha Vantage   APIKEYS_SECRET (cuga-agent-apps-1-env) in the SRC project
  GitHub token             GITHUB_SECRET (demo-tools-secrets) in the DST project
  Discord bot token        DISCORD_TOKEN_FILE (~/.cuga-always-on/discord_token) if present, else
                           DISCORD_SECRET (demo-events-secrets) in the DST project: posting only
  Destination              DST_PROJECT/DST_REGION/DST_RG (ce-cugaplusplus, eu-gb, cugaplusplus)
                           PREFIX (always-on), DB_NAME (cuga_always_on)
Values move through memory and mode-600 temp files only. The CLI target is restored to DST at the end.
"""
from __future__ import annotations

import os
import secrets
import sys
from pathlib import Path

os.environ.setdefault("PREFIX", "always-on")
os.environ.setdefault("DB_NAME", "cuga_always_on")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "github_demo"))
import demo_secrets as ds  # noqa: E402  (shares _use, _secret_data, _write_secret, _ensure_db, ...)

E = os.environ.get
PREFIX, DB_NAME = ds.PREFIX, ds.DB_NAME
TOOL_KEYS = ["TAVILY_API_KEY", "ALPHA_VANTAGE_API_KEY"]


def _discord_token() -> str:
    """The bot token: from DISCORD_TOKEN_FILE when that file exists, else from DISCORD_SECRET (default
    demo-events-secrets, the same bot the github demo uses) in the DST project. A shared bot is fine
    because the always-on events service only POSTS (deploy.sh sets LOCAL_HONOR_DISCORD=false, so it
    never opens the gateway and never answers @mentions twice)."""
    p = Path(os.path.expanduser(E("DISCORD_TOKEN_FILE", "~/.cuga-always-on/discord_token")))
    if not p.is_file():
        ds._use(*ds.DST)
        tok = ds._secret_data(E("DISCORD_SECRET", "demo-events-secrets")).get("DISCORD_BOT_TOKEN", "")
        if not tok:
            raise SystemExit(f"no token file at {p} and no DISCORD_BOT_TOKEN in {E('DISCORD_SECRET', 'demo-events-secrets')}")
        return tok
    if p.stat().st_mode & 0o077:
        raise SystemExit(f"{p} is readable by others; run: chmod 600 {p}")
    tok = p.read_text().strip()
    if not tok or "\n" in tok:
        raise SystemExit(f"{p} must hold exactly one line: the bot token")
    return tok


def cmd_prepare(*flags: str) -> None:
    force = "--force" in flags
    discord = _discord_token()
    try:
        ds._use(*ds.SRC)
        ev = ds._secret_data(E("SRC_EVENTS", "oncall-events-secrets"))
        core = ds._secret_data(E("SRC_CORE", "oncall-core-secrets"))
        apikeys = ds._secret_data(E("APIKEYS_SECRET", "cuga-agent-apps-1-env"))
        ds._ensure_db(ev["EVENTS_DB"], ev.get("EVENTS_DB_CA_B64"), DB_NAME)
        db = {"EVENTS_DB": ds._with_db(ev["EVENTS_DB"], DB_NAME),
              "DYNACONF_STORAGE__POSTGRES_URL": ds._with_db(ev.get("DYNACONF_STORAGE__POSTGRES_URL") or ev["EVENTS_DB"], DB_NAME)}
        ds._use(*ds.DST)
        github = ds._secret_data(E("GITHUB_SECRET", "demo-tools-secrets")).get("GITHUB_TOKEN", "")
        missing = [k for k in TOOL_KEYS if not apikeys.get(k)] + ([] if github else ["GITHUB_TOKEN"])
        if missing:
            raise SystemExit(f"missing tool keys in the sources: {', '.join(missing)}")
        gateway = (ds._secret_data(f"{PREFIX}-core-secrets").get("GATEWAY_TOKEN")
                   if ds._exists(f"{PREFIX}-core-secrets") and not force else None) or secrets.token_urlsafe(32)
        core_data = {**ds._pick(core, ds.CORE_KEYS), **ds._pick(ev, ["EVENTS_DB_CA_B64"]), **db, "GATEWAY_TOKEN": gateway}
        events_data = {**core_data, "DISCORD_BOT_TOKEN": discord, "EVENTS_WEBHOOK_KEY": secrets.token_urlsafe(32)}
        tools_data = {**ds._pick(apikeys, TOOL_KEYS), "GITHUB_TOKEN": github}
        ds._write_secret(f"{PREFIX}-core-secrets", core_data, force)
        ds._write_secret(f"{PREFIX}-events-secrets", events_data, force)
        ds._write_secret(f"{PREFIX}-tools-secrets", tools_data, force)
    finally:
        ds._use(*ds.DST)


def cmd_local_env(path: str) -> None:
    ds._use(*ds.DST)
    ev = ds._secret_data(f"{PREFIX}-events-secrets")
    keys = ["EVENTS_DB", "EVENTS_DB_CA_B64", "DISCORD_BOT_TOKEN", "GATEWAY_TOKEN"]
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        for k in keys:
            if ev.get(k):
                f.write(f"{k}={ev[k]}\n")
    print(f"wrote {', '.join(k for k in keys if ev.get(k))} to {path} (mode 600)")


if __name__ == "__main__":
    cmd, *args = sys.argv[1:] or ["-h"]
    fns = {"prepare": cmd_prepare, "local-env": cmd_local_env, "keys": ds.cmd_keys}
    if cmd not in fns:
        print(__doc__)
        sys.exit(2)
    fns[cmd](*args)
