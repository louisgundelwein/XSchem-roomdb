"""Acceptance gate: every pinned public Xschem schematic through a ROOM route, judged by native Xschem.

For each discovered schematic, native Xschem writes the reference netlist (and a pin-to-net dump).
A route takes the schematic through ROOM back to something Xschem opens; native Xschem netlists
that too, and the two native netlists must be exactly equal. Every case ends in exactly one status,
and the statuses and mismatch evidence must equal the checked-in baseline case by case.

    python3 -I -S corpus_gate.py --config gate-config.json [--route room-convert] [--update-baseline]

Exit codes: 0 gate passed, 1 gate failed, 2 missing or wrong prerequisites.
"""
import argparse
from functools import cache
import runpy
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
import datetime
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
from typing import Callable

HERE = Path(__file__).resolve().parent
sandbox_command = runpy.run_path(str(HERE / "sandbox.py"))["command"]
DEFAULT_MANIFEST = HERE / "public-corpus.json"
DEFAULT_BASELINE_DIR = HERE / "corpus-gate-baseline"
DEFAULT_TOOL_LOCK = HERE / "corpus-gate-tools.json"

# Statuses where the input cannot serve as an electrical reference. They leave the denominator.
EXCLUDED = {"empty", "other_format", "incomplete_reference", "inconsistent_reference"}
# Passing statuses. `pass_in_context` needs a documented project context (see manifest "contexts").
PASSING = {"pass", "pass_in_context"}
# Eligible but failing: a known mismatch is allowed only when the baseline lists that exact case.
KNOWN_FAILURES = {"route_error", "roundtrip_crash", "export_mismatch"}
# A harness error (timeout, crash, unreadable evidence) is never accepted, not even by a baseline.
HARNESS_ERROR = "test_error"
STATUSES = EXCLUDED | PASSING | KNOWN_FAILURES | {HARNESS_ERROR}

# Native messages that make a netlist incomplete as a reference.
NATIVE_FAILURE_MARKERS = ["Symbol not found", "Error:", "SKIP RECORD", "SKIPPING |", "not found",
                          "Nonisolated USER_CONF_DIR", "invalid command name", "couldn't execute", "Unsupported generator", "Empty generated"]


class PrerequisiteError(Exception):
    """A missing or wrong input. The gate stops before measuring anything."""


class ToolDied(Exception):
    """A tool ended by a signal: it measured nothing."""

    def __init__(self, tool: str, returncode: int, log: Path):
        super().__init__(f"{tool} died (exit {returncode}), see {log}")
        self.returncode = returncode

    @property
    def crashed(self) -> bool:
        """The tool crashed by itself (SIGSEGV, SIGABRT), unlike being killed from outside."""
        return self.returncode in (-11, -6, 139, 134)


@dataclass(frozen=True)
class Tools:
    sources: Path       # root holding the pinned checkouts
    xschem: Path        # native Xschem binary
    sharedir: Path      # its XSCHEM_SHAREDIR (system xschemrc and library)
    room_build: Path    # build folder with the ROOM tools a route uses
    timeout: int
    checkouts: tuple[str, ...] = ()


@dataclass
class Native:
    """One native Xschem netlisting run."""
    complete: bool
    netlist: list[str]
    pins: list[tuple]
    report: dict


@dataclass
class RouteResult:
    """What a route hands back to the gate. `open_path` is the file native Xschem netlists for the
    roundtrip; the gate shows it at the original file's path inside the sandbox, so "./x.sym" and
    project settings resolve exactly as for the original. `libraries` is the library path it may
    use, in order. `ok=False` means the route itself failed."""
    ok: bool
    diagnostics: list[str]
    open_path: Path | None = None
    libraries: list[Path] = field(default_factory=list)


# --- tool invocation -------------------------------------------------------------------------

def sandboxed(tools: Tools, command: list[str], cwd: Path, env: dict, log: Path,
              overlay: tuple[Path, Path] | None = None) -> subprocess.CompletedProcess:
    """Run a tool without network, with the pinned sources read-only and a private /tmp (Xschem
    names its temp dirs from a time-seeded random, so parallel runs would collide), and keep its
    output as evidence. `overlay` (file, at) shows `file` at path `at` inside the sandbox."""
    tmp = log.with_suffix(".tmp")
    tmp.mkdir(exist_ok=True)
    wrapped = sandbox_command(command, sandbox_runtime(tools), tools.sources,
                              [tools.sharedir, Path(command[0]), HERE / 'native_pin_dump.tcl',
                               HERE / 'materialize_symbols.tcl'], log.parent, cwd, overlay, checkouts=tools.checkouts)
    # clearenv in bubblewrap also removes inherited credentials; forward only this explicit env.
    position = wrapped.index("--clearenv") + 1
    wrapped[position:position] = [item for key, value in env.items() for item in ('--setenv', key, value)]
    result = subprocess.run(wrapped, env=env, text=True, capture_output=True, timeout=tools.timeout,
                            errors="replace")
    log.write_text(result.stdout + result.stderr)
    # A tool killed by a signal measured nothing. Never read that as a result.
    if result.returncode < 0 or result.returncode >= 128:
        raise ToolDied(Path(command[0]).name, result.returncode, log)
    return result


def base_env(home: Path) -> dict:
    home.mkdir(parents=True, exist_ok=True)
    return {"PATH": "/usr/bin", "LC_ALL": "C", "TZ": "UTC", "HOME": str(home)}


# --- native Xschem ---------------------------------------------------------------------------

def project_rc(source: Path, sources: Path) -> Path | None:
    """The design project's own xschemrc, searched from the schematic up to its checkout root."""
    if not source.is_relative_to(sources):
        return None
    checkout = sources / source.relative_to(sources).parts[0]
    for folder in [source.parent, *source.parent.parents]:
        if (folder / "xschemrc").is_file():
            return folder / "xschemrc"
        if folder == checkout:
            return None
    return None


def symbol_paths(source: Path, checkout: Path, libraries: list[Path]) -> list[Path]:
    """Library order for the reference: source folder, checkout, every folder with symbols in the
    checkout, then the pinned shared libraries."""
    paths = [source.parent, checkout, *sorted({p.parent for p in checkout.rglob("*.sym")}), *libraries]
    return list(dict.fromkeys(paths))


def native(tools: Tools, source: Path, output: Path, tag: str, paths: list[Path], *,
           context: Path | None = None, materialize: bool = False, hooks: list[Path] = (),
           content: Path | None = None) -> Native:
    """Netlist `source` with native Xschem. `context` replays that file's project rcfile and
    working folder, while symbols come only from `paths`. `hooks` are library init scripts
    (lib_init.tcl) sourced after startup without adding their folder to the path. `content`
    replaces the file's bytes in the sandbox, so relative references resolve as for the original."""
    anchor = context or source
    project = project_rc(anchor, tools.sources)
    # The project's rcfile decides the library order, as when a designer runs the flow. An error in
    # it (e.g. a foreign PDK) is reported, not fatal: the netlist diagnostics decide completeness.
    load_project = ("" if project is None else
        f"set rc {{{project}}}\n"
        "set f [open $rc]; fconfigure $f -encoding utf-8; set text [read $f]; close $f\n"
        "if {[string index $text 0] eq \"\\uFEFF\"} {set text [string range $text 1 end]}\n"
        "info script $rc\n"
        "if {[catch {uplevel #0 $text} err]} {puts \"ROOM_PROJECT_RC_ERROR=[string map {\\n { }} $err]\"}\n")
    rc = output / f"{tag}.xschemrc"
    rc.write_text(
        'if {$USER_CONF_DIR ne [file join $env(HOME) .xschem]} {error "Nonisolated USER_CONF_DIR: $USER_CONF_DIR"}\n'
        + "source [file join $XSCHEM_SHAREDIR xschemrc]\nset XSCHEM_LIBRARY_PATH {}\n" + load_project
        + ("set XSCHEM_LIBRARY_PATH {" if context else "append XSCHEM_LIBRARY_PATH {:")
        + ":".join(str(p) for p in paths) + "}\n"
        + f"set PDK_ROOT {{{tools.sources / 'PDK'}}}\nset PDK ihp-sg13g2\nset local_netlist_dir 0\n"
        + "set spiceprefix 1\nset lvs_netlist 1\nset top_is_subckt 1\nset lvs_ignore 1\n"
        # Without a display Xschem never asks; say explicitly that embedded scripts (tcleval) run,
        # as they did in the historical reference. The sandbox has no network and read-only sources.
        + "set xschem_execute_scripts yes\n"
        + "".join(f"append postinit_commands {{\nsource {{{h}}}\n}}\n" for h in hooks)
        + 'puts "ROOM_LIBRARY_PATH=$XSCHEM_LIBRARY_PATH"\n')
    commands = f"source {{{HERE / 'native_pin_dump.tcl'}}}"
    if materialize:
        commands += f"; source {{{HERE / 'materialize_symbols.tcl'}}}"
    env = {**base_env(output / "home"), "ROOM_PIN_DUMP": str(output / f"{tag}.pins.tsv"),
           "ROOM_GENERATED_MANIFEST": str(output / f"{tag}.generated.tsv"),
           "PDK_ROOT": str(tools.sources / "PDK"), "PDK": "ihp-sg13g2", "PWD": str(anchor.parent),
           "XSCHEM_SHAREDIR": str(tools.sharedir)}
    # Xschem resolves "./x.sym" against the working directory, so start where the schematic lives.
    result = sandboxed(tools, [str(tools.xschem), "--preinit", "set xschem_execute_scripts no",
                               "-x", "-q", "-r", "-s", "-n", "--rcfile", str(rc),
                               "--command", commands, "-o", str(output), "-N", f"{tag}.cdl", str(source)],
                       anchor.parent, env, output / f"{tag}.native.log", (content, source) if content else None)
    text = result.stdout + result.stderr
    messages = [line for line in text.splitlines() if any(m in line for m in NATIVE_FAILURE_MARKERS)]
    # Xschem's ERC reports undriven nodes (e.g. driven only by SPICE code) but still writes the full
    # netlist, and exits non-zero. Such warnings are kept; they do not void the reference.
    warnings = [line for line in messages if line.startswith("Error: undriven node: ")]
    diagnostics = [line for line in messages if line not in warnings]
    netlist, pinfile = output / f"{tag}.cdl", output / f"{tag}.pins.tsv"
    complete = ((result.returncode == 0 or bool(warnings)) and netlist.exists() and pinfile.exists()
                and not diagnostics)
    lines = comparison_lines(netlist.read_bytes()) if netlist.exists() else []
    pins = []
    if pinfile.exists():
        for line in pinfile.read_text().splitlines():
            fields = line.split("\t")
            pins.append((int(fields[0]), *(bytes.fromhex(x).decode() for x in fields[1:])))
    reported = [line.split("=", 1)[1] for line in result.stdout.splitlines() if line.startswith("ROOM_LIBRARY_PATH=")]
    library = []
    for entry in (reported[0].split(":") if reported else []):
        folder = Path(os.path.normpath(anchor.parent / entry)) if entry else None
        if folder and folder.is_dir() and folder not in library:
            library.append(folder)
    rc_errors = [line.split("=", 1)[1] for line in result.stdout.splitlines() if line.startswith("ROOM_PROJECT_RC_ERROR=")]
    report = {"complete": complete, "returncode": result.returncode, "diagnostics": diagnostics,
              "erc_warnings": warnings, "library_path": [str(p) for p in library],
              "project_rc": str(project) if project else None, "project_rc_errors": rc_errors}
    return Native(complete, lines, pins, report)


# --- comparison ------------------------------------------------------------------------------

def comparison_lines(data: bytes) -> list[str]:
    """Preserve native output exactly except Xschem's symbol-path comment.

    `** sym_path:` is a SPICE comment recording library lookup provenance, never a
    connection. Reference and replay may spell the same path relatively/absolutely.
    Retain every other comment, whitespace, line ending and identifier literally.
    """
    return [line for line in data.decode("utf-8").splitlines(keepends=True)
            if not line.startswith("** sym_path: ")]


# --- routes ----------------------------------------------------------------------------------

Route = Callable[[Tools, Path, Path, Native], RouteResult]


def room_convert(tools: Tools, source: Path, work: Path, original: Native) -> RouteResult:
    """Current converter: xschem_to_room imports the file into a ROOM database, saves it, reloads it
    and exports the top cell back to .sch. The export holds only the top cell, so the roundtrip
    resolves symbols and child schematics from the original library path."""
    restored = work / "restored" / source.name
    restored.parent.mkdir(parents=True, exist_ok=True)
    env = {**base_env(work / "home"), "XSCHEM_LIBRARY_PATH": ":".join(original.report["library_path"])}
    result = sandboxed(tools, [str(tools.room_build / "xschem_to_room"), str(source), str(work / "design.room"),
                               str(restored)], source.parent, env, work / "route.log")
    diagnostics = [x for x in (result.stdout + result.stderr).splitlines() if x.startswith(("warning:", "error:"))]
    if result.returncode or not restored.is_file():
        return RouteResult(False, diagnostics + [f"exit {result.returncode}"])
    return RouteResult(True, diagnostics, restored, [Path(p) for p in original.report["library_path"]])


def native_copy(tools: Tools, source: Path, work: Path, original: Native) -> RouteResult:
    """Control route without ROOM: an unchanged copy of the file. It must pass every eligible case;
    a mismatch here is a harness defect, not a ROOM one."""
    copy = work / "restored" / source.name
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, copy)
    return RouteResult(True, [], copy, [Path(p) for p in original.report["library_path"]])


ROUTES: dict[str, Route] = {"room-convert": room_convert, "native-copy": native_copy}
# Tools each route needs from the ROOM build folder.
ROUTE_TOOLS = {"room-convert": ["xschem_to_room"], "native-copy": []}


# --- one case --------------------------------------------------------------------------------

def check_case(tools: Tools, route: Route, source: Path, input_source: Path, output: Path,
               libraries: list[Path]) -> dict:
    """Measure one schematic. `input_source` is a byte-identical copy placed in a project context,
    or `source` itself."""
    output.mkdir(parents=True, exist_ok=True)
    report = {}
    data = source.read_bytes()
    if input_source != source and input_source.read_bytes() != data:
        raise RuntimeError(f"Prepared context changed source bytes: {input_source}")
    if not data:
        return {"status": "empty"}
    if data.decode(errors="replace").lstrip().startswith("<Qucs"):
        return {"status": "other_format"}
    checkout = tools.sources / source.relative_to(tools.sources).parts[0]
    original = native(tools, input_source, output, "original", symbol_paths(input_source, checkout, libraries),
                      materialize=True)
    report["original"] = original.report
    generated = output / "original.generated.tsv"
    report["generated_symbols"] = len(generated.read_text().splitlines()) if generated.exists() else 0
    if not original.complete:
        return {**report, "status": "incomplete_reference"}
    result = route(tools, input_source, output, original)
    report["route"] = {"ok": result.ok, "diagnostics": result.diagnostics}
    if not result.ok:
        return {**report, "status": "route_error"}
    # Library init hooks are tool environment, not design data: sourced, but not on the path.
    hooks = [Path(d) / "lib_init.tcl" for d in original.report["library_path"] if (Path(d) / "lib_init.tcl").is_file()]
    try:
        roundtrip = native(tools, input_source, output, "roundtrip", result.libraries, context=input_source,
                           hooks=hooks, content=result.open_path)
    except ToolDied as died:
        # Native Xschem crashing on the route's output is a route failure; any other death is not.
        if not died.crashed:
            raise
        return {**report, "status": "roundtrip_crash", "roundtrip": {"error": str(died)}}
    report["roundtrip"] = roundtrip.report
    # Instance indices describe file order, not connectivity. Preserve the multiset of exact
    # (instance name, pin name, net name) triples, including duplicate names and repeated pins.
    original_pins = sorted(pin[1:] for pin in original.pins)
    roundtrip_pins = sorted(pin[1:] for pin in roundtrip.pins)
    report["pins_equal"] = original_pins == roundtrip_pins
    if not report["pins_equal"]:
        (output / "pins.diff").write_text("".join(difflib.unified_diff(
            [json.dumps(pin) + "\n" for pin in original_pins],
            [json.dumps(pin) + "\n" for pin in roundtrip_pins], "original", "roundtrip")))
    report["result_evidence"] = {
        # Native Tcl can embed HOME/output paths, including timestamped context copies.
        # Normalize only this measurement's directory for baseline evidence, not comparison.
        "netlist_sha256": hashlib.sha256(
            "".join(roundtrip.netlist).replace(str(output), "${CASE_EVIDENCE}").encode("utf-8")
        ).hexdigest(),
        "pins_sha256": hashlib.sha256(json.dumps(roundtrip_pins).encode("utf-8")).hexdigest(),
        "complete": roundtrip.complete,
        "diagnostics": roundtrip.report.get("diagnostics", []),
    }
    report["netlist_equal"] = original.netlist == roundtrip.netlist
    if not report["netlist_equal"]:
        (output / "netlist.diff").write_text("\n".join(difflib.unified_diff(
            original.netlist, roundtrip.netlist, "original", "roundtrip", lineterm="")) + "\n")
    if roundtrip.complete and report["netlist_equal"] and report["pins_equal"]:
        return {**report, "status": "pass"}
    return {**report, "status": "export_mismatch"}


def context_status(statuses: list[str]) -> str:
    """A usable project reference stays eligible even when its ROOM route fails."""
    if not statuses:
        raise ValueError("Project context list is empty")
    if all(s in PASSING for s in statuses):
        return "pass_in_context"
    for status in [HARNESS_ERROR, "roundtrip_crash", "route_error", "export_mismatch"]:
        if status in statuses:
            return status
    # Partial recovery cannot establish a passing conversion in every required context.
    return "export_mismatch" if any(s in PASSING for s in statuses) else "incomplete_reference"


def prepare_context(source: Path, folder: Path, design: Path) -> Path:
    """Put a copy of a simulation template where its project expects it: <folder>/tests/<file>,
    with <folder>/design linking to the design folder the template references as ../design."""
    (folder / "tests").mkdir(parents=True, exist_ok=True)
    link = folder / "design"
    if not link.is_symlink():
        link.symlink_to(design, target_is_directory=True)
    if link.resolve() != design.resolve():
        raise RuntimeError(f"{link} points elsewhere than {design}")
    prepared = folder / "tests" / source.name
    shutil.copyfile(source, prepared)
    return prepared


def run_case(tools: Tools, route: Route, case_id: str, output: Path, libraries: list[Path],
             contexts: list[dict]) -> dict:
    """Direct measurement, then the documented project contexts for an incomplete reference."""
    source = tools.sources / case_id
    try:
        report = check_case(tools, route, source, source, output / "cases" / case_id, libraries)
        matching = [c for c in contexts if source.relative_to(tools.sources).match(f"{c['checkout']}/{c['pattern']}")]
        if report["status"] == "incomplete_reference" and matching:
            replays = []
            for name, design in matching[0]["contexts"].items():
                folder = output / "cases" / case_id / "context" / name
                prepared = prepare_context(source, folder / "project", tools.sources / matching[0]["checkout"] / design)
                replay = check_case(tools, route, source, prepared, folder, libraries)
                replays.append({"context": name, **replay})
            report["contexts"] = replays
            report["status"] = context_status([r["status"] for r in replays])
    except Exception as ex:  # any harness failure becomes a visible, never-accepted status
        report = {"status": HARNESS_ERROR, "error": f"{type(ex).__name__}: {ex}"}
    report["artifacts"] = artifact_hashes(output / "cases" / case_id)
    return {"id": case_id, **report}


def artifact_hashes(folder: Path) -> dict:
    if not folder.exists():
        return {}
    return {str(p.relative_to(folder)): sha256(p) for p in sorted(folder.rglob("*"))
            if p.is_file() and not p.is_symlink()
            and not any(part == "home" or part.endswith(".tmp") for part in p.relative_to(folder).parts)}


# --- gate verdict ----------------------------------------------------------------------------

def compare_to_baseline(statuses: dict[str, str], baseline: dict[str, str]) -> list[str]:
    """All reasons the gate fails. Empty means pass. The case sets must be identical and every
    status must equal the baseline's; harness errors fail even if the baseline lists them."""
    failures = []
    for case in sorted(statuses.keys() - baseline.keys()):
        failures.append(f"new case not in baseline: {case} ({statuses[case]})")
    for case in sorted(baseline.keys() - statuses.keys()):
        failures.append(f"baseline case not discovered: {case} (was {baseline[case]})")
    for case in sorted(statuses.keys() & baseline.keys()):
        now, was = statuses[case], baseline[case]
        if now == HARNESS_ERROR:
            failures.append(f"harness error: {case}")
        elif now != was:
            kind = ("regression" if was in PASSING or (was in KNOWN_FAILURES and now in EXCLUDED)
                    else "improvement" if now in PASSING else "changed")
            failures.append(f"{kind}: {case}: {was} -> {now}")
    return failures


def summarize(statuses: dict[str, str]) -> dict:
    counts = Counter(statuses.values())
    eligible = sum(n for s, n in counts.items() if s not in EXCLUDED)
    return {"discovered": len(statuses), "eligible": eligible,
            "passing": sum(counts[s] for s in PASSING), "direct_pass": counts["pass"],
            "counts": dict(sorted(counts.items()))}


def mismatch_evidence(reports: list[dict]) -> dict:
    """Freeze every native replay of a mismatching case, including required project contexts."""
    evidence = {}
    for report in reports:
        if report["status"] != "export_mismatch":
            continue
        measurements = report.get("contexts", [report])
        evidence[report["id"]] = [
            {"context": replay.get("context"), "status": replay["status"],
             "result": replay.get("result_evidence")}
            for replay in measurements]
        assert any(replay["result"] is not None for replay in evidence[report["id"]])
    return evidence


def compare_evidence(actual: dict, expected: dict) -> list[str]:
    """Missing evidence fails too: a status-only baseline cannot accept a mismatch."""
    return [f"mismatch evidence changed: {case}" for case in sorted(actual.keys() | expected.keys())
            if case not in actual or case not in expected or actual[case] != expected[case]]


def baseline_document(route: str, statuses: dict[str, str], manifest_sha: str, evidence: dict) -> dict:
    """The frozen case-by-case expectation. Call only for a run without harness errors."""
    assert set(statuses.values()) <= STATUSES - {HARNESS_ERROR}
    assert set(evidence) == {case for case, status in statuses.items() if status == "export_mismatch"}
    return {"route": route, "manifest_sha256": manifest_sha, "summary": summarize(statuses),
            "cases": dict(sorted(statuses.items())), "mismatch_evidence": evidence}


# --- prerequisites and provenance ------------------------------------------------------------

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(folder: Path, *args: str) -> str:
    return subprocess.run(["/usr/bin/git", "-c", "core.fsmonitor=false", "-C", str(folder), *args],
                          env={"PATH": "/usr/bin", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
                               "GIT_CONFIG_GLOBAL": "/dev/null"},
                          check=True, capture_output=True, text=True).stdout.strip()


def require(condition: bool, message: str):
    if not condition:
        raise PrerequisiteError(message)


def source_provenance(folder: Path) -> dict:
    require((folder / ".git").exists(), f"Not a git checkout: {folder}")
    return {"path": str(folder), "head": git(folder, "rev-parse", "HEAD"),
            "dirty": bool(git(folder, "status", "--porcelain", "--untracked-files=no"))}


def check_sources(manifest: dict, sources: Path) -> dict:
    """Every pinned checkout exists at its revision and is unmodified."""
    revisions = {}
    for config in manifest["sources"] + manifest["symbol_dependencies"]:
        folder = sources / config["checkout"]
        require(folder.is_dir(), f"Missing checkout {folder}; run fetch_public_sources.py --root {sources}")
        head = git(folder, "rev-parse", "HEAD")
        require(head == config["revision"], f"{folder} is at {head}, manifest pins {config['revision']}")
        status = git(folder, "status", "--porcelain")
        require(not status, f"{folder} has local changes:\n{status}")
        revisions[config["checkout"]] = head
    return revisions


def load_config(path: Path) -> dict:
    require(path.is_file(), f"Missing config file {path}")
    config = json.loads(path.read_text())
    keys = {"sources", "xschem", "xschem_src", "room_build", "room_src", "results"}
    require(keys <= config.keys(), f"Config {path} lacks {sorted(keys - config.keys())}")
    return {k: Path(v) if k in keys else v for k, v in config.items()}


def tool_provenance(config: dict, route_tools: list[str]) -> tuple[Tools, dict]:
    xschem = config["xschem"]
    require(xschem.is_file() and os.access(xschem, os.X_OK), f"Xschem binary not executable: {xschem}")
    sharedir = xschem.resolve().parent.parent / "share/xschem"
    require((sharedir / "xschemrc").is_file(), f"No system xschemrc next to Xschem: {sharedir}/xschemrc")
    require(shutil.which("bwrap", path="/usr/bin") is not None, "bwrap (bubblewrap) not found; native tools run sandboxed")
    for name in route_tools:
        tool = config["room_build"] / name
        require(tool.is_file() and os.access(tool, os.X_OK), f"ROOM tool not built: {tool}")
    require(sys.flags.isolated and sys.flags.no_site,
            "Run the gate with python3 -I -S (isolated standard library, no site startup scripts)")
    version = subprocess.run([str(xschem), "-v"], capture_output=True, text=True, timeout=30,
                             env=base_env(config["results"] / ".home")).stdout
    match = re.search(r"XSCHEM V(\S+)", version)
    require(match is not None, f"Cannot read the Xschem version from `{xschem} -v`")
    tools = Tools(config["sources"].resolve(), xschem, sharedir, config["room_build"], config.get("timeout", 60))
    provenance = {
        "xschem": {"binary": str(xschem), "sha256": sha256(xschem), "version": match.group(1),
                   "system_xschemrc_sha256": sha256(sharedir / "xschemrc"),
                   "source": source_provenance(config["xschem_src"])},
        "room": {"tools": {n: {"path": str(config["room_build"] / n), "sha256": sha256(config["room_build"] / n)}
                           for n in route_tools},
                 "source": source_provenance(config["room_src"])},
        "bwrap": shutil.which("bwrap", path="/usr/bin"),
    }
    return tools, provenance


def tool_hashes(tools: Tools, names: list[str]) -> dict:
    """Hash the executables and installed Xschem runtime, including its rcfile and libraries."""
    return {
        "xschem": sha256(tools.xschem),
        "room": {name: sha256(tools.room_build / name) for name in names},
        "xschem_runtime": {str(p.relative_to(tools.sharedir)): sha256(p)
                           for p in sorted(tools.sharedir.rglob("*")) if p.is_file()},
    }


# Xschem's SPICE postprocessor uses awk; source generators restart via sh/tclsh.
# Include shell utilities used by native scripts and ldd's own interpreter.
RUNTIME_COMMANDS = ("python3", "git", "bwrap", "awk", "gawk", "sh", "bash", "tclsh", "tclsh8.6",
                    "env", "sort", "sed", "grep", "cat", "cut", "tr", "mv", "rm", "cp", "mkdir",
                    "head", "tail", "readlink", "ldd", "uname", "ps", "gzip")


def runtime_tree_hashes(root: Path) -> dict[str, str]:
    """Inventory a required runtime tree; Python third-party packages are outside isolated mode."""
    require(root.is_dir(), f"Missing system runtime directory: {root}")
    return {str(p): sha256(p) for p in sorted(root.rglob("*"))
            if "site-packages" not in p.relative_to(root).parts and p.is_file()}


def system_runtime_hashes(tools: Tools, names: list[str], extra_tools: tuple[Path, ...] = ()) -> dict:
    """Pin command resolution, interpreted runtimes and transitive ELF dependency resolution."""
    require(sys.flags.isolated and sys.flags.no_site,
            "Run the gate with python3 -I -S (isolated standard library, no site startup scripts)")
    commands = {}
    for name in RUNTIME_COMMANDS:
        path = Path("/usr/bin") / name
        require(path.is_file() and os.access(path, os.X_OK), f"Missing runtime executable: {path}")
        commands[name] = {"path": str(path.resolve()), "sha256": sha256(path)}
    require(Path(sys.executable).resolve() == Path(commands["python3"]["path"]),
            f"Python interpreter is not the pinned /usr/bin/python3: {sys.executable}")
    roots = [Path(sysconfig.get_path("stdlib")), Path("/usr/lib/tcl8.6"),
             Path("/usr/lib/tcl8"), Path("/usr/lib/tk8.6"),
             Path("/etc/fonts"), Path("/usr/share/fonts"), Path("/usr/share/fontconfig")]
    trees = {str(root): runtime_tree_hashes(root) for root in roots}
    require(all(trees.values()), "A required system runtime tree is empty")
    files = {"/etc/ld.so.cache": sha256(Path("/etc/ld.so.cache"))}
    candidates = {tools.xschem, *extra_tools, *(tools.room_build / name for name in names),
                  *(Path(item["path"]) for item in commands.values()),
                  *(Path(path) for tree in trees.values() for path in tree if path.endswith(".so"))}
    dependencies = {}
    for path in sorted(candidates):
        # ldd itself is a shell script; its shell is explicitly pinned above.
        with path.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                continue
        result = subprocess.run(["/usr/bin/ldd", str(path)], env={"PATH": "/usr/bin", "LC_ALL": "C"},
                                capture_output=True, text=True, timeout=30)
        require(result.returncode == 0 and "not found" not in result.stdout,
                f"Cannot resolve runtime libraries for {path}: {result.stdout}{result.stderr}")
        loaded = re.findall(r"(?:=>\s+|^\s*)(/\S+)\s+\(", result.stdout, re.MULTILINE)
        require(bool(loaded) or result.stdout.strip() == "statically linked",
                f"Unrecognized runtime library report for {path}: {result.stdout}")
        dependencies[str(path)] = sorted(set(loaded))
        for library in loaded:
            files[library] = sha256(Path(library))
    return {"commands": commands, "trees": trees, "dependencies": dependencies,
            "files": dict(sorted(files.items()))}


@cache
def sandbox_runtime(tools: Tools) -> dict:
    """Use the gate's exact pinned runtime inventory for the sandbox mounts too."""
    return system_runtime_hashes(tools, ROUTE_TOOLS['room-convert'])


def execution_hashes(tools: Tools, names: list[str]) -> dict:
    """The same complete runtime contract is checked before and after every route."""
    return {**tool_hashes(tools, names), "system_runtime": system_runtime_hashes(tools, ROUTE_TOOLS["room-convert"])}


def input_hashes(paths: list[Path]) -> dict:
    """Keep the exact configuration and measurement code stable for a whole run."""
    return {str(path): sha256(path) for path in paths}


def discover(manifest: dict, sources: Path, only: list[str] | None) -> list[str]:
    cases = []
    for config in manifest["sources"]:
        if only and config["checkout"] not in only:
            continue
        root = sources / config["checkout"]
        found = sorted({f for pattern in config["patterns"] for f in root.glob(pattern) if f.is_file()})
        require(bool(found), f"No schematics found for {config['checkout']}")
        cases += [str(f.relative_to(sources)) for f in found]
    require(len(cases) == len(set(cases)), "Manifest discovers duplicate case identities")
    require(bool(cases), "No schematics selected")
    return cases


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True, help="JSON with sources, xschem, xschem_src, room_build, room_src, results")
    parser.add_argument("--route", choices=sorted(ROUTES), default="room-convert")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--baseline", type=Path, help="default: corpus-gate-baseline/<route>.json beside this script")
    parser.add_argument("--tool-lock", type=Path, default=DEFAULT_TOOL_LOCK, help="Pinned executable and runtime SHA256 values")
    parser.add_argument("--workers", type=int, default=os.cpu_count())
    parser.add_argument("--source", action="append", help="Measure only this checkout (repeatable); the gate then compares only its cases")
    parser.add_argument("--update-baseline", action="store_true", help="Write this run's statuses as the new baseline")
    args = parser.parse_args(argv)
    baseline_path = args.baseline or DEFAULT_BASELINE_DIR / f"{args.route}.json"
    started = now()
    try:
        require(not (args.update_baseline and args.source), "--update-baseline needs the full corpus, not --source")
        config = load_config(args.config)
        # Every tool sees a private /tmp, which would hide evidence written below /tmp.
        require(not config["results"].resolve().is_relative_to("/tmp"), "The results folder must not be under /tmp")
        require(args.manifest.is_file(), f"Missing manifest {args.manifest}")
        manifest = json.loads(args.manifest.read_text())
        require(args.update_baseline or baseline_path.is_file(), f"Missing baseline {baseline_path}; create it deliberately with --update-baseline")
        tools, provenance = tool_provenance(config, ROUTE_TOOLS[args.route])
        require(args.tool_lock.is_file(), f"Missing tool lock {args.tool_lock}")
        locked = json.loads(args.tool_lock.read_text())
        initial_tools = execution_hashes(tools, ROUTE_TOOLS[args.route])
        expected_tools = {**locked, "room": {name: locked["room"][name] for name in ROUTE_TOOLS[args.route]}}
        require(initial_tools == expected_tools, f"Tool hashes differ from {args.tool_lock}; restore pinned tools or deliberately supply another lock")
        revisions = check_sources(manifest, tools.sources)
        tools = replace(tools, checkouts=tuple(revisions))
        libraries = [tools.sources / p for p in manifest["libraries"]]
        for folder in libraries:
            require(folder.is_dir(), f"Missing pinned library folder {folder}")
        cases = discover(manifest, tools.sources, args.source)
        baseline = None if args.update_baseline else json.loads(baseline_path.read_text())
        require(baseline is None or baseline["route"] == args.route, f"Baseline {baseline_path} is for another route")
        require(baseline is None or baseline["manifest_sha256"] == sha256(args.manifest), "Manifest differs from the frozen baseline")
        watched_paths = [args.config, args.manifest, args.tool_lock, Path(__file__),
                         HERE / "native_pin_dump.tcl", HERE / "materialize_symbols.tcl", HERE / "sandbox.py"]
        if baseline is not None:
            watched_paths.append(baseline_path)
        initial_inputs = input_hashes(watched_paths)
    except (PrerequisiteError, subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError, ValueError, KeyError) as ex:
        print(f"PREREQUISITE ERROR: {ex}", file=sys.stderr)
        return 2

    output = config["results"] / f"{started.replace(':', '')}-{args.route}"
    output.mkdir(parents=True, exist_ok=False)
    print(f"{len(cases)} schematics, route {args.route}, evidence in {output}", flush=True)
    route = ROUTES[args.route]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        reports = []
        for report in pool.map(lambda case: run_case(tools, route, case, output, libraries, manifest.get("contexts", [])), cases):
            reports.append(report)
            print(f"{len(reports)}/{len(cases)} {report['status']}: {report['id']}", flush=True)
    statuses = {r["id"]: r["status"] for r in reports}

    evidence = mismatch_evidence(reports)

    # Persist provenance failures alongside the case evidence; never bless a mixed-tool run.
    stability_failures = []
    try:
        check_sources(manifest, tools.sources)
        require(execution_hashes(tools, ROUTE_TOOLS[args.route]) == initial_tools,
                "Tool binaries or Xschem runtime changed during the run (including system execution dependencies)")
        require(input_hashes(watched_paths) == initial_inputs, "Gate inputs changed during the run")
    except (PrerequisiteError, subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as ex:
        stability_failures.append(str(ex))

    if args.update_baseline:
        # A baseline never accepts harness errors: such a run fails and writes none.
        failures = [f"harness error: {c}" for c, s in sorted(statuses.items()) if s == HARNESS_ERROR]
        failures += stability_failures
        if not failures:
            baseline_path.parent.mkdir(parents=True, exist_ok=True)
            baseline_path.write_text(json.dumps(baseline_document(args.route, statuses, sha256(args.manifest), evidence), indent=1) + "\n")
    else:
        expected = baseline["cases"]
        if args.source:
            expected = {c: s for c, s in expected.items() if c.split("/", 1)[0] in args.source}
        expected_evidence = {c: e for c, e in baseline.get("mismatch_evidence", {}).items() if c in expected}
        failures = (compare_to_baseline(statuses, expected)
                    + compare_evidence(evidence, expected_evidence) + stability_failures)

    summary = summarize(statuses)
    results = {
        "measurement": {"started": started, "finished": now(), "route": args.route, "host": platform.node(),
                        "platform": platform.platform(), "workers": args.workers, "timeout_s": tools.timeout,
                        "only_sources": args.source, "config": {k: str(v) for k, v in config.items()}},
        "inputs": {"manifest": str(args.manifest), "manifest_sha256": sha256(args.manifest),
                   "source_revisions": revisions, "libraries": [str(p) for p in libraries],
                   "baseline": str(baseline_path), "baseline_sha256": sha256(baseline_path) if baseline_path.is_file() else None,
                   "native_scripts_sha256": {n: sha256(HERE / n) for n in ["native_pin_dump.tcl", "materialize_symbols.tcl"]},
                   "gate_sha256": sha256(Path(__file__))},
        "tools": provenance,
        "pinned_tools": initial_tools,
        "input_hashes_at_start": initial_inputs,
        "verdict": {"passed": not failures, "failures": failures, "baseline_updated": args.update_baseline},
        "summary": summary,
        "cases": reports,
    }
    (output / "results.json").write_text(json.dumps(results, indent=1) + "\n")
    print(json.dumps(summary), flush=True)
    for failure in failures:
        print(f"FAIL {failure}", file=sys.stderr)
    print(("GATE FAILED" if failures else "GATE PASSED") + f": {output / 'results.json'}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
