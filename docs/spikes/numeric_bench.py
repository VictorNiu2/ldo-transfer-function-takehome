# Nominal only. Numeric-tool comparison. Usage: numeric_bench.py OUTPUT_DIR MATERIALS_DIR
import sys,re,time,subprocess,numpy as np,scipy.linalg as sl,mpmath as mp
from pathlib import Path
from scipy.interpolate import AAA
S,M=sys.argv[1],sys.argv[2]
src=open(Path(__file__).with_name('spike.py')).read()
sys.argv=['x',S,M]
import io,contextlib
g={'__name__':'__main__'}
buf=io.StringIO()
with contextlib.redirect_stdout(buf): exec(compile(src,'spike','exec'),g)
print('[15-digit .op]'); print('\n'.join(l for l in buf.getvalue().splitlines() if l.startswith(('full','no series','poles'))))
build,H,f,ref,op,head=g['build'],g['H'],g['f'],g['ref'],g['op'],g['head']
exact=H(f); ns,ix,G,C=build(); n=len(ns)
print('cond(G)=%.2e, |G| span %.1e..%.1e, |C| span %.1e..%.1e'%(np.linalg.cond(G),np.abs(G[G!=0]).min(),np.abs(G).max(),np.abs(C[C!=0]).min(),np.abs(C).max()))
t=time.time(); [np.linalg.solve(G+2j*np.pi*x*C,np.eye(n)[ix['vout']]) for x in f]; print('direct LU sweep %d pts: %.3fs'%(len(f),time.time()-t))
t=time.time(); w,vl,vr=sl.eig(-G,C,left=True,right=True); print('QZ eig: %.4fs'%(time.time()-t))
fin=np.isfinite(w)&(np.abs(w)<1e18); P=w[fin]; P=P[np.argsort(np.abs(P))]
print('QZ slow poles Hz:',[complex(np.round(p/2/np.pi,1)) for p in P[:4]])
# mpmath: exact-ish check via det(G+sC) Newton refinement from the QZ root, 60 digits
mp.mp.dps=60
Gm,Cm=mp.matrix(G.tolist()),mp.matrix(C.tolist())
def dl(s):
    A=Gm+s*Cm; return mp.det(A)
p0=mp.mpc(P[0].real,abs(P[0].imag))
root=mp.findroot(dl,(p0,p0*(1+1e-5),p0*(1-1e-5)),solver='muller',tol=1e-30,verify=False)
print('mp root Hz',mp.nstr(root/(2*mp.pi),14),'rel diff to QZ',mp.nstr(abs(root-complex(P[0].real,abs(P[0].imag)))/abs(root),3))
# Independent: AAA on reference AC only
sc=2*np.pi*1e6; z=1j*2*np.pi*f/sc
for rt in (1e-3,1e-5):
    a=AAA(z,ref,rtol=rt); po=a.poles()*sc/2/np.pi; ze=a.roots()*sc/2/np.pi
    print(f'AAA rtol={rt}: terms={len(a.support_points)} poles',[complex(np.round(p,0)) for p in po[np.abs(po)<2e7]],'zeros<20M',[complex(np.round(q,0)) for q in ze[np.abs(ze)<2e7]])
# ngspice .pz on same deck (current input at vout)
d=head+f'.control\nset numdgt=12\nop\npz vout vss vout vss cur pz\nprint all\nquit\n.endc\n.end\n'
open(S+'/pz.cir','w').write(d)
out=subprocess.run(['ngspice','-n','-b',S+'/pz.cir'],capture_output=True,text=True,cwd=S,timeout=120).stdout
L=[l for l in out.splitlines() if re.search(r'pole|zero|fail|error|Error',l)]
print('ngspice pz lines',len(L)); print('\n'.join(L[:30]))
