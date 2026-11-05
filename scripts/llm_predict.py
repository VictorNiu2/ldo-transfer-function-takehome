"""Make the single blind LLM prediction for case C and archive it.

Run once, after the tool's predictions are frozen and before any case C
reference exists. Each call is a fresh, tool-free, non-persisted Claude Code
session in an empty directory. The prompt contains the assignment's circuit,
fixture, conditions and a nominal summary, and nothing from case C.

With --with-case-c-op, the prompt also gets the 30 mA operating point the tool
used, so both have the same inputs. That second call came after the references
existed. The model saw no AC result for case C, but it is labeled as not blind in
order. It writes to its own directory and never changes the blind archive.

The call pattern is adapted from claude_proposer.py in the author's earlier
small-signal project.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from ldotf import config, workflows

MODEL = "claude-opus-5-5"
SYSTEM = ("You are an analog circuit expert. Answer from reasoning alone. You have no tools "
          "and no simulator. Return only the requested JSON object.")
DEVICE_FIELDS = ("id", "gm", "gds", "gmbs", "cgg", "vds", "vgs", "vth", "vdsat")


def nominal_summary(out: Path, grid: np.ndarray) -> dict:
    """Declared nominal information only; reads nothing from any variant."""
    nominal = out / "nominal"
    response = workflows.load_response(nominal / "reference" / "response.npz")
    if not np.allclose(response.frequency_hz, grid, rtol=1e-9, atol=0):
        raise SystemExit("nominal reference grid differs")
    op = workflows.load_op(nominal / "op" / "operating_point.json")
    peak = int(np.argmax(np.abs(response.values)))
    return {
        "nominal_ngspice_ac": [
            {"hz": float(f), "real_ohm": float(v.real), "imag_ohm": float(v.imag)}
            for f, v in zip(response.frequency_hz[::50], response.values[::50])],
        "nominal_peak": {"hz": float(response.frequency_hz[peak]),
                         "magnitude_ohm": float(abs(response.values[peak]))},
        "nominal_node_voltages_v": op.voltages,
        "nominal_device_operating_points": {
            name: {k: values[k] for k in DEVICE_FIELDS} for name, values in op.devices.items()},
    }


def case_c_block(out: Path) -> str:
    op = workflows.load_op(out / "C" / "prediction" / "op" / "operating_point.json")
    data = {"node_voltages_v": op.voltages,
            "device_operating_points": {name: {k: values[k] for k in DEVICE_FIELDS}
                                        for name, values in op.devices.items()}}
    return ("30 mA operating point from ngspice, in the same JSON form:\n"
            f"{json.dumps(data, indent=1)}\n")


def build_prompt(condition: config.ResolvedCondition, summary: dict, anchors: list[float],
                 extra: str = "No 30 mA data is available.\n") -> str:
    return f"""Predict the small-signal response of the Sky130 PMOS-pass LDO below for one change.

Target: H_I(s) = delta Vout(s) / delta Iload(s). Positive load current flows from vout to vss.
Output voltage is measured from vout to vss. The unit is ohm, so H is negative at low frequency.

Change to predict: DC load current 30 mA instead of 10 mA. All else stays nominal:
TT, 27 C, 1.8 V supply, 1 uF output capacitance, 50 milliohm ESR.

Circuit file:
{condition.circuit_path.read_text()}
Fixture:
{condition.fixture_path.read_text()}
Nominal 10 mA data from ngspice, in JSON. Device currents, conductances and capacitances
include multiplicity.
{json.dumps(summary, indent=1)}

{extra}

Return one JSON object and nothing else, with these keys:
"variant": "C"
"sign_convention": one sentence
"anchors": a list with one object per frequency below, in the same order, each with
  "hz" (copied exactly), "real_ohm" and "imag_ohm" giving complex H at that frequency.
"peak": an object with "hz" and "magnitude_ohm" for your estimated |H| peak.
"assumptions": a list of short strings.

Frequencies in Hz:
{json.dumps(anchors)}
"""


def clean_environment() -> dict[str, str]:
    return {k: v for k, v in os.environ.items()
            if k == "CLAUDE_CONFIG_DIR" or not k.startswith(("ANTHROPIC_", "CLAUDE"))}


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def call(prompt: str) -> tuple[str, str, dict, list[str]]:
    command = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--input-format", "text",
               "--tools", "", "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
               "--safe-mode", "--model", MODEL, "--system-prompt", SYSTEM]
    with tempfile.TemporaryDirectory(prefix="ldo-llm-") as work:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, cwd=work,
                              env=clean_environment(), timeout=540)
    if done.returncode:
        raise SystemExit(f"claude failed ({done.returncode}): {done.stderr[-500:]}")
    result, init, tool_uses = None, {}, 0
    for line in done.stdout.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") == "system" and event.get("subtype") == "init":
            init = event
        if event.get("type") == "assistant":
            content = event.get("message", {}).get("content", [])
            tool_uses += sum(1 for block in content if block.get("type") == "tool_use")
        if event.get("type") == "result":
            result = event
    if result is None or result.get("is_error"):
        raise SystemExit("claude returned no successful result")
    if tool_uses:
        raise SystemExit("the blind call used a tool")
    metadata = {
        "requested_model": MODEL,
        "reported_model": init.get("model"),
        "tools_offered": init.get("tools"),
        "mcp_servers": init.get("mcp_servers"),
        "tool_uses": tool_uses,
        "duration_ms": result.get("duration_ms"),
        "usage": result.get("usage"),
    }
    return result.get("result", ""), done.stdout, metadata, command


def parse(text: str, anchors: list[float]) -> dict:
    body = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", body, re.S)
    data = json.loads(fenced.group(1) if fenced else body)
    rows = data["anchors"]
    if len(rows) != len(anchors):
        raise ValueError(f"expected {len(anchors)} anchors, got {len(rows)}")
    parsed = []
    for row, hz in zip(rows, anchors):
        if not np.isclose(float(row["hz"]), hz, rtol=1e-6, atol=0):
            raise ValueError(f"anchor {row['hz']} differs from {hz}")
        parsed.append({"hz": hz, "real_ohm": float(row["real_ohm"]), "imag_ohm": float(row["imag_ohm"])})
    return {"variant": "C", "anchors": parsed, "peak": data.get("peak"),
            "sign_convention": data.get("sign_convention"), "assumptions": data.get("assumptions")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--conditions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="run directory")
    parser.add_argument("--with-case-c-op", type=Path, metavar="BUNDLE",
                        help="make the same-inputs call and archive it in BUNDLE")
    arguments = parser.parse_args()
    bundle = arguments.with_case_c_op or arguments.out / "llm"
    if bundle.exists():
        raise SystemExit("the LLM bundle already exists; each call runs once")
    if not arguments.with_case_c_op and (arguments.out / "C" / "reference").exists():
        raise SystemExit("case C already has a reference; the call would no longer be blind")
    condition = config.resolve(arguments.conditions, "C")
    manifest = workflows.verify_manifest(arguments.out / "C" / "prediction", condition)
    grid = workflows.frequency_grid(condition)
    anchors = [float(f) for f in grid[::50]]
    summary = nominal_summary(arguments.out, grid)
    if arguments.with_case_c_op:
        prompt = build_prompt(condition, summary, anchors, case_c_block(arguments.out))
    else:
        prompt = build_prompt(condition, summary, anchors)
    started = datetime.now(timezone.utc).isoformat()
    text, events, metadata, command = call(prompt)

    bundle.mkdir(parents=True)
    (bundle / "prompt.md").write_text(prompt)
    (bundle / "response.txt").write_text(text)
    (bundle / "events.jsonl").write_text(events)
    workflows.write_json(bundle / "metadata.json", {
        **metadata, "command": command, "system_prompt": SYSTEM, "started_utc": started,
        "blind_in_order": not arguments.with_case_c_op,
        "cli_version": subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip(),
        "tool_prediction_manifest_at_call": manifest["manifest_hash"],
        "prompt_sha256": sha256(prompt), "response_sha256": sha256(text),
    })
    try:
        workflows.write_json(bundle / "parsed.json", parse(text, anchors))
    except (ValueError, KeyError, TypeError) as error:
        (bundle / "parse_failure.txt").write_text(f"{error}\n")
        print(f"response retained but not parsed: {error}", file=sys.stderr)
        return 1
    print(f"archived in {bundle}; model {metadata['reported_model']}, tools {metadata['tools_offered']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
