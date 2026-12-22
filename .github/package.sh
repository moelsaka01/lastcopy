#!/usr/bin/env bash
# Packs the program that was proved and tested, for a release.   package.sh PROGRAM NEW_FOLDER
# It builds nothing: the program in the archive is the same file that the tests ran.
set -euo pipefail
program=$(realpath "$1") out=$2 name=lastcopy-x86_64-linux
root=$(cd "$(dirname "$0")/.." && pwd)

# It has to run on any Linux, without a library or a loader from that system.
if readelf -l "$program" | grep -q INTERP || readelf -d "$program" | grep -q NEEDED; then
  echo "the program isn't static"; exit 1
fi

mkdir -p "$out/$name/rattle"
install -m 755 "$program" "$out/$name/lastcopy"
install -m 644 "$root"/{LICENSE,NOTICE,README.md,CLAIM.md,CHANGELOG.md} "$out/$name"
# The program holds parts of Rattle's library, and of the work that it adapts. These are their notices.
cp -r "$RATTLE_HOME/notices/rattle/." "$out/$name/rattle"
test -s "$out/$name/rattle/NOTICE"

cd "$out"
tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --mode=u+w,go-w -c "$name" | gzip -n9 > "$name.tar.gz"
sha256sum "$name.tar.gz" > SHA256SUMS

# Unpack it as a user would, and run it.
mkdir try
sha256sum -c SHA256SUMS
tar xzf "$name.tar.gz" -C try
cmp "$program" "try/$name/lastcopy"
"try/$name/lastcopy" --self-test
tar tzvf "$name.tar.gz" | sort -k3 -n -r | sed -n 1,12p
echo "files in it: $(tar tzf "$name.tar.gz" | grep -vc '/$')"
echo "the archive: $(stat -c %s "$name.tar.gz") bytes, $(cut -c1-64 SHA256SUMS)"
echo "the program: $(stat -c %s "$program") bytes, $(sha256sum "$program" | cut -c1-64)"
