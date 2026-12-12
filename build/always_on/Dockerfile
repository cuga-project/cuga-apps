# cuga-always-on: a CUGA events image (built from cuga-agent) + the cuga-apps tool servers the
# watchers use + the always_on roster. Nothing in CUGA itself changes; this layer only adds files.
#
#   BASE            a CUGA events image built from cuga-agent (events/deploy/1_build_push_image.sh)
#   /opt/cuga-apps  cuga-apps MCP servers (web, knowledge, repo_pulse, geo, finance), run by CUGA's
#                   Python as stdio subprocesses
#   /app/always_on  roster, MCP registry and automations, copied from cuga-agent
ARG BASE=icr.io/routing_namespace/cuga-events:latest
FROM ${BASE}

# What the tool servers need beyond CUGA's own dependencies (bs4, tavily, httpx, fastmcp are there).
RUN uv pip install --python /app/.venv/bin/python "feedparser>=6.0,<7" "youtube-transcript-api>=1.0,<2"

COPY cuga-apps/mcp_servers/  /opt/cuga-apps/mcp_servers/
COPY cuga-apps/apps/__init__.py cuga-apps/apps/_ports.py  /opt/cuga-apps/apps/
COPY roster/  /app/always_on/
RUN chmod +x /opt/cuga-apps/mcp_servers/_core/with_secrets.sh \
 && /app/.venv/bin/python -c "import feedparser, bs4, tavily, youtube_transcript_api"

ENV MCP_SERVERS_FILE=/app/always_on/mcp_servers.yaml
ENV CUGA_SUPERVISOR_ROSTER=/app/always_on/always_on.yaml
