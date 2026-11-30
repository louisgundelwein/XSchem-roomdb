# Corpus gate review invariants

- Compare net and instance names exactly. Never infer generated-name provenance from spelling,
  parse labels to protect selected names, fold case, or rename any identifier.
- Native netlist lines stay literal, including whitespace, continuation lines, expressions,
  parameters, directives and comments. The sole omission is `** sym_path: ` provenance comments:
  Xschem may report a relative symbol path in the reference and an absolute one in the replay.
  This SPICE comment cannot change a connection; test its omission and retain raw netlists.
- Native Xschem decides reference completeness. Do not add a second property-language validator:
  native-accepted stray quotes caused 38 runner errors in the former label parser.
- Exercise all four native label forms (`lab = net1`, `lab= net1`, multiline `lab\n=\nnet1`,
  `lab=ne"t1"`) through check_case with a net1 -> net9 connection change. Every verdict must be
  export_mismatch; the unchanged pairs must pass. Also exercise instance renames and case changes.
- Once a reference completes, route failures remain eligible. Equal netlists with route-only pin
  disagreement remain export_mismatch, including recovered contexts. Harness errors always fail.
- Preserve every discovered identity and the 806 eligible identities. Freeze original baseline
  bytes in corpus-gate-baseline/frozen-2026-11-13; deliberate expectation changes require an
  identity-by-identity audit and retained full-run evidence. Native-copy must pass 806/806.
- Both routes enforce the same explicit runtime inventory before/after measurement. Missing or
  changed dependencies fail. Use disposable copies for tamper probes; never mutate pinned tools.

Assumption: the explicit runtime inventory covers the pinned headless path. New generator
programs and runtime package loads require explicit inventory updates. Endpoint hashes cannot
identify replace-and-restore mutations between checks. This gate does not prove visual fidelity,
ROOM internal semantics, native editing/save behavior, or safety of unknown-field preservation.
