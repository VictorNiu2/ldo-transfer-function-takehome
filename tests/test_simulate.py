import json

import pytest
from conftest import CONDITIONS

from ldotf import config, simulate

CONDITION = config.resolve(CONDITIONS)
DEVICES = {"xpass": "m.xldo.xpass.msky130_fd_pr__pfet_01v8"}
OP = simulate.op_deck(CONDITION, ["vout"], DEVICES, ["gm"])
AC = simulate.ac_deck(CONDITION, ["vout"], DEVICES, ["gm"])


def test_generated_decks_pass_their_roles():
    assert simulate.audit_deck(OP.text, "prediction", CONDITION) == ("op",)
    assert simulate.audit_deck(AC.text, "validation", CONDITION) == ("op", "ac")


def test_op_deck_has_no_ac_excitation():
    assert " AC 1" not in OP.text and "ILOAD vout vss DC {LOAD_A} AC 1" in AC.text


def test_variant_values_reach_the_deck_without_changing_sources():
    deck = simulate.op_deck(config.resolve(CONDITIONS, "C"), ["vout"], DEVICES, ["gm"])
    assert ".param LOAD_A=0.03" in deck.text and ".param COUT_F=1e-06" in deck.text


def test_portable_hash_ignores_checkout_location():
    moved = simulate.Deck(
        OP.name, OP.text.replace(OP.root, "/other"), OP.analyses, OP.outputs, OP.probes, "/other"
    )
    assert moved.portable_hash == OP.portable_hash


@pytest.mark.parametrize(
    "inserted",
    [
        "ac dec 10 1 1000",
        "AC DEC 10 1 1000",
        "tran 1n 1u",
        "shell true",
        "source x.cir",
        "run",
        "linearize",
        "noise v(vout) iload dec 1 1 10",
        "pz vout 0 vout 0 cur pz",
    ],
)
def test_prediction_rejects_undotted_commands(inserted):
    text = OP.text.replace("write op.raw", f"{inserted}\nwrite op.raw")
    with pytest.raises(simulate.ProtocolError):
        simulate.audit_deck(text, "prediction", CONDITION)


@pytest.mark.parametrize(
    "card",
    [
        ".ac dec 10 1 1000",
        ".AC DEC 10 1 1000",
        ".tran 1n 1u",
        ".noise v(vout) i 1",
        ".pz a b c d",
        ".sens v(vout)",
        '.include "/tmp/other.spi"',
        "*#ac dec 10 1 100",
        ".func f(x) x",
        "BX a 0 V=1",
        "EX a 0 b 0 1",
    ],
)
def test_prediction_rejects_cards(card):
    text = OP.text.replace(".control", f"{card}\n.control")
    with pytest.raises(simulate.ProtocolError):
        simulate.audit_deck(text, "prediction", CONDITION)


def test_ac_deck_cannot_run_in_a_prediction_role(tmp_path):
    with pytest.raises(simulate.ProtocolError, match="may not run"):
        simulate.run(AC, "prediction", tmp_path / "r", CONDITION, simulate.Ledger(tmp_path / "l"))
    assert not (tmp_path / "r").exists()


@pytest.mark.parametrize(
    "role,variant",
    [("nominal_validation", "C"), ("model_construction", "A"), ("validation", None), ("prediction", None)],
)
def test_roles_are_bound_to_nominal_or_variant_conditions(tmp_path, role, variant):
    condition = config.resolve(CONDITIONS, variant)
    deck = (
        simulate.ac_deck(condition, ["vout"], DEVICES, ["gm"])
        if "validation" in role
        else simulate.op_deck(condition, ["vout"], DEVICES, ["gm"])
    )
    with pytest.raises(simulate.ProtocolError, match="does not apply"):
        simulate.run(deck, role, tmp_path / "r", condition, simulate.Ledger(tmp_path / "l"))
    assert not (tmp_path / "r").exists()


def test_unknown_role():
    with pytest.raises(simulate.ProtocolError, match="unknown role"):
        simulate.audit_deck(OP.text, "anything", CONDITION)


def test_ledger_links_and_detects_tampering(tmp_path):
    ledger = simulate.Ledger(tmp_path / "ledger.jsonl")
    ledger.append("one", {"a": 1})
    ledger.append("two", {"b": 2})
    ledger.verify()
    entries = ledger.path.read_text().splitlines()
    assert json.loads(entries[1])["previous"] == json.loads(entries[0])["hash"]
    ledger.path.write_text(entries[0].replace('"a": 1', '"a": 2') + "\n" + entries[1] + "\n")
    with pytest.raises(simulate.ProtocolError):
        ledger.verify()


def test_library_audit_rejects_hidden_control(tmp_path):
    (tmp_path / "x.spice").write_text(".control\nac dec 1 1 10\n.endc\n")
    circuit = tmp_path / "c.spi"
    circuit.write_text("* ok\n")
    with pytest.raises(simulate.ProtocolError):
        simulate.audit_library(tmp_path, circuit)


def test_supplied_library_is_clean():
    simulate.audit_library(CONDITION.pdk_dir, CONDITION.circuit_path)


@pytest.mark.ngspice
def test_missing_device_fails_even_if_ngspice_exits_zero(tmp_path):
    deck = simulate.op_deck(CONDITION, ["vout"], {"bad": "m.xldo.nothing.m1"}, ["gm"])
    with pytest.raises(simulate.SimulationError):
        simulate.run(deck, "model_construction", tmp_path / "r", CONDITION, simulate.Ledger(tmp_path / "l"))


@pytest.mark.ngspice
def test_output_directory_is_never_reused(tmp_path):
    (tmp_path / "r").mkdir()
    (tmp_path / "r" / "old").write_text("x")
    with pytest.raises(simulate.ProtocolError, match="reuse"):
        simulate.run(OP, "model_construction", tmp_path / "r", CONDITION, simulate.Ledger(tmp_path / "l"))


@pytest.mark.parametrize(
    "text",
    [
        "Error: no such parameter gm",
        "Fatal: out of memory",
        "simulation(s) aborted",
        "Warning from checkvalid: vector v(x) is not available or has zero length",
        "doAnalyses: Too many iterations",
        "no such vector v(x)",
    ],
)
def test_every_failure_text_is_detected_on_its_own(text):
    assert simulate._FAILURE.search(text)


def test_normal_output_is_not_a_failure():
    assert not simulate._FAILURE.search(
        "Note: No compatibility mode selected!\nDoing analysis at TEMP = 27\n"
    )
