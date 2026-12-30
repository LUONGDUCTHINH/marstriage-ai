#!/bin/zsh
set -eu
cd "$(dirname "$0")/../.."
exec .venv/bin/python -I -B frontend/e1-offline/dual/app.py --open
