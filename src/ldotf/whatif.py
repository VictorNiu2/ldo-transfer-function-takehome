"""Sweep the output capacitor and ESR without simulating.

Changing only the output branch leaves the bias alone, so one operating point
covers the whole map. A few off-grid points are then checked against ngspice AC.
This is an application of the frozen nominal model, not a blind prediction.
"""
from __future__ import annotations

import copy
import dataclasses
import time
from pathlib import Path
from typing import Any

import numpy as np

from . import analysis, compare, config, model, plots, simulate, workflows
from .analysis import Response
from .simulate import ProtocolError

COUT_RANGE_F = (0.22e-6, 10e-6)
ESR_RANGE_OHM = (5e-3, 500e-3)
GRID_POINTS = 41
SPOT_CHECKS = ((0.22e-6, 0.005), (0.47e-6, 0.02), (2.2e-6, 0.3), (4.7e-6, 0.01))
SPOT_LIMITS = {"max_db": 0.1, "max_deg": 1.0}


def with_branch(descriptor: model.DescriptorModel, esr: float, cout: float) -> model.DescriptorModel:
    """Copy a model with a new ESR and output capacitor. The bias must be unchanged."""
    changed = copy.deepcopy(descriptor)
    branch = descriptor.output_branch
    node, mid = changed.nodes.index(branch["node"]), changed.nodes.index(branch["mid"])
    delta = 1.0 / esr - 1.0 / branch["esr_ohm"]
    changed.G[node, node] += delta
    changed.G[mid, mid] += delta
    changed.G[node, mid] -= delta
    changed.G[mid, node] -= delta
    changed.C[mid, mid] += cout - branch["cout_f"]
    changed.metadata["output_branch"] = {**branch, "esr_ohm": esr, "cout_f": cout}
    return changed


def damping(descriptor: model.DescriptorModel, band_hz: float) -> float:
    """Lowest damping ratio among complex poles below band_hz."""
    poles = analysis.modes(descriptor).poles
    complex_poles = poles[(np.abs(poles.imag) > 1e-9 * np.abs(poles))
                          & (np.abs(poles) < 2 * np.pi * band_hz)]
    if not len(complex_poles):
        return 1.0
    return float((-complex_poles.real / np.abs(complex_poles)).min())


def sweep(descriptor: model.DescriptorModel, grid: np.ndarray) -> dict[str, np.ndarray]:
    """Peak ratio and damping across the Cout and ESR grid."""
    cout = np.geomspace(*COUT_RANGE_F, GRID_POINTS)
    esr = np.geomspace(*ESR_RANGE_OHM, GRID_POINTS)
    zint = analysis.internal_impedance(descriptor, grid)
    dc = abs(analysis.dc_value(descriptor))
    peak = np.zeros((len(esr), len(cout)))
    zeta = np.zeros_like(peak)
    for i, r in enumerate(esr):
        for j, c in enumerate(cout):
            peak[i, j] = np.abs(analysis.combine_output_branch(zint, r, c).values).max() / dc
            zeta[i, j] = damping(with_branch(descriptor, r, c), grid[-1])
    return {"cout_f": cout, "esr_ohm": esr, "peak_over_dc": peak, "damping": zeta}


def _spot_check(condition: config.ResolvedCondition, descriptor: model.DescriptorModel,
                nominal_op: simulate.OperatingPoint, circuit: model.Circuit, grid: np.ndarray,
                index: int, cout: float, esr: float, out: Path,
                ledger: simulate.Ledger) -> dict[str, Any]:
    spot = dataclasses.replace(
        condition, variant=f"whatif{index}",
        parameters={**condition.parameters, "COUT_F": cout, "ESR_OHM": esr})
    deck = simulate.ac_deck(spot, circuit.probe_nodes, circuit.device_paths, model.OP_PARAMETERS)
    started = time.perf_counter()
    record = simulate.run(deck, "experiment", out / f"spot_{index}", spot, ledger)
    seconds = time.perf_counter() - started
    frequency, values = simulate.read_ac(record, len(grid))
    predicted = analysis.evaluate(with_branch(descriptor, esr, cout), grid)
    comparison = compare.compare(predicted, Response(frequency, values), SPOT_LIMITS)
    return {"cout_f": cout, "esr_ohm": esr, "ac_seconds": seconds,
            "max_db_error": comparison.max_db_error, "max_deg_error": comparison.max_deg_error,
            "within_limits": comparison.within_limits,
            "op_agreement": compare.op_agreement(nominal_op, simulate.read_op(record))["agrees"]}


def run(config_path: Path, run_directory: Path, out: Path) -> dict[str, Any]:
    """Map peaking from a finished run's nominal model, then spot-check it."""
    condition = config.resolve(config_path)
    workflows._nominal_origin(condition, run_directory)
    if out.exists() and any(out.iterdir()):
        raise ProtocolError(f"{out} must be new or empty")
    descriptor = workflows.load_model(run_directory / "nominal" / "model")
    nominal_op = workflows.load_op(run_directory / "nominal" / "op" / "operating_point.json")
    grid = workflows.frequency_grid(condition)

    started = time.perf_counter()
    table = sweep(descriptor, grid)
    sweep_seconds = time.perf_counter() - started

    ledger = simulate.Ledger(out / "ledger.jsonl")
    circuit = workflows.load_circuit(condition)
    spots = [_spot_check(condition, descriptor, nominal_op, circuit, grid, i, c, r, out, ledger)
             for i, (c, r) in enumerate(SPOT_CHECKS, start=1)]
    worst = np.unravel_index(int(np.argmin(table["damping"])), table["damping"].shape)
    points = table["damping"].size
    mean_ac = float(np.mean([s["ac_seconds"] for s in spots]))
    summary = {
        "label": "application of the nominal model, not a blind prediction",
        "grid": {"points": points, "cout_f": list(COUT_RANGE_F), "esr_ohm": list(ESR_RANGE_OHM)},
        "sweep_seconds": sweep_seconds,
        "mean_ac_seconds_per_point": mean_ac,
        "lowest_damping": {"damping": float(table["damping"][worst]),
                           "cout_f": float(table["cout_f"][worst[1]]),
                           "esr_ohm": float(table["esr_ohm"][worst[0]])},
        "highest_peak_over_dc": float(table["peak_over_dc"].max()),
        "all_stable_on_grid": bool((table["damping"] > 0).all()),
        "spot_checks": spots,
    }
    workflows.write_json(out / "summary.json", summary)
    np.savez(out / "map.npz", **table)
    marks = {"Nominal": (1e-6, 0.05, (-48, 6)), "A": (1.2e-6, 0.05, (6, 5)), "B": (1e-6, 0.1, (6, 5))}
    plots.whatif_figure(out / "whatif.png", table, marks, [(c, r) for c, r in SPOT_CHECKS])
    return summary
