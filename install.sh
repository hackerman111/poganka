#!/usr/bin/env bash
set -euo pipefail

FORCE=0
if [[ "${1:-}" == "--force" ]]; then
  FORCE=1
  shift
fi

TARGET="${1:-}"
if [[ -z "$TARGET" ]]; then
  echo "Usage: ./install.sh [--force] <target-repo-dir>" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$TARGET"
TARGET_ABS="$(cd "$TARGET" && pwd)"

echo "Installing Poganka into: $TARGET_ABS"

# Copy runtime directories cleanly (excluding __pycache__)
tar --exclude='__pycache__' --exclude='*.pyc' -C "$SCRIPT_DIR" -cf - \
  .agents .claude .codex | tar -C "$TARGET_ABS" -xf -

for doc in AGENTS.md CLAUDE.md; do
  if [[ -f "$TARGET_ABS/$doc" && "$FORCE" -ne 1 ]]; then
    echo "Skipping existing $TARGET_ABS/$doc (pass --force to overwrite)"
  else
    cp "$SCRIPT_DIR/$doc" "$TARGET_ABS/$doc"
    echo "Installed $TARGET_ABS/$doc"
  fi
done

echo "Done. Consider adding 'poganka_runs/' and 'scratch/' to $TARGET_ABS/.gitignore."
