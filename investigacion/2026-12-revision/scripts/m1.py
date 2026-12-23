from base import *
import pickle, sys
# Segunda medida (2026-12-23, cinta reparada): lo unico que cambia es de donde sale el cierre del minuto sin dato, la vela
# publicada, con la misma lectura que congela los pesos. M1.tsv y RV.tsv son la primera; esta escribe las *_REPARADA.
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'scripts'))
from volatilidad_congela import cierre_por_minuto
def retornos(c):
    return np.log(c/c.shift())**2
def dias(rv,hora=0):
    g=rv.resample('D',offset=f'{hora}h')
    return g.sum(min_count=288).where(g.count()==288)
def camino(lags,w,h=9):
    x=list(lags)
    for _ in range(h):
        x.append(w[0]+w[1]*x[-1]+w[2]*sum(x[-7:])/7+w[3]*sum(x[-30:])/30)
    return np.exp(x[-h:])
def modelo(y,purga=1):
    z=np.log(y.where(y>0))
    X=np.stack([np.ones(len(y)),*[z.shift().rolling(k).mean() for k in [1,7,30]]],1)
    ok=np.isfinite(X).all(1)
    ent=ok & z.notna().values
    e=np.exp(z.ewm(alpha=.1,adjust=False,ignore_na=True).mean().shift())
    e2=y.ewm(alpha=.1,adjust=False,ignore_na=True).mean().shift()
    mesfit=None
    out=[]
    for i,t in enumerate(y.index):
        if not ok[i]: continue
        if mesfit!=t.month+t.year*12:
            j=np.flatnonzero(ent[:max(0,i-purga+1)])
            if len(j)<365: continue
            w=np.linalg.lstsq(X[j],z.iloc[j],rcond=None)[0]
            smear=np.exp(z.values[j]-X[j]@w).mean()
            mesfit=t.month+t.year*12
        f=camino(z.values[i-30:i],w)
        out.append(dict(t=t,RV=y.iloc[i],HAR=f[0],ayer=y.iloc[i-1],EWMA=e.iloc[i],HAR_media=f[0]*smear,EWMA_nivel=e2.iloc[i],v3=f[:3].sum(),v9=f.sum()))
    return pd.DataFrame(out).set_index('t')
def qlike(y,f):
    r=y/f
    return r-np.log(r)-1
def cinta(s):
    return pd.read_parquet(P/(s+'.parquet'))
def r5(u):
    # Etiqueta de apertura de bloque. Retorno respecto al cierre anterior.
    c=u.c.iloc[4::5].copy()
    c.index-=pd.Timedelta('4min')
    return retornos(c)
def main():
    con=db()
    rows=[];datos=[]
    for s in A:
        con.execute(f"""copy (select ts::timestamp t,apertura o,maximo h,minimo l,cierre c,funding_ts::timestamp pago,funding_tasa tasa from '{ruta(s)}' where cobertura=1 and conocido_ts=ts+interval '1 minute' order by ts) to '{P}/min{s}.parquet' (format parquet)""")
        u=pd.read_parquet(P/f'min{s}.parquet').set_index('t').asfreq('min')
        assert u.index[0].minute==0 and u.index.is_unique
        u.to_parquet(P/(s+'.parquet'))
        u['c']=cierre_por_minuto(s,D).reindex(u.index)
        t,b=pickle.load(open(P/f's5_{s}USDT.pkl','rb'))
        v=pd.Series([a[3] for a in b],index=fecha(t)).loc[:'2026-11-12'].asfreq('5min')
        x,y=dias(r5(u)),dias(retornos(v))
        par=pd.concat([x,y],axis=1,keys=['cinta','vela']).dropna()
        for tr,g in par.groupby(tramo(par.index)):
            a=u[tramo(u.index)==tr]
            datos.append(dict(activo=s,tramo=tr,minutos=len(a),sin_precio=a.c.isna().sum(),dias_cinta=x[tramo(x.index)==tr].count(),dias_vela=y[tramo(y.index)==tr].count(),N=len(g),igual=(g.cinta==g.vela).sum(),abs_RV=(g.cinta-g.vela).abs().mean(),ratio=g.cinta.sum()/g.vela.sum()))
        ms=[modelo(w).dropna() for w in [x,y]]
        comun=ms[0].index.intersection(ms[1].index)
        f=u.dropna(subset=['tasa']).pago
        print(s,len(f),f.min(),f.max(),f.diff().dt.round('h').value_counts().head())
        for nom,m in zip(['cinta','vela','cinta_par','vela_par'],ms+[a.loc[comun] for a in ms]):
            for tr,g in list(m.groupby(tramo(m.index)))+list(m.groupby(m.index.year)):
                for met,fun in [('QLIKE',qlike),('MAE',lambda y,f:abs(y-f)),('MAElog',lambda y,f:abs(np.log(y/f)))]:
                    h=fun(g.RV,g.HAR)
                    for k in ['HAR','ayer','EWMA','HAR_media','EWMA_nivel']:
                        v=fun(g.RV,g[k])
                        d=(h-v).values
                        a,z=resumen(np.stack([v,d],1),mes(g.index))
                        lo,hi,p=intervalo(a[1],z[:,1])
                        rows.append(dict(activo=s,fuente=nom,tramo=tr,metrica=met,modelo=k,N=len(g),meses=mes(g.index).nunique(),valor=a[0],li=np.quantile(z[:,0],.025),ls=np.quantile(z[:,0],.975),HAR_menos=a[1],dif_li=lo,dif_ls=hi,p=p if tr=='G' and nom=='cinta' and k in ['ayer','EWMA'] and met!='MAElog' else np.nan))
    write(rows,'M1_REPARADA')
    write(datos,'RV_REPARADA')
if __name__=='__main__': main()
