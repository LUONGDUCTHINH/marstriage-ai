#!/bin/zsh
set -eu
cd "${0:A:h}"
umask 077
if (( $# == 0 )); then
  folder="$HOME/MARSTRIAGE-Backups"
  mkdir -p "$folder"
  file="$folder/reviews-$(date +%Y%m%d-%H%M%S).zip"
  ./runtime/bin/python3.13 -IB frontend/e1-offline/local/backup.py backup "$file"
  print -r -- "$file"
else
  exec ./runtime/bin/python3.13 -IB frontend/e1-offline/local/backup.py "$@"
fi
