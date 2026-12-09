#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/bin"
for s in alpha beta gamma; do
  if [ -f "$ROOT/src/sample_$s.c" ]; then
    cc -O0 -g -o "$ROOT/bin/sample_$s" "$ROOT/src/sample_$s.c"
  fi
done
echo "built alpha beta gamma"
