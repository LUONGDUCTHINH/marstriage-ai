#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
launch_args=(--open)
if [[ "${1:-}" == "--no-browser" ]]; then
  shift
  launch_args=()
fi
exec ./runtime/bin/python3.13 -IB frontend/e1-offline/local/server.py "${launch_args[@]}" "$@"
