"""The only module that starts ngspice.

Decks are generated, audited against the role of the run, executed, and then
audited again from the plots they actually wrote. Every run enters a
hash-linked ledger. This is a self-attested record, not tamper-proof evidence.
"""
from __future__ import annotations

import json
import math
import os
import platform
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .config import NOMINAL, ResolvedCondition, canonical_json, sha256_bytes, sha256_file

SUPPORTED_NGSPICE_MAJOR = 47
AC_POINTS_PER_DECADE = 100
ROLES: dict[str, frozenset[str]] = {
    "model_construction": frozenset({"op"}),
    "nominal_validation": frozenset({"op", "ac"}),
    "prediction": frozenset({"op"}),
    "validation": frozenset({"op", "ac"}),
    "experiment": frozenset({"op", "ac", "tran"}),
}
_NOMINAL_ROLES = frozenset({"model_construction", "nominal_validation"})
_VARIANT_SPLIT_ROLES = _NOMINAL_ROLES | {"prediction", "validation"}
_PLOT_ANALYSIS = {
    "operating point": "op",
    "ac analysis": "ac",
    "transient analysis": "tran",
}
_FAILURE = re.compile(
    r"(?im)^\s*(error\b|fatal\b)|simulation\(s\) aborted|doanalyses:|"
    r"is not available or has zero length|no such (parameter|vector)"
)
_DOT_CARDS = {".lib", ".include", ".param", ".options", ".temp", ".control", ".endc", ".end"}
_ELEMENT = re.compile(r"^[vircx]\S*\s", re.I)
_CONTROL = [
    (re.compile(r"^set numdgt=\d+$"), None),
    (re.compile(r"^set filetype=ascii$"), None),
    (re.compile(r"^show all$"), None),
    (re.compile(r"^print (v\([\w.]+\)|@[\w.]+\[\w+\])$"), None),
    (re.compile(r"^write [\w.]+( v\([\w.]+\))*$"), None),
    (re.compile(r"^quit$"), None),
    (re.compile(r"^op$"), "op"),
    (re.compile(r"^ac dec \d+ [\d.eE+-]+ [\d.eE+-]+$"), "ac"),
    (re.compile(r"^tran [\d.eE+-]+ [\d.eE+-]+$"), "tran"),
]
_LIBRARY_FORBIDDEN = re.compile(r"(?im)^\s*(\.control\b|\*#)")


class SimulationError(RuntimeError):
    """ngspice failed, or its output failed an audit."""


class ProtocolError(RuntimeError):
    """A deck or run is not allowed for the requested role."""


@dataclass(frozen=True)
class Deck:
    name: str
    text: str
    analyses: tuple[str, ...]
    outputs: tuple[str, ...]
    probes: dict[str, Any]
    root: str

    @property
    def portable_hash(self) -> str:
        """Deck hash with the run-specific checkout path removed."""
        return sha256_bytes(self.text.replace(self.root, "<ROOT>").encode())


@dataclass(frozen=True)
class RunRecord:
    role: str
    variant: str
    directory: str
    deck: str
    deck_portable_hash: str
    command: list[str]
    ngspice_version: str
    returncode: int
    analyses: list[str]
    plots: list[str]
    probes: dict[str, Any]
    output_hashes: dict[str, str]
    status: str = "ok"


@dataclass(frozen=True)
class OperatingPoint:
    """Parsed DC operating point. Device values use ngspice's own scaling."""

    voltages: dict[str, float]
    devices: dict[str, dict[str, float]]
    device_models: list[str]
    source_hash: str

    @property
    def identity(self) -> str:
        return self.source_hash

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "OperatingPoint":
        return cls(**data)


@dataclass
class Ledger:
    """Append-only, hash-linked JSON-lines run log."""

    path: Path

    def _entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line]

    def append(self, event: str, payload: dict[str, Any]) -> str:
        entries = self._entries()
        entry = {
            "sequence": len(entries),
            "previous": entries[-1]["hash"] if entries else None,
            "event": event,
            "payload": payload,
            "utc": datetime.now(timezone.utc).isoformat(),
        }
        entry["hash"] = sha256_bytes(canonical_json(entry).encode())
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry["hash"]

    def events(self, event: str | None = None) -> list[dict[str, Any]]:
        return [e for e in self._entries() if event is None or e["event"] == event]

    def verify(self) -> None:
        previous = None
        for index, entry in enumerate(self._entries()):
            body = {k: v for k, v in entry.items() if k != "hash"}
            if (entry["sequence"] != index or entry["previous"] != previous
                    or sha256_bytes(canonical_json(body).encode()) != entry["hash"]):
                raise ProtocolError(f"ledger entry {index} is inconsistent")
            previous = entry["hash"]


def ngspice_version() -> str:
    binary = shutil.which("ngspice")
    if binary is None:
        raise SimulationError("ngspice is not on PATH")
    text = subprocess.run([binary, "-v"], capture_output=True, text=True, timeout=30).stdout
    match = re.search(r"ngspice-(\d+)", text)
    if match is None:
        raise SimulationError("cannot determine the ngspice version")
    return match.group(0)


def environment_record() -> dict[str, Any]:
    import numpy
    import scipy

    binary = Path(shutil.which("ngspice") or "ngspice").resolve()
    spinit = next(iter(binary.parents[1].glob("share/ngspice/scripts/spinit")), None)
    return {
        "ngspice": ngspice_version(),
        "ngspice_flags": ["-n", "-b"],
        "spinit_sha256": sha256_file(spinit) if spinit else None,
        "spice_environment": sorted(k for k in os.environ if "SPICE" in k.upper()),
        "python": platform.python_version(),
        "numpy": numpy.__version__,
        "scipy": scipy.__version__,
        "platform": platform.platform(),
    }


def audit_library(pdk_dir: Path, circuit_path: Path) -> None:
    """Reject simulator commands hidden in supplied include files."""
    for path in [*sorted(Path(pdk_dir).iterdir()), Path(circuit_path)]:
        if path.is_file() and path.suffix == ".spice" or path == Path(circuit_path):
            if _LIBRARY_FORBIDDEN.search(path.read_text(errors="replace")):
                raise ProtocolError(f"control commands are not allowed in {path.name}")


def audit_deck(text: str, role: str, condition: ResolvedCondition) -> tuple[str, ...]:
    """Allow only generated commands; return the analyses the deck requests."""
    if role not in ROLES:
        raise ProtocolError(f"unknown role {role!r}")
    analyses: list[str] = []
    in_control = False
    for number, raw in enumerate(text.splitlines()[1:], start=2):
        line = raw.strip()
        lowered = line.lower()
        if lowered.startswith("*#"):
            raise ProtocolError(f"line {number}: control comments are not allowed")
        if not line or line.startswith("*"):
            continue
        if lowered == ".endc":
            in_control = False
            continue
        if in_control:
            for pattern, analysis in _CONTROL:
                if pattern.match(lowered):
                    if analysis:
                        analyses.append(analysis)
                    break
            else:
                raise ProtocolError(f"line {number}: command not allowed: {line}")
            continue
        if lowered.startswith("."):
            card = lowered.split()[0]
            if card not in _DOT_CARDS:
                raise ProtocolError(f"line {number}: card not allowed: {line}")
            if card == ".control":
                in_control = True
            elif card in {".lib", ".include"}:
                target = Path(line.split('"')[1])
                if target not in {condition.pdk_entry_path, condition.circuit_path}:
                    raise ProtocolError(f"line {number}: unexpected file {target}")
            continue
        if not _ELEMENT.match(line):
            raise ProtocolError(f"line {number}: element not allowed: {line}")
    illegal = set(analyses) - ROLES[role]
    if illegal:
        raise ProtocolError(f"role {role!r} may not run {sorted(illegal)}")
    return tuple(analyses)


def _fixture_lines(condition: ResolvedCondition, excite_input: bool) -> list[str]:
    source = condition.fixture_path.read_text().splitlines()
    input_element = condition.analysis["input_element"].lower()
    lines = [source[0]]
    lines.append(f'.lib "{condition.pdk_entry_path}" {condition.corner}')
    lines.append(f'.include "{condition.circuit_path}"')
    for key, value in condition.parameters.items():
        lines.append(f".param {key}={value!r}")
    for raw in source[1:]:
        line = raw.strip()
        lowered = line.lower()
        if not line or lowered.startswith(("*", ".lib", ".include", ".param", ".save", ".op", ".end")):
            continue
        if lowered.startswith(".temp"):
            lines.append(f".temp {condition.temperature_c!r}")
        elif excite_input and lowered.split()[0] == input_element:
            lines.append(f"{line} AC 1")
        else:
            lines.append(line)
    return lines


def op_deck(condition: ResolvedCondition, nodes: Iterable[str],
            devices: dict[str, str], parameters: Iterable[str]) -> Deck:
    """Deck for one DC operating point with explicit device probes."""
    return _deck("op", condition, nodes, devices, parameters, ())


def ac_deck(condition: ResolvedCondition, nodes: Iterable[str], devices: dict[str, str],
            parameters: Iterable[str]) -> Deck:
    """Reference deck: repeats the OP for agreement checks, then runs AC."""
    span = condition.analysis["frequency_hz"]
    sweep = f"ac dec {AC_POINTS_PER_DECADE} {span['start']!r} {span['stop']!r}"
    output = condition.analysis["output_voltage"]
    signals = " ".join(f"v({output[k]})" for k in ("positive_node", "negative_node"))
    return _deck("ac", condition, nodes, devices, parameters, (sweep, f"write ac.raw {signals}"))


def _deck(name: str, condition: ResolvedCondition, nodes: Iterable[str], devices: dict[str, str],
          parameters: Iterable[str], extra: tuple[str, ...]) -> Deck:
    nodes, parameters = list(nodes), list(parameters)
    control = [".control", "set numdgt=15", "set filetype=ascii", "op", "show all"]
    control += [f"print v({node})" for node in nodes]
    for path in devices.values():
        control += [f"print @{path}[{parameter}]" for parameter in parameters]
    control += ["write op.raw", *extra, "quit", ".endc", ".end"]
    lines = _fixture_lines(condition, excite_input=bool(extra))
    outputs = ("op.raw", "ac.raw") if extra else ("op.raw",)
    analyses = ("op", "ac") if extra else ("op",)
    root = str(condition.config_path.parents[2])
    probes = {"nodes": nodes, "devices": devices, "parameters": parameters}
    return Deck(name, "\n".join(lines + control) + "\n", analyses, outputs, probes, root)


def _raw_plots(path: Path) -> list[str]:
    return re.findall(r"(?im)^plotname:\s*(.+?)\s*$", path.read_text(errors="replace"))


def run(deck: Deck, role: str, out_dir: Path, condition: ResolvedCondition,
        ledger: Ledger) -> RunRecord:
    """Audit, execute and record one deck. Output directories are never reused."""
    requested = audit_deck(deck.text, role, condition)
    if (role in _NOMINAL_ROLES) != (condition.variant == NOMINAL) and role in _VARIANT_SPLIT_ROLES:
        raise ProtocolError(f"role {role!r} does not apply to variant {condition.variant!r}")
    audit_library(condition.pdk_dir, condition.circuit_path)
    version = ngspice_version()
    if int(version.split("-")[1]) != SUPPORTED_NGSPICE_MAJOR:
        raise SimulationError(f"unsupported simulator {version}")
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise ProtocolError(f"refusing to reuse output directory {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)

    deck_file = f"{deck.name}.cir"
    (out_dir / deck_file).write_text(deck.text)
    command = ["ngspice", "-n", "-b", deck_file]
    done = subprocess.run(command, capture_output=True, text=True, cwd=out_dir, timeout=600)
    log = done.stdout + done.stderr
    (out_dir / f"{deck.name}.log").write_text(log)
    if done.returncode or _FAILURE.search(log):
        raise SimulationError(f"ngspice failed (exit {done.returncode}); see {out_dir}")

    plots: list[str] = []
    hashes = {deck_file: sha256_file(out_dir / deck_file)}
    for output in deck.outputs:
        path = out_dir / output
        if not path.exists():
            raise SimulationError(f"expected output is missing: {path}")
        plots += _raw_plots(path)
        hashes[output] = sha256_file(path)
    produced = {_PLOT_ANALYSIS.get(p.lower(), f"unknown:{p}") for p in plots}
    if produced != set(requested) or not produced <= ROLES[role]:
        raise ProtocolError(f"plots {plots} do not match role {role!r} request {requested}")

    record = RunRecord(
        role=role, variant=condition.variant, directory=str(out_dir), deck=deck_file,
        deck_portable_hash=deck.portable_hash, command=command, ngspice_version=version,
        returncode=done.returncode, analyses=sorted(produced), plots=plots,
        probes=deck.probes, output_hashes=hashes,
    )
    (out_dir / "run.json").write_text(json.dumps(asdict(record), indent=2, sort_keys=True) + "\n")
    ledger.append("simulation", {
        k: getattr(record, k) for k in (
            "role", "variant", "deck_portable_hash", "ngspice_version", "analyses", "output_hashes")
    })
    return record


def read_op(record: RunRecord) -> OperatingPoint:
    """Parse and check every requested operating-point value."""
    log_path = Path(record.directory) / record.deck.replace(".cir", ".log")
    text = log_path.read_text()
    values: dict[str, float] = {}
    for key, number in re.findall(r"(?im)^\s*(v\([\w.]+\)|@[\w.]+\[\w+\])\s*=\s*(\S+)\s*$", text):
        values[key.lower()] = float(number)
    probes = record.probes
    voltages: dict[str, float] = {}
    for node in probes["nodes"]:
        voltages[node] = _required(values, f"v({node})")
    devices: dict[str, dict[str, float]] = {}
    for name, path in probes["devices"].items():
        devices[name] = {
            p: _required(values, f"@{path}[{p}]".lower()) for p in probes["parameters"]
        }
    models = sorted(set(re.findall(r"(?m)^\s*(BSIM\w+):", text)))
    return OperatingPoint(voltages, devices, models, sha256_file(log_path))


def _required(values: dict[str, float], key: str) -> float:
    if key not in values or not math.isfinite(values[key]):
        raise SimulationError(f"operating-point value missing or not finite: {key}")
    return values[key]


def read_ac(record: RunRecord, expected_points: int) -> tuple[Any, Any]:
    """Return (frequency, V(pos)-V(neg)) from the audited AC raw file."""
    import numpy as np

    path = Path(record.directory) / "ac.raw"
    text = path.read_text()
    variables = int(re.search(r"(?im)^no\. variables:\s*(\d+)", text).group(1))
    points = int(re.search(r"(?im)^no\. points:\s*(\d+)", text).group(1))
    if points != expected_points or variables != 3:
        raise SimulationError(f"AC output has {points} points and {variables} variables")
    numbers = re.findall(r"(?:^|\s)(-?[\d.]+e[-+]?\d+),(-?[\d.]+e[-+]?\d+)", text.split("Values:", 1)[1], re.I)
    data = np.array(numbers, dtype=float)
    if data.shape != (points * variables, 2) or not np.isfinite(data).all():
        raise SimulationError("AC output is incomplete")
    complex_data = (data[:, 0] + 1j * data[:, 1]).reshape(points, variables)
    return complex_data[:, 0].real, complex_data[:, 1] - complex_data[:, 2]
