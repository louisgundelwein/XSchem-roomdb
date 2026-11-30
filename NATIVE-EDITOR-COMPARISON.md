# Draft comparison: native ROOM editing

This branch is a prototype comparison, not an integration into the fork. Do not merge.
ROOM starts from prototype 88a8acde109396c1c0b563d86198174c52bff067; Xschem starts from
e242086bfdb665ebc9f6b151f53ff581f1b7146c. Publication adds counterpart pins and this note.

Target bases: ROOM c950936afe6ef952068ffe776a73c6a9e03c7c7c;
Xschem d73ae80f67689c979bc789c9d430f1e7490b6c87.
The ROOM comparison includes upstream/fork divergence (236 files before publication edits),
including unrelated removals. The Xschem comparison has 52 changed files before publication edits.
Those changes are visible for review, not accepted resolutions.

## Integration attempt

Applying the isolated native patch with `git apply --3way` to the ROOM fork reproduced
13 conflicted paths. The attempted application was preserved outside the checkout and discarded
from this publication branch. No conflict resolution is represented as complete.

| Path | Required resolution before an integrated PR |
| --- | --- |
| cmake/Tests.cmake | Retain fork tests; add native gates and supply missing xschem_pin_center prerequisite. |
| examples/xschem_to_room/main.cpp | Combine library-path input with existing LVS/generated-symbol options. |
| schema/design.capnp | Keep columns/rows defaults of 1 and Point stepA @5 / stepB @6; append ids without reusing fields. |
| schema/compact.capnp | Append shape ids without replacing fork packed streams or verbose extended-geometry handling. |
| src/compact_codec.cpp | Add stable ids across compact grouping/read order while retaining fork arrays, holes and end styles. Incoming code requires shape repetition APIs absent in fork. |
| src/compact_codec.h | Retain supportsCompactGeometry; narrow native id helpers independently of upstream streaming APIs. |
| src/database.cpp | Integrate safe publication and ROOMZ decoding with fork reader semantics. |
| src/file_summary.cpp | Integrate ROOMZ sniffing without copying undeclared hierarchy APIs. |
| src/serialization.cpp | Retain both complete Point vectors in verbose and compact instances; add ids and raw-patch writers. Do not import unrelated streaming/mapped-file dependencies. |
| src/serialization.h | Export only required patch writers; streaming visitor declarations require additional upstream APIs. |
| utils/xschem_importer.cpp | Preserve hierarchy resolution, generated symbols and fork net rebuilding while introducing verified native definitions. |
| utils/xschem_importer.h | Preserve existing options; reconcile explicit library path with symbolSearchPaths/environment semantics. |
| utils/xschem_io.cpp | Preserve fork hierarchy, bus/LVS connectivity, pin order, section G and existing converters while integrating native records/ids and refusal checks. |

The incoming native adapter also calls scalar instance-array and repeated-shape APIs not present
in the fork. Its path end names differ from beginExtension/endExtension/roundEnds in the fork.
Generated KLayout schemas and other readers must remain compatible with the fork wire format.
Copying the incoming codec or schema wholesale would violate these constraints.

## Required compatibility test

A focused old-fork-file round trip test remains outstanding, not passed or implemented here.
Generate a fixture with the target base schema, with nontrivial columns/rows and off-axis
stepA=(11,7), stepB=(-3,13). Load and save through both verbose and compact paths, reopen,
and assert counts and all four vector components, geometry, properties and converter outputs.
The existing compact_old_prototype test checks refusal of an older prototype id encoding;
it does not establish compatibility with the fork's Point representation.

## Independent validation handoff

No behavioral tests or build were run by the publisher on these final commits. Historical
prototype validation does not validate fork compatibility or this exact published pair.
Both workflows are high risk, stay draft, and must be independently run on their pinned pairs.
Use separate clones/build roots for each pair and inspect regression/commits.txt.

For EACH pair:

```bash
bash XSchem-roomdb/integrations/xschem_native/build-regression.sh "$PWD/Room" "$PWD/XSchem-roomdb" "$PWD/output"
bash XSchem-roomdb/integrations/xschem_native/run-regression.sh "$PWD/output"
ctest --test-dir output/room-build --output-on-failure
bash XSchem-roomdb/integrations/xschem_native/build-corpus-reference.sh "$PWD/XSchem-roomdb" "$PWD/output"
/usr/bin/python3 -I -S XSchem-roomdb/integrations/xschem_native/corpus/run.py --room-src "$PWD/Room" --xschem-src "$PWD/XSchem-roomdb" --build "$PWD/output" --sources "$PWD/public-sources"
```

Expect 39 editor cases; inspect all ROOM CTest results. Full corpus must enforce all 1,015
identities in both binaries and 805 eligible evidence fingerprints, plus 412 saved/reopened,
44 converter refusals and 349 editor refusals with exact per-identity diagnostics.
Run negative controls described in integrations/xschem_native/REGRESSION-AUDIT.md in Xschem.
Never regenerate expected outcomes merely to pass. Do not change desktop sysctls; unavailable
sandbox prerequisites must be reported. Preserve raw failure logs. No merge or main write.

Testing: Final-pair build, behavioral checks, compatibility test and independent review pending.
Risk: High (CI workflows, persistence, broad unresolved fork divergence).
Revert: Close the draft comparison PR; no target-branch change has been made.
