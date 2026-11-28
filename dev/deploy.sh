#!/usr/bin/env bash
# Deploy HEAD to the Space. A deploy restarts the Space and its log starts again, so this
# saves the run log to space-logs/ first.
#
#   bash dev/deploy.sh "commit message for the Space"
set -euo pipefail
SPACE=olaservo/mcp-events-test-kitchen
message="${1:?give a commit message for the Space}"
cd "$(dirname "$0")/.."

mkdir -p space-logs
PYTHONUTF8=1 hf spaces logs "$SPACE" > "space-logs/$(date -u +%Y%m%dT%H%M%SZ).log"

out=$(mktemp -d)
git archive HEAD | tar -x -C "$out"
PYTHONUTF8=1 hf upload "$SPACE" "$out" . --repo-type space --commit-message "$message"
