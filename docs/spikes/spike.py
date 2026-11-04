# Feasibility spike (nominal only): can an .op-only MNA model reproduce nominal ngspice AC?
import re, subprocess, sys
from pathlib import Path
import numpy as np
OUT, M = Path(sys.argv[1]).resolve(), str(Path(sys.argv[2]).resolve())
OUT.mkdir(parents=True, exist_ok=True)
DEVS = {  # name: (type, d,g,s,b, w, nf, m)
 'xinp':('n','nleft','fb','tail','vss',64,8,1),
 'xinn':('n','gate','vref','tail','vss',64,8,1),
 'xload':('p','nleft','nleft','vin','vin',64,8,1),
 'xlout':('p','gate','nleft','vin','vin',64,8,1),
 'xtail':('n','tail','ibias','vss','vss',128,16,1),
 'xbias':('n','ibias','ibias','vss','vss',64,8,1),
 'xpass':('p','vout','gate','vin','vin',256,32,10)}
PARAMS='gm gds gmbs cgg cgd cgs cgb cdg cdd cds cdb csg csd css csb cbg cbd cbs cbb cgso cgdo cgbo capbd capbs gbd gbs id'.split()
inst=lambda d,t: f"@m.xldo.{d}.msky130_fd_pr__{t}fet_01v8"
head=f'''* spike nominal
.lib "{M}/pdk/sky130A/continuous/sky130.lib.spice" tt
.include "{M}/ldo/circuit.spi"
.param SUPPLY_V=1.8 REFERENCE_V=0.8 BIAS_A=50u LOAD_A=10m COUT_F=1u ESR_OHM=50m RFB_TOP_OHM=300k RFB_BOTTOM_OHM=600k
.options reltol=2e-4 abstol=1e-12 vntol=1e-6
.temp 27
VSS vss 0 0
VIN vin vss DC {{SUPPLY_V}}
VREF vref vss DC {{REFERENCE_V}}
IBIAS vin ibias DC {{BIAS_A}}
ILOAD vout vss DC {{LOAD_A}} AC 1
XLDO vin vout vss vref ibias fb_div gate_drive gate ldo_ota5
RFBTOP vout fb_div {{RFB_TOP_OHM}}
RFBBOT fb_div vss {{RFB_BOTTOM_OHM}}
VJOIN gate_drive gate 0
RESR vout vcap {{ESR_OHM}}
COUT vcap vss {{COUT_F}}
'''
ctrl=['.control','set numdgt=15','op']
for d,v in DEVS.items():
    for p in PARAMS: ctrl.append(f'print {inst(d,v[0])}[{p}]')
ctrl+=[f'ac dec 100 10 10meg', 'wrdata spike_ac.txt v(vout)','quit','.endc','.end']
(OUT/'spike.cir').write_text(head+'\n'.join(ctrl)+'\n')
ac_file=OUT/'spike_ac.txt'
ac_file.unlink(missing_ok=True)
run=subprocess.run(['ngspice','-n','-b','spike.cir'],capture_output=True,text=True,cwd=OUT)
out=run.stdout
(OUT/'spike_ngspice.log').write_text(run.stdout+run.stderr)
if (run.returncode or not ac_file.exists()
        or re.search(r'(?im)^\s*(error\b|fatal\b)|simulation\(s\) aborted', run.stdout+run.stderr)):
    raise RuntimeError(f'ngspice failed with exit code {run.returncode}; see {OUT/"spike_ngspice.log"}')
op={}
for m in re.finditer(r'@m\.xldo\.(\w+)\.msky130_fd_pr__.fet_01v8\[(\w+)\]\s*=\s*([-+0-9.eE]+)',out):
    op.setdefault(m[1],{})[m[2]]=float(m[3])
assert all(len(op[d])==len(PARAMS) for d in DEVS), {d:len(op.get(d,{})) for d in DEVS}
gnd={'vin','vss','vref'}; RFT,RFB,ESR,COUT=300e3,600e3,.05,1e-6
nodes=['vout','vcap','fb','gate','nleft','tail','ibias']
def build(rser=True,fullcap=True,junction=True):
    ns=list(nodes); term={}
    for d,(t,a,g,sn,b,w,nf,m) in DEVS.items():
        if rser:
            dp,sp=d+'.d',d+'.s'; ns+= [dp,sp]; term[d]=(dp,g,sp,b)
        else: term[d]=(a,g,sn,b)
    ix={n:i for i,n in enumerate(ns)}; N=len(ns)
    G=np.zeros((N,N)); C=np.zeros((N,N))
    def st(M,r,c,v):
        if r in ix and c in ix: M[ix[r],ix[c]]+=v
    def R(M,a,b,g):
        st(M,a,a,g);st(M,b,b,g);st(M,a,b,-g);st(M,b,a,-g)
    R(G,'vout','fb',1/RFT); st(G,'fb','fb',1/RFB); R(G,'vout','vcap',1/ESR); st(C,'vcap','vcap',COUT)
    for d,(t,a,g,sn,b,w,nf,m) in DEVS.items():
        o=op[d]; D,Gt,Sn,B=term[d]
        if rser:
            rs=((361*nf/w+1489) if t=='p' else (89.1*nf/w+443.5))*(0.14/w)/m
            R(G,a,D,1/rs); R(G,sn,Sn,1/rs)
        for row,sgn in ((D,1),(Sn,-1)):
            st(G,row,Gt,sgn*o['gm']); st(G,row,D,sgn*o['gds']); st(G,row,B,sgn*o['gmbs'])
            st(G,row,Sn,-sgn*(o['gm']+o['gds']+o['gmbs']))
        if fullcap:
            T=dict(g=Gt,d=D,s=Sn,b=B)
            for i in 'gdsb':
                for j in 'gdsb':
                    st(C,T[i],T[j],o['c'+i+j])
        else:
            R(C,Gt,Sn,-o['cgs']); R(C,Gt,D,-o['cgd']); R(C,D,B,-o['cdb'])
        R(C,Gt,Sn,o['cgso']); R(C,Gt,D,o['cgdo'])
        if junction: R(C,D,B,o['capbd']); R(C,Sn,B,o['capbs'])
    return ns,ix,G,C
def H(f,*a,**k):
    ns,ix,G,C=build(*a,**k); b=np.zeros(len(ns),complex); b[ix['vout']]=-1
    return np.array([np.linalg.solve(G+2j*np.pi*x*C,b)[ix['vout']] for x in f])
d=np.loadtxt(ac_file); f=d[:,0]; ref=d[:,1]+1j*d[:,2]
def rep(name,h):
    e=np.abs(h-ref)/np.abs(ref); db=20*np.log10(np.abs(h)/np.abs(ref))
    ph=np.degrees(np.angle(h/ref)); i=np.argmax(np.abs(h)); j=np.argmax(np.abs(ref))
    print(f'{name:36s} max|cplx rel|={e.max():.3e} max|dB|={np.abs(db).max():.7f} max|deg|={np.abs(ph).max():.6f} DC={h[0].real:.8f} (ref {ref[0].real:.8f}) peak {f[i]/1e3:.3f}kHz {abs(h[i]):.7f} (ref {f[j]/1e3:.3f}kHz {abs(ref[j]):.7f})')
rep('full: matrix+overlap+junction+Rser',H(f))
rep('no series R',H(f,rser=False))
rep('no junction caps',H(f,junction=False))
rep('reciprocal caps only',H(f,fullcap=False))
ns,ix,G,C=build()
# generalized eigs: poles from (G + s C); zeros via removing output row/col with source
import scipy.linalg as sl
w=sl.eigvals(-G,C); fin=w[np.isfinite(w)&(np.abs(w)<1e13)]
print('poles (Hz, |p|<1.6THz):',sorted(set(np.round(np.abs(fin)/2/np.pi,-1)))[:12], 'unstable', int((fin.real>0).sum()))
print('pass dev', {k:op['xpass'][k] for k in ('gm','gds','gmbs','cgg','cgso','cgdo','capbd','capbs')})
