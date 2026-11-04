"""Command line for the LDO transfer-function tool."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from . import analysis, config, experiment, model, simulate, validation, workflows


def _print_comparison(label: str, summary: dict[str, Any]) -> None:
    c = summary["comparison"]
    print(f"{label}: max {c['max_db_error']:.5f} dB at {c['max_db_error_hz']:.4g} Hz, "
          f"{c['max_deg_error']:.5f} deg at {c['max_deg_error_hz']:.4g} Hz, "
          f"within limits: {c['within_limits']}")


def _print_experiment(summary: dict[str, Any]) -> None:
    for step in summary["steps"]:
        print(f"+{step['amplitude_a'] * 1e3:g} mA: error {step['relative_error'] * 100:.2f}% of "
              f"{step['max_excursion_v'] * 1e3:.3f} mV, within limit: {step['within_limit']}")
    print(f"baseline valid: {summary['baseline_valid']}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ldotf", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("analyze", "Build the nominal model and compare it with nominal AC"),
                       ("predict", "Predict and freeze one variant; never runs AC"),
                       ("validate", "Run one variant's AC reference after its freeze"),
                       ("experiment", "Run the load-step applicability experiment"),
                       ("all", "Reproduce everything in a fresh directory")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--conditions", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if name == "analyze":
            command.add_argument("--circuit", type=Path)
        if name in {"predict", "validate"}:
            command.add_argument("--variant", required=True)
        if name == "all":
            command.add_argument("--llm-archive", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    try:
        if arguments.command == "analyze":
            _print_comparison("nominal", validation.analyze(
                arguments.conditions, arguments.out, arguments.circuit))
        elif arguments.command == "predict":
            manifest = workflows.predict(arguments.conditions, arguments.variant, arguments.out)
            print(f"{arguments.variant}: frozen {manifest['manifest_hash']}")
        elif arguments.command == "validate":
            _print_comparison(arguments.variant, validation.validate(
                arguments.conditions, arguments.variant, arguments.out))
        elif arguments.command == "experiment":
            _print_experiment(experiment.run(arguments.conditions, arguments.out))
        else:
            summary = validation.reproduce(arguments.conditions, arguments.llm_archive, arguments.out)
            for variant, result in summary["variants"].items():
                _print_comparison(variant, result)
            _print_experiment(summary["experiment"])
    except (config.ConfigError, model.ModelError, analysis.AnalysisError, simulate.ProtocolError,
            simulate.SimulationError, ValueError) as error:
        print(f"ldotf: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
