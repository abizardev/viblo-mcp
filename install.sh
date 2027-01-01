#!/usr/bin/env bash
set -euo pipefail
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
VIBLO_DIR="${VIBLO_DIR:-$HOME/viblo}"
MCP_DIR="${OPENCODE_MCP_DIR:-$HOME/.config/opencode/mcp/viblo}"
SKILL_DIR="${OPENCODE_SKILL_DIR:-$HOME/.config/opencode/skill/viblo}"

mkdir -p "$VIBLO_DIR/driver.v2" "$MCP_DIR"
cp "$REPO_DIR/helpers/vl.py" "$REPO_DIR/helpers/goultra.py" "$REPO_DIR/helpers/fase2.py" "$REPO_DIR/helpers/hcsolve.py" "$VIBLO_DIR/"
cp "$REPO_DIR/helpers/driver.v2/f4.py" "$VIBLO_DIR/driver.v2/"
if [ ! -f "$VIBLO_DIR/accounts.py" ]; then
  if [ -f "$REPO_DIR/helpers/accounts.py" ]; then
    cp "$REPO_DIR/helpers/accounts.py" "$VIBLO_DIR/accounts.py"
  else
    cp "$REPO_DIR/helpers/accounts.example.py" "$VIBLO_DIR/accounts.py"
  fi
  echo "Created $VIBLO_DIR/accounts.py."
fi
cp "$REPO_DIR/mcp/viblo/server.py" "$REPO_DIR/mcp/viblo/generation.py" "$REPO_DIR/mcp/viblo/hcaptcha.py" "$MCP_DIR/"
mkdir -p "$SKILL_DIR"
cp "$REPO_DIR/skill/viblo/SKILL.md" "$SKILL_DIR/SKILL.md"
ln -sf SKILL.md "$SKILL_DIR/viblo.md"
chmod +x "$MCP_DIR/server.py"
echo "Installed MCP to $MCP_DIR, skill to $SKILL_DIR, and helpers to $VIBLO_DIR"
echo "Next: pip install -r $REPO_DIR/requirements.txt"
echo "Then add the viblo server to ~/.config/opencode/opencode.json (see README)."
