#!/usr/bin/env bash
# Applies one patch to a copy of the planner, runs the broken program, and checks that its proof is refused
# at exactly the expected goals and for no other reason.
#   broken.sh NAME EXIT_STATUS GOAL...
set -euo pipefail
name=$1 expected=$2
shift 2
work=$RUNNER_TEMP/broken/$name
root=$(pwd)
mkdir -p "$work"
cp -r planner/lastcopy "$work/lastcopy"
(cd "$work" && patch -E -p1 < "$root/broken/$name.patch")
for clause in 'ensures safe' 'ensures useful'; do
  cmp <(grep -A2 "$clause" planner/lastcopy/src/main.rt) <(grep -A2 "$clause" "$work/lastcopy/src/main.rt")
done
cmp <(sed '/Used between/,$d' planner/lastcopy/specs/Lib.antt) <(sed '/Used between/,$d' "$work/lastcopy/specs/Lib.antt")
echo "The public claim is the same text."

status=0
rattle-run --unproved "$work/lastcopy" -- --self-test || status=$?
echo "The broken program exits with $status (expected $expected)."
test "$status" = "$expected"

log=$work/proof.log
if rattle-run --proved --build-only --threads "$(nproc)" "$work/lastcopy" > "$log" 2>&1; then
  echo "THE BROKEN PLANNER WAS PROVED"
  exit 1
fi
cat "$log"
found=$(grep -oE '^    goal [^,]+' "$log" | sed 's/^    goal //' | sort | tr '\n' ' ')
wanted=$(printf '%s\n' "$@" | sort | tr '\n' ' ')
echo "Open goals: $found"
test "$found" = "$wanted"
grep -qx 'found 1 error' "$log"
