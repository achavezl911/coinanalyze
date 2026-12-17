"""Intervalos adicionales sobre los mismos resultados, sin ajustar ni seleccionar."""
from base import *
out=[]
def quant(x,b,p):
    order=np.argsort(x)
    _,ids=np.unique(b,return_inverse=True)
    w=pesos(ids.max()+1)
    y=x[order]
    bs=[]
    for wi in np.array_split(w,20):
        c=np.cumsum(wi[:,ids[order]],axis=1)
        j=(c[:,-1]-1)*p
        i=(c<=np.floor(j)[:,None]).sum(1)
        k=(c<=np.ceil(j)[:,None]).sum(1)
        bs.extend(y[i]+(y[k]-y[i])*(j-np.floor(j)))
    return np.quantile(bs,[.025,.975])
for s in A:
    for h in [4,24,72,216]:
        d=pd.read_parquet(P/f't46{s}{h}.parquet')
        for lado,g in d[d.tipo=='fija'].groupby('lado'):
            for k in ['MAE','MFE']:
                for p in [95,99]:
                    x=g[k].values
                    lo,hi=quant(x,mes(g.index),p/100)
                    out.append(dict(modulo='T46',definicion=k+str(p)+' pb horizonte completo',muestra=f'{s} G {h}h {lado}',N_efectivo=len(g),bloques=mes(g.index).nunique(),valor=np.percentile(x,p),IC95_inf=lo,IC95_sup=hi))
    for h in [8,24,72,216]:
        q=pd.read_parquet(P/f'w{s}_0_{h}.parquet')
        for k,method in [('v','raiz'),('v2','suma')]:
            for lado in 'LC':
                for r in [1,2]:
                    x=(q[k+lado+str(r)]=='TP').astype(float)
                    error=(x-x.expanding(30).mean().shift())**2
                    e=error[q.tramo=='G'].dropna()
                    m,l,u,_=ci(e,mes(e.index))
                    out.append(dict(modulo='M2',definicion='Brier TP propia barrera',muestra=f'{s} G {h}h 00 UTC {method} {lado} {r}:1',N_efectivo=len(e),bloques=mes(e.index).nunique(),valor=m,IC95_inf=l,IC95_sup=u))
write(out,'INTERVALOS')
