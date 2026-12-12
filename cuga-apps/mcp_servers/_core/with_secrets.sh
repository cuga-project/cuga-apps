#!/bin/sh
# Run a command with some keys from the tools' secret dir exported as env vars.
#
# CUGA's MCP registry passes each stdio server a fixed env and cannot read secret files, while some
# servers read their API key from the env (web: TAVILY_API_KEY, finance: ALPHA_VANTAGE_API_KEY).
# This wrapper reads ONLY the keys named in SECRET_KEYS from MCP_SECRETS_DIR (a Code Engine secret
# mounted as files) into the env of this one process, so a key never sits in CUGA's environment,
# in a config file, or in a server that does not need it.
#
#   MCP_SECRETS_DIR   dir holding one file per key            (e.g. /run/secrets/demo-tools)
#   SECRET_KEYS       space-separated key names to export     (e.g. "TAVILY_API_KEY")
#
# Usage: with_secrets.sh /app/.venv/bin/python -m mcp_servers.web.server --stdio
set -eu
dir="${MCP_SECRETS_DIR:-}"
for key in ${SECRET_KEYS:-}; do
  case "$key" in *[!A-Za-z0-9_]*|[0-9]*) echo "with_secrets: bad key name $key" >&2; exit 1 ;; esac
  if [ -n "$dir" ] && [ -r "$dir/$key" ]; then
    val="$(cat "$dir/$key")"
    export "$key=$val"
  else
    echo "with_secrets: $key not found in ${dir:-<unset MCP_SECRETS_DIR>}; continuing without it" >&2
  fi
done
unset SECRET_KEYS
exec "$@"
