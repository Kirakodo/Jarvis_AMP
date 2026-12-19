#!/usr/bin/env bash
# Jarvis-Versionsnummer X.Y.N für einen Stand (Standard: HEAD, sonst erstes Argument, z. B. ein Commit).
# X.Y steht in der Datei version-basis.txt (von Hand erhöhen bei großen Schritten),
# N = Anzahl Commits seit der letzten Änderung an version-basis.txt (jeder Merge auf main zählt +1).
# Nur auf main ergibt das die echte Nummer. Für Testzweige den Abzweig von main nehmen (git merge-base), siehe android-app.yml.
# Braucht die ganze Git-Geschichte (actions/checkout mit fetch-depth: 0).
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
rev="${1:-HEAD}"
base="$(git show "${rev}:version-basis.txt" | tr -d '[:space:]')"
[[ "$base" =~ ^[0-9]+\.[0-9]+$ ]] || { echo "version-basis.txt muss X.Y sein, ist: '$base'" >&2; exit 1; }
since="$(git log -1 --format=%H "$rev" -- version-basis.txt)"
n="$(git rev-list --count "${since}..${rev}")"
echo "${base}.${n}"
