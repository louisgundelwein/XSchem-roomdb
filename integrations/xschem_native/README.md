# Direct ROOM prototype

Private, opt-in, Linux Phase 1. The legacy `integrations/room.tcl` is unchanged.
Use a clean rcfile: the native binary refuses startup if legacy ROOM Tcl is loaded.

`file.room` opens the sole schematic cell. With multiple schematics it selects
`cell` when the file is named `cell.schematic.room`; otherwise it refuses and lists
cell names. The C API also accepts an explicit cell name. There is no filename
selector syntax. Instances use the ordinary external Xschem symbol search.
Hierarchy, ROOM-local symbols, generators, embedded symbols, Save As and creating
ROOM documents are refused. JSON ROOM opens by content but cannot be saved.

The view enters Xschem through the same constructors and finalization used by its
text reader. Save captures typed values from `xctx`; neither path uses text
schematic transport, `load_data`, temporary symbol files or Tcl command overrides.
Disk undo is Xschem's normal undo format and is not the document backend.

Build separately from the baseline tools:

```sh
P=/home/louis/Code/ihp-xschem-proto
cmake -S "$P/Room" -B "$P/build/prototype/room" \
  -DCMAKE_BUILD_TYPE=Release -DROOM_BOOTSTRAP_CAPNP=OFF -DCAPNP_ROOT=/usr \
  -DROOM_BUILD_PYTHON=OFF -DROOM_BUILD_XSCHEM_NATIVE=ON \
  -DCMAKE_INSTALL_PREFIX="$P/install/prototype/room"
cmake --build "$P/build/prototype/room" -j16
cmake --install "$P/build/prototype/room"
# For a fresh build directory; never overwrite the corpus baseline copy.
cp -a "$P/XSchem-roomdb/xschem-src" "$P/build/prototype/xschem-src"
cd "$P/build/prototype/xschem-src"
./configure --prefix="$P/install/prototype/xschem" \
  --user-conf-dir="$P/build/prototype/user-conf"
make -j16 ROOM_PREFIX="$P/install/prototype/room"
make install ROOM_PREFIX="$P/install/prototype/room"
```

`ROOM_PREFIX` is a make-time switch. Use separate build copies for enabled and
ordinary builds; changing it does not invalidate existing object files.
Without `ROOM_PREFIX`, no ROOM headers or libraries are needed.

Independent validation (the builder has only compiled, not run these checks):

```sh
ctest --test-dir "$P/build/prototype/room" -R '^xschem_native$' --output-on-failure
python3 "$P/XSchem-roomdb/integrations/xschem_native/demo.py" --root "$P"
```

The C++ test compares typed C callbacks with parsed text export for the ROOM
bundled example and four fixtures copied unchanged from Room PR #2. It also
checks edit/save/reopen, layout and another cell, an unknown Cap'n Proto field,
a stale revision, and a real write failure injected through `RLIMIT_FSIZE`.
The demo compares SPICE from original `cmos_inv.sch` with direct ROOM loading,
changes `R1.value` through Xschem's Tcl command interface and reopens the ROOM file.
It compares all typed objects before/after, normalizing empty optional globals and
wire/line endpoint order, and checks final file listings for new `.sch`/`.sym` files.
An independent reviewer should additionally monitor filesystem writes to catch
transient files and check negative open/save cases and both undo backends.
