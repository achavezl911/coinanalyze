from pathlib import Path
from functools import lru_cache
import duckdb, numpy as np, pandas as pd
P=Path('/home/revisor/privado')
V=Path('/datos/externo/binance-vision')
D=Path('/datos/derivados/v2')
A=['BTC','ETH','SOL']
BOLSAS=['binance','bybit','okx']
def db():
    return duckdb.connect(config={'threads':6,'memory_limit':'10GB','temp_directory':str(P/'temp')})
def ruta(s,b='binance',m='perpetuo',tabla='velas_1m'):
    assert s in A
    return f'{D}/{tabla}/bolsa={b}/mercado={m}/simbolo={s}/*/*.parquet'
def write(rows,name):
    pd.DataFrame(rows).to_csv(name+'.tsv',sep='\t',index=False,float_format='%.10g',na_rep='NA')
def tramo(t):
    return np.where(t<'2024-01-01','A',np.where(t<'2025-07-01','S','G'))
def mes(t):
    return t.year*12+t.month
@lru_cache(40)
def pesos(k):
    return np.random.default_rng(32052).multinomial(k,[1/k]*k,10000).astype(float)
def resumen(v,b):
    # medias ponderadas por observaciones, mismos meses y pesos para todas las columnas
    v=np.asarray(v,float).reshape(len(b),-1)
    assert np.isfinite(v).all()
    _,i=np.unique(b,return_inverse=True)
    w=pesos(i.max()+1)
    s=np.stack([np.bincount(i,x) for x in v.T],1)
    rep=(w@s)/(w@np.bincount(i))[:,None]
    return v.mean(0),rep
def intervalo(x,bs):
    bs=bs[np.isfinite(bs)]
    lo,hi=np.quantile(bs,[.025,.975])
    return lo,hi,(1+(np.abs(bs-x)>=abs(x)).sum())/(1+len(bs))
def ci(v,b):
    a,z=resumen(v,b)
    return [a[0],*intervalo(a[0],z[:,0])]
def fecha(x):
    return pd.to_datetime(x,unit='s')
def primero(fav,adv,tp,sl):
    a=np.flatnonzero(fav>=tp)
    b=np.flatnonzero(adv>=sl)
    t=a[0] if a.size else len(fav)
    u=b[0] if b.size else len(fav)
    return ('V' if min(t,u)==len(fav) else 'TP' if t<u else 'SL', min(t,u,len(fav)-1), t==u<len(fav))
