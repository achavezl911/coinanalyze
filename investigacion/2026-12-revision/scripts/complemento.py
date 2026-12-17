"""Auditoría de elegibilidad y escenarios de coste, sin pruebas adicionales."""
from base import *
import os, pickle, bisect, collections
from scipy.stats import rankdata
import zipfile
def z(x):
    a=x.dropna()
    w=a.shift().rolling(2880,min_periods=201)
    return ((a-w.mean())/w.std(ddof=0)).reindex(x.index)
p=pd.read_parquet(P/'BTC.parquet',columns=['pago','tasa']).dropna()
pagos=p.pago.values.astype('datetime64[ms]').astype('int64')
assert np.diff(pagos).max()<8*3600000+60000
suma=np.r_[0,p.tasa.cumsum().values]*1e4
cost=[]
def netos(nombre,x,y,h,tr):
    a=pd.DataFrame(dict(x=x,y=y)).dropna()
    i=a.index.as_unit('ms').astype('int64').to_numpy()
    ok=(i>=pagos.min())&(i+h*60000<=pagos.max())
    j=i[ok]
    f=suma[np.searchsorted(pagos,j+h*60000,side='right')]-suma[np.searchsorted(pagos,j,side='right')]
    gross=a.x.values[ok]*a.y.values[ok]
    fund=f*a.x.values[ok]
    for usd in [200,1000]:
        if not len(gross):
            cost.append(dict(serie=nombre,tramo=tr,min=h,USD=usd,N_total=len(a),N=0,bloques=0))
            continue
        net=gross-fund-12-.5*usd/200
        b=a.index[ok].normalize() if nombre.startswith('32') else mes(a.index[ok])
        v,lo,hi,_=ci(net,b)
        cost.append(dict(serie=nombre,tramo=tr,min=h,USD=usd,N_total=len(a),N=len(net),bloques=b.nunique(),bruto=gross.mean(),funding=fund.mean(),neto=v,li=lo,ls=hi,estres=v-2))
q=pd.read_parquet(P/'q15.parquet')
for h in [1,4]:
    y=np.log(q.c.shift(-h)/q.c).where(q.index.to_series().diff(-h)==-pd.Timedelta(minutes=h*15))*1e4
    for name,v in [('momentum',np.log(q.c/q.o)),('largos',q.ll)]:
        x=z(v)
        a=pd.DataFrame(dict(x=x,y=y)).dropna()
        print(name,h,len(a),a.index.min(),a.index.max(),a.index.normalize().nunique())
        g=a[abs(a.x)>1].copy()
        g.index+=pd.Timedelta(minutes=15)
        netos('32 '+name,np.sign(g.x),g.y,h*15,'común')
# Reutilizar únicamente preparación de ternas, sin rellenar ausencias
I=next(Path('/home/revisor/insumos').glob('*-1216'))
src=(I/'sql-consulta-32/r1.py').read_text()
prep=src[:src.index('    # H1')]
for j in (4,6,7):
    prep=prep.replace(f'sum(x[{j}] or 0 for x in rr)',f'None if any(x[{j}] is None for x in rr) else sum(x[{j}] for x in rr)')
prep=prep.replace('win.append(x);','\n        if x is None: continue\n        win.append(x);')
prep=prep.replace("open('q5.txt')","open(P/'q5.txt')")
piece=src[src.index('    # H4/H5'):src.index('        if len(E)<10:')]
piece=piece.replace('if p is NA or b[key]<=','if p is NA or b[key] is None or b[key]<=').replace("if res=='nada':","if res=='nada':")
piece=piece.replace("return dict(r1=", "return dict(ts=b['t']+900,r1=")
# Solo elegibilidad para H5
piece=piece.replace("        evset=set(ev)", """        if key=='sl':
            n5=sum(B[i]['sig4'] is not None and B[i]['y4'] is not None and all((B[i]['t']+900+300*k) in rows for k in range(48)) for i in ev)
            print('N5',n5)
            continue
        evset=set(ev)""")
def audita(tr,S,E,Ctl):
    h2=[sum(b['z_sn'] is not None and b['z_dl'] is not None and b['y1'] is not None and b['z_sn']*ss>1 and b['z_dl']*sf>1 for b in S) for ss in [1,-1] for sf in [1,-1]]
    print('H2',h2)
    e=pd.DataFrame(E)
    e.index=fecha(e.ts)
    netos('32-R1 H4',pd.Series(1,index=e.index),e.r4,240,tr)
    c=pd.DataFrame([item for v in Ctl.values() for item in v])
    days=np.union1d(c.day,e.day)
    w=pesos(len(days))
    we=w[:,np.searchsorted(days,e.day)]
    wc=w[:,np.searchsorted(days,c.day)]
    mix=np.column_stack([we[:,e.d==k].sum(1) for k in range(10)])
    print('control N',len(c))
    for col in ['tp','sl','r4']:
        ctrl=np.zeros(10000)
        val=we@e[col].to_numpy(float)/we.sum(1)
        for k in range(10):
            idx=c.d==k
            den=wc[:,idx].sum(1)
            num=wc[:,idx]@c[col][idx].to_numpy(float)
            with np.errstate(invalid='ignore'):
                ctrl+=np.where(mix[:,k]==0,0,mix[:,k]*num/den)
        dif=val-ctrl/we.sum(1)
        print(tr,col,'IC',np.quantile(val,[.025,.975]),'ev-ctl',np.nanquantile(dif,[.025,.975]),np.isfinite(dif).sum())
    g=pd.DataFrame(S).dropna(subset=['z_dl','y1'])
    a=g[abs(g.z_dl)>2]
    vals=abs(a.y1.values)
    ww=pesos(len(np.unique(a.t//86400)))[:,np.unique(a.t//86400,return_inverse=True)[1]]
    j=np.argsort(vals)
    cum=ww[:,j].cumsum(1)
    for prob in [.5,.9]:
        quant=vals[j[(cum<=((cum[:,[-1]]-1)*prob)).sum(1)]]
        print(tr,'H6',prob,np.quantile(quant,[.025,.975]))
exec(prep+piece+'        audita(tr,S,E,Ctl)\n',dict(P=P,audita=audita))
# Repetición de los escenarios históricos, con y sin disponibilidad de pagos
src2=Path('scripts/replica.py').read_text().split('# #34c')[1].split('T,B=')[1]
src2=src2.replace("open('s5_", "open(P/'s5_")
def stats(x,y,months,sg):
    g=pd.DataFrame(dict(x=x,y=y)).dropna()
    a=g[abs(g.x)>1].copy()
    a.index+=pd.Timedelta('1h')
    netos('34c '+name,sg*np.sign(a.x),a.y,60*k,tr)
    return sg
exec('T,B='+src2.split("print('cubos parciales'")[0])
write(cost,'COSTES_R')
v=pd.read_csv(V/'klines/BTCUSDT-1m-2026-11.zip',header=None,skiprows=1,usecols=[0,4,5,9])
v.index=pd.to_datetime(v[0],unit='ms')
con=db()
o=con.sql("""select ts::timestamp t,close,volume,buy_volume from read_csv('/datos/corte-produccion-20261215/ohlcv.csv.gz') where symbol='BTCUSDT_PERP.A' and "interval"='1min' and ts>='2026-11-01' and ts<'2026-12-01'""").df().set_index('t')
c=o.join(v,how='inner')
print('nov .01',len(c),[(abs(c[x]-c[y])<.01).mean() for x,y in [('close',4),('volume',5),('buy_volume',9)]])
