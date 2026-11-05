"""What-if branch edits, checked against the existing branch formula."""

import numpy as np
import pytest

from ldotf import analysis, whatif

pytestmark = pytest.mark.ngspice
GRID = 10 * 10 ** (np.arange(0, 601, 10) / 100)


def test_unchanged_branch_is_an_identity(nominal_model):
    same = whatif.with_branch(nominal_model, 0.05, 1e-6)
    assert np.allclose(same.G, nominal_model.G, rtol=1e-12) and np.allclose(same.C, nominal_model.C)
    assert nominal_model.output_branch["esr_ohm"] == 0.05


@pytest.mark.parametrize("esr,cout", [(0.01, 4.7e-6), (0.3, 0.47e-6)])
def test_branch_edit_matches_the_output_branch_formula(nominal_model, esr, cout):
    direct = analysis.evaluate(whatif.with_branch(nominal_model, esr, cout), GRID).values
    zint = analysis.internal_impedance(nominal_model, GRID)
    formula = analysis.combine_output_branch(zint, esr, cout).values
    assert np.abs(direct / formula - 1).max() < 1e-7


def test_more_esr_adds_damping_near_nominal(nominal_model):
    low = whatif.damping(whatif.with_branch(nominal_model, 0.02, 1e-6), 1e7)
    high = whatif.damping(whatif.with_branch(nominal_model, 0.2, 1e-6), 1e7)
    assert 0 < low < high


def test_run_writes_its_map_and_spot_checks_only_in_a_new_folder(tmp_path, nominal_run, synthetic_config):
    run_directory = nominal_run[0]
    before = (run_directory / "ledger.jsonl").read_text()
    out = tmp_path / "map"
    summary = whatif.run(synthetic_config, run_directory, out)
    assert summary["all_stable_on_grid"] and len(summary["spot_checks"]) == 4
    assert all(s["within_limits"] and s["op_agreement"] for s in summary["spot_checks"])
    assert (out / "whatif.png").exists() and (out / "map.npz").exists()
    assert (run_directory / "ledger.jsonl").read_text() == before
    with pytest.raises(whatif.ProtocolError, match="new or empty"):
        whatif.run(synthetic_config, run_directory, out)
