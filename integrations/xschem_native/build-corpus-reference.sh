#!/usr/bin/env bash
# Immutable upstream control, built without ROOM. No checkout or tracked source is changed.
set -euo pipefail
repo=$(realpath "${1:?Xschem checkout}")
work=$(realpath "${2:?build output}")
reference=d73ae80f67689c979bc789c9d430f1e7490b6c87
mkdir "$work/upstream-src"
git -C "$repo" archive "$reference" xschem-src | tar -x -C "$work/upstream-src"
(cd "$work/upstream-src/xschem-src"
 ./configure --prefix="$work/install/upstream" --user-conf-dir="$work/upstream-conf"
 make -j"${JOBS:-2}"
 make install)
