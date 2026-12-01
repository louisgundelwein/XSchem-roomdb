# Native ROOM editing comparison

The original prototype comparison exposed conflicts with the fork's schema, codecs, importer
and build. That conflict list is historical: the integrated counterpart now retains the fork's
Point stepA/stepB fields and adds object ids without replacing those vectors.

The integrated legacy-fork fixture checks columns=3, rows=2, placement=(17,-23),
stepA=(11,7), stepB=(-3,13) through verbose and compact saves. This establishes those array
fields for that fixture. It does not establish all historical geometry, properties, rotation,
mirroring or converter outputs. The old compact-prototype refusal test covers a different format.

## Validation contract

Use a clean build root for the exact pinned pair and retain regression/commits.txt:

```bash
bash XSchem-roomdb/integrations/xschem_native/build-regression.sh "$PWD/Room" "$PWD/XSchem-roomdb" "$PWD/output"
bash XSchem-roomdb/integrations/xschem_native/run-regression.sh "$PWD/output"
ctest --test-dir output/room-build --output-on-failure
bash XSchem-roomdb/integrations/xschem_native/build-corpus-reference.sh "$PWD/XSchem-roomdb" "$PWD/output"
/usr/bin/python3 -I -S XSchem-roomdb/integrations/xschem_native/corpus/run.py --room-src "$PWD/Room" --xschem-src "$PWD/XSchem-roomdb" --build "$PWD/output" --sources "$PWD/public-sources"
```

The public workflows establish ordinary-build isolation and packaging, not native editing.
Native acceptance requires the integrated pair's editor, ROOM and corpus results.
Expect 39 editor cases plus independent probe framing assertions. Full corpus retains all
1,015 identities, 805 eligible evidence fingerprints, 412 saves/reopens, 44 converter refusals
and 349 editor refusals with exact per-identity diagnostics. The original 806-eligible frozen
baseline remains unchanged; the runner documents and executes its one upstream exception.
Never regenerate expected outcomes merely to pass. The corpus sandbox exposes only explicit
runtime files, vetted public inputs and disposable writes. Missing prerequisites fail loudly.

Testing: Exact-pair behavioral and full-corpus acceptance require retained run evidence.
Risk: High (persistence and CI workflows).
Revert: Revert the relevant changes; these draft PRs do not change their target branches.
