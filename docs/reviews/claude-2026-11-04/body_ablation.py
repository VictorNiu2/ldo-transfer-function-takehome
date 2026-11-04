"""Nominal-only body-network ablation on a temporary copy of the supplied PDK."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
with tempfile.TemporaryDirectory(prefix='ldo-body-ablation-') as tmp:
    copied = Path(tmp) / 'materials'
    shutil.copytree(ROOT / 'materials', copied)
    model = copied / 'pdk/sky130A/continuous/models_fet.spice'
    original = model.read_bytes()
    modified, count = re.subn(rb'\brbodymod\s*=\s*1\b', b'rbodymod = 0', original)
    assert count > 0
    model.write_bytes(modified)
    output = HERE / 'nominal-no-body-network'
    result = subprocess.run([
        sys.executable, str(ROOT / 'docs/spikes/spike.py'), str(output), str(copied)
    ], capture_output=True, text=True)
    (HERE / 'body-ablation.log').write_text(result.stdout + result.stderr)
    result.check_returncode()
    baseline = np.loadtxt(HERE / 'nominal-corrected/spike_ac.txt')
    changed = np.loadtxt(output / 'spike_ac.txt')
    assert np.allclose(baseline[:, 0], changed[:, 0])
    before = baseline[:, 1] + 1j * baseline[:, 2]
    after = changed[:, 1] + 1j * changed[:, 2]
    db = 20 * np.log10(abs(after / before))
    phase = np.degrees(np.angle(after / before))
    summary = {
        'condition': 'nominal only; compare original and rbodymod=0 reference AC',
        'note': 'Each circuit recomputes its own DC point; this is a model ablation, not a fixed-OP Jacobian comparison.',
        'model_original_sha256': hashlib.sha256(original).hexdigest(),
        'model_modified_sha256': hashlib.sha256(modified).hexdigest(),
        'replacements': count,
        'max_magnitude_difference_db': float(max(abs(db))),
        'max_phase_difference_deg': float(max(abs(phase))),
        'max_complex_relative_difference': float(max(abs(after / before - 1))),
    }
    (HERE / 'body-ablation.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))
    print(result.stdout)
