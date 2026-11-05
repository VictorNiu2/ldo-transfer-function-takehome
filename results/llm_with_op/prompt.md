Predict the small-signal response of the Sky130 PMOS-pass LDO below for one change.

Target: H_I(s) = delta Vout(s) / delta Iload(s). Positive load current flows from vout to vss.
Output voltage is measured from vout to vss. The unit is ohm, so H is negative at low frequency.

Change to predict: DC load current 30 mA instead of 10 mA. All else stays nominal:
TT, 27 C, 1.8 V supply, 1 uF output capacitance, 50 milliohm ESR.

Circuit file:
* Sky130 PMOS-pass LDO with a five-transistor error amplifier.
.subckt ldo_ota5 vin vout vss vref ibias fb gate_drive gate
XINP nleft fb tail vss sky130_fd_pr__nfet_01v8 l=1.0 w=64 nf=8
XINN gate_drive vref tail vss sky130_fd_pr__nfet_01v8 l=1.0 w=64 nf=8
XLOAD nleft nleft vin vin sky130_fd_pr__pfet_01v8 l=0.4 w=64 nf=8
XLOUT gate_drive nleft vin vin sky130_fd_pr__pfet_01v8 l=0.4 w=64 nf=8
XTAIL tail ibias vss vss sky130_fd_pr__nfet_01v8 l=0.5 w=128 nf=16
XBIAS ibias ibias vss vss sky130_fd_pr__nfet_01v8 l=0.5 w=64 nf=8
XPASS vout gate vin vin sky130_fd_pr__pfet_01v8 l=0.15 w=256 nf=32 m=10
.ends ldo_ota5

Fixture:
* Nominal operating-point fixture for the supplied Sky130 LDO.
.lib "../pdk/sky130A/continuous/sky130.lib.spice" tt
.include "circuit.spi"
.param SUPPLY_V=1.8 REFERENCE_V=0.8 BIAS_A=50u
.param LOAD_A=10m COUT_F=1u ESR_OHM=50m
.param RFB_TOP_OHM=300k RFB_BOTTOM_OHM=600k
.options filetype=ascii reltol=2e-4 abstol=1e-12 vntol=1e-6
.temp 27
VSS vss 0 0
VIN vin vss DC {SUPPLY_V}
VREF vref vss DC {REFERENCE_V}
IBIAS vin ibias DC {BIAS_A}
ILOAD vout vss DC {LOAD_A}
XLDO vin vout vss vref ibias fb_div gate_drive gate ldo_ota5
RFBTOP vout fb_div {RFB_TOP_OHM}
RFBBOT fb_div vss {RFB_BOTTOM_OHM}
VJOIN gate_drive gate 0
RESR vout vcap {ESR_OHM}
COUT vcap vss {COUT_F}
.save v(vin) v(vout) v(vss) v(ibias) v(gate_drive) v(gate) i(VIN)
.op
.end

Nominal 10 mA data from ngspice, in JSON. Device currents, conductances and capacitances
include multiplicity.
{
 "nominal_ngspice_ac": [
  {
   "hz": 10.0,
   "real_ohm": -0.2008688202810264,
   "imag_ohm": -8.814274978935779e-07
  },
  {
   "hz": 31.62277660168376,
   "real_ohm": -0.2008688206183763,
   "imag_ohm": -2.787318476797319e-06
  },
  {
   "hz": 99.99999999999969,
   "real_ohm": -0.2008688239956271,
   "imag_ohm": -8.814274663776993e-06
  },
  {
   "hz": 316.2277660168366,
   "real_ohm": -0.2008688577696952,
   "imag_ohm": -2.78731747862852e-05
  },
  {
   "hz": 999.9999999999944,
   "real_ohm": -0.2008691955136811,
   "imag_ohm": -8.814243122818735e-05
  },
  {
   "hz": 3162.277660168356,
   "real_ohm": -0.2008725729703615,
   "imag_ohm": -0.0002787217735897353
  },
  {
   "hz": 9999.999999999915,
   "real_ohm": -0.2009063498150969,
   "imag_ohm": -0.0008811088171814135
  },
  {
   "hz": 31622.77660168348,
   "real_ohm": -0.2012443452585345,
   "imag_ohm": -0.002777215849259716
  },
  {
   "hz": 99999.99999999882,
   "real_ohm": -0.2046463904698171,
   "imag_ohm": -0.008486815282955326
  },
  {
   "hz": 316227.7660168335,
   "real_ohm": -0.2400696553234938,
   "imag_ohm": -0.01485169584632698
  },
  {
   "hz": 999999.9999999842,
   "real_ohm": -0.1603143828165501,
   "imag_ohm": 0.1854912396886828
  },
  {
   "hz": 3162277.660168325,
   "real_ohm": -0.05348445239159536,
   "imag_ohm": 0.05246658075216361
  },
  {
   "hz": 9999999.999999812,
   "real_ohm": -0.05024917604383741,
   "imag_ohm": 0.01596793764357544
  }
 ],
 "nominal_peak": {
  "hz": 676082.9753919714,
  "magnitude_ohm": 0.32143486612446254
 },
 "nominal_node_voltages_v": {
  "fb_div": 0.8023431229742339,
  "gate": 0.9526521025851753,
  "gate_drive": 0.9526521025851753,
  "ibias": 0.6333655846081298,
  "vcap": 1.203514684461352,
  "vin": 1.8,
  "vout": 1.203514684461352,
  "vref": 0.7999999999999999,
  "vss": 0.0,
  "xldo.nleft": 0.7894939370031382,
  "xldo.tail": 0.1386529886392678
 },
 "nominal_device_operating_points": {
  "xbias": {
   "id": 4.99999993567463e-05,
   "gm": 0.0009961982146425223,
   "gds": 9.011409237425313e-06,
   "gmbs": 0.0002159086634219698,
   "cgg": 1.489793768921207e-13,
   "vds": 0.6332661326556446,
   "vgs": 0.6333158586322071,
   "vth": 0.6238998941732671,
   "vdsat": 0.06651844886537661
  },
  "xinn": {
   "id": 4.275683579081055e-05,
   "gm": 0.0008053515636851923,
   "gds": 4.232720839728713e-06,
   "gmbs": 0.0001771075786224718,
   "cgg": 3.10933890334256e-13,
   "vds": 0.8139140689285059,
   "vgs": 0.6613044888525915,
   "vth": 0.6220237467070664,
   "vdsat": 0.08295244766598805
  },
  "xinp": {
   "id": 4.394232423263651e-05,
   "gm": 0.0008240154701370775,
   "gds": 4.652240012061354e-06,
   "gmbs": 0.000181149971079977,
   "cgg": 3.118756145967936e-13,
   "vds": 0.6507535453638272,
   "vgs": 0.663646432835416,
   "vth": 0.6220241565167561,
   "vdsat": 0.08417261400079606
  },
  "xload": {
   "id": 4.394232283055226e-05,
   "gm": 0.0006485376248666841,
   "gds": 7.176197966549199e-06,
   "gmbs": 0.0001738012816839806,
   "cgg": 1.20067389730621e-13,
   "vds": 1.010211131044421,
   "vgs": 1.010358597024336,
   "vth": 0.9773203884129118,
   "vdsat": 0.09853682620906577
  },
  "xlout": {
   "id": 4.275683584217599e-05,
   "gm": 0.0006336971203923455,
   "gds": 7.412305801503558e-06,
   "gmbs": 0.000169948942344867,
   "cgg": 1.199588684548179e-13,
   "vds": 0.847060922214526,
   "vgs": 1.010362575398267,
   "vth": 0.9780201940678402,
   "vdsat": 0.09817187910677264
  },
  "xpass": {
   "id": 0.0100013372322941,
   "gm": 0.1096997731325544,
   "gds": 0.01441853293950851,
   "gmbs": 0.0231172003957917,
   "cgg": 2.275793602083214e-12,
   "vds": 0.594807141938587,
   "vgs": 0.8465088106150567,
   "vth": 0.7304985522864688,
   "vdsat": 0.1486461974028577
  },
  "xtail": {
   "id": 8.66991595778963e-05,
   "gm": 0.001732388027248437,
   "gds": 6.729549269566755e-05,
   "gmbs": 0.0003762434605371506,
   "cgg": 3.100050163980321e-13,
   "vds": 0.1385667646316509,
   "vgs": 0.6333224726043581,
   "vth": 0.6244967553436266,
   "vdsat": 0.0662996812040972
  }
 }
}

30 mA operating point from ngspice, in the same JSON form:
{
 "node_voltages_v": {
  "fb_div": 0.8005294548619316,
  "gate": 0.8272029084420451,
  "gate_drive": 0.8272029084420451,
  "ibias": 0.6333655846081655,
  "vcap": 1.200794182292898,
  "vin": 1.8,
  "vout": 1.200794182292898,
  "vref": 0.7999999999999999,
  "vss": 0.0,
  "xldo.nleft": 0.7902539565809351,
  "xldo.tail": 0.1376691692105882
 },
 "device_operating_points": {
  "xbias": {
   "id": 4.999999935678205e-05,
   "gm": 0.0009961982146431438,
   "gds": 9.011409237430643e-06,
   "gmbs": 0.0002159086634221019,
   "cgg": 1.48979376892128e-13,
   "vds": 0.6332661326556802,
   "vgs": 0.6333158586322427,
   "vth": 0.6238998941732671,
   "vdsat": 0.0665184488653897
  },
  "xinn": {
   "id": 4.3184905461738e-05,
   "gm": 0.0008123303524985944,
   "gds": 4.496608077306705e-06,
   "gmbs": 0.000178715282576067,
   "cgg": 3.114626581394875e-13,
   "vds": 0.6894478427668972,
   "vgs": 0.6622878825576216,
   "vth": 0.6217885300739123,
   "vdsat": 0.0835667129493392
  },
  "xinp": {
   "id": 4.34476884525289e-05,
   "gm": 0.0008164470932890687,
   "gds": 4.606613447618182e-06,
   "gmbs": 0.0001796073534304641,
   "cgg": 3.116857121519037e-13,
   "vds": 0.6524983682201904,
   "vgs": 0.6628170760767365,
   "vth": 0.6217886215625185,
   "vdsat": 0.08384295022264746
  },
  "xload": {
   "id": 4.344768707122855e-05,
   "gm": 0.0006424594499398117,
   "gds": 7.109799374168671e-06,
   "gmbs": 0.0001722141414953232,
   "cgg": 1.199365068609161e-13,
   "vds": 1.009454431361434,
   "vgs": 1.00960023739391,
   "vth": 0.9773231918677366,
   "vdsat": 0.09813782053510035
  },
  "xlout": {
   "id": 4.318490464921648e-05,
   "gm": 0.000639183566254306,
   "gds": 7.154439217217816e-06,
   "gmbs": 0.0001713645191802752,
   "cgg": 1.199111774288413e-13,
   "vds": 0.9725072432443472,
   "vgs": 1.009601119265029,
   "vth": 0.9774816758214621,
   "vdsat": 0.09805538936621061
  },
  "xpass": {
   "id": 0.03000133420968164,
   "gm": 0.214087021916691,
   "gds": 0.02921025600781096,
   "gmbs": 0.0413526328829459,
   "cgg": 2.419009740146835e-12,
   "vds": 0.5941717461767346,
   "vgs": 0.9702800557930271,
   "vth": 0.7309804704837592,
   "vdsat": 0.2325094029776408
  },
  "xtail": {
   "id": 8.663259347161195e-05,
   "gm": 0.001730793936834294,
   "gds": 6.818150407449597e-05,
   "gmbs": 0.0003759040614783123,
   "cgg": 3.102261539996286e-13,
   "vds": 0.1375830114042645,
   "vgs": 0.6333225057050403,
   "vth": 0.6244979375046998,
   "vdsat": 0.06629925621235515
  }
 }
}


Return one JSON object and nothing else, with these keys:
"variant": "C"
"sign_convention": one sentence
"anchors": a list with one object per frequency below, in the same order, each with
  "hz" (copied exactly), "real_ohm" and "imag_ohm" giving complex H at that frequency.
"peak": an object with "hz" and "magnitude_ohm" for your estimated |H| peak.
"assumptions": a list of short strings.

Frequencies in Hz:
[10.0, 31.622776601683796, 100.0, 316.2277660168379, 1000.0, 3162.2776601683795, 10000.0, 31622.776601683796, 100000.0, 316227.7660168379, 1000000.0, 3162277.660168379, 10000000.0]
