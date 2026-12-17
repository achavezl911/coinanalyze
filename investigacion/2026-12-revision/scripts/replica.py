from base import *
import pickle, random, os
from scipy.stats import rankdata
I=next(Path('/home/revisor/insumos').glob('*-1216'))
def z(x):
    a=x.dropna()
    w=a.shift().rolling(2880,min_periods=201)
    return ((a-w.mean())/w.std(ddof=0)).reindex(x.index)
def har(q,nombre):
    r=np.log(q.c/q.o)*1e4
    d=r.groupby(r.index.date)
    y=np.log(d.apply(lambda x:x@x)[d.size()>=90])
    X=np.stack([np.ones(len(y)),*[y.shift().rolling(k).mean() for k in [1,7,30]],y.ewm(alpha=.1,adjust=False).mean().shift()],1)
    err=[]
    for i in range(70,len(y)):
        w=np.linalg.lstsq(X[30:i,:4],y.iloc[30:i],rcond=None)[0]
        err.append(abs(y.iloc[i]-np.array([X[i,:4]@w,X[i,1],X[i,4]])))
    print(nombre,'cubos',len(r),'días',len(d),'>=90',len(y),'incompletos',d.size()[d.size()!=96].to_dict())
    e=np.array(err)
    print(nombre,'HAR',len(e),e.mean(0),ci(e[:,0]-e[:,1],y.index[70:]))
    print('sigma',[(k,np.log(q.c.shift(-k)/q.c).where(q.index.to_series().diff(-k)==-pd.Timedelta(minutes=k*15)).std(ddof=0)*1e4) for k in [1,4]])
q=pd.read_parquet(P/'q15.parquet')
u=pd.read_parquet(P/'publico.parquet')
print(q.count(),q.n.value_counts(),q.index.min(),q.index.max(),q.nl.value_counts())
har(q,'corte')
har(q.loc[:'2026-11-12'],'corte común')
har(u,'público')
print('común 15',len(q.index.intersection(u.index)),(q.c.reindex(u.index)==u.c).sum())
def stats(x,y,meses=False,signo=1):
    r=pd.concat([x,y],axis=1,sort=True).dropna()
    a,b=r.to_numpy().T
    i,j=[rankdata(v,method='ordinal') for v in (a,b)]
    mask=abs(a)>1
    g=np.sign(a[mask])*b[mask]*signo
    dias=r.index.normalize()
    bl=mes(dias) if meses else dias
    # suma de productos por bloque, correlación con rangos fijos como los guiones
    X=np.stack([i,j,i*i,j*j,i*j],1)
    def corr(M):
        x,y,xx,yy,xy=M.T
        return (xy-x*y)/np.sqrt((xx-x*x)*(yy-y*y))
    m,t=resumen(X,bl)
    print(len(b),dias.nunique(),'IC',corr(m),intervalo(corr(m),corr(t))[:2],'acierto',np.mean((a>0)==(b>0)),'N',len(g),'bruto',ci(g,bl[mask])[:3],'neto',g.mean()-11)
    return np.sign(corr(m))
r=z(np.log(q.c/q.o)*1e4)
doi=z(np.log(q.oi/q.oi.shift()).where(q.index.to_series().diff()==pd.Timedelta('15min')))
Z=pd.concat([r,z(q.sn),doi,z(q.ll),z(q.sl)],axis=1)
for k in [1,4]:
    y=np.log(q.c.shift(-k)/q.c).where(q.index.to_series().diff(-k)==-pd.Timedelta(minutes=k*15))*1e4
    a=Z[y.notna()]
    print('N',k,a.count().tolist(),a[abs(a)>1].count().tolist())
    for v in [a.dropna(),a.iloc[:,:3].dropna()]:
        te=v.index[v.index>=v.index[0]+pd.Timedelta('45D')]
        print('calendario',v.index[0],te[0],te[-1],len(te),te.normalize().nunique())
    print('momentum',k)
    stats(r,y)
    print('largos',k)
    stats(z(q.ll),y)
# Reusar solamente las ramas admisibles de R1. Los tres sumandos deben existir.
p=pd.read_parquet(P/'q5.parquet')
p.index=p.index.as_unit('s').astype('int64')
p.to_csv(P/'q5.txt',sep='|',header=False)
os.chdir(P)
src=(I/'sql-consulta-32/r1.py').read_text()
src=src[:src.index('    # H1')]+src[src.index('    # H3'):]
src=src.replace("('sl',-1,'H5 liq CORTOS -> CORTO')","")
src=src.replace("yb=qbin([b['y1']", "yb=qbin([abs(b['y1'])")
for j in (4,6,7):
    src=src.replace(f'sum(x[{j}] or 0 for x in rr)',f'None if any(x[{j}] is None for x in rr) else sum(x[{j}] for x in rr)')
src=src.replace('win.append(x);','\n        if x is None: continue\n        win.append(x);').replace('if p is NA or b[key]<=','if p is NA or b[key] is None or b[key]<=')
src=src.replace('if hitsl: res=',"if hitsl and hittp: dobles.add(i)\n                    if hitsl: res=")
dobles=set()
exec(src,dict(dobles=dobles))
print('dobles',len(dobles))
# #34c repetir las variables autorizadas a partir de las barras de referencia
T,B=pickle.load(open('s5_BTCUSDT.pkl','rb'))
t=fecha(T)
f=pd.Series([b[3] for b in B],index=t).resample('h')
c=f.last().where(f.count()>=11)
print('horas',c.count())
ac={}
for file in sorted((V/'metrics').glob('BTCUSDT-metrics-*.zip')):
    m=pd.read_csv(file,usecols=[0,6],dtype=str)
    for h,x in m.iloc[::1].itertuples(index=False):
        if str(h).endswith(':00:00') and pd.notna(x):
            ac[pd.Timestamp(h)-pd.Timedelta('1h')]=float(x)
for name,x in [('ret',np.log(c/c.shift())),('cuentas',pd.Series(ac).reindex(c.index).where(c.notna()))]:
    w=x.shift().rolling(720,min_periods=500)
    v=(x-w.mean())/w.std(ddof=0)
    for k in [1,4]:
        y=np.log(c.shift(-k)/c)*1e4
        if k==1: y.iloc[-2:]=np.nan
        else: y=y.where(c.rolling(k).count().shift(-k)==k)
        sg=-1
        for tr in 'ASG':
            print(name,k,tr)
            d=stats(v[tramo(c.index)==tr],y,True,sg)
            if tr=='A': sg=d
print('cubos parciales',q.index[q.n<3], 'ausentes',pd.date_range(q.index.min(),q.index.max(),freq='15min').difference(q.index))
print('N día con 96 ternas',((q.n==3).resample('D').sum()==96).sum())
