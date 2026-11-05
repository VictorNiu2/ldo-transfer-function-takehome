"""Comparison figures. Plots draw supplied arrays and compute no metrics."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

SURFACE = "#fcfcfb"
TEXT = "#0b0b0b"
MUTED = "#52514e"
GRID = "#e6e5e0"
SERIES = ("#2a78d6", "#eb6834")
STEP_SERIES = ("#2a78d6", "#eb6834", "#1baf7a", "#eda100")
LLM_SERIES = "#6250d6"


def anchored_phase_deg(values: np.ndarray) -> np.ndarray:
    """Continuous phase starting from the negative load-to-voltage DC sign."""
    return np.degrees(np.unwrap(np.angle(-values))) - 180.0


def _style(axis: plt.Axes, ylabel: str) -> None:
    axis.set_facecolor(SURFACE)
    axis.set_xscale("log")
    axis.set_ylabel(ylabel, color=MUTED)
    axis.grid(True, which="major", color=GRID, linewidth=0.6)
    axis.tick_params(colors=MUTED, length=0)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(GRID)


def response_figure(path: Path, title: str, frequency: np.ndarray, model: np.ndarray,
                    reference: np.ndarray | None = None, model_label: str = "Model",
                    reference_label: str = "ngspice AC") -> None:
    """Magnitude and phase, plus error panels when a reference exists."""
    rows = 4 if reference is not None else 2
    ratios = [3, 3, 1.4, 1.4][:rows]
    figure, axes = plt.subplots(rows, 1, sharex=True, figsize=(8, 2.1 * rows + 1),
                                height_ratios=ratios, facecolor=SURFACE, layout="constrained")
    _style(axes[0], "|H| (ohm)")
    axes[0].set_yscale("log")
    _style(axes[1], "Phase (deg)")
    axes[0].plot(frequency, np.abs(model), color=SERIES[0], linewidth=2, label=model_label)
    axes[1].plot(frequency, anchored_phase_deg(model), color=SERIES[0], linewidth=2)
    if reference is not None:
        for axis, trace in ((axes[0], np.abs(reference)), (axes[1], anchored_phase_deg(reference))):
            axis.plot(frequency, trace, color=SERIES[1], linewidth=2, linestyle=(0, (4, 3)),
                      label=reference_label if axis is axes[0] else None)
        ratio = model / reference
        _style(axes[2], "Error (dB)")
        _style(axes[3], "Error (deg)")
        axes[2].plot(frequency, 20 * np.log10(np.abs(ratio)), color=TEXT, linewidth=1.5)
        axes[3].plot(frequency, np.degrees(np.angle(ratio)), color=TEXT, linewidth=1.5)
        axes[0].legend(frameon=False, labelcolor=MUTED, loc="upper left")
    axes[0].set_title(title, color=TEXT, loc="left", fontsize=12)
    axes[-1].set_xlabel("Frequency (Hz)", color=MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def llm_figure(path: Path, frequency: np.ndarray, tool: np.ndarray, reference: np.ndarray,
               anchors_hz: np.ndarray, llm: np.ndarray) -> None:
    """SPICE and tool curves, with the LLM's stated values as markers only."""
    figure, axes = plt.subplots(2, 1, sharex=True, figsize=(8, 6), facecolor=SURFACE,
                                layout="constrained")
    _style(axes[0], "|H| (ohm)")
    axes[0].set_yscale("log")
    _style(axes[1], "Phase (deg)")
    axes[0].plot(frequency, np.abs(tool), color=SERIES[0], linewidth=2, label="ldotf")
    axes[0].plot(frequency, np.abs(reference), color=SERIES[1], linewidth=2,
                 linestyle=(0, (4, 3)), label="ngspice AC")
    axes[1].plot(frequency, anchored_phase_deg(tool), color=SERIES[0], linewidth=2)
    axes[1].plot(frequency, anchored_phase_deg(reference), color=SERIES[1], linewidth=2,
                 linestyle=(0, (4, 3)))
    axes[0].scatter(anchors_hz, np.abs(llm), color=LLM_SERIES, marker="D", s=36, zorder=3,
                    label="Blind LLM")
    axes[1].scatter(anchors_hz, anchored_phase_deg(llm), color=LLM_SERIES, marker="D", s=36,
                    zorder=3)
    axes[0].legend(frameon=False, labelcolor=MUTED, loc="upper left")
    axes[0].set_title("Case C: blind LLM, tool and ngspice AC", color=TEXT, loc="left", fontsize=12)
    axes[-1].set_xlabel("Frequency (Hz)", color=MUTED)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150)
    plt.close(figure)


def step_figure(path: Path, time: np.ndarray, linear: np.ndarray,
                traces: dict[float, np.ndarray]) -> None:
    """Output change per ampere of load step: one linear curve, one SPICE curve per step."""
    figure, axis = plt.subplots(figsize=(8, 4.2), facecolor=SURFACE, layout="constrained")
    axis.set_facecolor(SURFACE)
    axis.grid(True, color=GRID, linewidth=0.6)
    axis.tick_params(colors=MUTED, length=0)
    for side in ("top", "right", "left"):
        axis.spines[side].set_visible(False)
    axis.spines["bottom"].set_color(GRID)
    for color, (amplitude, trace) in zip(STEP_SERIES, traces.items()):
        axis.plot(time * 1e6, trace, color=color, linewidth=2, label=f"ngspice, +{amplitude * 1e3:g} mA")
    axis.plot(time * 1e6, linear, color=TEXT, linewidth=1.5, linestyle=(0, (4, 3)), label="Linear model")
    axis.set_xlabel("Time (us)", color=MUTED)
    axis.set_ylabel("Delta V / delta I (ohm)", color=MUTED)
    axis.set_title("Load-step response per ampere", color=TEXT, loc="left", fontsize=12)
    axis.legend(frameon=False, labelcolor=MUTED, loc="upper right")
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150)
    plt.close(figure)
