"""Shared fixtures. Tests never simulate the held-out cases A, B or C.

Protocol paths run on synthetic variants whose overrides equal nominal values.
"""

import json
from pathlib import Path

import pytest

from ldotf import validation, workflows

ROOT = Path(__file__).resolve().parents[1]
CONDITIONS = ROOT / "materials" / "ldo" / "conditions.json"


def write_synthetic_config(directory: Path) -> Path:
    data = json.loads(CONDITIONS.read_text())
    data["circuit"] = str(ROOT / "materials" / "ldo" / "circuit.spi")
    data["nominal_deck"] = str(ROOT / "materials" / "ldo" / "nominal.cir")
    data["variants"] = [
        {"id": "T1", "parameter_overrides": {"ESR_OHM": 0.05}},
        {"id": "T2", "parameter_overrides": {"LOAD_A": 0.01}},
    ]
    path = directory / "synthetic.json"
    path.write_text(json.dumps(data))
    return path


@pytest.fixture(scope="session")
def synthetic_config(tmp_path_factory) -> Path:
    return write_synthetic_config(tmp_path_factory.mktemp("config"))


@pytest.fixture(scope="session")
def nominal_run(tmp_path_factory, synthetic_config):
    """One analyzed nominal run; read-only for the tests that share it."""
    out = tmp_path_factory.mktemp("nominal_run")
    summary = validation.analyze(synthetic_config, out)
    return out, summary


@pytest.fixture(scope="session")
def nominal_op(nominal_run):
    return workflows.load_op(nominal_run[0] / "nominal" / "op" / "operating_point.json")


@pytest.fixture(scope="session")
def nominal_model(nominal_run):
    return workflows.load_model(nominal_run[0] / "nominal" / "model")
