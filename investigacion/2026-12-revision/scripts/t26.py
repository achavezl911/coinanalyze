from base import *
def prima(s):
    out=[]
    for file in sorted((V/'premium').glob(s+'USDT-5m-202[3456]-*.zip')):
        f=pd.read_csv(file,header=None,usecols=[0,4],dtype=str)
        f=f[f[0].str.isdigit()]
        t=pd.to_datetime(f[0].astype('int64'),unit='ms')+pd.Timedelta('5min')
        x=pd.Series(f[4].astype(float).values,index=t)
        out.append(x[t.dt.minute.values==0])
    return pd.concat(out)*1e4 if out else pd.Series(dtype=float)
def calc(x,s,b,nombre):
    es=nombre=='funding'
    d=7 if es else 1
    center=x.rolling('30D',closed='left',min_periods=60 if es else 576).median()
    for tr,g in x.groupby(tramo(x.index)):
        a=abs(g-center.reindex(g.index))
        y=g.values
        c=center.reindex(g.index).values
        if not es:
            futuro=np.lib.stride_tricks.sliding_window_view(y,25)[:,1:]
            hit=abs(futuro-c[:-24,None])<=.5*a.values[:-24,None]
            good=np.isfinite(futuro).all(axis=1)&(a.values[:-24]>0)
            delay=np.where(hit.any(axis=1),hit.argmax(axis=1)+1,25)[good]
            idx=g.index[:-24][good]
        else:
            temp=[];ix=[]
            ts=g.index.round('h').as_unit('s').astype('int64').to_numpy()//3600
            for i in np.flatnonzero(a.values>0):
                j=np.searchsorted(ts,ts[i]+168)
                if j>=len(y) or ts[j]!=ts[i]+168 or np.diff(ts[i:j+1]).max()>8:continue
                h=np.flatnonzero(abs(y[i+1:j+1]-c[i])<=a.iloc[i]/2)
                temp.append(ts[h[0]+i+1]-ts[i] if len(h) else 169)
                ix.append(i)
            delay=np.asarray(temp)
            idx=g.index[ix]
        ok=delay<=d*24
        val=g.dropna()
        media,li,ls,_=ci(val,mes(val.index))
        rate,lo,hi,_=ci(~ok,mes(idx))
        med=np.sort(delay)[(len(delay)-1)//2]
        # Mediana empírica con masa censurada en horizonte+1.
        grupos=np.unique(mes(idx),return_inverse=True)[1]
        dist=np.zeros((grupos.max()+1,d*24+2))
        np.add.at(dist,(grupos,delay.astype(int)),1)
        cdf=(pesos(len(dist))@dist).cumsum(axis=1)
        medianas=(cdf<cdf[:,[-1]]/2).sum(axis=1)
        lmed,hmed=np.quantile(medianas,[.025,.975])
        rows.append(dict(activo=s,bolsa=b,serie=nombre,tramo=tr,N=len(val),meses=mes(val.index).nunique(),media_pb=media,li=li,ls=ls,p05=val.quantile(.05),p95=val.quantile(.95),paga_L_pb=media if es else np.nan,paga_C_pb=-media if es else np.nan,n_paga_L=(val>0).sum() if es else np.nan,n_paga_C=(val<0).sum() if es else np.nan,N_desvio=len(delay),horizonte_h=d*24,sin_reducir=(~ok).sum(),fraccion=rate,frac_li=lo,frac_ls=hi,mediana_h=med if med<=24*d else np.nan,med_li=lmed if lmed<=d*24 else np.nan,med_ls=hmed if hmed<=d*24 else np.nan,mediana_si_h=np.median(delay[ok]) if ok.any() else np.nan))
rows=[]
for s in A:
    for b in BOLSAS:
        f=pd.read_parquet(P/f'{s}{b}perpetuo.parquet')
        g=pd.read_parquet(P/f'{s}{b}spot.parquet')
        x=(f.c/g.c-1)*1e4
        x=x[x.index.minute==0]
        calc(x,s,b,'basis')
        if b=='binance':
            p=prima(s).reindex(x.index)
            if p.notna().any():calc(p,s,b,'premium')
        t=f.dropna(subset=['tasa']).set_index('pago').tasa*1e4
        if len(t):calc(t,s,b,'funding')
write(rows,'T26')
