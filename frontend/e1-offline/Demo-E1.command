#!/bin/zsh
set -eu
cd "$(dirname "$0")/../.."
exec .venv/bin/python -I -B frontend/e1-offline/local/server.py --demo --open
