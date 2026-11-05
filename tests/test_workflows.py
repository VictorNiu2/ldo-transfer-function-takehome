"""Blind-protocol gates, exercised only on synthetic nominal-valued variants."""

import json
import shutil

import numpy as np
import pytest

from ldotf import cli, config, validation, workflows
from ldotf.simulate import Ledger, ProtocolError

pytestmark = pytest.mark.ngspice


@pytest.fixture
def run(tmp_path, nominal_run):
    out = tmp_path / "run"
    shutil.copytree(nominal_run[0], out)
    return out


def roles(out):
    return [e["payload"]["role"] for e in Ledger(out / "ledger.jsonl").events("simulation")]


def test_nominal_within_limits_and_op_agrees(nominal_run):
    _, summary = nominal_run
    assert summary["comparison"]["within_limits"] and summary["comparison"]["max_db_error"] < 1e-3
    assert summary["op_agreement"]["agrees"]


def test_nominal_artifacts_exist(nominal_run):
    out, _ = nominal_run
    for name in (
        "environment.json",
        "nominal/model/model.npz",
        "nominal/transfer/transfer_function.json",
        "nominal/transfer/response.csv",
        "nominal/reference/ac.raw",
        "nominal/comparison/response.png",
    ):
        assert (out / name).exists(), name
    assert roles(out) == ["model_construction", "nominal_validation"]


def test_branch_variant_reuses_op_without_simulation(run, synthetic_config):
    before = len(roles(run))
    manifest = workflows.predict(synthetic_config, "T1", run)
    assert len(roles(run)) == before and manifest["reused_nominal_origin"]
    assert not (run / "T1" / "reference").exists()


def test_bias_variant_runs_op_only(run, synthetic_config):
    manifest = workflows.predict(synthetic_config, "T2", run)
    assert roles(run)[-1] == "prediction" and manifest["reused_nominal_origin"] is None
    assert not list((run / "T2").rglob("ac.raw"))
    deck = (run / "T2" / "prediction" / "op" / "op.cir").read_text().lower()
    assert "ac dec" not in deck and " ac 1" not in deck
    assert manifest["comparison_limits"] == workflows.BIAS_CHANGE_LIMITS


def test_identical_variant_predicts_the_nominal_response(run, synthetic_config):
    workflows.predict(synthetic_config, "T2", run)
    nominal = workflows.load_response(run / "nominal" / "transfer" / "response.npz").values
    fresh = workflows.load_response(run / "T2" / "prediction" / "transfer" / "response.npz").values
    assert np.abs(fresh / nominal - 1).max() < 1e-9


def test_validate_records_the_frozen_hash(run, synthetic_config):
    manifest = workflows.predict(synthetic_config, "T1", run)
    summary = validation.validate(synthetic_config, "T1", run)
    assert summary["comparison"]["within_limits"] and summary["op_agreement"]["agrees"]
    assert (run / "T1" / "comparison" / "response.png").exists()
    ledger = Ledger(run / "ledger.jsonl")
    ledger.verify()
    assert ledger.events("validation_finished")[0]["payload"]["manifest_hash"] == manifest["manifest_hash"]
    frozen = ledger.events("prediction_frozen")[0]["sequence"]
    assert frozen < ledger.events("validation_started")[0]["sequence"]


def test_validate_requires_a_prediction(run, synthetic_config):
    before = len(roles(run))
    with pytest.raises(ProtocolError, match="no frozen prediction"):
        validation.validate(synthetic_config, "T1", run)
    assert len(roles(run)) == before


@pytest.mark.parametrize(
    "target",
    [
        "transfer/response.npz",
        "model/model.npz",
        "op/operating_point.json",
        "transfer/transfer_function.json",
    ],
)
def test_altered_frozen_file_blocks_validation(run, synthetic_config, target):
    workflows.predict(synthetic_config, "T1", run)
    path = run / "T1" / "prediction" / target
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ProtocolError, match="altered"):
        validation.validate(synthetic_config, "T1", run)
    assert not (run / "T1" / "reference").exists()


def test_removed_and_added_files_block_validation(run, synthetic_config):
    workflows.predict(synthetic_config, "T1", run)
    extra = run / "T1" / "prediction" / "extra.txt"
    extra.write_text("x")
    with pytest.raises(ProtocolError, match="altered"):
        validation.validate(synthetic_config, "T1", run)
    extra.unlink()
    (run / "T1" / "prediction" / "transfer" / "response.csv").unlink()
    with pytest.raises(ProtocolError, match="altered"):
        validation.validate(synthetic_config, "T1", run)


def test_altered_manifest_blocks_validation(run, synthetic_config):
    workflows.predict(synthetic_config, "T1", run)
    path = run / "T1" / "prediction" / "manifest.json"
    data = json.loads(path.read_text())
    data["comparison_limits"]["max_db"] = 99
    path.write_text(json.dumps(data))
    with pytest.raises(ProtocolError, match="manifest was altered"):
        validation.validate(synthetic_config, "T1", run)


def test_prediction_for_another_condition_is_rejected(run, synthetic_config):
    workflows.predict(synthetic_config, "T1", run)
    shutil.copytree(run / "T1", run / "T2")
    with pytest.raises(ProtocolError, match="different condition"):
        validation.validate(synthetic_config, "T2", run)


def test_changed_construction_code_blocks_validation(run, synthetic_config, monkeypatch):
    workflows.predict(synthetic_config, "T1", run)
    identity = workflows.construction_identity()
    monkeypatch.setattr(workflows, "construction_identity", lambda: {**identity, "model.py": "changed"})
    with pytest.raises(ProtocolError, match="construction code changed"):
        validation.validate(synthetic_config, "T1", run)


def test_reference_and_report_code_are_outside_the_identity():
    assert not {"compare.py", "validation.py", "plots.py", "cli.py"} & set(workflows.CONSTRUCTION_FILES)


def test_prediction_is_never_replaced(run, synthetic_config):
    workflows.predict(synthetic_config, "T1", run)
    with pytest.raises(ProtocolError, match="already has a prediction"):
        workflows.predict(synthetic_config, "T1", run)


def test_validation_runs_once(run, synthetic_config):
    workflows.predict(synthetic_config, "T1", run)
    validation.validate(synthetic_config, "T1", run)
    with pytest.raises(ProtocolError, match="already has a reference"):
        validation.validate(synthetic_config, "T1", run)


def test_predict_requires_nominal(tmp_path, synthetic_config):
    with pytest.raises(ProtocolError, match="run analyze"):
        workflows.predict(synthetic_config, "T1", tmp_path / "empty")


def test_stale_nominal_model_is_rejected(run, synthetic_config):
    path = run / "nominal" / "inputs.json"
    data = json.loads(path.read_text())
    data["construction_code"]["model.py"] = "old"
    path.write_text(json.dumps(data))
    with pytest.raises(ProtocolError, match="different construction code"):
        workflows.predict(synthetic_config, "T1", run)


def test_changed_nominal_bias_is_rejected_before_op_reuse(run, synthetic_config, tmp_path):
    changed = tmp_path / "changed.json"
    data = json.loads(synthetic_config.read_text())
    data["nominal"]["parameters"]["REFERENCE_V"] = 0.81
    changed.write_text(json.dumps(data))
    before = len(roles(run))
    with pytest.raises(ProtocolError, match="different nominal condition"):
        workflows.predict(changed, "T1", run)
    assert len(roles(run)) == before and not (run / "T1").exists()


def test_altered_nominal_op_is_rejected_before_reuse(run, synthetic_config):
    path = run / "nominal" / "op" / "operating_point.json"
    data = json.loads(path.read_text())
    data["devices"]["xpass"]["gm"] *= 1.1
    path.write_text(json.dumps(data))
    with pytest.raises(ProtocolError, match="nominal operating point.*altered"):
        workflows.predict(synthetic_config, "T1", run)
    assert not (run / "T1").exists()


@pytest.mark.parametrize("remove", [False, True])
def test_changed_nominal_op_source_is_rejected(run, synthetic_config, remove):
    path = run / "nominal" / "op" / "op.log"
    if remove:
        path.unlink()
    else:
        path.write_text(path.read_text() + "changed\n")
    with pytest.raises(ProtocolError, match="nominal operating point source was altered"):
        workflows.predict(synthetic_config, "T1", run)
    assert not (run / "T1").exists()


def test_nominal_cannot_be_predicted(run, synthetic_config):
    with pytest.raises(ProtocolError, match="not predicted"):
        workflows.predict(synthetic_config, "nominal", run)


def test_op_reuse_allowlist(synthetic_config):
    nominal = config.resolve(synthetic_config)
    assert workflows._may_reuse_op(config.resolve(synthetic_config, "T1"), nominal)
    assert not workflows._may_reuse_op(config.resolve(synthetic_config, "T2"), nominal)


def test_all_fails_before_simulating_without_llm_archive(tmp_path, synthetic_config):
    code = cli.main(
        [
            "all",
            "--conditions",
            str(synthetic_config),
            "--out",
            str(tmp_path / "x"),
            "--llm-archive",
            str(tmp_path / "none"),
        ]
    )
    assert code == 2 and not (tmp_path / "x").exists()


def test_all_refuses_a_used_directory(tmp_path, synthetic_config):
    bundle = llm_bundle(tmp_path / "llm", "T2", [10.0], [-0.2])
    used = tmp_path / "used"
    used.mkdir()
    (used / "x").write_text("x")
    with pytest.raises(ProtocolError, match="new or empty"):
        validation.reproduce(synthetic_config, bundle, used)


def llm_bundle(path, variant, hz, real):
    path.mkdir()
    for name in ("prompt.md", "response.txt"):
        (path / name).write_text("x")
    (path / "metadata.json").write_text(json.dumps({"model": "test-fixture"}))
    anchors = [{"hz": f, "real_ohm": r, "imag_ohm": 0.0} for f, r in zip(hz, real)]
    (path / "parsed.json").write_text(json.dumps({"variant": variant, "anchors": anchors}))
    return path


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b.update(variant="unknown"),
        lambda b: b.pop("variant"),
        lambda b: b.pop("anchors"),
        lambda b: b.update(anchors=[]),
        lambda b: b["anchors"][0].update(hz=0),
        lambda b: b["anchors"][0].update(hz=11.1),
        lambda b: b["anchors"][0].update(real_ohm=float("nan")),
        lambda b: b["anchors"][0].update(real_ohm=0, imag_ohm=0),
    ],
)
def test_invalid_llm_archive_is_rejected_before_simulation(tmp_path, synthetic_config, monkeypatch, change):
    bundle = llm_bundle(tmp_path / "llm", "T2", [10.0], [-0.2])
    path = bundle / "parsed.json"
    data = json.loads(path.read_text())
    change(data)
    path.write_text(json.dumps(data))
    monkeypatch.setattr(validation, "analyze", lambda *a, **kw: pytest.fail("simulation started"))
    out = tmp_path / "run"
    with pytest.raises(ProtocolError, match="LLM archive"):
        validation.reproduce(synthetic_config, bundle, out)
    assert not out.exists()


def test_all_freezes_every_variant_before_any_variant_ac(tmp_path, synthetic_config):
    grid = 10 * 10 ** (np.arange(0, 601, 50) / 100)
    bundle = llm_bundle(tmp_path / "llm", "T2", list(grid), [-0.2] * len(grid))
    out = tmp_path / "fresh"
    summary = validation.reproduce(synthetic_config, bundle, out)
    assert summary["label"].startswith("reproduction")
    entries = Ledger(out / "ledger.jsonl").events()
    last_freeze = max(e["sequence"] for e in entries if e["event"] == "prediction_frozen")
    first_ac = min(e["sequence"] for e in entries if e["event"] == "validation_started")
    assert last_freeze < first_ac
    assert (out / "llm" / "comparison.json").exists() and (out / "llm" / "comparison.png").exists()
    assert summary["llm"]["tool_max_db_error"] < 1e-3
    assert set(validation.verify_run(synthetic_config, out)["variants"]) == {"T1", "T2"}
    for variant in ("T1", "T2"):
        assert (out / variant / "comparison" / "metrics.json").exists()
    entries_before = Ledger(out / "ledger.jsonl").events()
    response = out / "T1" / "prediction" / "transfer" / "response.npz"
    original = response.read_bytes()
    response.write_bytes(original + b" ")
    with pytest.raises(ProtocolError, match="altered"):
        validation.verify_run(synthetic_config, out)
    response.write_bytes(original)
    assert Ledger(out / "ledger.jsonl").events() == entries_before
    ledger_text = (out / "ledger.jsonl").read_text().splitlines()
    swapped = [json.loads(line) for line in ledger_text]
    started = next(i for i, e in enumerate(swapped) if e["event"] == "validation_started")
    frozen = next(i for i, e in enumerate(swapped) if e["event"] == "prediction_frozen")
    for entry, position in (
        (swapped[frozen], swapped[started]["sequence"]),
        (swapped[started], swapped[frozen]["sequence"]),
    ):
        entry["sequence"] = position
    relinked = sorted(swapped, key=lambda e: e["sequence"])
    previous = None
    for entry in relinked:
        entry["previous"] = previous
        body = {k: v for k, v in entry.items() if k != "hash"}
        entry["hash"] = config.sha256_json(body)
        previous = entry["hash"]
    (out / "ledger.jsonl").write_text("\n".join(json.dumps(e, sort_keys=True) for e in relinked) + "\n")
    with pytest.raises(ProtocolError, match="after the freeze"):
        validation.verify_run(synthetic_config, out)


def test_llm_comparison_requires_a_reference(run, tmp_path, synthetic_config):
    workflows.predict(synthetic_config, "T2", run)
    llm_bundle(run / "llm", "T2", [10.0], [-0.2])
    with pytest.raises(ProtocolError, match="before comparing"):
        validation.compare_llm(synthetic_config, run / "llm", run)


def test_verify_requires_a_ledger(tmp_path, synthetic_config):
    assert cli.main(["verify", "--conditions", str(synthetic_config), "--out", str(tmp_path / "none")]) == 2


def test_cli_analyze_reports_the_transfer_function(tmp_path, synthetic_config, capsys):
    assert cli.main(["analyze", "--conditions", str(synthetic_config), "--out", str(tmp_path / "x")]) == 0
    text = capsys.readouterr().out
    assert "H(0) = -0.20086" in text and "poles (Hz)" in text


def test_cli_analyze_rejects_reuse(tmp_path, nominal_run, synthetic_config, capsys):
    code = cli.main(["analyze", "--conditions", str(synthetic_config), "--out", str(nominal_run[0])])
    assert code == 2 and "already exists" in capsys.readouterr().err
