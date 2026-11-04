"""Construction, prediction, freezing and their artifacts.

This file is part of the frozen construction identity. It must never read
reference AC.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from . import analysis, config, model, simulate
from .config import ResolvedCondition, sha256_file, sha256_json
from .simulate import Ledger, OperatingPoint, ProtocolError

BRANCH_ONLY_KEYS = frozenset({"COUT_F", "ESR_OHM"})
CONSTRUCTION_FILES = ("__init__.py", "config.py", "simulate.py", "model.py", "analysis.py",
                      "workflows.py")
BRANCH_LIMITS = {"max_db": 0.1, "max_deg": 1.0}
BIAS_CHANGE_LIMITS = {"max_db": 0.5, "max_deg": 3.0}
REDUCTION_LIMITS = analysis.ReductionLimits(max_db=0.01, max_deg=0.1)


def construction_identity() -> dict[str, str]:
    package = Path(__file__).parent
    return {name: sha256_file(package / name) for name in CONSTRUCTION_FILES}


def frequency_grid(condition: ResolvedCondition) -> np.ndarray:
    span = condition.analysis["frequency_hz"]
    per_decade = simulate.AC_POINTS_PER_DECADE
    count = int(round(per_decade * np.log10(span["stop"] / span["start"]))) + 1
    return span["start"] * 10 ** (np.arange(count) / per_decade)


def comparison_limits(condition: ResolvedCondition) -> dict[str, float]:
    if condition.overrides.keys() <= BRANCH_ONLY_KEYS:
        return dict(BRANCH_LIMITS)
    return dict(BIAS_CHANGE_LIMITS)


def load_circuit(condition: ResolvedCondition) -> model.Circuit:
    return model.parse_circuit(
        condition.circuit_path.read_text(), condition.fixture_path.read_text(),
        (condition.pdk_dir / "models_fet.spice").read_text())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True, default=float) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text())


def save_model(descriptor: model.DescriptorModel, directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    np.savez(directory / "model.npz", G=descriptor.G, C=descriptor.C, b=descriptor.b, c=descriptor.c)
    write_json(directory / "model.json", {"nodes": descriptor.nodes, "metadata": descriptor.metadata})


def load_model(directory: Path) -> model.DescriptorModel:
    arrays = np.load(directory / "model.npz")
    info = read_json(directory / "model.json")
    return model.DescriptorModel(arrays["G"], arrays["C"], arrays["b"], arrays["c"],
                                 info["nodes"], info["metadata"])


def save_response(response: analysis.Response, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, frequency_hz=response.frequency_hz, real=response.values.real,
             imag=response.values.imag)
    rows = np.column_stack([
        response.frequency_hz, response.values.real, response.values.imag,
        np.abs(response.values), np.degrees(np.angle(response.values))])
    np.savetxt(path.with_suffix(".csv"), rows, delimiter=",", comments="",
               header="frequency_hz,real_ohm,imag_ohm,magnitude_ohm,phase_deg")


def load_response(path: Path) -> analysis.Response:
    data = np.load(path)
    return analysis.Response(data["frequency_hz"], data["real"] + 1j * data["imag"])


def save_op(op: OperatingPoint, path: Path) -> None:
    write_json(path, op.to_json())


def load_op(path: Path) -> OperatingPoint:
    return OperatingPoint.from_json(read_json(path))


def _operating_point(condition: ResolvedCondition, circuit: model.Circuit, role: str,
                     directory: Path, ledger: Ledger) -> OperatingPoint:
    deck = simulate.op_deck(condition, circuit.probe_nodes, circuit.device_paths, model.OP_PARAMETERS)
    record = simulate.run(deck, role, directory / "op", condition, ledger)
    op = simulate.read_op(record)
    save_op(op, directory / "op" / "operating_point.json")
    return op


def _check_materials(condition: ResolvedCondition) -> None:
    mismatches = config.verify_supplied_materials(condition.config_path)
    if mismatches:
        raise ProtocolError(f"supplied files changed: {mismatches}")


def _transfer_artifacts(descriptor: model.DescriptorModel, condition: ResolvedCondition,
                        directory: Path) -> tuple[analysis.Response, analysis.PoleResidue]:
    """Evaluate, reduce and cross-check one case; write its transfer function."""
    grid = frequency_grid(condition)
    response = analysis.evaluate(descriptor, grid)
    reduction = analysis.reduce(descriptor, grid, REDUCTION_LIMITS)
    branch = descriptor.output_branch
    recombined = analysis.combine_output_branch(
        analysis.internal_impedance(descriptor, grid), branch["esr_ohm"], branch["cout_f"])
    decomposition = analysis.modes(descriptor)
    save_response(response, directory / "response.npz")
    write_json(directory / "transfer_function.json", {
        "authoritative_form": "H(s) = c^T solve(G + s*C, b); see model.npz",
        "unit": "ohm",
        "dc_value_ohm": analysis.dc_value(descriptor),
        "reduced_form": "H(s) = Ddc + sum_k r_k/(s - p_k), p and r in rad/s",
        "reduction": reduction.to_json(),
        "finite_poles_rad_s": [[p.real, p.imag] for p in decomposition.poles],
        "algebraic_modes": decomposition.infinite_count,
        "max_mode_conditioning": float(decomposition.conditioning.max()),
        "max_mode_residual": decomposition.max_residual,
        "branch_identity_max_relative_error": float(
            np.abs(recombined.values / response.values - 1).max()),
    })
    return response, reduction


@dataclass(frozen=True)
class Construction:
    condition: ResolvedCondition
    circuit: model.Circuit
    op: OperatingPoint
    descriptor: model.DescriptorModel
    response: analysis.Response
    reduction: analysis.PoleResidue


def start_run(out: Path) -> Ledger:
    out.mkdir(parents=True, exist_ok=True)
    ledger = Ledger(out / "ledger.jsonl")
    ledger.verify()
    if not (out / "environment.json").exists():
        write_json(out / "environment.json", simulate.environment_record())
    return ledger


def construct_nominal(config_path: Path, out: Path, circuit_path: Path | None = None) -> Construction:
    """Build the nominal model from one operating point."""
    condition = config.resolve(config_path, circuit=circuit_path)
    _check_materials(condition)
    directory = out / "nominal"
    if (directory / "model").exists():
        raise ProtocolError(f"nominal model already exists in {out}")
    ledger = start_run(out)
    write_json(directory / "inputs.json", {
        "condition": condition.canonical, "condition_identity": condition.identity,
        "materials_identity": condition.materials_identity,
        "construction_code": construction_identity(),
    })
    circuit = load_circuit(condition)
    op = _operating_point(condition, circuit, "model_construction", directory, ledger)
    descriptor = model.build(condition, circuit, op)
    save_model(descriptor, directory / "model")
    response, reduction = _transfer_artifacts(descriptor, condition, directory / "transfer")
    ledger.append("model_constructed", {
        "variant": condition.variant, "op_identity": op.identity,
        "inputs_sha256": sha256_file(directory / "inputs.json"),
        "operating_point_sha256": sha256_file(directory / "op" / "operating_point.json"),
    })
    return Construction(condition, circuit, op, descriptor, response, reduction)


def _nominal_origin(condition: ResolvedCondition, out: Path) -> tuple[dict[str, Any], OperatingPoint]:
    """Load the nominal OP after proving it belongs to these inputs and code."""
    directory = out / "nominal"
    if not (directory / "inputs.json").exists():
        raise ProtocolError("run analyze before predict")
    inputs = read_json(directory / "inputs.json")
    if inputs["materials_identity"] != condition.materials_identity:
        raise ProtocolError("the nominal model was built from different materials")
    if inputs["construction_code"] != construction_identity():
        raise ProtocolError("the nominal model was built by different construction code")
    if inputs["condition_identity"] != condition.identity:
        raise ProtocolError("the nominal model was built for a different nominal condition")
    ledger = Ledger(out / "ledger.jsonl")
    ledger.verify()
    records = [e["payload"] for e in ledger.events("model_constructed")
               if e["payload"]["variant"] == config.NOMINAL]
    if len(records) != 1:
        raise ProtocolError("the nominal model needs exactly one construction record")
    record = records[0]
    if record.get("inputs_sha256") != sha256_file(directory / "inputs.json"):
        raise ProtocolError("the nominal inputs were altered or lack a construction hash")
    op_path = directory / "op" / "operating_point.json"
    if not op_path.is_file() or record.get("operating_point_sha256") != sha256_file(op_path):
        raise ProtocolError("the nominal operating point was altered or lacks a construction hash")
    op = load_op(op_path)
    log_path = directory / "op" / "op.log"
    if (op.identity != record["op_identity"] or not log_path.is_file()
            or sha256_file(log_path) != op.identity):
        raise ProtocolError("the nominal operating point source was altered")
    return {"condition_identity": inputs["condition_identity"], "op_identity": op.identity,
            "operating_point_sha256": sha256_file(op_path)}, op


def _may_reuse_op(condition: ResolvedCondition, nominal: ResolvedCondition) -> bool:
    """Reuse needs branch-only changes and every other input identical."""
    if not condition.overrides.keys() <= BRANCH_ONLY_KEYS:
        return False
    same = {k: v for k, v in condition.parameters.items() if k not in BRANCH_ONLY_KEYS}
    base = {k: v for k, v in nominal.parameters.items() if k not in BRANCH_ONLY_KEYS}
    return same == base and condition.materials_identity == nominal.materials_identity


def predict(config_path: Path, variant: str, out: Path) -> dict[str, Any]:
    """Predict and freeze one variant. Never reads or runs AC."""
    if variant == config.NOMINAL:
        raise ProtocolError("nominal is analyzed, not predicted")
    condition = config.resolve(config_path, variant)
    nominal = config.resolve(config_path)
    _check_materials(condition)
    case = out / variant
    if (case / "prediction").exists():
        raise ProtocolError(f"{variant} already has a prediction; use a new run directory")
    if (case / "reference").exists():
        raise ProtocolError(f"{variant} already has a reference result")
    ledger = start_run(out)
    origin, nominal_op = _nominal_origin(nominal, out)
    circuit = load_circuit(condition)
    directory = case / "prediction"
    if _may_reuse_op(condition, nominal):
        op, reused = nominal_op, True
        save_op(op, directory / "op" / "operating_point.json")
    else:
        op, reused = _operating_point(condition, circuit, "prediction", directory, ledger), False
    descriptor = model.build(condition, circuit, op)
    save_model(descriptor, directory / "model")
    _, reduction = _transfer_artifacts(descriptor, condition, directory / "transfer")
    return freeze(condition, directory, op, origin if reused else None, ledger, reduction)


def _hash_tree(directory: Path) -> dict[str, str]:
    return {str(p.relative_to(directory)): sha256_file(p)
            for p in sorted(directory.rglob("*"))
            if p.is_file() and p.name != "manifest.json"}


def freeze(condition: ResolvedCondition, directory: Path, op: OperatingPoint,
           nominal_origin: dict[str, Any] | None, ledger: Ledger,
           reduction: analysis.PoleResidue) -> dict[str, Any]:
    """Bind a prediction's inputs, code, OP, model and response by hash."""
    body = {
        "variant": condition.variant,
        "condition": condition.canonical,
        "condition_identity": condition.identity,
        "construction_code": construction_identity(),
        "op_identity": op.identity,
        "reused_nominal_origin": nominal_origin,
        "approximations": list(model.APPROXIMATIONS),
        "comparison_limits": comparison_limits(condition),
        "reduction_limits": {"max_db": REDUCTION_LIMITS.max_db, "max_deg": REDUCTION_LIMITS.max_deg},
        "reduction_delivered": reduction.delivered,
        "files": _hash_tree(directory),
    }
    manifest = {**body, "manifest_hash": sha256_json(body)}
    write_json(directory / "manifest.json", manifest)
    ledger.append("prediction_frozen", {"variant": condition.variant,
                                        "manifest_hash": manifest["manifest_hash"]})
    return manifest


def verify_manifest(directory: Path, condition: ResolvedCondition) -> dict[str, Any]:
    """Recheck a frozen prediction against its bytes, inputs and code."""
    path = directory / "manifest.json"
    if not path.exists():
        raise ProtocolError(f"no frozen prediction at {directory}")
    manifest = read_json(path)
    body = {k: v for k, v in manifest.items() if k != "manifest_hash"}
    if sha256_json(body) != manifest["manifest_hash"]:
        raise ProtocolError("the manifest was altered")
    if manifest["variant"] != condition.variant or manifest["condition_identity"] != condition.identity:
        raise ProtocolError("the frozen prediction belongs to a different condition")
    if manifest["construction_code"] != construction_identity():
        raise ProtocolError("construction code changed after this prediction was frozen")
    if _hash_tree(directory) != manifest["files"]:
        raise ProtocolError("a frozen prediction file is missing, added or altered")
    return manifest
