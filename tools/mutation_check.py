"""Inject known bugs into a scratch copy of the source and confirm tests catch them.

The suite must pass on the unmodified source first. Otherwise a mutant can look
caught because of a failure that already existed. This shows the tests catch these
specific bugs, not that the tests are complete.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

MUTANTS = (
    (
        "input sign flipped",
        "model.py",
        "b[stamper.index[circuit.net(node)]] += sign",
        "b[stamper.index[circuit.net(node)]] -= sign",
    ),
    (
        "C matrix transposed",
        "model.py",
        'self._add(self.C, row, column, values[f"c{i}{j}"])',
        'self._add(self.C, row, column, values[f"c{j}{i}"])',
    ),
    ("drain overlap dropped", "model.py", 'self.capacitance(gate, drain, values["cgdo"])', "pass"),
    (
        "gmbs sign flipped",
        "model.py",
        "self._add(self.G, row, body, sign * gmbs)",
        "self._add(self.G, row, body, -sign * gmbs)",
    ),
    (
        "source resistance dropped",
        "model.py",
        "stamper.conductance(circuit.net(device.source), source, 1.0 / resistance)",
        "stamper.conductance(circuit.net(device.source), source, 1e6)",
    ),
    ("reverse gate removed", "model.py", "if external_vds <= 0:", "if False:"),
    (
        "AC allowed in prediction",
        "simulate.py",
        '"prediction": frozenset({"op"}),',
        '"prediction": frozenset({"op", "ac"}),',
    ),
    (
        "failure text check weakened",
        "simulate.py",
        '"is not available or has zero length|no such (parameter|vector)"',
        '"zzzz"',
    ),
    (
        "file hash check removed",
        "workflows.py",
        'if _hash_tree(directory) != manifest["files"]:',
        "if False:",
    ),
    (
        "code identity check removed",
        "workflows.py",
        'if manifest["construction_code"] != construction_identity():',
        "if False:",
    ),
    (
        "OP reuse allowlist removed",
        "workflows.py",
        "if not condition.overrides.keys() <= BRANCH_ONLY_KEYS:\n        return False",
        "if False:\n        return False",
    ),
    (
        "phase wrap unsafe",
        "compare.py",
        "degrees = np.degrees(np.angle(ratio))",
        "degrees = np.degrees(np.angle(p) - np.angle(r))",
    ),
    (
        "DC matching removed",
        "analysis.py",
        "ddc = dc + (r / p).sum()",
        'ddc = -model.output_branch["esr_ohm"] + 0j if "output_branch" in model.metadata '
        "else dc + (r / p).sum()",
    ),
    (
        "branch formula wrong",
        "analysis.py",
        "branch = esr + 1.0 / (s * cout)",
        "branch = esr + 1.0 / (s * 2 * cout)",
    ),
    (
        "run verification order check removed",
        "validation.py",
        'if not (frozen[0]["sequence"] < started[0]["sequence"]\n'
        '                < reference[0]["sequence"] < finished[0]["sequence"]):',
        "if False:",
    ),
)


def run_tests(root: Path, source: Path) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", str(root / "tests")]
    return subprocess.run(
        command,
        capture_output=True,
        text=True,
        cwd=root,
        timeout=300,
        env={**os.environ, "PYTHONPATH": str(source)},
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work_directory", type=Path, help="scratch directory for mutated source")
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if run_tests(root, root / "src").returncode:
        print("the unmodified suite fails; fix it before checking mutants", file=sys.stderr)
        return 2

    survivors = []
    arguments.work_directory.mkdir(parents=True, exist_ok=True)
    for name, filename, old, new in MUTANTS:
        # Only this newly allocated directory belongs to the tool. Never delete
        # a caller's existing src tree, even if they pass the project directory.
        with tempfile.TemporaryDirectory(prefix="ldotf-mutant-", dir=arguments.work_directory) as work:
            source = Path(work) / "src"
            shutil.copytree(root / "src", source)
            target = source / "ldotf" / filename
            text = target.read_text()
            if old not in text:
                raise SystemExit(f"mutant no longer applies: {name}")
            target.write_text(text.replace(old, new))
            done = run_tests(root, source)
        failures = [line for line in done.stdout.splitlines() if line.startswith(("FAILED", "ERROR"))]
        print(
            f"{'caught' if done.returncode else 'SURVIVED'}: {name}"
            f"{' | ' + failures[0][:70] if failures else ''}",
            flush=True,
        )
        if not done.returncode:
            survivors.append(name)
    print(f"{len(MUTANTS) - len(survivors)} of {len(MUTANTS)} caught")
    return 1 if survivors else 0


if __name__ == "__main__":
    raise SystemExit(main())
