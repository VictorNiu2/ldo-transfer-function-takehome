"""Read a physical story out of the saved models. Runs no simulation.

Reduces each case to the regulator's own output impedance Zint(s), fits it as a
resistor in series with an inductor, and compares that small model with the full
model. Also scales the feedback divider in the saved matrices, at fixed bias, to
identify the mode near 3 MHz. Interpretation only: nothing here is a prediction.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path

import numpy as np
import scipy.linalg as sl

from ldotf import analysis, config, workflows
from ldotf.model import DescriptorModel

CASES = {"nominal": "nominal/model", "A": "A/prediction/model", "B": "B/prediction/model",
         "C": "C/prediction/model"}
INDUCTANCE_FREQUENCY_HZ = 1e4
DIVIDER_SCALES = (2.0, 1.0, 0.5, 0.25)


def pair(poles: np.ndarray) -> complex:
    return complex(next(p for p in poles if p.imag > 0))


def internal_zeros(descriptor: DescriptorModel) -> np.ndarray:
    """Zeros of Zint: poles of the same network with the output node grounded."""
    G, C, selector = analysis._without_output_branch(descriptor)
    keep = np.flatnonzero(selector == 0)
    eigenvalues = sl.eigvals(-G[np.ix_(keep, keep)], C[np.ix_(keep, keep)])
    finite = eigenvalues[np.isfinite(eigenvalues) & (np.abs(eigenvalues) < 1e13)]
    return finite[np.argsort(np.abs(finite))]


def error(model_values: np.ndarray, full: np.ndarray) -> dict[str, float]:
    ratio = model_values / full
    return {"max_db": float(np.abs(20 * np.log10(np.abs(ratio))).max()),
            "max_deg": float(np.abs(np.degrees(np.angle(ratio))).max())}


def describe(descriptor: DescriptorModel, grid: np.ndarray) -> dict[str, object]:
    branch = descriptor.output_branch
    esr, cout = branch["esr_ohm"], branch["cout_f"]
    z = analysis.internal_impedance(descriptor, np.array([10.0, INDUCTANCE_FREQUENCY_HZ, 1e6, 3e6]))
    resistance = float(z.values[0].real)
    inductance = float(z.values[1].imag / (2 * np.pi * INDUCTANCE_FREQUENCY_HZ))
    s = analysis.laplace(grid)
    small = -1 / (1 / (resistance + s * inductance) + 1 / (esr + 1 / (s * cout)))
    full = analysis.evaluate(descriptor, grid).values
    pole = pair(analysis.modes(descriptor).poles)
    natural = abs(pole) / (2 * np.pi)
    zeros = internal_zeros(descriptor)
    peak = int(np.argmax(np.abs(full)))
    return {
        "resistance_ohm": resistance,
        "inductance_nh": inductance * 1e9,
        "inductance_at_1mhz_nh": float(z.values[2].imag / (2 * np.pi * 1e6)) * 1e9,
        "real_z_at_1mhz_ohm": float(z.values[2].real),
        "real_z_at_3mhz_ohm": float(z.values[3].real),
        "r_over_l_hz": resistance / inductance / (2 * np.pi),
        "first_internal_zero_hz": float(abs(zeros[0]) / (2 * np.pi)),
        "lc_resonance_hz": float(1 / (2 * np.pi * np.sqrt(inductance * cout))),
        "pole_natural_hz": float(natural),
        "pole_damping": float(-pole.real / abs(pole)),
        "esr_zero_hz": float(1 / (2 * np.pi * esr * cout)),
        "peak_over_dc": float(np.abs(full[peak]) / abs(full[0])),
        "rl_model_vs_full": error(small, full),
    }


def scale_divider(descriptor: DescriptorModel, scale: float, top_ohm: float,
                  bottom_ohm: float) -> DescriptorModel:
    """Scale both divider resistors in the matrices, leaving bias values fixed."""
    changed = copy.deepcopy(descriptor)
    i, j = changed.nodes.index("vout"), changed.nodes.index("fb_div")
    top_delta = (1 / scale - 1) / top_ohm
    changed.G[i, i] += top_delta
    changed.G[j, j] += top_delta + (1 / scale - 1) / bottom_ohm
    changed.G[i, j] -= top_delta
    changed.G[j, i] -= top_delta
    return changed


def divider_sensitivity(descriptor: DescriptorModel, top_ohm: float,
                        bottom_ohm: float) -> list[dict[str, float]]:
    rows = []
    for scale in DIVIDER_SCALES:
        scaled = scale_divider(descriptor, scale, top_ohm, bottom_ohm)
        poles = analysis.modes(scaled).poles
        real = poles[np.abs(poles.imag) < 1e-6 * np.abs(poles)]
        rows.append({"scale": scale, "real_mode_hz": float(abs(real[0]) / (2 * np.pi)),
                     "main_pair_damping": float(-pair(poles).real / abs(pair(poles))),
                     "main_pair_hz": float(abs(pair(poles)) / (2 * np.pi))})
    return rows


def estimates(devices: dict[str, dict[str, float]], feedback: float) -> dict[str, float]:
    """Hand estimates of R and L from named device values."""
    pass_device = devices["xpass"]
    gate_c = pass_device["cgg"] + pass_device["cgso"] + pass_device["cgdo"]
    gm_ota, gm_pass = devices["xinp"]["gm"], pass_device["gm"]
    gain = gm_ota / (devices["xlout"]["gds"] + devices["xinn"]["gds"])
    return {"gate_capacitance_f": gate_c, "gm_ota_s": gm_ota, "gm_pass_s": gm_pass,
            "amplifier_gain": gain, "resistance_estimate_ohm": 1 / (feedback * gain * gm_pass),
            "inductance_estimate_nh": gate_c / (feedback * gm_ota * gm_pass) * 1e9}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conditions", type=Path)
    parser.add_argument("run_directory", type=Path)
    parser.add_argument("output", type=Path, help="summary JSON to write")
    arguments = parser.parse_args()
    parameters = config.resolve(arguments.conditions).parameters
    top, bottom = parameters["RFB_TOP_OHM"], parameters["RFB_BOTTOM_OHM"]
    feedback = bottom / (top + bottom)
    grid = 10 * 10 ** (np.arange(601) / 100)
    models = {k: workflows.load_model(arguments.run_directory / v) for k, v in CASES.items()}
    nominal = models["nominal"]
    index = nominal.nodes.index("fb_div")
    fb_capacitance = float(nominal.C[index, index])
    operating_points = {"nominal": "nominal/op", "C": "C/prediction/op"}
    summary = {
        "label": "post-reference interpretation; nothing here is a prediction",
        "cases": {name: describe(model, grid) for name, model in models.items()},
        "hand_estimates": {
            name: estimates(workflows.load_op(
                arguments.run_directory / path / "operating_point.json").devices, feedback)
            for name, path in operating_points.items()},
        "fb_capacitance_f": fb_capacitance,
        "divider_rc_estimate_hz": 1 / (2 * np.pi * (top * bottom / (top + bottom)) * fb_capacitance),
        "divider_sensitivity": divider_sensitivity(nominal, top, bottom),
    }
    workflows.write_json(arguments.output, summary)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
