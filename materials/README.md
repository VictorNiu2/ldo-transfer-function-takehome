# Materials

The assignment is in `../TASK.md`. Paths below are relative to this directory.

| File | Purpose |
| --- | --- |
| `ldo/circuit.spi` | Fixed Sky130 LDO subcircuit, with seven MOS instances. |
| `ldo/nominal.cir` | Complete nominal connections and DC operating-point deck. |
| `ldo/conditions.json` | Nominal parameters, frequency range, and three independent changes. |
| `pdk/sky130A/continuous/sky130.lib.spice` | Simulation model entry point; keep its companion files together. |

## Interface and conditions

The DUT interface is `.subckt ldo_ota5 vin vout vss vref ibias fb gate_drive gate`.
The nominal deck defines every external connection. `VJOIN` connects
`gate_drive` and `gate` with a zero-volt source; the supplied analysis uses the
closed circuit. `ILOAD` draws current from `vout` to `vss`, and the measured
output voltage is `V(vout)-V(vss)`.

| Quantity | Nominal value |
| --- | --- |
| Process corner / temperature | TT / 27 C |
| Supply / reference voltage | 1.8 V / 0.8 V |
| Bias current, from `vin` into `ibias` | 50 uA |
| Feedback resistor, `vout` to `fb_div` | 300 kohm |
| Feedback resistor, `fb_div` to `vss` | 600 kohm |
| DC load current | 10 mA |
| External output capacitor | 1 uF |
| Series ESR, `vout` to `vcap` | 50 milliohm |
| Frequency range | 10 Hz to 10 MHz |

`conditions.json` uses SI numeric values. Its parameter keys match the `.param`
names in `nominal.cir`. Apply each variant's `parameter_overrides` to the nominal
parameters independently. The process corner and temperature remain nominal
for all three specified variants. The transfer-function unit is V/A (ohm).

## Running the supplied deck

Use ngspice. From the package root:

```sh
cd materials/ldo
ngspice -b -r nominal.raw nominal.cir
```

The deck performs DC operating-point analysis only. It uses paths relative to
`materials/ldo`; resolve them for your own working directory when creating new
decks. You supply the transfer-function extraction, AC analyses, and comparison
tooling. Work on copies when creating analysis decks or applying changes.
Record the simulator version and analysis settings needed to reproduce results.

The supplied models and all four operating conditions were checked with
ngspice 46. The transistor netlist comes from the local reproduction of Analog
Design Bench's `sky130-ldo-ota5-robust-pvt-mc` task; the analysis fixture and
condition configuration are prepared for this assignment.

This is a model-only Sky130A bundle. See `pdk/PROVENANCE.md` and
`pdk/LICENSE-APACHE-2.0.txt`. File hashes are in `../MANIFEST.sha256.json`.
