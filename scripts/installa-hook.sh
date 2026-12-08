#!/usr/bin/env bash
# Attiva gli hook versionati in `.githooks/` (pre-push: controlli da secondi). Si può rilanciare senza effetti.
set -euo pipefail
cd "$(dirname "$0")/.."
git config core.hooksPath .githooks
chmod +x .githooks/pre-push
echo "Hook attivo: core.hooksPath = $(git config core.hooksPath)"
