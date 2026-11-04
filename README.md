# LDO transfer-function tool

Builds the small-signal transfer function H_I(s) = delta Vout / delta Iload of the
supplied Sky130 LDO from a ngspice DC operating point, predicts specified changes,
and validates them against ngspice AC.

The method is in [docs/DESIGN.md](docs/DESIGN.md), the code structure is in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and the assignment is in
[TASK.md](TASK.md).

Private repository: [VictorNiu2/ldo-transfer-function-takehome](https://github.com/VictorNiu2/ldo-transfer-function-takehome).
The latest implementation review is in
[docs/reviews/codex-implementation-2026-11-04.md](docs/reviews/codex-implementation-2026-11-04.md).
Saved nominal results, including raw simulation output and plots, are in
[results/nominal-development](results/nominal-development).

## Status

Implemented: `config`, `simulate`, `model`, `analysis`, `compare`, `workflows`,
`validation`, `plots` and the CLI, with tests.

Not done yet: the frozen A, B and C predictions, the blind LLM call
(`scripts/llm_predict.py`), the additional experiment (`experiment.py`), and the
report. `ldotf all` exits with code 3 until the experiment exists. The optional
symbolic form and reference pole check are not built.

## Setup

Requires ngspice 47 and Python 3.14.

Clone the repository using a GitHub account with access, then run the setup
commands from the repository directory:

```bash
git clone https://github.com/VictorNiu2/ldo-transfer-function-takehome.git
cd ldo-transfer-function-takehome
```

```bash
python3.14 -m venv .venv
```

```bash
.venv/bin/pip install -r requirements.lock
```

```bash
.venv/bin/pip install -e . --no-deps
```

## Usage

```bash
.venv/bin/ldotf analyze --conditions materials/ldo/conditions.json --out results/run1
```

```bash
.venv/bin/ldotf predict --conditions materials/ldo/conditions.json --variant C --out results/run1
```

```bash
.venv/bin/ldotf validate --conditions materials/ldo/conditions.json --variant C --out results/run1
```

`predict` cannot run AC, and `validate` refuses to run unless a frozen prediction
exists and every hashed input, code file and artifact still matches. An output
directory is never reused. Exit code 2 means a checked error.

Reusing a nominal operating point also verifies its original input identity,
saved data hash, and simulator log. After changing construction code or nominal
inputs, start a fresh run. `all` checks the archived LLM variant and numerical
anchors before any simulation; it requires nonempty prompt/response files and
a nonempty JSON metadata object.

## Tests

```bash
.venv/bin/python -m pytest
```

Tests never simulate cases A, B or C. Protocol paths use synthetic variants whose
values equal nominal. Injected-bug coverage is checked with:

```bash
.venv/bin/python tools/mutation_check.py "$PWD" /tmp/ldotf-mutants
```
