"""Linear-integrator checks use analytic answers; no load-step SPICE run here."""

import numpy as np
import pytest
from conftest import CONDITIONS

from ldotf import config, experiment, model, simulate


def rc():
    stamper = model.Stamper(["a", "x"])
    stamper.conductance("a", "0", 1e-3)
    stamper.capacitance("a", "0", 1e-9)
    stamper.conductance("a", "x", 1e-3)
    stamper.conductance("x", "0", 1e-3)
    r = 1 / (1e-3 + 5e-4)
    return model.DescriptorModel(
        stamper.G, stamper.C, np.array([-1.0, 0]), np.array([1.0, 0]), stamper.nodes
    ), r


@pytest.mark.parametrize("method", ["trapezoidal", "backward_euler"])
def test_integrators_match_a_singular_c_rc_ramp(method):
    descriptor, r = rc()
    tau = r * 1e-9
    time, output = experiment.linear_transient(descriptor, 1e-10, 1e-3, method)
    t = np.clip(time - experiment.START_S, 0, experiment.RISE_S)
    ramp = r * 1e-3 / experiment.RISE_S * (t - tau * (1 - np.exp(-t / tau)))
    end = time > experiment.START_S + experiment.RISE_S
    ramp[end] = r * 1e-3 - (r * 1e-3 - ramp[end][0]) * np.exp(-(time[end] - time[end][0]) / tau)
    assert np.abs(output + ramp).max() < 1e-3 * r * 1e-3


def test_linear_output_scales_with_amplitude():
    descriptor, _ = rc()
    _, one = experiment.linear_transient(descriptor, 1e-8, 1.0)
    _, two = experiment.linear_transient(descriptor, 1e-8, 2.0)
    assert np.allclose(two, 2 * one)


def test_deck_has_the_declared_ramp_and_passes_the_experiment_role():
    condition = config.resolve(CONDITIONS)
    deck = experiment.transient_deck(condition, 5e-3, 2e-9)
    assert "PWL(0 0.01 1e-06 0.01 2e-06 0.015 1e-05 0.015)" in deck.text
    assert simulate.audit_deck(deck.text, "experiment", condition) == ("tran",)
    with pytest.raises(simulate.ProtocolError):
        simulate.audit_deck(deck.text, "prediction", condition)


def test_score_uses_the_spice_excursion():
    time = np.array([0.0, 1.0, 2.0])
    result = experiment.score(1e-3, time, np.array([0.0, 1.0, 1.1]), time, np.array([0.0, 1.0, 1.0]))
    assert result.relative_error == pytest.approx(0.1) and not result.within_limit


@pytest.mark.ngspice
def test_experiment_requires_validation_first(tmp_path, synthetic_config, nominal_run):
    with pytest.raises(simulate.ProtocolError, match="before the experiment"):
        experiment.run(synthetic_config, nominal_run[0])
