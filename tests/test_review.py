"""Regression checks for the final implementation review."""
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import CONDITIONS, ROOT
from ldotf import config, experiment, simulate, validation, workflows


@pytest.fixture(scope="session")
def validated_run(tmp_path_factory, nominal_run, synthetic_config):
    out = tmp_path_factory.mktemp("validated_review") / "run"
    shutil.copytree(nominal_run[0], out)
    for variant in ("T1", "T2"):
        workflows.predict(synthetic_config, variant, out)
        validation.validate(synthetic_config, variant, out)
    return out


@pytest.fixture
def completed(tmp_path, validated_run):
    out = tmp_path / "run"
    shutil.copytree(validated_run, out)
    return out


def rewrite_ledger(path, entries):
    previous = None
    for sequence, entry in enumerate(entries):
        entry.update(sequence=sequence, previous=previous)
        entry["hash"] = config.sha256_json({k: v for k, v in entry.items() if k != "hash"})
        previous = entry["hash"]
    path.write_text("".join(json.dumps(e) + "\n" for e in entries))


@pytest.mark.ngspice
def test_verify_rejects_an_unfinished_run(completed, synthetic_config):
    path = completed / "ledger.jsonl"
    entries = simulate.Ledger(path).events()
    entries = [e for e in entries if not e["event"].startswith("validation_")
               and e["payload"].get("role") != "validation"]
    rewrite_ledger(path, entries)
    for variant in ("T1", "T2"):
        shutil.rmtree(completed / variant / "reference")
    with pytest.raises(simulate.ProtocolError, match="incomplete"):
        validation.verify_run(synthetic_config, completed)


@pytest.mark.ngspice
@pytest.mark.parametrize("event_name", ["validation_started", "validation_finished"])
def test_verify_checks_validation_manifest_identity(completed, synthetic_config, event_name):
    path = completed / "ledger.jsonl"
    entries = simulate.Ledger(path).events()
    next(e for e in entries if e["event"] == event_name)["payload"]["manifest_hash"] = "wrong"
    rewrite_ledger(path, entries)
    with pytest.raises(simulate.ProtocolError, match="manifest"):
        validation.verify_run(synthetic_config, completed)


@pytest.mark.ngspice
def test_verify_checks_actual_ac_order(completed, synthetic_config):
    path = completed / "ledger.jsonl"
    entries = simulate.Ledger(path).events()
    ac = next(e for e in entries if e["payload"].get("role") == "validation")
    entries.remove(ac)
    entries.insert(0, ac)
    rewrite_ledger(path, entries)
    with pytest.raises(simulate.ProtocolError, match="after the freeze"):
        validation.verify_run(synthetic_config, completed)


@pytest.mark.ngspice
@pytest.mark.parametrize("remove", [False, True])
def test_verify_checks_reference_bytes(completed, synthetic_config, remove):
    path = completed / "T1" / "reference" / "ac.raw"
    if remove:
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b"changed\n")
    with pytest.raises(simulate.ProtocolError, match="reference.*missing or altered"):
        validation.verify_run(synthetic_config, completed)


@pytest.mark.ngspice
def test_verify_rejects_response_that_disagrees_with_raw(completed, synthetic_config):
    path = completed / "T1" / "reference" / "response.npz"
    response = workflows.load_response(path)
    response.values[0] *= 1.01
    workflows.save_response(response, path)
    with pytest.raises(simulate.ProtocolError, match="differs from raw AC"):
        validation.verify_run(synthetic_config, completed)


@pytest.mark.ngspice
def test_experiment_rejects_changed_nominal_conditions(completed, synthetic_config, tmp_path, monkeypatch):
    changed = tmp_path / "changed.json"
    data = workflows.read_json(synthetic_config)
    data["nominal"]["parameters"]["REFERENCE_V"] = 0.81
    changed.write_text(json.dumps(data))
    monkeypatch.setattr(simulate, "run", lambda *a, **k: pytest.fail("simulation started"))
    with pytest.raises(simulate.ProtocolError, match="different nominal condition"):
        experiment.run(changed, completed)
    assert not (completed / "experiment").exists()


def load_tool(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("use_project", [False, True])
def test_mutation_check_preserves_existing_source(tmp_path, monkeypatch, use_project):
    module = load_tool("mutation_check")
    root = tmp_path / "project"
    source = root / "src" / "ldotf"
    source.mkdir(parents=True)
    (source / "example.py").write_text("before")
    work = root if use_project else tmp_path / "scratch"
    (work / "src").mkdir(exist_ok=True, parents=True)
    sentinel = work / "src" / "keep.txt"
    sentinel.write_text("user data")
    monkeypatch.setattr(module, "__file__", str(root / "tools" / "mutation_check.py"))
    monkeypatch.setattr(module, "MUTANTS", (("one", "example.py", "before", "after"),))
    def fake_tests(root, source):
        changed = (source / "ldotf" / "example.py").read_text() != "before"
        return subprocess.CompletedProcess([], int(changed), "FAILED synthetic" if changed else "", "")
    monkeypatch.setattr(module, "run_tests", fake_tests)
    monkeypatch.setattr(sys, "argv", ["mutation_check.py", str(work)])
    assert module.main() == 0
    assert sentinel.read_text() == "user data"
    assert (source / "example.py").read_text() == "before"


@pytest.mark.ngspice
def test_body_diagnostic_requires_validated_cases(nominal_run, monkeypatch):
    module = load_tool("body_network_diagnostic")
    monkeypatch.setattr(simulate, "run", lambda *a, **k: pytest.fail("simulation started"))
    with pytest.raises(simulate.ProtocolError):
        module.main(CONDITIONS, nominal_run[0])
    assert not (nominal_run[0] / "diagnostics").exists()
