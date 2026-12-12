# Always-On CUGA

Six watcher agents that keep an eye on the AI world and daily life, each posting to its own Discord
channel. Nobody asks them anything: a clock or a change wakes them.

| Channel | Agent | What it watches | How often |
|---|---|---|---|
| `#ai-labs-cuga-watcher` | `lab_watcher` | Anthropic news page, OpenAI, Mistral, Google DeepMind and Hugging Face blogs; Hacker News stories on AI agents over 150 points | every 30 min to 2 h |
| `#papers-cuga-watcher` | `paper_watcher` | Hugging Face Daily Papers and arXiv (cs.CL) on agentic AI, LLMs, LLM benchmarking, GenAI; paper of the day at 08:30 ET | every 2 h / 6 h |
| `#repos-cuga-watcher` | `repo_scout` | New AI repos crossing 100 stars in their first week, with what each one does; top 10 on Mondays | every 4 h |
| `#daily-life-cuga-watcher` | `day_planner` | New York weather and what to wear (06:30 ET), weekend plan (Fri), holidays in US/IN/GB (Mon) | cron |
| `#markets-cuga-watcher` | `market_watcher` | Bitcoin, IBM and NVIDIA moves of 3% or more, with the likely reason; closing bell on weekdays | every 15 min / 3 h |
| `#daily-brief-cuga-watcher` | `editor` | The morning brief (09:00 ET) and the week in agentic AI (Fri 17:00 ET) | cron |

The roster, tool registry and the 20 automations live in cuga-agent:
`events/examples/rosters/always_on.yaml`, `events/examples/always_on/{mcp_servers,automations}.yaml`.

## How a watch works

A POLL has a **pre-check in code**. On every tick the events service calls the tool through CUGA
core's `/run/tool` (no LLM), compares the value with what it saw last time, and stops there when
nothing changed: the run shows as `NO_CHANGE` in Studio → Runs and costs no model call. When
something is new, the agent runs once and gets **only the new items**. Identity watches (feed links,
paper ids, repo names) record quietly on their first tick, so arming a watch never floods a channel.
If the new items are noise (a new nav link, an off-topic paper), the agent answers `NOTHING_NEW`
and nothing is posted.

A CRON wakes the agent at a fixed time; the agent calls its tools itself.

## Deploy

```bash
./build_push.sh all                      # CUGA events base image from cuga-agent-nov16, then this layer
./deploy.sh secrets                      # always-on-{core,events,tools}-secrets + database cuga_always_on
./deploy.sh core && ./deploy.sh events   # cuga-always-on, cuga-always-on-events-svc
./deploy.sh discord guilds               # find the server id
./deploy.sh discord setup <GUILD_ID>     # "Always-On" category + 6 channels → .channels.env
./deploy.sh seed                         # arm the 20 automations
./deploy.sh prime                        # each POLL records what is there today (posts nothing)
./deploy.sh fire brief-morning           # run any automation now, through the real path
```

Only `cuga-always-on`, `cuga-always-on-events-svc` and the `always-on-*` secrets are ever created or
replaced. Secrets carry only the always-on Discord bot's token: no Slack, Telegram or WhatsApp token
is copied, because a second deployment holding a bot token takes messages away from the first.

Keys: the Discord token comes from `~/.cuga-always-on/discord_token` (mode 600). Tavily and Alpha
Vantage keys from `cuga-agent-apps-1-env` (ce-project-routing); the GitHub token from
`demo-tools-secrets` (ce-cugaplusplus). Tool keys are mounted as files and reach only the server
that needs them (`mcp_servers/_core/with_secrets.sh`).

Limits: Alpha Vantage's free key allows 25 calls a day, so stock polls run every 3 hours. GitHub has
no trending API; `trending_repos` uses repos created in the window sorted by stars, and drops
star-farmed copies (forks, accounts under 60 days old, name+year throwaway logins, 3+ repos with the
same name).
