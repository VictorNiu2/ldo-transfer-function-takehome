"""Command line for the LDO transfer-function tool."""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path
from typing import Any

from . import analysis, config, experiment, model, simulate, validation, whatif, workflows

_COMMANDS = {
    "analyze": "Build the nominal model and compare it with nominal AC",
    "predict": "Predict and freeze one variant; never runs AC",
    "validate": "Run one variant's AC reference after its freeze",
    "compare-llm": "Compare an archived LLM response with the tool and ngspice",
    "experiment": "Run the load-step applicability experiment",
    "verify": "Recheck a finished run's ledger, order and frozen files",
    "whatif": "Map peaking across Cout and ESR from a finished run, with spot checks",
    "all": "Reproduce everything in a fresh directory",
}
_CHECKED_ERRORS = (config.ConfigError, model.ModelError, analysis.AnalysisError,
                   simulate.ProtocolError, simulate.SimulationError, ValueError, OSError)


def _print_transfer(directory: Path) -> None:
    transfer = workflows.read_json(directory / "transfer_function.json")
    reduction = transfer["reduction"]
    print(f"  H(s) = c^T solve(G + s*C, b); H(0) = {transfer['dc_value_ohm']:.6f} ohm")
    if reduction["delivered"]:
        print(f"  reduced: Ddc = {reduction['ddc']:.6f} ohm, poles (Hz):")
        for real, imag in reduction["poles"]:
            print(f"    {real / math.tau:.5g} {imag / math.tau:+.5g}j")
    else:
        print(f"  no reduced form delivered: {reduction['reason']}")
    print(f"  full model and response: {directory.parent}")


def _print_comparison(label: str, summary: dict[str, Any]) -> None:
    c = summary["comparison"]
    print(f"{label}: max {c['max_db_error']:.5f} dB at {c['max_db_error_hz']:.4g} Hz, "
          f"{c['max_deg_error']:.5f} deg at {c['max_deg_error_hz']:.4g} Hz, "
          f"within limits: {c['within_limits']}")


def _print_llm(result: dict[str, Any]) -> None:
    print(f"LLM: max {result['llm_max_db_error']:.3f} dB, {result['llm_max_deg_error']:.3f} deg")
    print(f"tool: max {result['tool_max_db_error']:.5f} dB, {result['tool_max_deg_error']:.5f} deg")


def _print_experiment(summary: dict[str, Any]) -> None:
    for step in summary["steps"]:
        print(f"+{step['amplitude_a'] * 1e3:g} mA: error {step['relative_error'] * 100:.2f}% of "
              f"{step['max_excursion_v'] * 1e3:.3f} mV, within limit: {step['within_limit']}")
    print(f"baseline valid: {summary['baseline_valid']}")


def _print_whatif(summary: dict[str, Any]) -> None:
    lowest = summary["lowest_damping"]
    print(f"{summary['grid']['points']} points in {summary['sweep_seconds']:.1f} s; "
          f"one ngspice AC run takes {summary['mean_ac_seconds_per_point']:.1f} s")
    print(f"lowest damping {lowest['damping']:.3f} at {lowest['cout_f'] * 1e6:.3g} uF, "
          f"{lowest['esr_ohm'] * 1e3:.3g} milliohm")
    for spot in summary["spot_checks"]:
        print(f"check {spot['cout_f'] * 1e6:.3g} uF, {spot['esr_ohm'] * 1e3:.3g} milliohm: "
              f"{spot['max_db_error']:.5f} dB, {spot['max_deg_error']:.5f} deg")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ldotf", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in _COMMANDS.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("--conditions", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if name == "analyze":
            command.add_argument("--circuit", type=Path)
        if name in {"predict", "validate"}:
            command.add_argument("--variant", required=True)
        if name == "all":
            command.add_argument("--llm-archive", type=Path, required=True)
        if name == "compare-llm":
            command.add_argument("--llm-archive", type=Path, help="defaults to <out>/llm")
        if name == "whatif":
            command.add_argument("--run", type=Path, required=True, help="finished run directory")
    return parser


def _run(arguments: argparse.Namespace) -> None:
    conditions, out = arguments.conditions, arguments.out
    if arguments.command == "analyze":
        summary = validation.analyze(conditions, out, arguments.circuit)
        _print_comparison("nominal", summary)
        _print_transfer(out / "nominal" / "transfer")
    elif arguments.command == "predict":
        manifest = workflows.predict(conditions, arguments.variant, out)
        print(f"{arguments.variant}: frozen {manifest['manifest_hash']}")
        _print_transfer(out / arguments.variant / "prediction" / "transfer")
    elif arguments.command == "validate":
        _print_comparison(arguments.variant, validation.validate(conditions, arguments.variant, out))
    elif arguments.command == "compare-llm":
        _print_llm(validation.compare_llm(conditions, arguments.llm_archive or out / "llm", out))
    elif arguments.command == "experiment":
        _print_experiment(experiment.run(conditions, out))
    elif arguments.command == "verify":
        result = validation.verify_run(conditions, out)
        print(f"ledger verified: {result['ledger_entries']} entries")
        for variant, manifest_hash in result["variants"].items():
            print(f"{variant}: frozen files, code and order verified ({manifest_hash[:12]})")
    elif arguments.command == "whatif":
        _print_whatif(whatif.run(conditions, arguments.run, out))
    else:
        summary = validation.reproduce(conditions, arguments.llm_archive, out)
        for variant, result in summary["variants"].items():
            _print_comparison(variant, result)
        _print_llm(summary["llm"])
        _print_experiment(summary["experiment"])


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        _run(arguments)
    except _CHECKED_ERRORS as error:
        print(f"ldotf: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
