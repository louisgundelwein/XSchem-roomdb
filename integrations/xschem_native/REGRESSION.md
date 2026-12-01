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

## Failure audit and ROOM persistence

The independent 2026-11-30 report found a shared `recent_files` race in both binaries. Build
scripts now compile `~/.xschem`, so each case's private HOME isolates both C clipboard paths
and Tcl configuration. A runtime guard refuses old builds with absolute shared configuration.
The `diff_amp.sym` pre_osdi directive uses `$USER_CONF_DIR/xschem_library/diff_amp.osdi`.
Both variants now expand it under their own case HOME; the existing case-directory fingerprint
normalization gives equivalent paths. No additional netlist content is normalized.

Lifecycle connectivity merges same-name net records but rejects duplicate points within a record
(the C++ probe) and across same-name records. Wire undo ignores only the exact redundant pair
`xschem.native.attributes=lab=<same label>` and `xschem.native.layer=0` on a two-point labelled
wire. Geometry, ids, labels, other properties and connectivity still compare exactly.

Export logs are retained and every error and exit code is checked. Two intentional fixtures
expect exit 10 with exact errors: the crossing reports `#net2 - #net1` shorted, and the foreign
terminal under a wire middle reports undriven `#net2`. The crossing also checks its exact open-net
warning. The exporter's inserted `lab=#net1` causes this ERC discrepancy in upstream and candidate;
this is a product limitation, not a demonstrated device-netlist or pin-connectivity change.
The latter fixture still runs its later pin refusal after the export check.

Nightly/manual corpus execution now also runs `corpus/room_save.py`, adapted from the existing
412-save reviewer harness. It imports every one of the exact 805 eligible identities, measures
ROOM nets, opens and saves the .room in a real editor, then reopens and saves it in a second
process. Net names, types and the terminal multiset must match before save, after save and after
reopen. Probe errors, timeouts and crashes fail. This does not claim arbitrary edit coverage.

`corpus/room-save-expected.json` freezes that reviewer's individual outcomes: 412 saves, 44
converter refusals and 349 editor refusals, with source report SHA256. It does not regenerate the
native-copy baseline. Every identity must execute and match its status and diagnostic, including
the offending instance, missing symbol or graph geometry. Only the lookup-path suffix, ROOM
filename and graph plotting contents are excluded from refusal comparison; complete raw output
is retained. Missing identities and unexpected successes fail just as unexpected failures do.
These refusals document unsupported product features, not successful ROOM persistence.

The original 1,015 native-copy identities remain checked upstream and candidate. All 7 mismatch
cases per binary in the independent report lacked netlist diffs; the report identifies corrupted
recent-file diagnostics, including context runs. No mismatch allowlist was added. The only explicit
native-copy exception remains the previously documented RON)tem input. Separate verification must
confirm isolation removes every unmatched outcome; implementation alone is not evidence of green.

Nightly/manual steps can run after an editor failure if the build succeeded, retaining both kinds
of evidence. Pull requests still run only the 39 editor cases and ROOM CTest.
