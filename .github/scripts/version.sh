#!/usr/bin/env bash
# Jarvis-Versionsnummer X.Y.N für den aktuellen Commit.
# X.Y steht in der Datei VERSION (von Hand erhöhen bei großen Schritten),
# N = Anzahl Commits seit der letzten Änderung an VERSION (jeder Merge auf main zählt +1).
# Braucht die ganze Git-Geschichte (actions/checkout mit fetch-depth: 0).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
base="$(tr -d '[:space:]' < VERSION)"
[[ "$base" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "VERSION muss X.Y sein, ist: '$base'" >&2; exit 1; }
since="$(git log -1 --format=%H -- VERSION)"
n="$(git rev-list --count "${since}..HEAD")"
echo "${base}.${n}"
