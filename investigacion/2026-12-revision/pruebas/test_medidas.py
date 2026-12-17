from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from m1 import modelo, camino, qlike, dias
from base import resumen, primero, pesos
from t46 import cola
import numpy as np
import pandas as pd

def test_orden_de_toque():
    a=np.array([0.,1.,2.])
    assert primero(a,a,1,1)==('SL',1,True)
    assert primero(a,a,1,2)==('TP',1,False)
    assert primero(a,a,3,4)==('V',2,False)
    assert primero(a,a,2,1)==('SL',1,False)

def test_al_entrar():
    dia=pd.date_range('2020-01-01',periods=600)
    y=pd.Series(np.exp(np.random.default_rng(44).normal(-7,.8,len(dia))),index=dia)
    a=modelo(y,9).loc[dia[500]]
    y.iloc[500:]*=50
    b=modelo(y,9).loc[dia[500]]
    assert a.RV!=b.RV
    assert (a[['v3','v9','HAR']]==b[['v3','v9','HAR']]).all()
    f=camino(np.full(30,np.log(4)),[0,.5,0,0])
    assert np.allclose(f[:3],[2,np.sqrt(2),2**.25])

def test_bootstrap_pareado():
    a=np.array([[1,-1],[2,-2],[3,-3]])
    _,bs=resumen(a,[0,0,1])
    w=np.random.default_rng(32052).multinomial(2,[.5,.5],10000)
    assert np.array_equal(w,pesos(2))
    assert np.allclose(bs[:,0],(w@np.array([3.,3.]))/(w@np.array([2.,1.])))
    assert np.all(bs.sum(1)==0)

def test_cola_fraccionaria():
    y=np.r_[-3.,-1.,np.ones(28)]
    es,b=cola(y,np.repeat([0,1],15))
    assert np.isclose(es,3.5/1.5)
    assert np.isclose(b.max(),3)
    assert np.isclose(b.min(),-1)

def test_ausencia():
    r=pd.Series(1.,index=pd.date_range('2021-01-01',periods=576,freq='5min'))
    r.iloc[0]=np.nan
    assert pd.isna(dias(r).iloc[0]) and dias(r).iloc[-1]==288
    assert qlike(2,2)==0 and qlike(1,2)>0
