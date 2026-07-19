#!/usr/bin/env bash
# Blocks committing known-sensitive files by path/pattern, regardless of
# .gitignore state (catches `git add -f` too). This project mixes real
# financial data (statements, DuckDB files, real account seeds) with code
# meant to be public — see README.md and .gitignore for the full rationale.
set -euo pipefail

staged_files=$(git diff --cached --name-only --diff-filter=ACM)

if [ -z "$staged_files" ]; then
  exit 0
fi

# Pattern: description
patterns=(
  '\.duckdb$:DuckDB database file (real financial data)'
  '^data/:data/ directory (raw synced financial data)'
  '^journal/:journal/ directory (rendered ledger, derived from real data)'
  '^statements/:statements/ directory (real bank/card statement PDFs)'
  '^monarch-screens/:monarch-screens/ directory (real account screenshots)'
  '^docs/:docs/ directory (internal notes with real reconciliation figures)'
  'account_mapping\.csv$:real account mapping seed (not the .example template)'
  'opening_balances\.csv$:real opening balances seed (not the .example template)'
  '\.monarch_session\.json$:Monarch session credential file'
  '^\.env$:.env secrets file'
)

blocked=0
for entry in "${patterns[@]}"; do
  pattern="${entry%%:*}"
  reason="${entry#*:}"
  matches=$(echo "$staged_files" | grep -E "$pattern" || true)
  if [ -n "$matches" ]; then
    echo "BLOCKED: $reason"
    echo "$matches" | sed 's/^/  /'
    blocked=1
  fi
done

if [ "$blocked" -eq 1 ]; then
  echo ""
  echo "Commit blocked. If this file genuinely belongs in the repo, edit"
  echo ".lefthook/block-sensitive-files.sh to adjust the pattern."
  exit 1
fi
