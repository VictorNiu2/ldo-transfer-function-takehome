"""Reference comparisons. Pure code outside the frozen construction identity.

Nothing here may change a model or choose prediction order or parameters.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import numpy as np

from .analysis import Response
from .simulate import OperatingPoint

OP_VOLTAGE_ABSOLUTE = 1e-6
OP_VOLTAGE_RELATIVE = 1e-6
OP_CURRENT_ABSOLUTE = 1e-9
OP_CURRENT_RELATIVE = 1e-5
_GRID_TOLERANCE = 1e-9


class ComparisonError(ValueError):
    """The two responses cannot be compared."""


@dataclass(frozen=True)
class Comparison:
    max_db_error: float
    max_db_error_hz: float
    max_deg_error: float
    max_deg_error_hz: float
    max_relative_error: float
    max_relative_error_hz: float
    low_frequency: dict[str, float]
    high_frequency: dict[str, float]
    peak: dict[str, float]
    limits: dict[str, float]
    within_limits: bool

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def _worst(errors: np.ndarray, frequency: np.ndarray) -> tuple[float, float]:
    index = int(np.argmax(np.abs(errors)))
    return float(abs(errors[index])), float(frequency[index])


def compare(prediction: Response, reference: Response, limits: dict[str, float]) -> Comparison:
    """Compare two responses on one grid; phase is safe across +/-180 degrees."""
    f = reference.frequency_hz
    if len(f) != len(prediction.frequency_hz) or not np.allclose(
            prediction.frequency_hz, f, rtol=_GRID_TOLERANCE, atol=0):
        raise ComparisonError("prediction and reference grids differ")
    p, r = prediction.values, reference.values
    if not (np.isfinite(p).all() and np.isfinite(r).all()) or (r == 0).any():
        raise ComparisonError("responses must be finite with a nonzero reference")
    ratio = p / r
    db = 20 * np.log10(np.abs(ratio))
    degrees = np.degrees(np.angle(ratio))
    relative = np.abs(p - r) / np.abs(r)
    max_db, max_db_hz = _worst(db, f)
    max_deg, max_deg_hz = _worst(degrees, f)
    max_rel, max_rel_hz = _worst(relative, f)
    i_p, i_r = int(np.argmax(np.abs(p))), int(np.argmax(np.abs(r)))
    return Comparison(
        max_db, max_db_hz, max_deg, max_deg_hz, max_rel, max_rel_hz,
        low_frequency={"hz": float(f[0]), "predicted_real_ohm": float(p[0].real),
                       "reference_real_ohm": float(r[0].real)},
        high_frequency={"hz": float(f[-1]), "predicted_abs_ohm": float(abs(p[-1])),
                        "reference_abs_ohm": float(abs(r[-1]))},
        peak={"predicted_hz": float(f[i_p]), "predicted_abs_ohm": float(abs(p[i_p])),
              "reference_hz": float(f[i_r]), "reference_abs_ohm": float(abs(r[i_r]))},
        limits=dict(limits),
        within_limits=bool(max_db <= limits["max_db"] and max_deg <= limits["max_deg"]),
    )


def op_agreement(model_op: OperatingPoint, reference_op: OperatingPoint) -> dict[str, Any]:
    """Check that a reference run sat at the same bias as the frozen model."""
    if model_op.voltages.keys() != reference_op.voltages.keys():
        raise ComparisonError("operating points cover different nodes")
    if model_op.devices.keys() != reference_op.devices.keys():
        raise ComparisonError("operating points cover different devices")
    failures: list[str] = []
    worst_v, worst_i = 0.0, 0.0
    for node, value in model_op.voltages.items():
        delta = abs(value - reference_op.voltages[node])
        worst_v = max(worst_v, delta)
        if delta > OP_VOLTAGE_ABSOLUTE + OP_VOLTAGE_RELATIVE * abs(value):
            failures.append(f"v({node}) differs by {delta:.3g} V")
    for name, values in model_op.devices.items():
        delta = abs(values["id"] - reference_op.devices[name]["id"])
        worst_i = max(worst_i, delta)
        if delta > OP_CURRENT_ABSOLUTE + OP_CURRENT_RELATIVE * abs(values["id"]):
            failures.append(f"id({name}) differs by {delta:.3g} A")
    return {"agrees": not failures, "failures": failures,
            "max_voltage_delta_v": worst_v, "max_current_delta_a": worst_i}


def anchor_comparison(anchors_hz: np.ndarray, llm: np.ndarray, tool: Response,
                      reference: Response) -> dict[str, Any]:
    """Compare stated LLM values at grid anchors, with no interpolation."""
    f = reference.frequency_hz
    index = [int(np.argmin(np.abs(np.log(f / a)))) for a in anchors_hz]
    if not np.allclose(f[index], anchors_hz, rtol=1e-6, atol=0):
        raise ComparisonError("LLM anchors are not on the reference grid")
    rows = []
    for position, i in enumerate(index):
        r = reference.values[i]
        rows.append({
            "hz": float(f[i]),
            "reference_abs_ohm": float(abs(r)),
            "llm_db_error": float(20 * np.log10(abs(llm[position] / r))),
            "llm_deg_error": float(np.degrees(np.angle(llm[position] / r))),
            "tool_db_error": float(20 * np.log10(abs(tool.values[i] / r))),
            "tool_deg_error": float(np.degrees(np.angle(tool.values[i] / r))),
        })
    return {"rows": rows,
            "llm_max_db_error": max(abs(row["llm_db_error"]) for row in rows),
            "llm_max_deg_error": max(abs(row["llm_deg_error"]) for row in rows),
            "tool_max_db_error": max(abs(row["tool_db_error"]) for row in rows),
            "tool_max_deg_error": max(abs(row["tool_deg_error"]) for row in rows)}
