"""Evaluate, decompose and reduce a descriptor model.

Pure code. No function here may read reference AC or run a simulator. The full
descriptor model stays authoritative; a reduction is delivered only if it passes
its own limits against that model on the requested grid.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import scipy.linalg as sl

from .model import DescriptorModel

_INFINITE_MODE_RATIO = 1e-13
_MODE_RESIDUAL_LIMIT = 1e-7
_SOLVE_RESIDUAL_LIMIT = 1e-10
_FREQUENCY_SCALE_RAD_S = 2 * np.pi * 1e6


class AnalysisError(ValueError):
    """A numerical check failed."""


@dataclass(frozen=True)
class Response:
    frequency_hz: np.ndarray
    values: np.ndarray
    unit: str = "ohm"
    quantity: str = "delta V(out,neg) / delta I(load)"
    model_identity: str = ""


@dataclass(frozen=True)
class Modes:
    poles: np.ndarray
    residues: np.ndarray
    conditioning: np.ndarray
    infinite_count: int
    max_residual: float


@dataclass(frozen=True)
class ReductionLimits:
    max_db: float = 0.01
    max_deg: float = 0.1


@dataclass(frozen=True)
class PoleResidue:
    delivered: bool
    reason: str
    poles: np.ndarray = field(default_factory=lambda: np.zeros(0, complex))
    residues: np.ndarray = field(default_factory=lambda: np.zeros(0, complex))
    ddc: float = 0.0
    max_db_error: float = float("nan")
    max_deg_error: float = float("nan")
    max_relative_error: float = float("nan")
    unstable_poles: int = 0

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("poles", "residues"):
            data[key] = [[float(v.real), float(v.imag)] for v in getattr(self, key)]
        return data


def laplace(frequency_hz: np.ndarray) -> np.ndarray:
    return 2j * np.pi * np.asarray(frequency_hz, dtype=float)


def _solve_h(G: np.ndarray, C: np.ndarray, b: np.ndarray, c: np.ndarray,
             s_values: np.ndarray) -> np.ndarray:
    out = np.empty(len(s_values), dtype=complex)
    for index, s in enumerate(s_values):
        matrix = G + s * C
        x = np.linalg.solve(matrix, b)
        scale = np.abs(matrix).max() * np.abs(x).max() + np.abs(b).max()
        if np.abs(matrix @ x - b).max() > _SOLVE_RESIDUAL_LIMIT * scale:
            raise AnalysisError(f"solve residual too large at s={s}")
        out[index] = c @ x
    return out


def evaluate(model: DescriptorModel, frequency_hz: np.ndarray) -> Response:
    """Return H on a grid from the full descriptor model."""
    frequency_hz = np.asarray(frequency_hz, dtype=float)
    values = _solve_h(model.G, model.C, model.b, model.c, laplace(frequency_hz))
    return Response(frequency_hz, values, model_identity=model.metadata.get("op_identity", ""))


def dc_value(model: DescriptorModel) -> float:
    value = model.c @ np.linalg.solve(model.G, model.b)
    return float(value)


def _without_output_branch(model: DescriptorModel) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return G, C and the unit output vector with the ESR/capacitor branch removed."""
    branch = model.output_branch
    node = model.nodes.index(branch["node"])
    mid = model.nodes.index(branch["mid"])
    G, C = model.G.copy(), model.C.copy()
    conductance = 1.0 / branch["esr_ohm"]
    G[node, node] -= conductance
    keep = [i for i in range(len(model.nodes)) if i != mid]
    selector = np.zeros(len(keep))
    selector[keep.index(node)] = 1.0
    return G[np.ix_(keep, keep)], C[np.ix_(keep, keep)], selector


def internal_impedance(model: DescriptorModel, frequency_hz: np.ndarray) -> Response:
    """Impedance looking into the regulator with the output branch removed."""
    frequency_hz = np.asarray(frequency_hz, dtype=float)
    G, C, selector = _without_output_branch(model)
    return Response(frequency_hz, _solve_h(G, C, selector, selector, laplace(frequency_hz)))


def combine_output_branch(zint: Response, esr: float, cout: float) -> Response:
    """Sampled H from Zint and a series ESR/capacitor branch."""
    s = laplace(zint.frequency_hz)
    branch = esr + 1.0 / (s * cout)
    return Response(zint.frequency_hz, -1.0 / (1.0 / zint.values + 1.0 / branch))


def modes(model: DescriptorModel) -> Modes:
    """Finite poles and residues from the scaled generalized eigenproblem."""
    scale = 1.0 / np.sqrt(np.abs(np.diag(model.G)) + _FREQUENCY_SCALE_RAD_S * np.abs(np.diag(model.C)))
    D = np.diag(scale)
    G = D @ model.G @ D
    C = _FREQUENCY_SCALE_RAD_S * (D @ model.C @ D)
    b, c = scale * model.b, scale * model.c
    w_alpha_beta, left, right = sl.eig(-G, C, left=True, right=True, homogeneous_eigvals=True)
    alpha, beta = w_alpha_beta
    finite = np.abs(beta) > _INFINITE_MODE_RATIO * np.abs(alpha)
    poles, residues, conditioning, worst = [], [], [], 0.0
    for k in np.where(finite)[0]:
        pole = alpha[k] / beta[k]
        v, w = right[:, k], left[:, k]
        worst = max(worst, float(np.abs((G + pole * C) @ v).max() / max(1.0, abs(pole))))
        denominator = w.conj() @ (C @ v)
        if denominator == 0:
            raise AnalysisError("defective mode")
        poles.append(pole * _FREQUENCY_SCALE_RAD_S)
        residues.append((c @ v) * (w.conj() @ b) / denominator * _FREQUENCY_SCALE_RAD_S)
        conditioning.append(np.linalg.norm(v) * np.linalg.norm(w) / abs(denominator))
    order = np.argsort(np.abs(poles))
    if worst > _MODE_RESIDUAL_LIMIT:
        raise AnalysisError(f"mode residual too large: {worst:.3g}")
    return Modes(np.array(poles)[order], np.array(residues)[order], np.array(conditioning)[order],
                 int((~finite).sum()), worst)


def _pair_groups(poles: np.ndarray) -> list[list[int]]:
    """Group each complex pole with its conjugate; every group is real overall."""
    groups, used = [], set()
    for i, pole in enumerate(poles):
        if i in used:
            continue
        if abs(pole.imag) <= 1e-12 * abs(pole):
            groups.append([i])
            used.add(i)
            continue
        candidates = [j for j in range(len(poles)) if j != i and j not in used]
        j = min(candidates, key=lambda n: abs(poles[n] - pole.conjugate()))
        if abs(poles[j] - pole.conjugate()) > 1e-7 * abs(pole):
            raise AnalysisError("complex pole has no conjugate")
        groups.append([i, j])
        used.update((i, j))
    return groups


def pole_residue_values(poles: np.ndarray, residues: np.ndarray, ddc: float,
                        frequency_hz: np.ndarray) -> np.ndarray:
    s = laplace(frequency_hz)[:, None]
    return ddc + (residues / (s - poles)).sum(axis=1)


def _errors(reduced: np.ndarray, full: np.ndarray) -> tuple[float, float, float]:
    ratio = reduced / full
    return (float(np.abs(20 * np.log10(np.abs(ratio))).max()),
            float(np.abs(np.degrees(np.angle(ratio))).max()),
            float(np.abs(ratio - 1).max()))


def reduce(model: DescriptorModel, frequency_hz: np.ndarray,
           limits: ReductionLimits = ReductionLimits()) -> PoleResidue:
    """Smallest real pole-residue form within limits, or a stated failure."""
    frequency_hz = np.asarray(frequency_hz, dtype=float)
    decomposition = modes(model)
    poles, residues = decomposition.poles, decomposition.residues
    unstable = int((poles.real >= 0).sum())
    if unstable:
        return PoleResidue(False, f"{unstable} unstable poles; not reduced", unstable_poles=unstable)
    full = evaluate(model, frequency_hz).values
    dc = dc_value(model)
    s = laplace(frequency_hz)[:, None]
    # The DC correction absorbs each mode's constant part, so rank what it cannot absorb.
    shaped = np.abs(residues * s / (poles * (s - poles))).T / np.abs(full)
    groups = _pair_groups(poles)
    groups.sort(key=lambda g: -max(shaped[i].max() for i in g))
    kept: list[int] = []
    for group in groups:
        kept += group
        p, r = poles[kept], residues[kept]
        ddc = dc + (r / p).sum()
        if abs(ddc.imag) > 1e-9 * max(abs(ddc.real), abs(dc)):
            raise AnalysisError("reduction DC term is not real")
        ddc = float(ddc.real)
        errors = _errors(pole_residue_values(p, r, ddc, frequency_hz), full)
        if errors[0] <= limits.max_db and errors[1] <= limits.max_deg:
            order = np.argsort(np.abs(p))
            return PoleResidue(True, "within limits", p[order], r[order], ddc, *errors)
    return PoleResidue(False, "no retained mode set met the limits")
