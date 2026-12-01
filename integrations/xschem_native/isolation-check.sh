#!/usr/bin/env bash
# Prove an ordinary build (no ROOM_PREFIX) is unchanged: every C source differing from the
# upstream base preprocesses to identical output with XSCHEM_HAS_ROOM undefined.
# Usage: isolation-check.sh <output-dir> [commit]   (commit defaults to HEAD)
set -euo pipefail
out=${1:?output directory}
repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
base=${BASE:-78af8ac7b0f2c331e98914bfddc8592cf5bfc953}
commit=$(git -C "$repo" rev-parse --verify "${2:-HEAD}^{commit}")
mkdir -p "$out"
out=$(cd "$out" && pwd)
rm -f "$out"/*.i  # outputs of an earlier run would count as already compared
for side in base new; do
  rev=$base; [[ $side == new ]] && rev=$commit
  rm -rf "$out/$side"; mkdir -p "$out/$side"
  git -C "$repo" archive "$rev" xschem-src | tar -x -C "$out/$side"
  # Same prefix for both so generated config is identical.
  (cd "$out/$side/xschem-src" && unset ROOM_PREFIX && ./configure --prefix="$out/prefix" > "$out/$side-configure.log" 2>&1 &&
   make -C src expandlabel.h > "$out/$side-generate.log" 2>&1)
done
cflags=$(sed -n 's/^CFLAGS=//p' "$out/base/xschem-src/Makefile.conf")
status=0
for file in $(git -C "$repo" diff --name-only "$base" "$commit" -- xschem-src/src | grep -E '\.(c|h|inc)$'); do
  name=$(basename "$file")
  if [[ $name == *.c ]]; then
    for side in base new; do
      (cd "$out/$side/xschem-src/src" && gcc -E -P $cflags "$name" > "$out/$side-$name.i")
    done
    if cmp -s "$out/base-$name.i" "$out/new-$name.i"; then echo "identical: $file"
    else echo "DIFFERENT: $file"; diff "$out/base-$name.i" "$out/new-$name.i" | head -20; status=1; fi
  else
    echo "header/include (checked through the .c files): $file"
  fi
done
# Every .c including a changed header is covered: compare all sources.
checked=0
for c in "$out"/base/xschem-src/src/*.c; do
  name=$(basename "$c")
  [[ -f "$out/base-$name.i" ]] && continue
  for side in base new; do
    (cd "$out/$side/xschem-src/src" && gcc -E -P $cflags "$name" > "$out/$side-$name.i")
  done
  if ! cmp -s "$out/base-$name.i" "$out/new-$name.i"; then echo "DIFFERENT (via header): $name"; status=1; fi
  checked=$((checked + 1))
done
echo "compared via headers: $checked other C sources"
flags() { (cd "$out/$1/xschem-src/src" && make -pn | grep -E '^(CFLAGS|LDFLAGS) ' | sort); }
make_base=$(flags base); make_new=$(flags new)
[[ -n $make_base ]] || { echo "No make flags found"; exit 1; }
if [[ $make_base == "$make_new" ]]; then echo "identical: make CFLAGS/LDFLAGS without ROOM_PREFIX"
else echo "DIFFERENT: make flags"; status=1; fi
make_env=$(export ROOM_PREFIX=/nonexistent; flags new)
if [[ $make_base == "$make_env" ]]; then echo "identical: make CFLAGS/LDFLAGS with ROOM_PREFIX only in the environment"
else echo "DIFFERENT: ROOM_PREFIX in the environment changes make flags"; status=1; fi
[[ $status == 0 ]] && echo "ISOLATION OK: $commit vs $base" || echo "ISOLATION FAILED"
exit $status
