"""Task 3 experiment: where does the small-signal model stop applying?

The AC comparison cannot show this, because the tool and ngspice AC linearize at
one operating point. This compares the same load-current waveform in the full
linear descriptor system and in nonlinear ngspice transient analysis. It runs
only after case C is validated, because the largest step reaches 30 mA.

Declared before any result: steps of 0.1, 1, 5 and 20 mA from the nominal 10 mA
load, a 1 us linear ramp starting at 1 us, a 10 us window, and a 5% limit on the
maximum waveform error divided by the maximum SPICE excursion. The 5% figure is
a chosen engineering threshold, not a universal boundary. Larger steps count
only if the smallest step agrees and its numerics converge.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import scipy.linalg as sl

from . import config, model, plots, simulate, validation, workflows
from .model import DescriptorModel
from .simulate import Deck, ProtocolError, RunRecord

AMPLITUDES_A = (1e-4, 1e-3, 5e-3, 20e-3)
START_S = 1e-6
RISE_S = 1e-6
STOP_S = 10e-6
STEP_S = 2e-9
ERROR_LIMIT = 0.05
CONVERGENCE_LIMIT = 0.01


def load_step(time: np.ndarray, amplitude: float) -> np.ndarray:
    """Incremental load current for the declared ramp."""
    return amplitude * np.clip((time - START_S) / RISE_S, 0.0, 1.0)


def linear_transient(descriptor: DescriptorModel, step: float, amplitude: float,
                     method: str = "trapezoidal") -> tuple[np.ndarray, np.ndarray]:
    """Integrate C x' + G x = b u from rest; return time and incremental output."""
    G, C, b, c = descriptor.G, descriptor.C, descriptor.b, descriptor.c
    time = np.arange(int(round(STOP_S / step)) + 1) * step
    u = load_step(time, amplitude)
    state = np.zeros(len(b))
    output = np.zeros(len(time))
    if method == "trapezoidal":
        factor = sl.lu_factor(2.0 * C / step + G)
        history = 2.0 * C / step - G
        for n in range(1, len(time)):
            state = sl.lu_solve(factor, history @ state + b * (u[n] + u[n - 1]))
            output[n] = c @ state
    elif method == "backward_euler":
        factor = sl.lu_factor(C / step + G)
        history = C / step
        for n in range(1, len(time)):
            state = sl.lu_solve(factor, history @ state + b * u[n])
            output[n] = c @ state
    else:
        raise ValueError(f"unknown integrator {method}")
    return time, output


def transient_deck(condition: config.ResolvedCondition, amplitude: float, step: float) -> Deck:
    """Fixture with a ramped load; nonlinear, so it uses the experiment role."""
    load = condition.parameters["LOAD_A"]
    element = condition.analysis["input_element"].lower()
    t1, t2 = START_S, START_S + RISE_S
    wave = f"PWL(0 {load!r} {t1!r} {load!r} {t2!r} {load + amplitude!r} {STOP_S!r} {load + amplitude!r})"
    lines = []
    for line in simulate._fixture_lines(condition, False):
        parts = line.split()
        if parts and parts[0].lower() == element:
            lines.append(" ".join(parts[:3]) + " " + wave)
        else:
            lines.append(line)
    output = condition.analysis["output_voltage"]
    signals = " ".join(f"v({output[k]})" for k in ("positive_node", "negative_node"))
    control = [".control", "set numdgt=15", "set filetype=ascii", f"tran {step!r} {STOP_S!r}",
               f"write tran.raw {signals}", "quit", ".endc", ".end"]
    return Deck("tran", "\n".join(lines + control) + "\n", ("tran",), ("tran.raw",), {},
                str(condition.config_path.parents[2]))


def read_transient(record: RunRecord) -> tuple[np.ndarray, np.ndarray]:
    """Return time and incremental V(pos)-V(neg) from the audited raw file."""
    text = (Path(record.directory) / "tran.raw").read_text()
    table = np.array(text.split("Values:", 1)[1].split(), dtype=float).reshape(-1, 4)
    time, voltage = table[:, 1], table[:, 2] - table[:, 3]
    if not np.isfinite(table).all() or len(time) < 100 or not np.isclose(time[-1], STOP_S):
        raise simulate.SimulationError("transient output is incomplete")
    return time, voltage - voltage[0]


@dataclass(frozen=True)
class StepResult:
    amplitude_a: float
    max_error_v: float
    max_excursion_v: float
    relative_error: float
    settled_linear_v: float
    settled_spice_v: float
    within_limit: bool


def score(amplitude: float, time: np.ndarray, linear: np.ndarray, spice_time: np.ndarray,
          spice: np.ndarray) -> StepResult:
    sampled = np.interp(time, spice_time, spice)
    error = float(np.abs(linear - sampled).max())
    excursion = float(np.abs(sampled).max())
    relative = error / excursion
    return StepResult(amplitude, error, excursion, relative, float(linear[-1]), float(sampled[-1]),
                      relative <= ERROR_LIMIT)


def _require_validated(out: Path, config_path: Path) -> None:
    variants = [v["id"] for v in workflows.read_json(config_path)["variants"]]
    finished = simulate.Ledger(out / "ledger.jsonl").events("validation_finished")
    done = {entry["payload"]["variant"] for entry in finished}
    missing = [v for v in variants if v not in done]
    if missing:
        raise ProtocolError(f"validate {missing} before the experiment")
    validation.verify_run(config_path, out)


def run(config_path: Path, out: Path) -> dict[str, Any]:
    """Run the declared experiment on the nominal model."""
    _require_validated(out, config_path)
    directory = out / "experiment"
    if directory.exists():
        raise ProtocolError(f"{directory} already exists")
    condition = config.resolve(config_path)
    ledger = simulate.Ledger(out / "ledger.jsonl")
    ledger.verify()
    _, op = workflows._nominal_origin(condition, out)
    descriptor = model.build(condition, workflows.load_circuit(condition), op)

    def spice(amplitude: float, step: float, name: str) -> tuple[np.ndarray, np.ndarray]:
        record = simulate.run(transient_deck(condition, amplitude, step), "experiment",
                              directory / name, condition, ledger)
        return read_transient(record)

    results, traces = [], {}
    time, unit = linear_transient(descriptor, STEP_S, 1.0)
    for amplitude in AMPLITUDES_A:
        spice_time, response = spice(amplitude, STEP_S, f"step_{amplitude * 1e3:g}mA")
        results.append(score(amplitude, time, unit * amplitude, spice_time, response))
        traces[amplitude] = np.interp(time, spice_time, response) / amplitude

    small = AMPLITUDES_A[0]
    half_time, half = linear_transient(descriptor, STEP_S / 2, small)
    euler_time, euler = linear_transient(descriptor, STEP_S / 2, small, "backward_euler")
    fine_time, fine = spice(small, STEP_S / 2, "convergence_half_step")
    reference = np.interp(time, fine_time, fine)
    peak = float(np.abs(reference).max())
    numerics = {
        "linear_halved_step_relative": float(np.abs(half[::2] - unit * small).max()) / peak,
        "linear_backward_euler_relative": float(np.abs(euler[::2] - half[::2]).max()) / peak,
        "spice_halved_step_relative": float(np.abs(reference - traces[small] * small).max()) / peak,
        "limit": CONVERGENCE_LIMIT,
    }
    numerics["converged"] = all(numerics[k] <= CONVERGENCE_LIMIT for k in numerics if k.endswith("relative"))
    baseline_valid = bool(numerics["converged"] and results[0].within_limit)
    exceeded = [r.amplitude_a for r in results if not r.within_limit]
    summary = {
        "declared": {"amplitudes_a": list(AMPLITUDES_A), "start_s": START_S, "rise_s": RISE_S,
                     "stop_s": STOP_S, "step_s": STEP_S, "error_limit": ERROR_LIMIT},
        "steps": [vars(r) for r in results],
        "numerics": numerics,
        "baseline_valid": baseline_valid,
        "first_amplitude_over_limit_a": exceeded[0] if exceeded and baseline_valid else None,
    }
    workflows.write_json(directory / "summary.json", summary)
    plots.step_figure(directory / "load_step.png", time, unit, traces)
    ledger.append("experiment_finished", {
        "baseline_valid": baseline_valid,
        "first_amplitude_over_limit_a": summary["first_amplitude_over_limit_a"],
    })
    return summary
