#!/usr/bin/env bash
# Deploy Always-On CUGA: two Code Engine apps from the cuga-always-on image, beside (never instead
# of) the other deployments in the project.
#
#   cuga-always-on              CUGA + the always_on roster; runs the cuga-apps tool servers as stdio
#   cuga-always-on-events-svc   Discord delivery (post only: the bot is shared with the github demo,
#                               which answers @mentions), the native scheduler (cron + polls)
#
# Steps (each idempotent; only these two apps and the always-on-* secrets are ever created or replaced):
#   secrets           database cuga_always_on + always-on-{core,events,tools}-secrets (secrets_prep.py)
#   core              create/replace cuga-always-on
#   events            create/replace cuga-always-on-events-svc (pointed at cuga-always-on)
#   discord guilds    list the servers the bot is in
#   discord setup ID  create the "Always-On" category + six channels; ids → .channels.env
#   seed [--dry-run|--remove]   arm the automations in cuga-agent's always_on/automations.yaml
#   prime             run every POLL once now, so each records what is there today (posts nothing)
#   fire ID           run one armed automation now, through the real path, and print the answer
#   urls              print the two URLs
#
# Env: IMAGE (default build/always_on/.last_image), CE_PROJECT/CE_REGION/CE_RESOURCE_GROUP,
#      REGISTRY_SECRET, CUGA_AGENT_DIR (for seed/fire), PYTHON (with psycopg, for secrets)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CE_PROJECT="${CE_PROJECT:-ce-cugaplusplus}"
CE_REGION="${CE_REGION:-eu-gb}"
CE_RESOURCE_GROUP="${CE_RESOURCE_GROUP:-cugaplusplus}"
REGISTRY_SECRET="${REGISTRY_SECRET:-icr-routing-pull}"
IMAGE="${IMAGE:-$(cat "$HERE/.last_image" 2>/dev/null || true)}"
CUGA_AGENT_DIR="${CUGA_AGENT_DIR:-$(cd "$REPO/.." && pwd)/cuga-agent-nov16}"
PYTHON="${PYTHON:-python3}"
PREFIX="always-on"
CORE_APP="${CORE_APP:-cuga-always-on}"
EVENTS_APP="${EVENTS_APP:-cuga-always-on-events-svc}"
AUTOMATIONS="events/examples/always_on/automations.yaml"
export PREFIX

target() {
  ibmcloud target -r "$CE_REGION" -g "$CE_RESOURCE_GROUP" -q >/dev/null
  ibmcloud ce project select --name "$CE_PROJECT" >/dev/null
}

recreate() {  # name, args...  — only ever called with CORE_APP or EVENTS_APP
  local name="$1"; shift
  case "$name" in "$CORE_APP"|"$EVENTS_APP") ;; *) echo "refusing to touch $name"; exit 1 ;; esac
  if ibmcloud ce app get --name "$name" >/dev/null 2>&1; then
    ibmcloud ce app delete --name "$name" --force --wait --ignore-not-found >/dev/null
  fi
  echo "== creating $name ($IMAGE)"
  ibmcloud ce app create --name "$name" "$@" --wait --wait-timeout 900 >/dev/null
}

url_of() { ibmcloud ce app get --name "$1" --output url 2>/dev/null || true; }

with_env() {  # run "$@" with the local env (DB, Discord token, gateway token, channel ids) loaded
  local envfile; envfile="$(mktemp -t always-on-env-XXXXXX)"
  trap "rm -f '$envfile'; trap - RETURN" RETURN
  "$PYTHON" "$HERE/secrets_prep.py" local-env "$envfile" >/dev/null
  # shellcheck disable=SC1090
  ( set -a; . "$envfile"; [ -f "$HERE/.channels.env" ] && . "$HERE/.channels.env"; set +a; "$@" )
}

step_secrets() { "$PYTHON" "$HERE/secrets_prep.py" prepare "$@"; }

step_core() {
  [[ -n "$IMAGE" ]] || { echo "IMAGE not set and no build/always_on/.last_image (run build_push.sh all)"; exit 1; }
  local events_url; events_url="$(url_of "$EVENTS_APP")"
  recreate "$CORE_APP" \
    --image "$IMAGE" --registry-secret "$REGISTRY_SECRET" --port 7860 \
    --min-scale 1 --max-scale 1 --cpu 2 --memory 8G --ephemeral-storage 4G --request-timeout 600 \
    --env-from-secret "$PREFIX-core-secrets" \
    --mount-secret "/run/secrets/always-on-tools=$PREFIX-tools-secrets" \
    --env "CUGA_EVENTS_ENABLED=true" --env "DEPLOY_REV=$(date +%s)" \
    --env "DYNACONF_SUPERVISOR__REGISTRY_ENABLED=true" \
    --env "DYNACONF_STORAGE__MODE=local" \
    ${events_url:+--env "EVENTS_API_URL=$events_url"} \
    --command /usr/local/bin/entrypoint.sh \
    --argument uv --argument run --argument cuga --argument start --argument demo
  echo "CORE_URL=$(url_of "$CORE_APP")"
}

step_events() {
  [[ -n "$IMAGE" ]] || { echo "IMAGE not set"; exit 1; }
  local core_url; core_url="$(url_of "$CORE_APP")"
  [[ -n "$core_url" ]] || { echo "$CORE_APP not found; run '$0 core' first"; exit 1; }
  recreate "$EVENTS_APP" \
    --image "$IMAGE" --registry-secret "$REGISTRY_SECRET" --port 8100 \
    --min-scale 1 --max-scale 1 --cpu 1 --memory 4G --ephemeral-storage 4G --request-timeout 600 \
    --env-from-secret "$PREFIX-events-secrets" \
    --env "EVENTS_SERVICE_PORT=8100" --env "EVENTS_HOST=0.0.0.0" --env "CUGA_URL=$core_url" \
    --env "EVENTS_SCHEDULER=native" --env "EVENTS_DISCORD_BACKEND=direct" --env "LOCAL_HONOR_DISCORD=false" \
    --env "EVENTS_PRECHECK_TIMEOUT=120" --env "EVENTS_FIRE_LABEL=0" \
    --env "DEPLOY_REV=$(date +%s)" --env "EVENTS_CORS_ORIGINS=$core_url" \
    --command /usr/local/bin/entrypoint.sh \
    --argument uv --argument run --argument python --argument -m --argument cuga.backend.events.service
  local events_url; events_url="$(url_of "$EVENTS_APP")"
  ibmcloud ce app update --name "$EVENTS_APP" --env "EVENTS_PUBLIC_URL=$events_url" --wait >/dev/null
  ibmcloud ce app update --name "$CORE_APP" --env "EVENTS_API_URL=$events_url" --wait >/dev/null
  step_urls
}

step_discord() { with_env python3 "$HERE/discord_channels.py" "$@"; }

step_seed() {
  [ -f "$HERE/.channels.env" ] || { echo "no .channels.env: run '$0 discord setup GUILD_ID' first"; exit 1; }
  with_env sh -c "cd '$CUGA_AGENT_DIR' && uv run --quiet python events/scripts/seed_automations.py $AUTOMATIONS $*"
}

fire_py() {  # FIRE_IDS (space-separated) — post the scheduler's own /invoke envelope for each
  cd "$CUGA_AGENT_DIR" && uv run --quiet python - <<'PY'
import json, os, time, urllib.request
from cuga.backend.events import native_scheduler
from cuga.backend.events.subscriptions import SubscriptionStore

store = SubscriptionStore(os.environ["EVENTS_DB"])
ids = os.environ["FIRE_IDS"].split()
if ids == ["ALL_POLLS"]:
    ids = [s.id for s in store.list(scope="default/default/admin") if s.mode == "POLL"]
for sid in ids:
    sub = store.get(sid)
    if sub is None:
        print(f"{sid}: not armed (run: deploy.sh seed)")
        continue
    body = native_scheduler._invoke_body(sub)
    req = urllib.request.Request(os.environ["EVENTS_URL"] + "/invoke", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Gateway-Token": os.environ["GATEWAY_TOKEN"]})
    t = time.time()
    try:
        d = json.load(urllib.request.urlopen(req, timeout=600))
    except Exception as e:  # noqa: BLE001
        print(f"{sid}: request failed: {e}")
        continue
    poll = d.get("poll")
    print(f"{sid} ({sub.mode}) → {sub.target_agent}: {time.time() - t:.0f}s"
          + (f", changed={poll.get('changed')} ({poll.get('reason')})" if poll else ""))
    if os.environ.get("FIRE_SHOW", "1") == "1":
        print((d.get("answer") or d.get("error") or "")[:1500])
PY
}

step_fire() {
  local ids="${*:?usage: $0 fire AUTOMATION_ID [...]}"
  local events_url; events_url="$(url_of "$EVENTS_APP")"
  FIRE_IDS="$ids" EVENTS_URL="$events_url" with_env fire_py
}

step_prime() {
  local events_url; events_url="$(url_of "$EVENTS_APP")"
  FIRE_IDS="ALL_POLLS" FIRE_SHOW=0 EVENTS_URL="$events_url" with_env fire_py
}

step_urls() {
  local core events; core="$(url_of "$CORE_APP")"; events="$(url_of "$EVENTS_APP")"
  printf 'CORE_URL=%s\nEVENTS_URL=%s\n' "$core" "$events" | tee "$HERE/.urls.env"
  echo "Studio: $core/studio"
}

export -f fire_py
target
trap target EXIT
cmd="${1:-}"; shift || true
case "$cmd" in
  secrets) step_secrets "$@" ;;
  core) step_core ;;
  events) step_events ;;
  discord) step_discord "$@" ;;
  seed) step_seed "$@" ;;
  prime) step_prime ;;
  fire) step_fire "$@" ;;
  urls) step_urls ;;
  *) echo "usage: $0 secrets|core|events|discord guilds|discord setup GUILD_ID|seed [--dry-run|--remove]|prime|fire ID...|urls"; exit 2 ;;
esac
