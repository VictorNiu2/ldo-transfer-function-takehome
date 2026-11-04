# Nominal only. Usage: symbolic_bench.py OUTPUT_DIR MATERIALS_DIR. Which capacitances matter? Then a compact symbolic model with those kept, truncated to s^2.
import sys,io,contextlib,time,numpy as np,sympy as sp
from sympy.polys.rings import ring
S,M=sys.argv[1],sys.argv[2]
from pathlib import Path
src=open(Path(__file__).with_name('spike.py')).read()
sys.argv=['x',S,M]; g={'__name__':'__main__'}
with contextlib.redirect_stdout(io.StringIO()): exec(compile(src,'spike','exec'),g)
op,f,ref,H=g['op'],g['f'],g['ref'],g['H']
st=lambda h:(round(float(np.abs(20*np.log10(np.abs(h)/np.abs(ref))).max()),3),round(float(np.abs(np.degrees(np.angle(h/ref))).max()),3))
CK=[k for k in next(iter(op.values())) if k[0]=='c']
saved={d:dict(v) for d,v in op.items()}
print('full',st(H(f)))
for d in op:
    for k in CK: op[d][k]=0.
    print(f'drop all caps of {d:6s}',st(H(f)))
    op[d].update(saved[d])
for keep in (['xpass'],['xpass','xinp'],['xpass','xinp','xinn'],['xpass','xinp','xinn','xlout','xload']):
    for d in op:
        if d not in keep:
            for k in CK: op[d][k]=0.
    print('keep only',keep,st(H(f)))
    for d in op: op[d].update(saved[d])
# Reduced symbolic: nodes vout vcap fb gate nleft tail pd ps; nmos series R omitted at first, full 3x3 pass-side/INP/INN capacitance terms
names='s gp dp bp GSP GDP gi di bi gn dn bn gl dl gx dx dt GT GB GE CO Cgg Cgd Cdg Cdd Cgs Csg Csd Css Cds Cff Cfd Cft Cdf Cdd1 Cdt Ctf Ctd1 Ctt Ctg Cgt Cgg2 Cn'.split()
sy=sp.symbols(names); N_=dict(zip(names,sy)); s=N_['s']
R,*xs=ring(names,sp.ZZ); X=dict(zip(names,xs))
N=8; Y=[[R.zero for _ in range(N)] for _ in range(N)]
def I(r,c,y):
    if r is not None and c is not None: Y[r][c]=Y[r][c]+y
def Rr(a,b,y):
    I(a,a,y);I(b,b,y);I(a,b,-y);I(b,a,-y)
def mos(d,gt,sn,b,gm,gd,gmb):
    for row,sg in ((d,1),(sn,-1)):
        I(row,gt,sg*gm); I(row,d,sg*gd)
        if gmb is not None: I(row,b,sg*gmb); I(row,sn,-sg*gmb)
        I(row,sn,-sg*(gm+gd))
x=X; S_=x['s']
Rr(0,2,x['GT']); I(2,2,x['GB']); Rr(0,1,x['GE']); I(1,1,S_*x['CO'])
Rr(0,6,x['GDP']); I(7,7,x['GSP'])
mos(6,3,7,None,x['gp'],x['dp'],x['bp'])
mos(4,2,5,None,x['gi'],x['di'],x['bi']); mos(3,None,5,None,x['gn'],x['dn'],x['bn'])
mos(4,4,None,None,x['gl'],x['dl'],None); mos(3,4,None,None,x['gx'],x['dx'],None)
I(5,5,x['dt'])
# pass caps (g=3,d=6,s=7)
for r,c,nm in ((3,3,'Cgg'),(3,6,'Cgd'),(6,3,'Cdg'),(6,6,'Cdd'),(3,7,'Cgs'),(7,3,'Csg'),(7,6,'Csd'),(7,7,'Css'),(6,7,'Cds')): I(r,c,S_*x[nm])
# INP caps g=2 d=4 s=5; INN gate fixed, d=3 s=5
for r,c,nm in ((2,2,'Cff'),(2,4,'Cfd'),(2,5,'Cft'),(4,2,'Cdf'),(4,4,'Cdd1'),(4,5,'Cdt'),(5,2,'Ctf'),(5,4,'Ctd1'),(5,5,'Ctt'),(5,3,'Ctg'),(3,5,'Cgt'),(3,3,'Cgg2'),(4,4,'Cn')): I(r,c,S_*x[nm])
o=op; P=o['xpass']; A=o['xinp']; B=o['xinn']; Rs=(361*32/256+1489)*(.14/256)/10
ov=lambda d: (d['cgso'],d['cgdo'])
sub=dict(gp=P['gm'],dp=P['gds'],bp=P['gmbs'],GSP=1/Rs,GDP=1/Rs,gi=A['gm'],di=A['gds'],bi=A['gmbs'],gn=B['gm'],dn=B['gds'],bn=B['gmbs'],
 gl=o['xload']['gm'],dl=o['xload']['gds'],gx=o['xlout']['gm'],dx=o['xlout']['gds'],dt=o['xtail']['gds'],GT=1/3e5,GB=1/6e5,GE=20.,CO=1e-6,
 Cgg=P['cgg']+P['cgso']+P['cgdo'],Cgd=P['cgd']-P['cgdo'],Cdg=P['cdg']-P['cgdo'],Cdd=P['cdd']+P['cgdo']+P['capbd'],Cgs=P['cgs']-P['cgso'],Csg=P['csg']-P['cgso'],Csd=P['csd'],Css=P['css']+P['cgso']+P['capbs'],Cds=P['cds'],
 Cff=A['cgg']+A['cgso']+A['cgdo'],Cfd=A['cgd']-A['cgdo'],Cft=A['cgs']-A['cgso'],Cdf=A['cdg']-A['cgdo'],Cdd1=A['cdd']+A['cgdo']+A['capbd'],Cdt=A['cds'],
 Ctf=A['csg']-A['cgso'],Ctd1=A['csd'],Ctt=A['css']+A['cgso']+A['capbs']+B['css']+B['cgso']+B['capbs']+o['xtail']['cdd']+o['xtail']['cgdo']+o['xtail']['capbd'],
 Ctg=B['csd'],Cgt=B['cds'],Cgg2=B['cdd']+B['cgdo']+B['capbd']+o['xlout']['cdd']+o['xlout']['cgdo']+o['xlout']['capbd'],
 Cn=o['xload']['cgg']+o['xload']['cdd']+o['xload']['cdg']+o['xload']['cgd']+o['xload']['capbd']+o['xlout']['cgg'])
def det(rows,cols):
    memo={}; rows=tuple(rows)
    def rec(ri,mask):
        if ri==len(rows): return R.one
        k=(ri,mask)
        if k in memo: return memo[k]
        tot=R.zero;pos=0
        for c,cn in enumerate(cols):
            if mask>>c&1: continue
            e=Y[rows[ri]][cn]
            if e:
                q=rec(ri+1,mask|1<<c)
                if q: tot = tot+e*q if pos%2==0 else tot-e*q
            pos+=1
        memo[k]=tot; return tot
    return rec(0,0)
t=time.time(); den=det(range(N),range(N)); num=det(range(1,N),range(1,N)); print('symbolic %.1fs terms den %d num %d symbols %d'%(time.time()-t,len(den),len(num),len(names)))
vals=np.array([float(sub[n]) for n in names[1:]]); w=2j*np.pi*f
def bysp(p):
    out={}
    for mono,c in p.terms():
        e=np.array(mono[1:],float); v=float(c)*float(np.prod(np.where(e>0,vals**e,1.0)))
        out.setdefault(mono[0],[]).append((v,mono,int(c)))
    return out
nd,dd=bysp(num),bysp(den)
ev=lambda tab,K=None:sum(sum(v for v,*_ in t_)*w**k for k,t_ in tab.items() if K is None or k<=K)
print('exact symbolic vs SPICE',st(-ev(nd)/ev(dd)))
for K in (2,3): print('truncate to s^%d'%K,st(-ev(nd,K)/ev(dd,K)))
def prune(tab,eps,K):
    out={}
    for k,t_ in tab.items():
        if k>K: continue
        tot=sum(v for v,*_ in t_); srt=sorted(t_,key=lambda q:-abs(q[0])); run=0;kp=[]
        for tup in srt:
            kp.append(tup); run+=tup[0]
            if abs(run-tot)<=eps*abs(tot): break
        out[k]=kp
    return out
for eps in (.1,.05,.02,.01,.005):
    a,b=prune(nd,eps,3),prune(dd,eps,3); print(f'K=3 eps={eps}: terms num {sum(map(len,a.values()))} den {sum(map(len,b.values()))} -> {st(-ev(a)/ev(b))}')
for eps in ():
    a,b=prune(nd,eps,2),prune(dd,eps,2)
    print(f'K=2 eps={eps}: terms num {[len(a[k]) for k in sorted(a)]} den {[len(b[k]) for k in sorted(b)]} -> {st(-ev(a)/ev(b))}')
