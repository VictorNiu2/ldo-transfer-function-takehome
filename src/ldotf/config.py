"""Resolve one analysis condition from the supplied configuration.

A resolved condition has a portable identity: it depends on file contents and
parameter values, never on absolute paths or timestamps.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
NOMINAL = "nominal"
_REQUIRED_PARAMETERS = {
    "SUPPLY_V", "REFERENCE_V", "BIAS_A", "LOAD_A", "COUT_F", "ESR_OHM",
    "RFB_TOP_OHM", "RFB_BOTTOM_OHM",
}
_POSITIVE_PARAMETERS = _REQUIRED_PARAMETERS
_LIB_LINE = re.compile(r'^\s*\.lib\s+"([^"]+)"\s+(\w+)\s*$', re.I | re.M)


class ConfigError(ValueError):
    """The configuration is malformed or outside the supported contract."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode())


@dataclass(frozen=True)
class ResolvedCondition:
    """One fully resolved analysis condition."""

    variant: str
    parameters: dict[str, float]
    overrides: dict[str, float]
    corner: str
    temperature_c: float
    analysis: dict[str, Any]
    config_path: Path
    circuit_path: Path
    fixture_path: Path
    pdk_entry_path: Path
    file_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def pdk_dir(self) -> Path:
        return self.pdk_entry_path.parent

    @property
    def canonical(self) -> dict[str, Any]:
        """Portable content; excludes every path and timestamp."""
        return {
            "variant": self.variant,
            "parameters": self.parameters,
            "overrides": self.overrides,
            "corner": self.corner,
            "temperature_c": self.temperature_c,
            "analysis": self.analysis,
            "file_hashes": self.file_hashes,
        }

    @property
    def identity(self) -> str:
        return sha256_json(self.canonical)

    @property
    def materials_identity(self) -> str:
        """Identity shared by every variant: files, corner and temperature."""
        return sha256_json({
            "file_hashes": self.file_hashes,
            "corner": self.corner,
            "temperature_c": self.temperature_c,
            "analysis": self.analysis,
        })


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read configuration {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("configuration root must be an object")
    return data


def _numbers(section: Any, label: str) -> dict[str, float]:
    if not isinstance(section, dict):
        raise ConfigError(f"{label} must be an object")
    out: dict[str, float] = {}
    for key, value in section.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{label}.{key} must be a number")
        out[key] = float(value)
    return out


def _variant_overrides(data: dict[str, Any], variant: str) -> dict[str, float]:
    if variant == NOMINAL:
        return {}
    if data.get("variant_base") != NOMINAL:
        raise ConfigError("variant_base must be 'nominal'")
    matches = [v for v in data.get("variants", []) if v.get("id") == variant]
    if len(matches) != 1:
        raise ConfigError(f"variant {variant!r} is not defined exactly once")
    return _numbers(matches[0].get("parameter_overrides"), f"variant {variant}")


def _check_analysis(analysis: Any) -> None:
    if not isinstance(analysis, dict):
        raise ConfigError("analysis must be an object")
    if analysis.get("transfer") != "delta_vout_over_delta_iload":
        raise ConfigError("only delta_vout_over_delta_iload is supported")
    if analysis.get("transfer_unit") != "V/A":
        raise ConfigError("transfer_unit must be V/A")
    span = analysis.get("frequency_hz", {})
    if not 0 < span.get("start", 0) < span.get("stop", 0):
        raise ConfigError("frequency_hz must satisfy 0 < start < stop")


def _pdk_hash(pdk_dir: Path) -> str:
    files = sorted(p for p in pdk_dir.iterdir() if p.is_file())
    return sha256_json({p.name: sha256_file(p) for p in files})


def verify_supplied_materials(config_path: Path) -> list[str]:
    """Return mismatches against MANIFEST.sha256.json when that file exists."""
    for parent in Path(config_path).resolve().parents:
        manifest = parent / "MANIFEST.sha256.json"
        if manifest.exists():
            expected = json.loads(manifest.read_text())
            return [
                name for name, digest in expected.items()
                if name.startswith("materials/")
                and (not (parent / name).exists() or sha256_file(parent / name) != digest)
            ]
    return []


def resolve(config_path: str | Path, variant: str | None = None,
            circuit: str | Path | None = None) -> ResolvedCondition:
    """Resolve a condition, applying one variant's overrides to nominal only."""
    config_path = Path(config_path).resolve()
    data = _load(config_path)
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ConfigError(f"unsupported schema_version {data.get('schema_version')!r}")
    nominal = data.get("nominal")
    if not isinstance(nominal, dict):
        raise ConfigError("nominal section is missing")
    _check_analysis(data.get("analysis"))

    base = _numbers(nominal.get("parameters"), "nominal.parameters")
    missing = _REQUIRED_PARAMETERS - base.keys()
    if missing:
        raise ConfigError(f"nominal.parameters is missing {sorted(missing)}")
    variant = variant or NOMINAL
    overrides = _variant_overrides(data, variant)
    unknown = overrides.keys() - base.keys()
    if unknown:
        raise ConfigError(f"variant {variant!r} overrides unknown keys {sorted(unknown)}")
    parameters = {**base, **overrides}
    bad = [k for k in _POSITIVE_PARAMETERS if parameters[k] <= 0]
    if bad:
        raise ConfigError(f"parameters must be positive: {sorted(bad)}")

    root = config_path.parent
    circuit_path = Path(circuit).resolve() if circuit else (root / data["circuit"]).resolve()
    fixture_path = (root / data["nominal_deck"]).resolve()
    for path in (circuit_path, fixture_path):
        if not path.is_file():
            raise ConfigError(f"required file not found: {path}")
    library = _LIB_LINE.search(fixture_path.read_text())
    if library is None:
        raise ConfigError("the fixture must contain one .lib line")
    pdk_entry = (fixture_path.parent / library.group(1)).resolve()
    if not pdk_entry.is_file():
        raise ConfigError(f"PDK entry file not found: {pdk_entry}")

    corner = str(nominal.get("corner", "")).lower()
    if not corner:
        raise ConfigError("nominal.corner is required")
    return ResolvedCondition(
        variant=variant,
        parameters=parameters,
        overrides=overrides,
        corner=corner,
        temperature_c=float(nominal["temperature_c"]),
        analysis=data["analysis"],
        config_path=config_path,
        circuit_path=circuit_path,
        fixture_path=fixture_path,
        pdk_entry_path=pdk_entry,
        file_hashes={
            "circuit": sha256_file(circuit_path),
            "fixture": sha256_file(fixture_path),
            "pdk": _pdk_hash(pdk_entry.parent),
        },
    )
