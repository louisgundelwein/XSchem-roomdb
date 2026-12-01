# Direct ROOM prototype

Private, opt-in, Linux. Xschem opens a flat schematic cell from a `.room` file and edits it
freely: add, delete, move, rotate/flip, rename and copy instances, change symbols, add,
delete and move wires, edit labels, texts, lines, boxes, arcs and polygons, undo, then
save. Other views (layout etc.), other cells and fields Xschem does not know are kept.
The Room adapter README describes the save contract. Review 3 findings and fixes:
`review3/REVIEW.md`, `review3/FIXES.md` in the workspace.

`file.room` opens the sole schematic cell. With several, it selects `cell` when the file is
named `cell.schematic.room`; otherwise it refuses and lists cell names. Instances use the
ordinary external Xschem symbol search. Use a clean rcfile: the native binary refuses
startup if the legacy `integrations/room.tcl` is loaded. A `.room` that cannot be opened at
startup reports the error and leaves an empty `untitled.sch`; later failed opens keep the
current document.

## Object ids in Xschem

Every wire, line, box, arc, polygon, text and instance has a `room_id` field (only in ROOM
builds). Load fills it from the ROOM record. Each object Xschem creates (placement,
drawing, paste, copy, wire splitting, file merge) gets a fresh editor-local id
(`RX_LOCAL_ID` bit set), so copies never repeat an id. Moves, edits and reordering keep the
id. Memory undo copies it with the object. Disk undo files of a ROOM document keep the
loaded versions and write numbers with 17 digits, so undo restores them exactly; ordinary
`.sch` saves keep 16. Disk undo stores the ids in `undo<n>.room_ids` next to each undo file; if they cannot be restored exactly, saving is
refused until the document is reloaded. Save sends every object's id; the adapter maps
local ids to ROOM ids, so undo across saves restores the same ids. Cut and paste keeps ids
within one document session: the clipboard gets a sidecar `.clipboard.sch.room_ids`, and a
pasted object takes its clipboard id when no object in the drawing holds it (it was cut);
otherwise, or in another document, it gets a new id. If the sidecar cannot be written,
saving is refused until reload, as for disk undo. The adapter then restores what Xschem
did not show (other properties, newer-schema fields) for a returning id.

## Nets on save

Save first resolves net names the way the netlister does, so every wire carries the name
Xschem shows (the saved ROOM net name does not depend on a netlist run). It also stages each
instance's pin points with the instance and the net the netlister gave each pin: the adapter keeps a net's id and
signal type through the pins and wires it shares with the earlier net, never through points where
an old wire only ended, and stores pins that touch without a wire (`gnd.sym` on a device pin, two
device pins on one point) as a net, as Xschem connects them. Two named nets on one such point are
a short and refuse the save.

## Refused

Changing schematic properties (version header, G/K/V/S/E/F), Save As, new ROOM files,
JSON saves, read-only or hard-linked files, hierarchy, ROOM-local/embedded/generated
symbols, wires joining nets of different signal types, and anything the adapter cannot
reopen exactly. A refused save keeps the editor dirty and the file unchanged, prints the
reason, and with a display also shows it in a dialog. For Open, close and other flows that
ask "Save file?", a refused save counts as Cancel, so the edits stay. `xschem save` and
`xschem saveas` return a Tcl error.

## Build

Build separately from the baseline tools, in fresh directories:

```sh
P=/home/louis/Code/ihp-xschem-proto V=free
cmake -S "$P/Room" -B "$P/build/$V/room" \
  -DCMAKE_BUILD_TYPE=Release -DROOM_BOOTSTRAP_CAPNP=OFF -DCAPNP_ROOT=/usr \
  -DROOM_BUILD_PYTHON=OFF -DROOM_BUILD_XSCHEM_NATIVE=ON \
  -DCMAKE_INSTALL_PREFIX="$P/install/$V/room"
cmake --build "$P/build/$V/room" -j16 && cmake --install "$P/build/$V/room"
cp -a "$P/XSchem-roomdb/xschem-src" "$P/build/$V/xschem-src"
cd "$P/build/$V/xschem-src"
./configure --prefix="$P/install/$V/xschem" --user-conf-dir="$P/build/$V/user-conf"
make -j16 ROOM_PREFIX="$P/install/$V/room" && make install ROOM_PREFIX="$P/install/$V/room"
```

`ROOM_PREFIX` is a make command-line switch (the environment is ignored); without it no
ROOM header or library is used and the build preprocesses identically to upstream `d73ae80`.

## Checks

```sh
ctest --test-dir "$P/build/$V/room" --output-on-failure
python3 integrations/xschem_native/structural.py --root "$P" --variant $V
python3 integrations/xschem_native/demo.py --root "$P" --variant $V
python3 integrations/xschem_native/roundtrip.py --root "$P" --variant $V
python3 integrations/xschem_native/large.py --root "$P" --variant $V [--existing file.room ...]
python3 integrations/xschem_native/nets.py --root "$P" --variant $V
python3 integrations/xschem_native/freedraw.py --root "$P" --variant $V
integrations/xschem_native/isolation-check.sh "$P/build/$V/isolation"
```

The converter reads symbols, so the checks convert their fixtures with `XSCHEM_LIBRARY_PATH` set to
the library path their Xschem rcfile uses.

- `structural.py`: for each edit scenario on converted `cmos_inv` plus a layout view and a
  second cell, Xschem's SPICE netlist right before save must equal the netlist a new Xschem
  process writes from the saved file; layout and the other cell stay byte-identical in the
  raw message; ids stay unique and instances keep theirs (also through cut and paste). Also
  refusal flows: header edit, refused save then Open, Ctrl+S dialog, Save As, read-only file;
  an unreadable `.room` at startup.
- `large.py`: 1000 and 5000 resistors (2000 and 10000 wires) converted, opened, edited and
  saved twice in one session; the reopened netlist equals the one before the second save.
  `--existing` runs the same edit on given `.room` files (e.g. saved by earlier builds).
- `roundtrip.py`: for each fixture and bundled example, the netlist from the `.sch` equals the
  netlist from the same design opened as `.room` (anonymous `netN` renamed bijectively);
  designs ROOM refuses to open are listed with the reason.
- `demo.py`: original `.sch` versus direct ROOM netlist, a parameter edit with save and
  reopen, a refused header edit, exactly one changed object, no `.sch`/`.sym` files.
- `nets.py`: net ids and types through Xschem edits on `fixtures/two_rails.sch` (VDD power):
  a pin moved from VDD to OUT (also OUT ground), VDD deleted and its pin tied to OUT, a stub
  left on a pin, a stub on a pin of a VDD deleted earlier, another tool's net on a junction
  beside an unrelated edit; on `cmos_inv`, the saved name after joining D and `#net2` without
  netlisting, and a refused save after the clipboard id file could not be written.
- `freedraw.py`: edits checked without Xschem's ROOM reader: the `room_to_xschem` export's
  netlist must equal the editor's, and ROOM net names must group wires and connected pins like
  Xschem. Cases on
  `fixtures/star.sch` (a pin with three wires): stretch move, rotate, copy of a wired group,
  delete of a wired device, a T junction, a move that detaches a device from its wires; on
  `cmos_inv`: no reuse of deleted ids after reopen, a parameter edit (after a netlist run) and a
  disk undo changing no other record, `gnd.sym` placement, a stale save from a second editor;
  on `supplies.sch`: a converted schematic with `gnd.sym` and `vdd.sym`, supply symbols and device
  pins touching without wires, a label on a wired pin, a short of two labels on one pin (refused);
  on `pin_on_pin.sch`: a converted file holds its pin-to-pin nets and a plain save changes no
  net, a net lost with its label; on `two_rails.sch`: a refused power-ground join recovered by undo.
- `converted_save.py --results <corpus gate results>`: each eligible corpus schematic converted in
  place with the gate's library path, opened in Xschem as ROOM and saved without an edit: no ROOM
  net may change. Lists converter and open refusals and counts the nets of pins alone.
- `blockers.tcl` (run with `REVIEW_FILE`): undo after a saved move in both undo backends,
  and exact quotes, backslashes and braces.
- `isolation-check.sh`: every C source differing from `d73ae80` preprocesses identically
  without `XSCHEM_HAS_ROOM`, and the make flags match, also with `ROOM_PREFIX` only in the
  environment.
- `room_probe.cpp` is the helper the Python checks compile: it builds fixtures, prints hashes
  of everything outside schematic views plus schematic object ids, prints nets and decoded
  schematic objects, and sets net types, adds wire-less nets or sets shape properties as
  another tool would.

## CI placement

Public Xschem Actions checks ordinary-build isolation and Linux bundles.
Cross-repository native editor tests run in private ROOM Actions against
immutable ROOM and public Xschem revisions. The full public corpus runs
nightly or through the private workflow's pre-release dispatch.
