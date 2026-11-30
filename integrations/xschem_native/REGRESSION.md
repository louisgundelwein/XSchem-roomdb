# Shared editor regression suite

Both repositories run this Xschem-owned suite on Linux. No installed PDK, user configuration,
workspace scripts, personal token, or sibling-folder name is needed.

Build (does not execute tests):

```sh
bash "$XSCHEM/integrations/xschem_native/build-regression.sh" "$ROOM" "$XSCHEM" "$OUTPUT"
```

Separate tester:

```sh
bash "$XSCHEM/integrations/xschem_native/run-regression.sh" "$OUTPUT"
ctest --test-dir "$OUTPUT/room-build" --output-on-failure
bash "$XSCHEM/integrations/xschem_native/build-corpus-reference.sh" "$XSCHEM" "$OUTPUT"
/usr/bin/python3 -I -S "$XSCHEM/integrations/xschem_native/corpus/run.py" \
  --room-src "$ROOM" --xschem-src "$XSCHEM" --build "$OUTPUT" --sources "$SOURCES"
```

Use absolute paths, a new OUTPUT directory outside /tmp, and a disposable SOURCES directory.
Install Ubuntu dependencies with `install-ci-deps.sh`. The corpus fetch reads public Git remotes;
it never writes to them. Reruns need a fresh OUTPUT. Keep logs and all output directories.

The 36 existing real-editor cases remain, plus three lifecycle checks. Every editor session
uses Tcl public actions under Xvfb. A new process reopens saved ROOM documents. `room_probe`
reads ROOM through its C++ API independently of the editor bridge; fixed fixture expectations
check values and exact terminal sets. Export/netlist comparisons are additional evidence.
The probe rejects duplicate terminal points and object dictionaries reject duplicate ids.

Creation exercises the existing Tcl Save as ROOM callback, automating only its filename dialog.
Native `xschem saveas` intentionally refuses ROOM creation. The extension must come from the
same ROOM build as the native adapter. Deletion checks remove a wire or device, save, undo across
save and save again; exact objects and nets must return. The refusal check pauses the editor
while Python verifies unchanged file bytes, then removes the short and saves the retained edit.

The complete public corpus uses the existing native-copy harness, pinned public-source manifest,
Tcl pin dumps and original frozen baseline. Each of 1,015 discovered inputs has an explicit
expected status (including empty, wrong format and missing-symbol references); missing inputs,
changed statuses, timeouts, crashes and harness errors fail. Every expected exception is still
executed and appears in results. The one later upstream failure, `transmission_gate_tb_RON)tem.sch`,
is explicitly expected to be `incomplete_reference`, not silently skipped. Its original baseline
entry remains untouched. Fixing it requires changing the explicit exception after review.
Both the immutable upstream binary (without ROOM) and candidate (with ROOM) run the full gate;
their eligible netlist and pin fingerprints must also match each other. This corpus gate checks
native behavior, not every corpus file's edit/save route; the editor suite checks that route.

## Commit dependency order

1. Xschem shared suite, no cross-repository pin.
2. ROOM workflow pins that Xschem suite commit, testing candidate ROOM.
3. Xschem workflow pins the ROOM workflow commit, testing candidate Xschem.

There is no circular pin: the earlier Xschem suite already has every script ROOM needs. Later
suite changes require deliberately updating ROOM's pin. Workflow runs record both commit ids.
PR jobs use the candidate checkout plus immutable counterpart; schedules and manual pre-release
runs use exactly the same suite and additionally run the public corpus. Existing build workflows
remain separate. Never treat green packaging jobs as a replacement for these regression jobs.

Implementation has not executed these tests. Independent validation is required before release.
