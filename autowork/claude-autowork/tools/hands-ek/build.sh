#!/bin/bash
# Build hands-ek (EventKit reader for Reminders) into tools/hands-ek/bin, with the Info.plist that carries the
# Reminders usage text embedded, and sign it ad hoc so macOS remembers the access it was given.
# Run once after a change to hands-ek.swift, then `hands-ek auth` once (macOS asks to allow access to Reminders).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="${HANDS_EK:-$here/bin/hands-ek}"
mkdir -p "$(dirname "$out")"
swiftc -O -o "$out" "$here/hands-ek.swift" -Xlinker -sectcreate -Xlinker __TEXT -Xlinker __info_plist -Xlinker "$here/Info.plist"
codesign -s - -f -i com.hllqk.hands-ek "$out"
echo "built $out"
