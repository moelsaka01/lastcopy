#!/usr/bin/env bash
# Searches the source for anything that could change a file, outside the few places that may. The tests check the
# same against the system calls that the program really makes.
set -euo pipefail
cd planner/lastcopy/src
strip() { grep -hvE '^ *//|^#!\[targets' "$@"; }
count() { grep -cE "$1" <<< "$2" || true; }
expect() { # WHAT WANTED FOUND
  echo "$1: $3"
  test "$2" = "$3"
}

reading=$(strip main.rt scan.rt scan/report.rt)
moving=$(strip quarantine.rt)
changes='\b(remove_|unlink|rmdir|truncate|set_len|hard_link|fs::copy|io::copy|fs::write|fs::rename|File::|chown|chmod|set_permissions|symlink\(|raw::|intrinsics|unsafe)'
expect "lines that could delete, copy or overwrite" 0 "$(count "$changes" "$reading$moving")"
expect "lines outside quarantine.rt that could change a file" 0 \
  "$(count '\b(rename_|rename\(|renameat|create|write\((true|&|to_|p)|append\(|linux::|DirBuilder)' "$reading")"
expect "raw system calls" 1 "$(count 'linux::' "$(grep -v '^use ' <<< "$moving")")"
expect "renames, all of which refuse to overwrite" 1 "$(count 'linux::renameat2\(.*, RENAME_NOREPLACE\);' "$moving")"
expect "definitions of that flag as 1" 1 "$(count '^const RENAME_NOREPLACE: u32 = 1;' "$moving")"
expect "calls to rename_new (in, undo and back)" 3 "$(count '[^n] rename_new\(' "$moving")"
expect "places that open a file to write" 1 "$(count '\.write\(true\)' "$moving")"
expect "of those, places that only make a new one" 1 "$(count '\.write\(true\)\.create_new\(true\)' "$moving")"
expect "calls to move_out" 1 "$(count 'quarantine::move_out\(' "$reading")"
expect "calls to move_out inside quarantine.rt" 0 "$(count '(^| )move_out\(' "$(grep -v 'pub fn move_out' <<< "$moving")")"
