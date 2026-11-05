"""Sequence analysis and reference validation; own reference and report files.

Outside the frozen construction identity. Reports may be recomputed from saved
arrays, but nothing here may replace a frozen prediction.
"""
from __future__ import annotations

import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np

from . import compare, config, model, plots, simulate, workflows
from .analysis import Response
from .simulate import ProtocolError

LLM_BUNDLE_FILES = ("prompt.md", "metadata.json", "response.txt", "parsed.json")


def _reference(condition: config.ResolvedCondition, circuit: model.Circuit, role: str,
               directory: Path, ledger: simulate.Ledger) -> tuple[Response, simulate.OperatingPoint]:
    deck = simulate.ac_deck(condition, circuit.probe_nodes, circuit.device_paths, model.OP_PARAMETERS)
    record = simulate.run(deck, role, directory, condition, ledger)
    frequency, values = simulate.read_ac(record, len(workflows.frequency_grid(condition)))
    response = Response(frequency, values)
    workflows.save_response(response, directory / "response.npz")
    op = simulate.read_op(record)
    workflows.save_op(op, directory / "operating_point.json")
    return response, op


def _report(case: Path, title: str, prediction: Response, reference: Response,
            frozen_op: simulate.OperatingPoint, reference_op: simulate.OperatingPoint,
            limits: dict[str, float]) -> dict[str, Any]:
    agreement = compare.op_agreement(frozen_op, reference_op)
    comparison = compare.compare(prediction, reference, limits)
    summary = {"comparison": comparison.to_json(), "op_agreement": agreement}
    workflows.write_json(case / "comparison" / "metrics.json", summary)
    plots.response_figure(case / "comparison" / "response.png", title,
                          reference.frequency_hz, prediction.values, reference.values)
    if not agreement["agrees"]:
        raise ProtocolError(f"reference bias disagrees with the model: {agreement['failures']}")
    return summary


def analyze(config_path: Path, out: Path, circuit: Path | None = None) -> dict[str, Any]:
    """Build the nominal model and compare it with nominal ngspice AC."""
    built = workflows.construct_nominal(config_path, out, circuit)
    case = out / "nominal"
    ledger = simulate.Ledger(out / "ledger.jsonl")
    reference, reference_op = _reference(built.condition, built.circuit, "nominal_validation",
                                         case / "reference", ledger)
    return _report(case, "Nominal: model built from .op vs ngspice AC", built.response, reference,
                   built.op, reference_op, workflows.comparison_limits(built.condition))


def validate(config_path: Path, variant: str, out: Path) -> dict[str, Any]:
    """Run one variant's AC reference only after verifying its frozen prediction."""
    condition = config.resolve(config_path, variant)
    case = out / variant
    prediction_dir = case / "prediction"
    manifest = workflows.verify_manifest(prediction_dir, condition)
    if (case / "reference").exists():
        raise ProtocolError(f"{variant} already has a reference result")
    ledger = simulate.Ledger(out / "ledger.jsonl")
    ledger.verify()
    ledger.append("validation_started", {"variant": variant,
                                         "manifest_hash": manifest["manifest_hash"]})
    circuit = workflows.load_circuit(condition)
    reference, reference_op = _reference(condition, circuit, "validation", case / "reference", ledger)
    prediction = workflows.load_response(prediction_dir / "transfer" / "response.npz")
    frozen_op = workflows.load_op(prediction_dir / "op" / "operating_point.json")
    summary = _report(case, f"Case {variant}: frozen prediction vs ngspice AC", prediction,
                      reference, frozen_op, reference_op, manifest["comparison_limits"])
    ledger.append("validation_finished", {
        "variant": variant, "manifest_hash": manifest["manifest_hash"],
        "within_limits": summary["comparison"]["within_limits"]})
    return summary


def check_llm_bundle(path: Path, config_path: Path) -> dict[str, Any]:
    """Require a usable archived LLM response before any simulation starts."""
    missing = [name for name in LLM_BUNDLE_FILES if not (path / name).is_file()]
    if missing:
        raise ProtocolError(f"LLM archive {path} is missing {missing}")
    try:
        bundle = workflows.read_json(path / "parsed.json")
        metadata = workflows.read_json(path / "metadata.json")
        if not isinstance(metadata, dict) or not metadata:
            raise ValueError("metadata.json must be a nonempty object")
        for name in ("prompt.md", "response.txt"):
            if not (path / name).read_text().strip():
                raise ValueError(f"{name} is empty")
        if not isinstance(bundle, dict) or not isinstance(bundle.get("variant"), str):
            raise ValueError("parsed.json must specify a variant")
        if bundle["variant"] == config.NOMINAL:
            raise ValueError("the LLM must predict a changed case")
        condition = config.resolve(config_path, bundle["variant"])
        grid = workflows.frequency_grid(condition)
        anchors = bundle.get("anchors")
        if not isinstance(anchors, list) or not anchors:
            raise ValueError("anchors must be a nonempty list")
        for row in anchors:
            if not isinstance(row, dict):
                raise ValueError("each anchor must be an object")
            values = [row.get(k) for k in ("hz", "real_ohm", "imag_ohm")]
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in values):
                raise ValueError("anchor values must be finite numbers")
            hz, real, imag = values
            if hz <= 0 or not np.isclose(grid, hz, rtol=1e-6, atol=0).any():
                raise ValueError("anchor frequencies must be on the reference grid")
            if real == 0 and imag == 0:
                raise ValueError("anchor responses must be nonzero for dB comparison")
    except (OSError, ValueError) as error:
        raise ProtocolError(f"LLM archive {path} is invalid: {error}") from error
    return bundle


def compare_llm(config_path: Path, archive: Path, out: Path) -> dict[str, Any]:
    """Compare an archived LLM response with the tool and its reference."""
    bundle = check_llm_bundle(archive, config_path)
    case = out / bundle["variant"]
    if not (case / "reference" / "response.npz").exists():
        raise ProtocolError(f"validate {bundle['variant']} before comparing the LLM response")
    prediction = workflows.load_response(case / "prediction" / "transfer" / "response.npz")
    reference = workflows.load_response(case / "reference" / "response.npz")
    anchors = np.array([row["hz"] for row in bundle["anchors"]])
    values = np.array([complex(row["real_ohm"], row["imag_ohm"]) for row in bundle["anchors"]])
    result = compare.anchor_comparison(anchors, values, prediction, reference)
    result["llm_peak"] = bundle.get("peak")
    workflows.write_json(out / "llm" / "comparison.json", result)
    plots.llm_figure(out / "llm" / "comparison.png", reference.frequency_hz, prediction.values,
                     reference.values, anchors, values)
    return result


def verify_run(config_path: Path, out: Path) -> dict[str, Any]:
    """Recheck a finished run: materials, ledger order and every frozen prediction."""
    condition = config.resolve(config_path)
    mismatches = config.verify_supplied_materials(condition.config_path)
    if mismatches:
        raise ProtocolError(f"supplied files changed: {mismatches}")
    ledger = simulate.Ledger(out / "ledger.jsonl")
    ledger.verify()
    events = ledger.events()
    if not events:
        raise ProtocolError(f"no ledger found in {out}")
    workflows._nominal_origin(condition, out)
    variants = {}
    for variant in [v["id"] for v in workflows.read_json(config_path)["variants"]]:
        resolved = config.resolve(config_path, variant)
        manifest = workflows.verify_manifest(out / variant / "prediction", resolved)
        case_events = [e for e in events if e["payload"].get("variant") == variant]
        frozen = [e for e in case_events if e["event"] == "prediction_frozen"]
        if len(frozen) != 1 or frozen[0]["payload"]["manifest_hash"] != manifest["manifest_hash"]:
            raise ProtocolError(f"{variant}: the ledger does not match the frozen manifest")
        started = [e for e in case_events if e["event"] == "validation_started"]
        finished = [e for e in case_events if e["event"] == "validation_finished"]
        reference = [e for e in case_events if e["event"] == "simulation"
                     and e["payload"].get("role") == "validation"]
        if any(len(group) != 1 for group in (started, reference, finished)):
            raise ProtocolError(f"{variant}: validation is incomplete or recorded more than once")
        if any(e["payload"].get("manifest_hash") != manifest["manifest_hash"]
               for e in (started[0], finished[0])):
            raise ProtocolError(f"{variant}: validation refers to a different manifest")
        if not (frozen[0]["sequence"] < started[0]["sequence"]
                < reference[0]["sequence"] < finished[0]["sequence"]):
            raise ProtocolError(f"{variant}: validation is not recorded after the freeze")
        _verify_reference(out / variant / "reference", resolved, reference[0]["payload"])
        variants[variant] = manifest["manifest_hash"]
    return {"ledger_entries": len(events), "variants": variants}


def _verify_reference(directory: Path, condition: config.ResolvedCondition,
                      recorded: dict[str, Any]) -> None:
    """Check reference artifacts against the simulation's ledger entry."""
    hashes = recorded.get("output_hashes", {})
    if (set(recorded.get("analyses", [])) != {"op", "ac"}
            or set(hashes) != {"ac.cir", "op.raw", "ac.raw"}):
        raise ProtocolError(f"{condition.variant}: incomplete reference simulation record")
    for name, digest in hashes.items():
        path = directory / name
        if not path.is_file() or config.sha256_file(path) != digest:
            raise ProtocolError(f"{condition.variant}: reference {name} is missing or altered")
    try:
        record_data = workflows.read_json(directory / "run.json")
        if any(record_data.get(k) != v for k, v in recorded.items()):
            raise ProtocolError(f"{condition.variant}: reference run record was altered")
        # Saved runs retain the original machine's paths; use this checkout.
        record_data["directory"] = str(directory)
        record = simulate.RunRecord(**record_data)
        frequency, values = simulate.read_ac(record, len(workflows.frequency_grid(condition)))
        response = workflows.load_response(directory / "response.npz")
        if not (np.array_equal(response.frequency_hz, frequency)
                and np.array_equal(response.values, values)):
            raise ProtocolError(f"{condition.variant}: reference response differs from raw AC")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ProtocolError(f"{condition.variant}: reference artifacts are incomplete: {error}") from error


def reproduce(config_path: Path, llm_archive: Path, out: Path) -> dict[str, Any]:
    """Rerun everything in a fresh directory. A rerun is not a new blind experiment."""
    from . import experiment

    check_llm_bundle(llm_archive, config_path)
    if out.exists() and any(out.iterdir()):
        raise ProtocolError(f"{out} must be new or empty")
    analyze(config_path, out)
    variants = [v["id"] for v in workflows.read_json(config_path)["variants"]]
    for variant in variants:
        workflows.predict(config_path, variant, out)
    shutil.copytree(llm_archive, out / "llm")
    results = {variant: validate(config_path, variant, out) for variant in variants}
    llm = compare_llm(config_path, out / "llm", out)
    summary = {"label": "reproduction, not a blind run", "variants": results, "llm": llm,
               "experiment": experiment.run(config_path, out)}
    workflows.write_json(out / "summary.json", summary)
    return summary
