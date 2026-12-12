#!/usr/bin/env bash
# Build the Always-On images on Code Engine (no local docker).
#
#   build_push.sh base     CUGA events image from CUGA_AGENT_DIR (events/deploy/1_build_push_image.sh),
#                          tagged cuga-events:always-on-<cuga-agent sha>; never touches :latest
#   build_push.sh layer    BASE_IMAGE (default: the last base) + cuga-apps tool servers + always_on roster
#   build_push.sh all      base, then layer
#
#   CUGA_AGENT_DIR  checkout of cuga-agent           default: ../cuga-agent-nov16 next to this repo
#   BASE_IMAGE      CUGA events image to extend       default: build/always_on/.last_base
#   IMAGE           image to produce                  default: icr.io/routing_namespace/cuga-always-on:<git sha>[-dirty-<ts>]
#   BUILD_PROJECT / BUILD_REGION / BUILD_RG / REGISTRY_SECRET   where the buildrun runs (needs a push secret)
#   RESTORE_PROJECT / RESTORE_REGION / RESTORE_RG               CLI target restored afterwards
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
CUGA_AGENT_DIR="${CUGA_AGENT_DIR:-$(cd "$REPO/.." && pwd)/cuga-agent-nov16}"
BUILD_PROJECT="${BUILD_PROJECT:-ce-project-routing}"
BUILD_REGION="${BUILD_REGION:-us-east}"
BUILD_RG="${BUILD_RG:-routing}"
REGISTRY_SECRET="${REGISTRY_SECRET:-icr-secret-1}"
RESTORE_PROJECT="${RESTORE_PROJECT:-ce-cugaplusplus}"
RESTORE_REGION="${RESTORE_REGION:-eu-gb}"
RESTORE_RG="${RESTORE_RG:-cugaplusplus}"
REG="icr.io/routing_namespace"

restore() { ibmcloud target -r "$RESTORE_REGION" -g "$RESTORE_RG" -q >/dev/null 2>&1 || true
            ibmcloud ce project select --name "$RESTORE_PROJECT" >/dev/null 2>&1 || true; }
tag_of() { echo "$(git -C "$1" rev-parse --short HEAD)$( [ -z "$(git -C "$1" status --porcelain)" ] || echo "-dirty-$(date +%m%d%H%M)")"; }

build_base() {
  local ref="$REG/cuga-events:always-on-$(tag_of "$CUGA_AGENT_DIR")"
  echo "== base: $ref from $CUGA_AGENT_DIR"
  ( cd "$CUGA_AGENT_DIR/events/deploy" && IMAGE_REF="$ref" CUGA_CE_ADMIN=1 YES=1 \
      REGION="$BUILD_REGION" RESOURCE_GROUP_NAME="$BUILD_RG" CE_PROJECT_NAME="$BUILD_PROJECT" \
      REGISTRY_SECRET_NAME="$REGISTRY_SECRET" ./1_build_push_image.sh -y )
  echo "$ref" > "$HERE/.last_base"
  restore
}

build_layer() {
  local base="${BASE_IMAGE:-$(cat "$HERE/.last_base" 2>/dev/null || true)}"
  [[ -n "$base" ]] || { echo "no BASE_IMAGE and no .last_base: run '$0 base' first"; exit 1; }
  local image="${IMAGE:-$REG/cuga-always-on:$(tag_of "$REPO")}"
  local ex="$CUGA_AGENT_DIR/events/examples"
  for f in "$ex/rosters/always_on.yaml" "$ex/always_on/mcp_servers.yaml" "$ex/always_on/automations.yaml"; do
    [[ -f "$f" ]] || { echo "not found: $f (set CUGA_AGENT_DIR)"; exit 1; }
  done
  local stage; stage="$(mktemp -d -t cuga-always-on-XXXXXX)"
  trap 'rm -rf "$stage"; restore' RETURN
  mkdir -p "$stage/cuga-apps/mcp_servers" "$stage/cuga-apps/apps" "$stage/build/always_on" "$stage/roster"
  for d in __init__.py _core web knowledge repo_pulse geo finance; do
    rsync -a --exclude '__pycache__/' --exclude 'tests/' "$REPO/cuga-apps/mcp_servers/$d" "$stage/cuga-apps/mcp_servers/"
  done
  cp "$REPO/cuga-apps/apps/__init__.py" "$REPO/cuga-apps/apps/_ports.py" "$stage/cuga-apps/apps/"
  # `ibmcloud ce buildrun submit` has no --build-arg, so the base image is written into the staged copy
  sed "s|^ARG BASE=.*|ARG BASE=$base|" "$HERE/Dockerfile" > "$stage/build/always_on/Dockerfile"
  cp "$ex/rosters/always_on.yaml" "$ex/always_on/mcp_servers.yaml" "$ex/always_on/automations.yaml" "$stage/roster/"
  if find "$stage" \( -name '.env*' -o -name '*.key' -o -name '*.pem' -o -name '.channels.env' \) | grep -q .; then
    echo "ABORT: secret-looking file in build context"; exit 1
  fi
  ibmcloud target -r "$BUILD_REGION" -g "$BUILD_RG" -q >/dev/null
  ibmcloud ce project select --name "$BUILD_PROJECT" >/dev/null
  local name="cuga-always-on-$(date +%s)"
  echo "== layer: $image from $base (buildrun $name in $BUILD_PROJECT)"
  ibmcloud ce buildrun submit --name "$name" --source "$stage" \
    --strategy dockerfile --dockerfile build/always_on/Dockerfile --image "$image" \
    --registry-secret "$REGISTRY_SECRET" --size large --timeout 1800 --wait --wait-timeout 1800 \
    >"$stage.submit.log" 2>&1 || { echo "-- buildrun submit output:"; tail -15 "$stage.submit.log"; }
  rm -f "$stage.submit.log"
  local status
  status=$(ibmcloud ce buildrun get -n "$name" -o json 2>/dev/null | python3 -c 'import sys,json
d=json.load(sys.stdin); s=d.get("status")
if isinstance(s,dict):
    s=s.get("reason") or next((c.get("reason") for c in s.get("conditions",[]) if c.get("type")=="Succeeded"),"")
print(str(s or "unknown").lower())' 2>/dev/null || echo unknown)
  echo "buildrun $name: $status"
  if [[ "$status" != "succeeded" ]]; then ibmcloud ce buildrun logs -n "$name" | tail -40; exit 1; fi
  echo "$image" > "$HERE/.last_image"
  echo "Image: $image"
}

case "${1:-}" in
  base) build_base ;;
  layer) build_layer ;;
  all) build_base; build_layer ;;
  *) echo "usage: $0 base|layer|all"; exit 2 ;;
esac
