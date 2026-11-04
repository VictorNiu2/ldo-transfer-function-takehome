# Take-Home: LDO Transfer Function Analysis

Build a repeatable tool that analyzes the small-signal transfer function of the
supplied Sky130 LDO, predicts the effects of specified parameter changes, and
validates its results against ngspice. We care about your implementation,
validation method, and engineering judgment. Suggested time budget: 6-8 hours.
You may reuse existing research code and open-source libraries.

## What You Receive

- `materials/ldo/circuit.spi`: the transistor-level LDO.
- `materials/ldo/nominal.cir` and `materials/ldo/conditions.json`: connections, bias, and evaluation conditions.
- `materials/pdk/sky130A/continuous/sky130.lib.spice`: Sky130A simulation models
  and dependencies. This is a model-only bundle, not a complete PDK.
- `materials/README.md`: file interfaces and simulation setup.

## Analysis Target

Analyze H_I(s) = ΔVout(s) / ΔIload(s) from 10 Hz to 10 MHz. The deltas denote
small-signal perturbations. Positive load current flows from `vout` to `vss`;
output voltage is measured from `vout` to `vss`. Report magnitude and phase
using this sign convention. Nominal conditions are TT, 27 C, 1.8 V supply,
10 mA DC load, 1 uF output capacitance, and 50 milliohm ESR. Full bias and
connection details are supplied in the materials.

## Task 1 - Build the Analysis Tool

From the supplied circuit and operating conditions, construct an evaluable
H_I(s), using a symbolic expression or rational approximation. Identify the
sources of its parameters, your approximations, and applicable conditions.

Provide a command that accepts the circuit and condition configuration and
produces the transfer function, frequency response, and a comparison with the
nominal ngspice AC response, including magnitude and phase errors.

## Task 2 - Predict and Validate Changes

Evaluate each change independently, keeping all other conditions nominal:

| Case | Change |
| --- | --- |
| A | Output capacitance: 1.2 uF |
| B | Output-capacitor ESR: 100 milliohm |
| C | DC load current: 30 mA |

For each case, save your predicted frequency response before obtaining its
reference AC result. DC operating-point analysis is allowed during prediction.
Then run ngspice AC analysis, compare the responses, and explain the main
discrepancies and limitations. Distinguish the simulation calls used for model
construction, prediction, and validation.

Also ask any LLM to predict one of these changes and compare its prediction
with your tool and the SPICE results. Choose the model and calling method yourself.

## Task 3 - Scope and Reliability

Explain which circuits, devices, and conditions your tool supports, what is
specific to this LDO, and what would need to change for another circuit.
Describe how you validated the tool itself. Choose one additional experiment
to test or challenge its applicability and report the result.

## Deliverables

Please share a private GitHub repository containing:

- Source code, dependencies, and reproduction instructions.
- Transfer functions, parameters, and condition configurations.
- Predictions, reference simulation artifacts, and comparison plots.
- A short report covering methods, findings, errors, scope, and unfinished work.
