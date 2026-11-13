# Direct ROOM prototype

**Acceptance blocked by independent review R1–R4.** The implementation remains
unchanged. R3 requires a scope decision: a whole-view record list has no stable
object identity or explicit net model, so rebuilding the selected view cannot
safely preserve its unexposed data after arbitrary edits. See workspace
`prototype-review-round-1/{REVIEW,FIXES}.md`.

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

Independent validation commands (round 1 failed; these are not pass claims):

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

## Review invariants

The Room adapter README owns the detailed R1–R4 invariants. The editor review must
also demonstrate the following using a fresh prototype build and disposable data:

- Real library devices save/reopen with exact attributes and connectivity. Keep
  the ordinary CMOS R1 edit; a custom-symbol-only demonstration is insufficient.
- Malformed native metadata and unsupported magnification fail before clearing
  the drawing. Assert the prior binding, unsaved changes and undo still work.
- Preserve opaque object properties, view properties and explicit nets/terminals
  on no-op saves and real edits. The current `room_emit` record list carries
  neither stable object identifiers nor explicit net data. Do not repair this
  by matching list positions, geometry or mutable instance names after edits.
- Failed saves retain exact edits and original bytes; external revisions refuse
  with a visible error. The final revision-check/rename race remains a documented
  single-writer limitation.
- Retain the typed in-memory path and shared constructors. No `.sch`/`.sym` working
  copies, Tcl transport/overrides, legacy changes or hidden dependency in the
  disabled build. Use a syscall observer to cover transient file writes.

The existing demo also stops early on anonymous SPICE net numbering (N1). A future
fix must constrain renaming to actual anonymous node tokens with one consistent
bijection, retaining pin order, named nodes, directives and parameters. Never
ignore arbitrary token differences or remove the separate typed edit assertion.
Until that change is independently checked, the demo is not an end-to-end save
acceptance result. Preserve the original round-1 evidence.
