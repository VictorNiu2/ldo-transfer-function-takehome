import numpy as np
import pytest

from ldotf import compare, plots
from ldotf.analysis import Response
from ldotf.simulate import OperatingPoint

LIMITS = {"max_db": 0.1, "max_deg": 1.0}
F = np.array([10.0, 100.0, 1000.0])


def test_phase_error_is_wrap_safe():
    reference = Response(F, np.exp(1j * np.radians([179.0, 179.0, 179.0])))
    prediction = Response(F, np.exp(1j * np.radians([-179.0, 179.0, 179.0])))
    result = compare.compare(prediction, reference, {"max_db": 1, "max_deg": 3})
    assert result.max_deg_error == pytest.approx(2.0)
    assert result.max_deg_error_hz == 10.0 and result.within_limits


def test_magnitude_error_and_limits():
    reference = Response(F, np.array([-1.0, -2.0, -1.0], complex))
    prediction = Response(F, reference.values * np.array([1, 10 ** (0.2 / 20), 1]))
    result = compare.compare(prediction, reference, LIMITS)
    assert result.max_db_error == pytest.approx(0.2) and result.max_db_error_hz == 100.0
    assert not result.within_limits
    assert result.peak["reference_hz"] == 100.0


def test_mismatched_grids_are_rejected():
    with pytest.raises(compare.ComparisonError):
        compare.compare(Response(F * 1.01, np.ones(3, complex)), Response(F, np.ones(3, complex)), LIMITS)


def test_nonfinite_values_are_rejected():
    with pytest.raises(compare.ComparisonError):
        compare.compare(
            Response(F, np.array([np.nan, 1, 1], complex)), Response(F, np.ones(3, complex)), LIMITS
        )


def op(voltage=1.0, current=1e-3):
    return OperatingPoint({"a": voltage}, {"d": {"id": current}}, [], "x")


def test_op_agreement_thresholds():
    assert compare.op_agreement(op(), op(1.0 + 1.5e-6))["agrees"]
    assert not compare.op_agreement(op(), op(1.0 + 3e-6))["agrees"]
    assert compare.op_agreement(op(), op(current=1e-3 + 1e-8))["agrees"]
    assert not compare.op_agreement(op(), op(current=1e-3 + 2e-8))["agrees"]


def test_anchors_must_be_on_the_grid():
    reference = Response(F, -np.ones(3, complex))
    with pytest.raises(compare.ComparisonError, match="grid"):
        compare.anchor_comparison(np.array([20.0]), np.array([-1 + 0j]), reference, reference)


def test_anchor_errors():
    reference = Response(F, -np.ones(3, complex))
    result = compare.anchor_comparison(np.array([100.0]), np.array([-2 + 0j]), reference, reference)
    assert result["llm_max_db_error"] == pytest.approx(6.0206, rel=1e-3)
    assert result["tool_max_db_error"] == 0


def test_plot_phase_starts_at_negative_sign():
    values = -np.exp(-1j * np.radians([0.0, 170.0, 340.0]))
    assert plots.anchored_phase_deg(values) == pytest.approx([-180.0, -350.0, -520.0])
