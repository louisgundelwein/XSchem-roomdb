#!/usr/bin/env bash
# Both repositories use this entry point and the same independent ROOM reader.
set -euo pipefail
suite=$(cd "$(dirname "$0")" && pwd)
work=$(realpath "${1:?build-regression output directory}")
python3 "$suite/freedraw.py" --room-prefix "$work/install/room" \
  --xschem-prefix "$work/install/xschem" \
  --room-tcl "$work/room-build/integrations/xschem_tcl/roomtcl.so" \
  --work-dir "$work/editor-results"
