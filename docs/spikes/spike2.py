# Nominal only: rational reduction, external-branch identity, low-order symbolic form.
import sys, numpy as np, scipy.linalg as sl, runpy, io, contextlib
from pathlib import Path
sys.argv=['spike.py',sys.argv[1],sys.argv[2]]
with contextlib.redirect_stdout(io.StringIO()):
    g=runpy.run_path(str(Path(__file__).with_name('spike.py')))
build,H,f,ref,op=g['build'],g['H'],g['f'],g['ref'],g['op']
ns,ix,G,C=build(); n=len(ns); sel=np.zeros(n); sel[ix['vout']]=1; b=-sel.astype(complex)
def stats(h):
    return (np.abs(20*np.log10(np.abs(h)/np.abs(ref))).max(), np.abs(np.degrees(np.angle(h/ref))).max())
# modal form: pencil (G, C) -> pole-residue + direct term
w,vl,vr=sl.eig(-G,C,left=True,right=True)
fin=np.isfinite(w)&(np.abs(w)<1e18)
print('finite poles',fin.sum(),'of',n)
exact=H(f)
dc=(sel@np.linalg.solve(G,b)).real
P=w[fin]; R=[]
for k in np.where(fin)[0]:
    l,r=vl[:,k],vr[:,k]; R.append((sel@r)*(l.conj()@b)/(l.conj()@(C@r)))
R=np.array(R); o=np.argsort(np.abs(P)); P,R=P[o],R[o]
s=2j*np.pi*f
print('slowest poles (Hz, Q):')
for p,r in list(zip(P,R))[:8]:
    print(f'  {p.real/2/np.pi:14.5g} {p.imag/2/np.pi:+14.5g}j  |res|={abs(r):.3g}')
for order in (2,3,4,6,8,len(P)):
    h=sum(r/(s-p) for p,r in zip(P[:order],R[:order]))
    # A real DC correction to the retained modes, not an AC fit or HF limit.
    modal_dc=sum(-r/p for p,r in zip(P[:order],R[:order]))
    if abs(modal_dc.imag)>1e-8:
        raise ValueError('Retain conjugate pole pairs together for a real model')
    d=dc-modal_dc.real
    reduction=np.max(np.abs((h+d)/exact-1))
    print(f'order {order:2d}: SPICE dB,deg {stats(h+d)} MNA max rel {reduction:.3e} DC correction={d:.12g}')
# identity check: remove external branch, recombine with Zcap analytically
ESR,COUT=.05,1e-6
G2=G.copy();C2=C.copy()
iv,ic=ix['vout'],ix['vcap']
# strip branch stamps
for a,c in ((iv,iv),(ic,ic)): G2[a,c]-=1/ESR
G2[iv,ic]+=1/ESR;G2[ic,iv]+=1/ESR;C2[ic,ic]-=COUT
keep=[i for i in range(n) if i!=ic]
Gi,Ci=G2[np.ix_(keep,keep)],C2[np.ix_(keep,keep)]
e=np.zeros(n-1);e[keep.index(iv)]=1
Zint=np.array([e@np.linalg.solve(Gi+2j*np.pi*x*Ci,e) for x in f])
def Hcomp(R,Cv): return -1/(1/Zint+1/(R+1/(2j*np.pi*f*Cv)))
print('external branch identity vs full MNA, max rel', np.abs(Hcomp(.05,1e-6)/exact-1).max())
print('Zint(10Hz)=',Zint[0],'(output capacitor/ESR branch removed)')
# Low-order symbolic form: H = -Zo/(1+T), from named device params
o=op; gmp,gdp=o['xpass']['gm'],o['xpass']['gds']; gmo=o['xinp']['gm']; gmb=o['xinp']['gmbs']
Rg=1/(o['xlout']['gds']+o['xinn']['gds']); Cg=o['xpass']['cgg']+o['xpass']['cgso']+o['xpass']['cgdo']
ro=1/(gdp+1/900e3); be=2/3; T0=gmo*Rg*gmp*ro*be
def low(Cgv):
    Zc=ESR+1/(s*COUT); Zo=1/(1/ro+1/Zc); T=T0*(Zo/ro)/(1+s*Rg*Cgv)
    return -Zo/(1+T)
h=low(Cg); print('symbolic 2nd/3rd order H=-Zo/(1+T): dB,deg',stats(h),'DC',h[0].real,'T0',T0,'Rg',Rg,'Cg',Cg,'peak kHz',f[np.argmax(abs(h))]/1e3,abs(h).max())
print('ref DC',ref[0].real,'ref peak',f[np.argmax(abs(ref))]/1e3,abs(ref).max())
