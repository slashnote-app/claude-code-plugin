#!/bin/bash
# SessionStart hook — show project context and available note count
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MCP_BASE_URL="${MCP_BASE_URL:-http://127.0.0.1:51423}"

# Source git utilities
source "$SCRIPT_DIR/../scripts/git-context.sh"

# Collect git context
branch=$(get_git_branch)
project=$(get_project_name)
stats=$(curl -s -f --connect-timeout 2 --max-time 3 "$MCP_BASE_URL/stats" 2>/dev/null) || stats=""
python3 - "$project" "$branch" "$stats" <<'PYTHON'
import json
import sys

project, branch, stats = sys.argv[1:]
message = f"[SlashNote] {project} @ {branch}"
try:
    count = json.loads(stats)["totalNotes"]
    if type(count) is int and count > 0:
        message += f" | SlashNote: {count} notes"
except (ValueError, KeyError, TypeError):
    pass
print(json.dumps({"systemMessage": message}))
PYTHON
