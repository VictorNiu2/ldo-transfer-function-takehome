"""Post-reference diagnostic: does the omitted body network explain the residual?

Reruns AC for nominal and each case on a temporary PDK copy with rbodymod=0, then
compares the frozen predictions with both references. This never changes a frozen
prediction and is not part of the blind result.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

from ldotf import config, simulate, validation, workflows
from ldotf.analysis import Response


def errors(prediction: Response, reference: Response) -> dict[str, float]:
    ratio = prediction.values / reference.values
    return {"max_db": float(np.abs(20 * np.log10(np.abs(ratio))).max()),
            "max_deg": float(np.abs(np.degrees(np.angle(ratio))).max())}


def main(conditions: Path, out: Path) -> None:
    destination = out / "diagnostics" / "body_network"
    if destination.exists():
        raise SystemExit(f"{destination} already exists")
    ledger = simulate.Ledger(out / "ledger.jsonl")
    ledger.verify()
    rows = {}
    with tempfile.TemporaryDirectory(prefix="ldo-body-") as work:
        materials = Path(work) / "a" / "b" / "materials"
        shutil.copytree(conditions.parents[1], materials)
        models = materials / "pdk/sky130A/continuous/models_fet.spice"
        text, count = re.subn(r"\brbodymod\s*=\s*1\b", "rbodymod = 0", models.read_text())
        assert count > 0
        models.write_text(text)
        copied = materials / "ldo" / conditions.name
        for variant in ("nominal", "A", "B", "C"):
            condition = config.resolve(copied, None if variant == "nominal" else variant)
            original = config.resolve(conditions, None if variant == "nominal" else variant)
            from ldotf import model as device_model
            parsed = device_model.parse_circuit(
                original.circuit_path.read_text(), original.fixture_path.read_text(),
                (original.pdk_dir / "models_fet.spice").read_text())
            deck = simulate.ac_deck(condition, parsed.probe_nodes, parsed.device_paths,
                                    device_model.OP_PARAMETERS)
            record = simulate.run(deck, "experiment", destination / variant, condition, ledger)
            frequency, values = simulate.read_ac(record, len(workflows.frequency_grid(condition)))
            ablated = Response(frequency, values)
            case = out / variant
            frozen = (case / "transfer" if variant == "nominal" else case / "prediction" / "transfer")
            prediction = workflows.load_response(frozen / "response.npz")
            reference = workflows.load_response(case / "reference" / "response.npz")
            rows[variant] = {"against_supplied_reference": errors(prediction, reference),
                             "against_rbodymod0_reference": errors(prediction, ablated),
                             "reference_change": errors(ablated, reference)}
    workflows.write_json(destination / "summary.json", rows)
    print(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
