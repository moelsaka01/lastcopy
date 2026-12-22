#!/usr/bin/env bash
# Switches off the check for old quarantine folders. The proof still goes through, since it is about one scan only. The
# tests have to notice that the last copy is lost, also those that make random runs.
set -euo pipefail
work=$RUNNER_TEMP/blind
mkdir -p "$work"
cp -r planner/lastcopy "$work/lastcopy"
patch -d "$work/lastcopy" -p1 --fuzz=0 < broken/blind-to-quarantines.patch
rattle-run --proved --release --build-only -o "$work/program" "$work/lastcopy" > "$work/build.log" 2>&1 || {
  cat "$work/build.log"; exit 1; }
if python3 .github/quarantine_tests.py "$work/program" "$work/tests" '^(an_old|random_runs)' > "$work/tests.log" 2>&1; then
  echo "THE TESTS DIDN'T NOTICE"; exit 1
fi
grep -E '^(ok|FAILED|AssertionError)|passed' "$work/tests.log" | cut -c1-200
grep -q 'AssertionError: THE LAST COPY IS IN QUARANTINE' "$work/tests.log"
found=$(grep -c 'LAST COPIES ARE IN QUARANTINE$' "$work/tests.log" || true)
echo "random runs that noticed: $found of 8"
test "$found" -ge 4
