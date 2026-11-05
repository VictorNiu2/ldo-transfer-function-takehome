import json
import shutil

import pytest
from conftest import CONDITIONS

from ldotf import config


def test_nominal_values():
    condition = config.resolve(CONDITIONS)
    assert condition.variant == "nominal" and condition.corner == "tt"
    assert condition.parameters["LOAD_A"] == 0.01 and condition.overrides == {}


@pytest.mark.parametrize(
    "variant,key,value", [("A", "COUT_F", 1.2e-6), ("B", "ESR_OHM", 0.1), ("C", "LOAD_A", 0.03)]
)
def test_variants_override_only_their_key(variant, key, value):
    nominal, condition = config.resolve(CONDITIONS), config.resolve(CONDITIONS, variant)
    assert condition.overrides == {key: value}
    changed = {k for k, v in condition.parameters.items() if nominal.parameters[k] != v}
    assert changed == {key} and condition.materials_identity == nominal.materials_identity


def test_identity_ignores_location(tmp_path):
    data = json.loads(CONDITIONS.read_text())
    data["circuit"] = str(CONDITIONS.parent / "circuit.spi")
    data["nominal_deck"] = str(CONDITIONS.parent / "nominal.cir")
    moved = tmp_path / "moved.json"
    moved.write_text(json.dumps(data))
    assert config.resolve(moved).identity == config.resolve(CONDITIONS).identity


@pytest.mark.parametrize(
    "edit,message",
    [
        (lambda d: d.update(schema_version=2), "schema_version"),
        (lambda d: d["nominal"]["parameters"].update(LOAD_A=0), "positive"),
        (lambda d: d["nominal"]["parameters"].pop("BIAS_A"), "missing"),
        (lambda d: d["nominal"]["parameters"].update(LOAD_A="10m"), "number"),
        (lambda d: d["analysis"].update(transfer="other"), "supported"),
    ],
)
def test_bad_configuration_is_rejected(tmp_path, edit, message):
    data = json.loads(CONDITIONS.read_text())
    data["circuit"] = str(CONDITIONS.parent / "circuit.spi")
    data["nominal_deck"] = str(CONDITIONS.parent / "nominal.cir")
    edit(data)
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    with pytest.raises(config.ConfigError, match=message):
        config.resolve(path)


def test_unknown_variant_and_key(tmp_path):
    with pytest.raises(config.ConfigError, match="not defined"):
        config.resolve(CONDITIONS, "Z")
    data = json.loads(CONDITIONS.read_text())
    data["circuit"] = str(CONDITIONS.parent / "circuit.spi")
    data["nominal_deck"] = str(CONDITIONS.parent / "nominal.cir")
    data["variants"] = [{"id": "X", "parameter_overrides": {"NEW": 1}}]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data))
    with pytest.raises(config.ConfigError, match="unknown keys"):
        config.resolve(path, "X")


def test_supplied_materials_match_manifest():
    assert config.verify_supplied_materials(CONDITIONS) == []


def test_altered_material_is_detected(tmp_path):
    package = tmp_path / "p"
    shutil.copytree(CONDITIONS.parents[2] / "materials" / "ldo", package / "materials" / "ldo")
    shutil.copy(CONDITIONS.parents[2] / "MANIFEST.sha256.json", package)
    (package / "materials" / "ldo" / "circuit.spi").write_text("* changed\n")
    found = config.verify_supplied_materials(package / "materials" / "ldo" / "conditions.json")
    assert "materials/ldo/circuit.spi" in found
