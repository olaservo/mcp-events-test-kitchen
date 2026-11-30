#!/usr/bin/env bash
# Start the cooks for one scene on the Space, for a demo or a recording.
#
#   bash dev/scene.sh <scene> [room] [minutes]
#
# Scenes:
#   solo    one fast-agent cook, by push
#   duo     two fast-agent cooks in one room
#   crowd   four fast-agent cooks in one room
#   mixed   one fast-agent cook and one opencode cook in one room
#   poll    one fast-agent cook, by poll
#
# It prints the room's link, starts the cooks and returns. The cooks stop by themselves after
# the given minutes (default 8). fast-agent cooks run fast-agent-mcp $FAST_AGENT_RELEASE from
# PyPI, default 0.10.72. Set FAST_AGENT_CHECKOUT to run the push cooks from a fast-agent checkout
# instead. opencode cooks need opencode 2.4 or later, signed in to a provider that has
# $OPENCODE_MODEL. Set COOK_MODEL to change the model and SCENE_WORK to keep the cooks' logs and
# sessions somewhere other than the temp folder.

SITE="${KITCHEN_SITE:-https://olaservo-mcp-events-test-kitchen.hf.space}"
FAST_AGENT="${FAST_AGENT_CHECKOUT:-}"
RELEASED="${FAST_AGENT_RELEASE:-0.10.72}"
# GLM-5.3-Flash cooks talked to each other the most in testing. The opencode cook uses the same
# model through opencode's Hugging Face provider, which takes no provider suffix.
MODEL="${COOK_MODEL:-hf.zai-org/GLM-5.3-Flash:baseten}"
BARE="${MODEL#hf.}"
BARE="${BARE%%[:?]*}"
OPENCODE_MODEL="${OPENCODE_MODEL:-huggingface/$BARE}"

SCENE="${1:?scene: solo, duo, crowd, mixed or poll}"
ROOM="${2:-$SCENE-$((RANDOM % 90 + 10))}"
MINUTES="${3:-8}"
WORK="${SCENE_WORK:-${TMPDIR:-/tmp}/kitchen-scene-$ROOM}"
mkdir -p "$WORK"

cat > "$WORK/cook.yaml" <<EOF
default_model: $MODEL
logger:
  level: error
  type: console
mcp:
  servers:
    kitchen:
      url: $SITE/r/$ROOM/mcp
      transport: http
      protocol_mode: modern
      events:
        - name: diner.customer
          wake: true
        - name: kitchen.timer
          wake: true
        - name: town.happening
          wake: true
EOF
sed 's/^\( *\)wake: true$/&\n\1delivery: poll/' "$WORK/cook.yaml" > "$WORK/poll.yaml"
# The release does not ship the example, so take it from the release's tag.
curl -fsSL "https://raw.githubusercontent.com/evalstate/fast-agent/v$RELEASED/examples/mcp/events/event_loop.py" -o "$WORK/event_loop.py" || exit 1

NAMES=(A B C D)
COUNT=0

intro() {
  local total=$1 name=$2
  if ((total > 1)); then
    echo "Open the diner. You are Cook $name. $((total - 1)) other cook(s) share this kitchen and are woken by the same events."
  else
    echo "Open the diner."
  fi
}

fast_agent_cook() {
  local total=$1 name=${NAMES[$COUNT]}
  COUNT=$((COUNT + 1))
  mkdir -p "$WORK/$name"
  local run=(uv run --no-project --with "fast-agent-mcp==$RELEASED" python "$WORK/event_loop.py")
  if [[ -n "$FAST_AGENT" ]]; then
    run=(uv run --project "$FAST_AGENT" python "$FAST_AGENT/examples/mcp/events/event_loop.py")
  fi
  (cd "$WORK/$name" && PYTHONUTF8=1 timeout $((MINUTES * 60)) "${run[@]}" --config "$WORK/cook.yaml" --server kitchen --start "$(intro "$total" "$name")" --max-turns 200 > "$WORK/$name.log" 2>&1 &)
}

released_cook() {
  mkdir -p "$WORK/released"
  (cd "$WORK/released" && PYTHONUTF8=1 timeout $((MINUTES * 60)) uv run --no-project --with "fast-agent-mcp==$RELEASED" python "$WORK/event_loop.py" --config "$WORK/poll.yaml" --server kitchen --start "Open the diner." --max-turns 200 > "$WORK/released.log" 2>&1 &)
}

opencode_cook() {
  local total=$1 name=${NAMES[$COUNT]}
  COUNT=$((COUNT + 1))
  mkdir -p "$WORK/$name"
  cat > "$WORK/$name/opencode.json" <<EOF
{
  "\$schema": "https://opencode.ai/config.json",
  "mcp": {"kitchen": {"type": "remote", "url": "$SITE/r/$ROOM/mcp", "enabled": true}},
  "permission": {"*": "allow", "bash": "deny", "edit": "deny", "webfetch": "deny", "websearch": "deny", "external_directory": "deny"}
}
EOF
  # The automations expire by themselves, so the cook stops without anyone deleting them.
  (cd "$WORK/$name" && timeout 150 opencode run -m "$OPENCODE_MODEL" --title "Cook $name in $ROOM" "You are Cook $name at the diner behind the kitchen MCP server. $((total - 1)) other cook(s) share this kitchen and are woken by the same events. Do this now: 1) Create three automations with the automation create tool, one for each of the events diner.customer, kitchen.timer and town.happening on the server 'kitchen'. Each uses the trigger {type: 'event', server: 'kitchen', event: '<event name>'}, expires 'in $MINUTES minutes', and a prompt action that says: 'A kitchen event arrived. You are Cook $name. Follow the kitchen server instructions: look, cook what waiting customers ordered, serve what is ready, toss only what is burnt, and say what you are taking. Keep your reply to one sentence.' 2) Then call the kitchen look tool once and act on what you see. Do not use any other tools." > "$WORK/$name.log" 2>&1 &)
}

case "$SCENE" in
  solo) fast_agent_cook 1 ;;
  duo) fast_agent_cook 2; fast_agent_cook 2 ;;
  crowd) for _ in 1 2 3 4; do fast_agent_cook 4; done ;;
  mixed) fast_agent_cook 2; opencode_cook 2 ;;
  poll) released_cook ;;
  *) echo "unknown scene: $SCENE" >&2; exit 2 ;;
esac

echo "Watch:  $SITE/r/$ROOM"
echo "Cooks stop after $MINUTES minutes. Logs are in $WORK"
