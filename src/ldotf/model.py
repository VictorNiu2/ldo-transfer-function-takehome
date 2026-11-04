"""Parse the supported netlist and stamp the small-signal descriptor model.

Pure code: text and parsed data go in, data comes out. No file or simulator
access. The model solves (G + sC)x = b*u with y = c^T*x, so H(s) = c^T
solve(G + sC, b).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

import numpy as np

from .config import ResolvedCondition
from .simulate import OperatingPoint

GROUND = "0"
SUPPORTED_DEVICE_MODELS = ["BSIM4v5"]
CHARGE_TERMINALS = "gdsb"
OP_PARAMETERS = tuple(
    "gm gds gmbs id isub vds vgs vbs vdsat vth cgso cgdo cgbo capbd capbs gbd gbs "
    "m nf l w nrd nrs rbodymod rgatemod trnqsmod acnqsmod geomod".split()
) + tuple(f"c{a}{b}" for a in CHARGE_TERMINALS for b in CHARGE_TERMINALS)
_REQUIRED_MODEL_OPTIONS = {
    "rdsmod": "0", "rgatemod": "0", "igcmod": "0", "igbmod": "0", "acnqsmod": "0",
    "trnqsmod": "0", "rbodymod": "1", "capmod": "2", "geomod": "0", "permod": "1",
}
_SUPPORTED_CELLS = {"sky130_fd_pr__nfet_01v8": "n", "sky130_fd_pr__pfet_01v8": "p"}
_SERIES_R_CHECK_RELATIVE = 2e-3
_SERIES_R_CHECK_ABSOLUTE_V = 1e-7
_CHARGE_SUM_LIMIT = 1e-9
_KCL_LIMIT_A = 1e-8
APPROXIMATIONS = (
    "Quasi-static linearization about one DC operating point (acnqsmod=trnqsmod=0).",
    "rbodymod=1 body resistors omitted: intrinsic body nodes are tied to the external body.",
    "Impact-ionization and gate-induced currents are not stamped (igcmod=igbmod=0).",
    "Ideal voltage sources are AC shorts and ideal current sources other than the input are AC opens.",
    "Forward-mode devices only; a reverse-biased device is rejected.",
)
PARAMETER_SOURCES = (
    ("Device connections, l, w, nf, m", "Parsed circuit file and resolved wrapper instance"),
    ("gm, gds, gmbs, charge derivatives, overlap and junction terms",
     "ngspice OP values; already scaled by multiplicity"),
    ("Extrinsic Rs, Rd",
     "swx_nrds and nrd expressions parsed from the supplied wrapper, checked against the OP voltage drop"),
    ("External R and C, supply, reference, load, bias, corner, temperature",
     "Resolved fixture plus nominal configuration and one variant's overrides"),
)


class ModelError(ValueError):
    """The circuit or operating point is outside the supported contract."""


@dataclass(frozen=True)
class WrapperFormula:
    cell: str
    rsh_slope: float
    rsh_offset: float
    nrd_numerator: float

    def series_resistance(self, w_um: float, nf: float, m: float) -> float:
        return (self.rsh_slope * nf / w_um + self.rsh_offset) * (self.nrd_numerator / w_um) / m


@dataclass(frozen=True)
class DeviceInstance:
    name: str
    path: str
    polarity: str
    drain: str
    gate: str
    source: str
    body: str
    l_um: float
    w_um: float
    nf: float
    m: float
    wrapper: WrapperFormula


@dataclass(frozen=True)
class Element:
    kind: str
    name: str
    a: str
    b: str
    value: str


@dataclass(frozen=True)
class Circuit:
    devices: tuple[DeviceInstance, ...]
    elements: tuple[Element, ...]
    nets: dict[str, str]

    def net(self, node: str) -> str:
        return self.nets[node]

    @property
    def probe_nodes(self) -> list[str]:
        return sorted(n for n in self.nets if n != GROUND)

    @property
    def device_paths(self) -> dict[str, str]:
        return {d.name: d.path for d in self.devices}


@dataclass
class DescriptorModel:
    G: np.ndarray
    C: np.ndarray
    b: np.ndarray
    c: np.ndarray
    nodes: list[str]
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def output_branch(self) -> dict[str, Any]:
        return self.metadata["output_branch"]


def parse_wrapper(model_text: str, cell: str) -> WrapperFormula:
    """Read one wrapper's resistance expressions; require uniform options."""
    match = re.search(rf"(?is)\.subckt\s+{cell}\s+d g s b.*?\.ends", model_text)
    if match is None:
        raise ModelError(f"wrapper {cell} not found in the supplied models")
    body = match.group(0)
    for option, required in _REQUIRED_MODEL_OPTIONS.items():
        values = set(re.findall(rf"(?i)(?<![a-z_]){option}\s*=\s*([-\d.eE]+)", body))
        if values != {required}:
            raise ModelError(f"{cell}: {option} values {sorted(values)} are not supported")
    if set(re.findall(r"(?i)(?<![a-z_])rsh\s*=\s*(\{\w+\}|\S+)", body)) != {"{swx_nrds}"}:
        raise ModelError(f"{cell}: rsh does not use swx_nrds in every bin")
    rsh = re.search(r"swx_nrds\s*=\s*\{([\d.]+)\*nf/w\+([\d.]+)\}", body)
    nrd = re.search(r"\bnrd\s*=\s*\{([\d.]+)/w\}", body)
    nrs = re.search(r"\bnrs\s*=\s*\{([\d.]+)/w\}", body)
    if not (rsh and nrd and nrs) or nrd.group(1) != nrs.group(1):
        raise ModelError(f"{cell}: unsupported series-resistance expressions")
    return WrapperFormula(cell, float(rsh.group(1)), float(rsh.group(2)), float(nrd.group(1)))


def _statements(text: str) -> list[str]:
    lines = [line.strip() for line in text.splitlines()]
    if any(line.startswith("+") for line in lines):
        raise ModelError("continuation lines are not supported")
    return [line for line in lines if line and not line.startswith("*")]


def _parse_subckt(text: str) -> tuple[str, list[str], list[list[str]]]:
    statements = _statements(text)
    if not statements or not statements[0].lower().startswith(".subckt"):
        raise ModelError("the circuit file must start with one .subckt")
    if statements[-1].lower().split()[0] != ".ends":
        raise ModelError("the circuit file must end with .ends")
    header = statements[0].lower().split()
    body = [line.lower().split() for line in statements[1:-1]]
    return header[1], header[2:], body


def _parse_device(fields: list[str], ports: dict[str, str], instance: str,
                  wrappers: dict[str, WrapperFormula]) -> DeviceInstance:
    if not fields[0].startswith("x") or len(fields) < 6:
        raise ModelError(f"unsupported subcircuit statement: {' '.join(fields)}")
    cell = fields[5]
    if cell not in _SUPPORTED_CELLS:
        raise ModelError(f"unsupported device cell {cell}")
    values: dict[str, float] = {"m": 1.0}
    for token in fields[6:]:
        key, _, value = token.partition("=")
        if key not in {"l", "w", "nf", "m"} or not value:
            raise ModelError(f"unsupported device parameter {token}")
        values[key] = float(value)
    if not {"l", "w", "nf"} <= values.keys():
        raise ModelError(f"{fields[0]} needs l, w and nf")
    mapped = [ports.get(n, f"{instance}.{n}") for n in fields[1:5]]
    return DeviceInstance(
        name=fields[0], path=f"m.{instance}.{fields[0]}.m{cell}",
        polarity=_SUPPORTED_CELLS[cell], drain=mapped[0], gate=mapped[1], source=mapped[2],
        body=mapped[3], l_um=values["l"], w_um=values["w"], nf=values["nf"], m=values["m"],
        wrapper=wrappers[cell],
    )


def _source_value(fields: list[str]) -> str:
    tokens = fields[3:]
    if tokens and tokens[0] == "dc":
        tokens = tokens[1:]
    if len(tokens) != 1:
        raise ModelError(f"unsupported source: {' '.join(fields)}")
    return tokens[0]


def parse_circuit(circuit_text: str, fixture_text: str, model_text: str) -> Circuit:
    """Parse the supported transistor netlist and fixture into one circuit."""
    subckt, port_names, body = _parse_subckt(circuit_text)
    wrappers = {cell: parse_wrapper(model_text, cell) for cell in _SUPPORTED_CELLS}
    elements: list[Element] = []
    instance_fields: list[list[str]] = []
    for line in _statements(fixture_text)[1:] if fixture_text else []:
        fields = line.lower().split()
        head = fields[0]
        if head.startswith("."):
            continue
        kind = head[0]
        if kind == "x":
            instance_fields.append(fields)
        elif kind in "ri" or kind in "vc":
            value = _source_value(fields) if kind in "vi" else fields[3]
            elements.append(Element(kind, head, fields[1], fields[2], value))
        else:
            raise ModelError(f"unsupported fixture element {head}")
    if len(instance_fields) != 1 or instance_fields[0][-1] != subckt:
        raise ModelError(f"the fixture must instantiate {subckt} exactly once")
    instance = instance_fields[0]
    connections = instance[1:-1]
    if len(connections) != len(port_names):
        raise ModelError("the subcircuit instance does not match its ports")
    ports = dict(zip(port_names, connections))
    devices = tuple(_parse_device(f, ports, instance[0], wrappers) for f in body)
    if len({d.name for d in devices}) != len(devices) or not devices:
        raise ModelError("device names must be present and unique")

    parent: dict[str, str] = {}
    def find(node: str) -> str:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node
    for element in elements:
        find(element.a), find(element.b)
        if element.kind == "v":
            a, b = find(element.a), find(element.b)
            keep, drop = (a, b) if a == GROUND or b != GROUND else (b, a)
            parent[drop] = keep
    for device in devices:
        for node in (device.drain, device.gate, device.source, device.body):
            find(node)
    find(GROUND)
    nets = {node: find(node) for node in list(parent)}
    return Circuit(devices, tuple(elements), nets)


def _value(token: str, parameters: dict[str, float]) -> float:
    match = re.fullmatch(r"\{(\w+)\}", token)
    if match:
        lookup = {k.lower(): v for k, v in parameters.items()}
        if match.group(1) not in lookup:
            raise ModelError(f"unknown parameter {token}")
        return lookup[match.group(1)]
    suffix = {"m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12, "k": 1e3, "meg": 1e6}
    number = re.fullmatch(r"([-\d.eE+]+)(meg|[munpk])?", token)
    if number is None:
        raise ModelError(f"unsupported value {token}")
    return float(number.group(1)) * suffix.get(number.group(2) or "", 1.0)


class Stamper:
    """Accumulate conductance and capacitance stamps on named nodes."""

    def __init__(self, nodes: Iterable[str]) -> None:
        self.nodes = list(nodes)
        self.index = {node: i for i, node in enumerate(self.nodes)}
        size = len(self.nodes)
        self.G = np.zeros((size, size))
        self.C = np.zeros((size, size))

    def _add(self, matrix: np.ndarray, row: str, column: str, value: float) -> None:
        if row in self.index and column in self.index:
            matrix[self.index[row], self.index[column]] += value

    def admittance(self, matrix: np.ndarray, a: str, b: str, value: float) -> None:
        self._add(matrix, a, a, value)
        self._add(matrix, b, b, value)
        self._add(matrix, a, b, -value)
        self._add(matrix, b, a, -value)

    def conductance(self, a: str, b: str, value: float) -> None:
        self.admittance(self.G, a, b, value)

    def capacitance(self, a: str, b: str, value: float) -> None:
        self.admittance(self.C, a, b, value)

    def transistor(self, drain: str, gate: str, source: str, body: str,
                   values: dict[str, float]) -> None:
        """Stamp one forward-mode device on its intrinsic terminals."""
        gm, gds, gmbs = values["gm"], values["gds"], values["gmbs"]
        for row, sign in ((drain, 1.0), (source, -1.0)):
            self._add(self.G, row, gate, sign * gm)
            self._add(self.G, row, drain, sign * gds)
            self._add(self.G, row, body, sign * gmbs)
            self._add(self.G, row, source, -sign * (gm + gds + gmbs))
        self.conductance(drain, body, values["gbd"])
        self.conductance(source, body, values["gbs"])
        terminals = {"g": gate, "d": drain, "s": source, "b": body}
        for i, row in terminals.items():
            for j, column in terminals.items():
                self._add(self.C, row, column, values[f"c{i}{j}"])
        self.capacitance(gate, source, values["cgso"])
        self.capacitance(gate, drain, values["cgdo"])
        self.capacitance(gate, body, values["cgbo"])
        self.capacitance(drain, body, values["capbd"])
        self.capacitance(source, body, values["capbs"])


def check_device(device: DeviceInstance, values: dict[str, float],
                 voltages: dict[str, float]) -> dict[str, float]:
    """Fail closed on unsupported states; return per-device diagnostics."""
    name = device.name
    for key, expected in (("rbodymod", 1), ("rgatemod", 0), ("trnqsmod", 0), ("acnqsmod", 0),
                          ("geomod", 0), ("m", device.m), ("nf", device.nf)):
        if values[key] != expected:
            raise ModelError(f"{name}: {key}={values[key]} is not supported or disagrees with the netlist")
    if not math.isclose(values["w"] * 1e6, device.w_um, rel_tol=1e-9):
        raise ModelError(f"{name}: width disagrees with the netlist")
    if not math.isclose(values["l"] * 1e6, device.l_um, rel_tol=1e-9):
        raise ModelError(f"{name}: length disagrees with the netlist")

    matrix = np.array([[values[f"c{a}{b}"] for b in CHARGE_TERMINALS] for a in CHARGE_TERMINALS])
    worst = max(np.abs(matrix.sum(axis=0)).max(), np.abs(matrix.sum(axis=1)).max())
    if worst > _CHARGE_SUM_LIMIT * np.abs(matrix).max():
        raise ModelError(f"{name}: capacitance matrix does not conserve charge")

    sign = 1.0 if device.polarity == "n" else -1.0
    external_vds = sign * (voltages[device.drain] - voltages[device.source])
    if external_vds <= 0:
        raise ModelError(f"{name}: reverse or zero-Vds operation is not supported")
    resistance = device.wrapper.series_resistance(device.w_um, device.nf, device.m)
    measured_drop = external_vds - abs(values["vds"])
    expected_drop = 2 * resistance * abs(values["id"])
    limit = _SERIES_R_CHECK_ABSOLUTE_V + _SERIES_R_CHECK_RELATIVE * expected_drop
    if abs(measured_drop - expected_drop) > limit:
        raise ModelError(
            f"{name}: series drop {measured_drop:.6g} V disagrees with wrapper {expected_drop:.6g} V")
    return {
        "series_resistance_ohm": resistance,
        "series_drop_measured_v": measured_drop,
        "series_drop_wrapper_v": expected_drop,
        "saturation_margin_v": abs(values["vds"]) - values["vdsat"],
        "gm_over_id": values["gm"] / abs(values["id"]),
    }


def _kcl_residuals(circuit: Circuit, op: OperatingPoint,
                   parameters: dict[str, float]) -> dict[str, float]:
    """Sum DC current leaving each non-ground net."""
    totals: dict[str, float] = {}
    def leaving(node: str, current: float) -> None:
        net = circuit.net(node)
        if net != GROUND:
            totals[net] = totals.get(net, 0.0) + current
    def volts(node: str) -> float:
        return 0.0 if circuit.net(node) == GROUND else op.voltages[node]
    for element in circuit.elements:
        if element.kind == "r":
            current = (volts(element.a) - volts(element.b)) / _value(element.value, parameters)
        elif element.kind == "i":
            current = _value(element.value, parameters)
        else:
            continue
        leaving(element.a, current)
        leaving(element.b, -current)
    for device in circuit.devices:
        current = abs(op.devices[device.name]["id"]) * (1.0 if device.polarity == "n" else -1.0)
        leaving(device.drain, current)
        leaving(device.source, -current)
    return totals


def _input_output(circuit: Circuit, stamper: Stamper,
                  analysis: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, str, str]:
    name = analysis["input_element"].lower()
    matches = [e for e in circuit.elements if e.name == name and e.kind == "i"]
    direction = analysis["input_positive_direction"]
    source, sink = direction["from"].lower(), direction["to"].lower()
    if len(matches) != 1 or (matches[0].a, matches[0].b) != (source, sink):
        raise ModelError(f"input element {name} does not match the configured direction")
    size = len(stamper.nodes)
    b, c = np.zeros(size), np.zeros(size)
    for node, sign in ((source, -1.0), (sink, 1.0)):
        if circuit.net(node) in stamper.index:
            b[stamper.index[circuit.net(node)]] += sign
    output = analysis["output_voltage"]
    for node, sign in ((output["positive_node"], 1.0), (output["negative_node"], -1.0)):
        if circuit.net(node.lower()) in stamper.index:
            c[stamper.index[circuit.net(node.lower())]] += sign
    return b, c, source, sink


def _output_branch(circuit: Circuit, parameters: dict[str, float]) -> dict[str, Any]:
    resistor = [e for e in circuit.elements if e.value == "{esr_ohm}"]
    capacitor = [e for e in circuit.elements if e.value == "{cout_f}"]
    if len(resistor) != 1 or len(capacitor) != 1:
        raise ModelError("the fixture must have one ESR resistor and one output capacitor")
    r, cap = resistor[0], capacitor[0]
    joint = ({r.a, r.b} & {cap.a, cap.b})
    if len(joint) != 1:
        raise ModelError("the ESR resistor and output capacitor must be in series")
    mid = joint.pop()
    outer = r.a if r.b == mid else r.b
    other = cap.a if cap.b == mid else cap.b
    if circuit.net(other) != GROUND:
        raise ModelError("the output capacitor must return to ground")
    return {"node": circuit.net(outer), "mid": circuit.net(mid),
            "esr_ohm": parameters["ESR_OHM"], "cout_f": parameters["COUT_F"]}


def build(condition: ResolvedCondition, circuit: Circuit, op: OperatingPoint) -> DescriptorModel:
    """Stamp one condition's descriptor model from one operating point."""
    if op.device_models != SUPPORTED_DEVICE_MODELS:
        raise ModelError(f"unsupported device models {op.device_models}")
    parameters = condition.parameters
    diagnostics = {
        d.name: check_device(d, op.devices[d.name], op.voltages) for d in circuit.devices
    }
    residuals = _kcl_residuals(circuit, op, parameters)
    if residuals and max(abs(v) for v in residuals.values()) > _KCL_LIMIT_A:
        raise ModelError(f"DC current balance failed: {residuals}")

    external = sorted(set(circuit.nets.values()) - {GROUND})
    internal = [f"{d.name}.{side}" for d in circuit.devices for side in ("d", "s")]
    stamper = Stamper(external + internal)
    for element in circuit.elements:
        a, b = circuit.net(element.a), circuit.net(element.b)
        if element.kind == "r":
            stamper.conductance(a, b, 1.0 / _value(element.value, parameters))
        elif element.kind == "c":
            stamper.capacitance(a, b, _value(element.value, parameters))
    for device in circuit.devices:
        resistance = diagnostics[device.name]["series_resistance_ohm"]
        drain, source = f"{device.name}.d", f"{device.name}.s"
        stamper.conductance(circuit.net(device.drain), drain, 1.0 / resistance)
        stamper.conductance(circuit.net(device.source), source, 1.0 / resistance)
        stamper.transistor(drain, circuit.net(device.gate), source, circuit.net(device.body),
                           op.devices[device.name])
    b, c, source, sink = _input_output(circuit, stamper, condition.analysis)
    return DescriptorModel(
        stamper.G, stamper.C, b, c, stamper.nodes,
        metadata={
            "variant": condition.variant,
            "condition_identity": condition.identity,
            "op_identity": op.identity,
            "quantity": "delta V(out,neg) / delta I(load)",
            "input": {"element": condition.analysis["input_element"], "from": source,
                      "to": sink, "unit": "A"},
            "output": {**condition.analysis["output_voltage"], "unit": "V"},
            "transfer_unit": "ohm",
            "output_branch": _output_branch(circuit, parameters),
            "approximations": list(APPROXIMATIONS),
            "parameter_sources": [list(row) for row in PARAMETER_SOURCES],
            "device_diagnostics": diagnostics,
            "dc_kcl_residual_a": residuals,
        },
    )
