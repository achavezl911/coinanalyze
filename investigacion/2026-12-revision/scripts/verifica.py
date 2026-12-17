from base import *
import hashlib
def leer(nombre):return pd.read_csv(nombre+'.tsv',sep='\t')
for r in leer('PREREGISTROS').itertuples():
    assert hashlib.sha256(Path(r.fichero).read_bytes()).hexdigest()==r.sha256
x=leer('M2')
assert ((x.nTP+x.nSL+x.nV)==x.N).all()
assert (x.empates<=x.nSL).all()
assert np.allclose(x.TP_max+x.SL_min+x.V,1)
q=leer('SIGMA')
assert (q[q.h<=24].dif==0).all()
h=leer('HIPOTESIS')
a=h[h.p_Holm.notna()]
assert len(a)==72 and (a.p_bruta<=a.p_Holm).all()
assert (a.groupby('familia').size().sort_values().values==[12,12,12,36]).all()
g=leer('T46')
assert (g.TP+g.SL+g.V==g.N).all()
assert np.allclose(g.bruto-g.comision-g.spread-g.desliz-g.funding,g.neto)
assert (g.ES>=g.ES_min-1e-7).all()
assert (g.neto<=g.neto_max+1e-7).all()
assert (leer('T41').captura_max>=leer('T41').captura).all()
c=leer('CIFRAS')
assert c.N_efectivo.gt(0).all()
assert not c.duplicated(['modulo','definicion','muestra']).any()
assert (c.IC95_inf<=c.IC95_sup).all()
print('Cifras',len(c),'réplica',len(leer('REPRODUCCION')),'contrastes',len(a),'variantes descriptivas',h[h.familia.str.startswith('desglose')].variantes.sum())
print('Empates M2',x.empates.sum(),'T46',g[(g.USD==200)&(g.tamano=='nominal')].groupby(['h','activo']).empates.sum())
y=pd.read_parquet(P/'q15.parquet')
spot=y.sn.dropna().index[201:]
y1=y.index[y.index.to_series().diff(-1)==-pd.Timedelta('15min')]
e=spot.intersection(y1)
print('spot',e.min(),e.max(),len(e),e.normalize().nunique())
assert len(e)==10880 and e.normalize().nunique()==116
print('Decisiones',a.groupby(['familia','decision']).size())
