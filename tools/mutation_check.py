import shutil, subprocess, sys, os, time
from pathlib import Path
root=Path(sys.argv[1]); work=Path(sys.argv[2])
M=[
 ('model.py','b[stamper.index[circuit.net(node)]] += sign','b[stamper.index[circuit.net(node)]] -= sign','input sign flipped'),
 ('model.py','self._add(self.C, row, column, values[f"c{i}{j}"])','self._add(self.C, row, column, values[f"c{j}{i}"])','C matrix transposed'),
 ('model.py','self.capacitance(gate, drain, values["cgdo"])','pass','drain overlap dropped'),
 ('model.py','self._add(self.G, row, body, sign * gmbs)','self._add(self.G, row, body, -sign * gmbs)','gmbs sign flipped'),
 ('model.py','stamper.conductance(circuit.net(device.source), source, 1.0 / resistance)','stamper.conductance(circuit.net(device.source), source, 1e6)','source resistance dropped'),
 ('model.py','if external_vds <= 0:','if False:','reverse gate removed'),
 ('simulate.py','"prediction": frozenset({"op"}),','"prediction": frozenset({"op", "ac"}),','AC allowed in prediction'),
 ('simulate.py','"is not available or has zero length|no such (parameter|vector)"','"zzzz"','failure text check weakened'),
 ('workflows.py','if _hash_tree(directory) != manifest["files"]:','if False:','file hash check removed'),
 ('workflows.py','if manifest["construction_code"] != construction_identity():','if False:','code identity check removed'),
 ('workflows.py','if not condition.overrides.keys() <= BRANCH_ONLY_KEYS:\n        return False','if False:\n        return False','OP reuse allowlist removed'),
 ('compare.py','degrees = np.degrees(np.angle(ratio))','degrees = np.degrees(np.angle(p) - np.angle(r))','phase wrap unsafe'),
 ('analysis.py','ddc = dc + (r / p).sum()','ddc = -model.output_branch["esr_ohm"] + 0j if "output_branch" in model.metadata else dc + (r / p).sum()','DC matching removed'),
 ('analysis.py','branch = esr + 1.0 / (s * cout)','branch = esr + 1.0 / (s * 2 * cout)','branch formula wrong'),
]
killed=0
for fn,a,b,name in [m for m in M if len(sys.argv)<4 or m[3] in sys.argv[3:]]:
    w=work/'src'; shutil.rmtree(w,ignore_errors=True); shutil.copytree(root/'src',w)
    f=w/'ldotf'/fn; t=f.read_text(); assert a in t,name; f.write_text(t.replace(a,b))
    env={**os.environ,'PYTHONPATH':str(w)}
    r=subprocess.run([str(root/'.venv/bin/python'),'-m','pytest','-q','-x','-p','no:cacheprovider',str(root/'tests')],capture_output=True,text=True,cwd=root,env=env,timeout=120)
    ok=r.returncode!=0; killed+=ok
    tail=[l for l in r.stdout.splitlines() if l.startswith('FAILED') or l.startswith('ERROR')]
    print(('killed  ' if ok else 'SURVIVED'),name,'|',(tail[0][:70] if tail else ''),flush=True)
print(killed,'of',len(M))
