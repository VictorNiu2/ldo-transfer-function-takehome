import dataclasses

import numpy as np
import pytest
from conftest import CONDITIONS

from ldotf import config, model, simulate

CONDITION = config.resolve(CONDITIONS)
MODELS = (CONDITION.pdk_dir / "models_fet.spice").read_text()
CIRCUIT = model.parse_circuit(
    CONDITION.circuit_path.read_text(), CONDITION.fixture_path.read_text(), MODELS
)
ZERO = {k: 0.0 for k in model.OP_PARAMETERS}


def solve(stamper, source, output, s):
    x = np.linalg.solve(stamper.G + s * stamper.C, source)
    return x[output]


def test_rc_matches_closed_form():
    stamper = model.Stamper(["a"])
    r, c = 1e3, 1e-9
    stamper.conductance("a", "0", 1 / r)
    stamper.capacitance("a", "0", c)
    for s in (0, 2j * np.pi * 1e3, 2j * np.pi * 1e6):
        assert solve(stamper, np.array([-1.0]), 0, s) == pytest.approx(-r / (1 + s * r * c))


def test_common_source_with_nonreciprocal_capacitance_matches_closed_form():
    gm, gds, rg, rl = 1e-3, 1e-5, 1e4, 1e5
    cgg, cgd, cdg, cdd = 2e-12, -1e-13, -4e-13, 3e-13
    stamper = model.Stamper(["g", "d"])
    stamper.conductance("g", "0", 1 / rg)
    stamper.conductance("d", "0", 1 / rl)
    values = {**ZERO, "gm": gm, "gds": gds, "cgg": cgg, "cgd": cgd, "cdg": cdg, "cdd": cdd}
    stamper.transistor("d", "g", "0", "0", values)
    for s in (0.0, 2j * np.pi * 1e6, 2j * np.pi * 1e8):
        y11, y12 = 1 / rg + s * cgg, s * cgd
        y21, y22 = gm + s * cdg, gds + 1 / rl + s * cdd
        expected = -y21 / (y11 * y22 - y12 * y21)
        assert solve(stamper, np.array([1.0, 0.0]), 1, s) == pytest.approx(expected)


def test_source_and_body_transconductance_signs():
    stamper = model.Stamper(["d", "g", "s", "b"])
    values = {**ZERO, "gm": 2.0, "gds": 3.0, "gmbs": 5.0}
    stamper.transistor("d", "g", "s", "b", values)
    expected = np.array([[3, 2, -10, 5], [0, 0, 0, 0], [-3, -2, 10, -5], [0, 0, 0, 0]], float)
    assert np.array_equal(stamper.G, expected)


def test_stamps_conserve_current_for_a_common_mode_shift():
    stamper = model.Stamper(["d", "g", "s", "b"])
    matrix = np.arange(16.0).reshape(4, 4)
    matrix -= matrix.mean(axis=1, keepdims=True)
    matrix -= matrix.mean(axis=0, keepdims=True)
    values = {
        **ZERO,
        "gm": 2.0,
        "gds": 3.0,
        "gmbs": 5.0,
        "gbd": 1.0,
        "gbs": 1.0,
        "cgso": 1.0,
        "cgdo": 1.0,
        "cgbo": 1.0,
        "capbd": 1.0,
        "capbs": 1.0,
    }
    for i, a in enumerate(model.CHARGE_TERMINALS):
        for j, b in enumerate(model.CHARGE_TERMINALS):
            values[f"c{a}{b}"] = matrix[i, j]
    stamper.transistor("d", "g", "s", "b", values)
    for target in (stamper.G, stamper.C):
        assert np.allclose(target.sum(axis=0), 0) and np.allclose(target.sum(axis=1), 0)


def test_wrapper_formulas_are_read_from_supplied_models():
    n = model.parse_wrapper(MODELS, "sky130_fd_pr__nfet_01v8")
    p = model.parse_wrapper(MODELS, "sky130_fd_pr__pfet_01v8")
    assert (n.rsh_slope, n.rsh_offset, n.nrd_numerator) == (89.1, 443.5, 0.14)
    assert (p.rsh_slope, p.rsh_offset, p.nrd_numerator) == (361.0, 1489.0, 0.14)
    assert p.series_resistance(256, 32, 10) == pytest.approx(0.0838969, rel=1e-5)
    assert n.series_resistance(64, 8, 1) == pytest.approx(0.994520, rel=1e-5)


def test_wrapper_option_change_is_rejected():
    changed = MODELS.replace("rdsmod = 0", "rdsmod = 1", 400)
    with pytest.raises(model.ModelError, match="rdsmod"):
        model.parse_wrapper(changed, "sky130_fd_pr__nfet_01v8")


def test_parser_derives_devices_and_nets():
    names = {d.name: d for d in CIRCUIT.devices}
    assert len(names) == 7
    device = names["xpass"]
    assert (device.polarity, device.w_um, device.nf, device.m) == ("p", 256.0, 32.0, 10.0)
    assert (device.drain, device.gate, device.source, device.body) == ("vout", "gate", "vin", "vin")
    assert device.path == "m.xldo.xpass.msky130_fd_pr__pfet_01v8"
    assert names["xinp"].gate == "fb_div" and names["xinp"].drain == "xldo.nleft"
    assert CIRCUIT.net("vin") == CIRCUIT.net("vss") == CIRCUIT.net("vref") == model.GROUND
    assert CIRCUIT.net("gate") == CIRCUIT.net("gate_drive") != model.GROUND


@pytest.mark.parametrize(
    "old,new,message",
    [
        (
            "sky130_fd_pr__nfet_01v8 l=1.0 w=64 nf=8\nXINN",
            "sky130_fd_pr__nfet_g5v0d10v5 l=1.0 w=64 nf=8\nXINN",
            "unsupported device cell",
        ),
        (" l=0.5 w=64 nf=8", " l=0.5 w=64 nf=8 sa=1", "unsupported device parameter"),
        (
            "XBIAS ibias ibias vss vss sky130_fd_pr__nfet_01v8 l=0.5 w=64 nf=8",
            "RX ibias vss 1k",
            "unsupported subcircuit",
        ),
        (" l=0.5 w=64 nf=8", "\n+ l=0.5 w=64 nf=8", "continuation"),
    ],
)
def test_unsupported_circuit_is_rejected(old, new, message):
    text = CONDITION.circuit_path.read_text()
    assert old in text
    with pytest.raises(model.ModelError, match=message):
        model.parse_circuit(text.replace(old, new), CONDITION.fixture_path.read_text(), MODELS)


def test_unsupported_fixture_element_is_rejected():
    fixture = CONDITION.fixture_path.read_text().replace("COUT vcap", "LX vcap 0 1n\nCOUT vcap")
    with pytest.raises(model.ModelError, match="fixture element"):
        model.parse_circuit(CONDITION.circuit_path.read_text(), fixture, MODELS)


def device(name):
    return next(d for d in CIRCUIT.devices if d.name == name)


@pytest.mark.ngspice
def test_nominal_devices_pass_every_check(nominal_model):
    diagnostics = nominal_model.metadata["device_diagnostics"]
    assert len(diagnostics) == 7
    for values in diagnostics.values():
        assert values["series_drop_measured_v"] == pytest.approx(values["series_drop_wrapper_v"], rel=2e-3)


@pytest.mark.ngspice
def test_model_shape_and_sign(nominal_model):
    assert len(nominal_model.nodes) == 21
    index = nominal_model.nodes.index("vout")
    assert nominal_model.b[index] == -1 and nominal_model.c[index] == 1
    assert np.abs(nominal_model.b).sum() == 1 and np.abs(nominal_model.c).sum() == 1
    assert nominal_model.metadata["transfer_unit"] == "ohm"


def altered(op, name, **changes):
    return {**op.devices[name], **changes}


@pytest.mark.ngspice
def test_reverse_operation_is_rejected(nominal_op):
    voltages = {**nominal_op.voltages, "vout": 1.9}
    with pytest.raises(model.ModelError, match="reverse"):
        model.check_device(device("xpass"), nominal_op.devices["xpass"], voltages)


@pytest.mark.ngspice
def test_nmos_reverse_operation_is_rejected(nominal_op):
    d = device("xinp")
    voltages = {**nominal_op.voltages, d.drain: nominal_op.voltages[d.source] - 0.1}
    with pytest.raises(model.ModelError, match="reverse"):
        model.check_device(d, nominal_op.devices["xinp"], voltages)


@pytest.mark.ngspice
def test_broken_charge_conservation_is_rejected(nominal_op):
    values = altered(nominal_op, "xpass", cgd=nominal_op.devices["xpass"]["cgd"] * 1.01)
    with pytest.raises(model.ModelError, match="conserve charge"):
        model.check_device(device("xpass"), values, nominal_op.voltages)


@pytest.mark.ngspice
def test_wrong_series_resistance_is_rejected(nominal_op):
    d = device("xpass")
    wrong = dataclasses.replace(
        d, wrapper=dataclasses.replace(d.wrapper, rsh_offset=d.wrapper.rsh_offset * 1.2)
    )
    with pytest.raises(model.ModelError, match="series drop"):
        model.check_device(wrong, nominal_op.devices["xpass"], nominal_op.voltages)


@pytest.mark.ngspice
def test_nmos_given_the_pmos_formula_is_rejected(nominal_op):
    d = device("xinp")
    pmos = device("xpass").wrapper
    with pytest.raises(model.ModelError, match="series drop"):
        model.check_device(
            dataclasses.replace(d, wrapper=pmos), nominal_op.devices["xinp"], nominal_op.voltages
        )


@pytest.mark.ngspice
@pytest.mark.parametrize("key,value", [("rgatemod", 1), ("acnqsmod", 1), ("m", 2), ("nf", 4)])
def test_unsupported_options_are_rejected(nominal_op, key, value):
    with pytest.raises(model.ModelError, match=key):
        model.check_device(
            device("xpass"), altered(nominal_op, "xpass", **{key: value}), nominal_op.voltages
        )


@pytest.mark.ngspice
def test_current_imbalance_is_rejected(nominal_op):
    devices = {
        **nominal_op.devices,
        "xpass": altered(nominal_op, "xpass", id=nominal_op.devices["xpass"]["id"] + 1e-6),
    }
    op = simulate.OperatingPoint(nominal_op.voltages, devices, nominal_op.device_models, "x")
    with pytest.raises(model.ModelError, match="current balance"):
        model.build(CONDITION, CIRCUIT, op)


@pytest.mark.ngspice
def test_unsupported_device_model_is_rejected(nominal_op):
    op = simulate.OperatingPoint(nominal_op.voltages, nominal_op.devices, ["BSIM4v7"], "x")
    with pytest.raises(model.ModelError, match="device models"):
        model.build(CONDITION, CIRCUIT, op)
