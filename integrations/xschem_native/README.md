# Native ROOM editor (Linux)

Build Xschem with `make ROOM_PREFIX=<installed ROOM prefix>` to open and edit flat
ROOM schematics directly. Ordinary builds do not use ROOM. The counterpart must
include the native adapter. Cross-repository editor tests run in the private
ROOM repository against immutable ROOM and public Xschem revisions. Public
Xschem CI verifies ordinary-build isolation and Linux bundles.

Instances, wires, labels and graphics retain object identities through editing,
copy, cut, paste, undo and save. A failed save reports an error, keeps the file
unchanged and leaves edits available for correction. Unsupported hierarchy and
embedded/generated symbols are refused.

## Verification

```sh
bash integrations/xschem_native/build-regression.sh /path/to/Room "$PWD" /tmp/editor-build
bash integrations/xschem_native/run-regression.sh /tmp/editor-build
ctest --test-dir /tmp/editor-build/room-build --output-on-failure
bash integrations/xschem_native/isolation-check.sh /tmp/editor-isolation
```

The real editor checks creation, editing, save/reopen, disk undo, concurrent
stale saves, refusal recovery, pin-only nets and connectivity. They inspect
ROOM through an independent reader and converter. Every run uses a private
HOME, temporary directory and X server. `structural.py` supplies the process
runner and additional object identity/refusal checks.

The isolation check compares preprocessed ordinary-build sources and flags
with the base revision. CI also builds and packages ordinary Linux bundles.
