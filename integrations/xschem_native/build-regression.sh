#!/usr/bin/env bash
# Build the two explicit checkouts into a disposable output directory. Does not run tests.
set -euo pipefail
room=$(realpath "${1:?ROOM checkout}")
xschem=$(realpath "${2:?Xschem checkout}")
work=$(realpath -m "${3:?new output directory}")
mkdir "$work"
cmake -S "$room" -B "$work/room-build" -DCMAKE_BUILD_TYPE=Release \
  -DROOM_BOOTSTRAP_CAPNP=OFF -DCAPNP_ROOT=/usr -DROOM_BUILD_PYTHON=OFF \
  -DROOM_BUILD_XSCHEM_NATIVE=ON -DROOM_BUILD_XSCHEM_TCL=ON \
  -DCMAKE_INSTALL_PREFIX="$work/install/room"
cmake --build "$work/room-build" -j"${JOBS:-2}"
cmake --install "$work/room-build"
cp -a "$xschem/xschem-src" "$work/xschem-src"
(cd "$work/xschem-src"
 ./configure --prefix="$work/install/xschem" --user-conf-dir="$work/user-conf"
 make -j"${JOBS:-2}" ROOM_PREFIX="$work/install/room"
 make install ROOM_PREFIX="$work/install/room")
printf 'ROOM %s\nXschem %s\n' "$(git -C "$room" rev-parse HEAD)" "$(git -C "$xschem" rev-parse HEAD)" > "$work/commits.txt"
