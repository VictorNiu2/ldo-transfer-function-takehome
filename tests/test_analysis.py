import numpy as np
import pytest

from ldotf import analysis, model
from ldotf.analysis import Response

GRID = 10 * 10 ** (np.arange(601) / 100)


def ladder(r1=1e3, c1=1e-9, r2=1e4, c2=1e-10):
    """Current into a two-section RC ladder, with one algebraic node."""
    s = model.Stamper(["a", "b", "x"])
    s.conductance("a", "0", 1 / r1)
    s.capacitance("a", "0", c1)
    s.conductance("a", "b", 1 / r2)
    s.capacitance("b", "0", c2)
    s.conductance("a", "x", 1e-3)
    s.conductance("x", "0", 1e-3)
    b, c = np.array([-1.0, 0, 0]), np.array([1.0, 0, 0])
    return model.DescriptorModel(s.G, s.C, b, c, s.nodes, {})


def test_singular_c_modes_match_direct_response():
    descriptor = ladder()
    assert np.linalg.matrix_rank(descriptor.C) < 3
    found = analysis.modes(descriptor)
    assert found.infinite_count == 1 and len(found.poles) == 2
    expected = np.sort(
        np.linalg.eigvals(
            -np.linalg.solve(
                descriptor.C[:2, :2],
                (
                    descriptor.G[:2, :2]
                    - np.outer(descriptor.G[:2, 2], descriptor.G[2, :2]) / descriptor.G[2, 2]
                ),
            )
        )
    )
    assert np.sort(found.poles.real) == pytest.approx(expected, rel=1e-9)
    ddc = analysis.dc_value(descriptor) + (found.residues / found.poles).sum().real
    rebuilt = analysis.pole_residue_values(found.poles, found.residues, ddc, GRID)
    assert np.abs(rebuilt / analysis.evaluate(descriptor, GRID).values - 1).max() < 1e-9


def test_reduce_keeps_only_what_the_limits_need():
    separated = ladder(r1=1e3, c1=1e-6, r2=1.0, c2=1e-16)
    result = analysis.reduce(separated, GRID)
    assert result.delivered and len(result.poles) == 1


def test_unstable_model_is_reported_not_reduced():
    descriptor = ladder()
    descriptor.G[0, 0] *= -5
    result = analysis.reduce(descriptor, GRID)
    assert not result.delivered and result.unstable_poles >= 1
    assert "unstable" in result.reason


def test_failed_limits_report_a_reason():
    result = analysis.reduce(ladder(), GRID, analysis.ReductionLimits(max_db=-1, max_deg=-1))
    assert not result.delivered and result.reason


def test_solver_refuses_a_bad_system():
    singular = ladder()
    singular.G[:, 0] = 0
    singular.G[0, :] = 0
    singular.C[:, 0] = 0
    singular.C[0, :] = 0
    with pytest.raises((np.linalg.LinAlgError, analysis.AnalysisError)):
        analysis.evaluate(singular, GRID[:1])


def test_output_branch_formula_matches_closed_form():
    z = Response(np.array([1e3]), np.array([2.0 + 0j]))
    s = 2j * np.pi * 1e3
    expected = -1 / (1 / 2.0 + 1 / (0.5 + 1 / (s * 1e-6)))
    assert analysis.combine_output_branch(z, 0.5, 1e-6).values[0] == pytest.approx(expected)


@pytest.mark.ngspice
def test_nominal_branch_identity(nominal_model):
    full = analysis.evaluate(nominal_model, GRID)
    branch = nominal_model.output_branch
    z = analysis.internal_impedance(nominal_model, GRID)
    joined = analysis.combine_output_branch(z, branch["esr_ohm"], branch["cout_f"])
    assert np.abs(joined.values / full.values - 1).max() < 1e-8


@pytest.mark.ngspice
def test_nominal_reduction_is_two_stable_poles(nominal_model):
    result = analysis.reduce(nominal_model, GRID)
    assert result.delivered and len(result.poles) == 2
    assert (result.poles.real < 0).all() and result.poles[0] == pytest.approx(result.poles[1].conjugate())
    assert np.abs(result.poles[0]) / (2 * np.pi) == pytest.approx(755.8e3, rel=1e-3)
    assert result.max_db_error < 0.01 and result.max_deg_error < 0.1


@pytest.mark.ngspice
def test_nominal_response_is_negative_at_low_frequency(nominal_model):
    values = analysis.evaluate(nominal_model, GRID).values
    assert values[0].real < 0 and abs(values[0].imag) < 1e-4 * abs(values[0])


@pytest.mark.ngspice
def test_nominal_reduction_matches_the_full_dc_value(nominal_model):
    result = analysis.reduce(nominal_model, GRID)
    reduced_dc = result.ddc - (result.residues / result.poles).sum().real
    assert reduced_dc == pytest.approx(analysis.dc_value(nominal_model), rel=1e-12)
