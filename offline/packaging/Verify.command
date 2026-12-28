#!/bin/zsh
set -eu
cd "${0:A:h}"
exec ./runtime/bin/python3.13 -IB verify_install.py
