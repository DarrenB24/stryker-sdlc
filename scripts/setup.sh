#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -x .venv/bin/python ]; then
  if command -v python3.12 >/dev/null; then
    WORKSPACE_PYTHON="$(command -v python3.12)"
  elif [ -x "$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3" ]; then
    WORKSPACE_PYTHON="$HOME/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
  else
    WORKSPACE_PYTHON="$(command -v python3)"
  fi
  "$WORKSPACE_PYTHON" -c 'import sys; assert sys.version_info >= (3,12), "Python 3.12 or newer is required"'
  "$WORKSPACE_PYTHON" -m venv .venv
fi
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-deps -e .
pnpm install --frozen-lockfile
pnpm exec puppeteer browsers install chrome-headless-shell
if [ ! -f .env ]; then cp .env.example .env; fi
if ! command -v soffice >/dev/null && [ ! -x /Applications/LibreOffice.app/Contents/MacOS/soffice ]; then
  if command -v brew >/dev/null; then
    brew install --cask libreoffice
  else
    echo 'Install LibreOffice and set SOFFICE_PATH in .env for Word/PDF export.'
  fi
fi
pnpm types
printf '\nSetup complete. Add the Azure OpenAI endpoint, key, and deployment names to .env, then run pnpm dev.\n'
