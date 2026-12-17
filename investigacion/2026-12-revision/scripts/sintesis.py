from base import *
from statsmodels.stats.multitest import multipletests
import itertools
def lee(t): return pd.read_csv(t+'.tsv',sep='\t')
cif=[];hip=[]
def cifra(m,d,t,n,v,l=None,h=None,meses=None):
    cif.append(dict(modulo=m,definicion=d,muestra=t,N_efectivo=n,bloques=meses,valor=v,IC95_inf=l,IC95_sup=h))
def hipotesis(f,d,n,decision,p=None,ph=None,variantes=1):
    hip.append(dict(familia=f,contraste=d,N=n,p_bruta=p,p_Holm=ph,decision=decision,variantes=variantes))
def hist(k,label,n,desc):
    hipotesis('R',k+' '+label,None,desc,variantes=n)
def prueba(f,table,keys):
    a=lee(table)
    g=a.dropna(subset=['p']).copy()
    g['holm']=multipletests(g.p,method='holm')[1]
    assert len(g)==(36 if f=='L' else 12)
    for r in g.itertuples():
        desc=' '.join(str(getattr(r,k)) for k in keys)
        if f=='M1':
            v,l,h=r.HAR_menos,r.dif_li,r.dif_ls
        else:v,l,h=r.dif,r.li,r.ls
        signo=1 if f=='T46' and r.metrica=='media' else -1
        ok=r.holm<.05 and l*h>0
        if f!='T46':
            sel=a[a.tramo=='S']
            for k in keys:sel=sel[sel[k]==getattr(r,k)]
            assert len(sel)==1
            vs=sel.HAR_menos.iloc[0] if f=='M1' else sel.dif.iloc[0]
            estable=v*vs>0
        else:estable=True
        if not ok: resultado='inconcluso'
        elif not estable:resultado='cambia signo S/G'
        elif f=='L':resultado='asimetría positiva' if v>0 else 'asimetría negativa'
        else:resultado='favorable' if v*signo>0 else 'contrario'
        hipotesis(f,desc,r.N,resultado,r.p,r.holm)
        if f=='L':cifra('T32','corr ida menos vuelta '+desc,'G',r.N,v,l,h,r.meses)
prueba('M1','M1',['activo','fuente','metrica','modelo'])
prueba('M2','SIGMA',['activo','h','hora','metrica'])
prueba('T46','DIF_T46',['activo','h','lado','USD','tamano','metrica'])
prueba('L','LIDER',['activo','mercado','otra','minutos'])
for k in ['spot','retorno','OI','liq largos','liq cortos','OLS']:
    hist('32',k+' 15 y 60 min',2,'réplica parcial' if k in ['retorno','liq largos'] else 'R6 sin predicción')
hist('32','HAR 15 min contra ayer y EWMA, dos cortes y solape',6,'réplica parcial')
for k,n,desc in [('H1',1,'R6'),('H2',4,'solo elegibilidad R6'),('H3 retorno y signo',12,'sin contraste direccional R6'),('H3 magnitud',6,'réplica parcial de permutación'),('H4 retorno 1 y 4h, TP SL MFE MAE',6,'réplica parcial R5'),('H5',6,'archivada R6'),('H6 cuantiles',2,'réplica parcial')]:
    hist('32-R1',k,n,desc)
hist('33','log HAR vs ayer y EWMA',2,'réplica')
hist('34a','BTC GARCH y GJR, ETH y SOL ayer y EWMA',6,'réplica')
hist('34b','3 activos × 4 plazos × 2 lados × 2 ratios',48,'réplica')
hist('34b','brecha terciles por activo y plazo',12,'réplica')
hist('34b','simulación 4 horizontes × 2 ratios',8,'referencia posterior')
hist('34c','retorno y cuentas 1h y 4h',4,'réplica')
hist('34c','delta OI funding 1h y 4h',6,'R6')
for d,n in [('35 volatilidad implícita',1),('39 divergencia',1),('25 espera de liquidaciones',1)]:hipotesis('fuera',d,None,'no ejecutada',variantes=n)
for f,desc,n in [('M1','4 fuentes o soportes × 3 activos × 5 modelos × 3 métricas',180),('M2','primer toque por activo × 4 horas × 4 horizontes × 2 métodos × 2 lados × 2 ratios',384),('SIGMA','activo × 4 horas × 4 horizontes × 3 pérdidas',144),('T46','3 activos × 4 plazos × 2 lados × 2 tamaños × 2 nominales × 2 barreras × 2 costes',384),('T26','9 basis, 6 funding, 1 prima',16),('T41','6 mercados × 11 representaciones y umbrales',66),('T32','9 series × 3 horizontes × 205 grupos temporales o regímenes',5535),('MERCADOS','dos pares, dos mercados, tres activos',12),('COSTES_R','escenarios de presupuesto por tramo, incluidos no disponibles',len(lee('COSTES_R'))),('COBERTURA','noviembre tolerancia 0,01 precio y volúmenes',3)]:
    hipotesis('desglose '+f,desc,None,'celdas sin selección, incluyen las bases de contrastes' if f!='COBERTURA' else 'exploratorio',variantes=n)
# Estimaciones para cotejo, una por fila
for r in lee('MARGENES_R').itertuples():
    if r.muestra.startswith('BTC'):cifra(str(r.consulta),r.metrica,r.muestra,r.N,r.valor,r.li,r.ls,r.meses)
cifra('32','HAR menos ayer MAE log RV 15min','corte',49,.02325311963,-.14198557,.19402173,49)
cifra('32','HAR menos ayer MAE log RV 15min','público común',17,-.13037921,-.39017470,.11816580,17)
cifra('32-R1','H4 P(TP) largo','A+S',82,25/82,.20588235,.41333333,53)
cifra('32-R1','H4 P(TP) largo','G corto de calendario',24,.25,.1,.42105263,16)
for r in lee('COSTES_R').itertuples():
    if r.N:cifra('R',f'{r.serie} {r.min}min neto pb {r.USD}USD',r.tramo,r.N,r.neto,r.li,r.ls,r.bloques)
for r in lee('M1').itertuples():
    if r.tramo not in ('G','S') or r.fuente not in ('cinta','vela'):continue
    t=f'{r.activo} {r.fuente} {r.tramo}'
    cifra('M1',r.metrica+' '+r.modelo,t,r.N,r.valor,r.li,r.ls,r.meses)
    if r.modelo!='HAR':cifra('M1',r.metrica+' HAR menos '+r.modelo,t,r.N,r.HAR_menos,r.dif_li,r.dif_ls,r.meses)
for r in lee('SIGMA').itertuples():
    if r.h<=24 or r.tramo=='A':continue
    t=f'{r.activo} {r.tramo} {r.h}h inicio {r.hora:02} UTC'
    cifra('M2',r.metrica+' suma menos raíz',t,r.n_pares,r.dif,r.li,r.ls,r.meses)
for r in lee('M2').itertuples():
    if r.tramo!='G' or r.hora!=0:continue
    t=f'{r.activo} G {r.h}h 00 UTC {r.sigma} {r.lado} {r.ratio}:1'
    for k in ['TP','SL','V']:cifra('M2','frecuencia '+k,t,r.N,getattr(r,k),getattr(r,k+'_li'),getattr(r,k+'_ls'),r.meses)
for r in lee('DIF_T46').itertuples():
    t=f'{r.activo} G {r.h}h {r.lado} {r.USD} USD {r.tamano}'
    cifra('T46',r.metrica+' neta escalada menos fija pb',t,r.N,r.dif,r.li,r.ls,r.meses)
for r in lee('T46').itertuples():
    t=f'{r.activo} G {r.h}h {r.lado} {r.USD} USD {r.tamano} {r.barrera}'
    cifra('T46','media neta pb',t,r.N,r.neto,r.li,r.ls,r.meses)
    cifra('T46','ES pérdida neta peor 5% pb',t,r.N,r.ES,r.ES_li,r.ES_ls,r.meses)
for r in lee('T26').itertuples():
    if r.tramo!='G': continue
    t=f'{r.activo} G {r.bolsa} {r.serie}'
    cifra('T26','mediana horas hasta mitad de desvío',t,r.N_desvio,r.mediana_h,r.med_li,r.med_ls,r.meses)
    cifra('T26','media pb',t,r.N,r.media_pb,r.li,r.ls,r.meses)
    cifra('T26',f'fracción sin semirreversión en {r.horizonte_h}h',t,r.N_desvio,r.fraccion,r.frac_li,r.frac_ls,r.meses)
for r in lee('T41').itertuples():
    if r.tramo!='G':continue
    t=f'{r.activo} G {r.mercado} {r.tipo} {r.regla}'
    cifra('T41','fracción USD capturada, extremo inferior',t,r.N,r.captura,r.li,r.ls,r.meses)
    cifra('T41','frecuencia por h, extremo inferior',t,r.N,r.por_h,r.n_li,r.n_ls,r.meses)
for r in lee('T32').itertuples():
    if r.tramo=='G' and r.bolsa=='binance' and r.grupo in ['dia','reg']:
        t=f'{r.activo} G {r.bolsa} {r.h}h {r.grupo} {r.nivel}'
        cifra('T32','media magnitud log pb',t,r.N,r.magnitud,r.mag_li,r.mag_ls,r.meses)
        cifra('T32','P(retorno>0)',t,r.N,r.sube,r.sube_li,r.sube_ls,r.meses)
cif.extend(lee('INTERVALOS').to_dict('records'))
for r in lee('MARGENES_34A').itertuples():
    t=f'{r.activo} {r.tramo}'
    cifra('34a','MAE log RV '+r.modelo,t,r.N,r.MAElog,r.li,r.ls,r.meses)
    if r.modelo!='HAR':cifra('34a','HAR menos '+r.modelo,t,r.N,r.HAR_menos,r.dif_li,r.dif_ls,r.meses)
import re
rep=(P/'replica.txt').read_text()
for m in re.finditer(r'^(momentum|largos|cuentas|ret) ([14])( [ASG])?\n(.*)$',rep,re.M):
    nombre,h,tr,line=m.groups()
    x=[float(v) for v in re.findall(r'[+-]?\d+(?:\.\d+)?',line.replace('np.float64',''))]
    l='34c' if tr else '32'
    t=f'BTC {tr or "corte"} {int(h)*(60 if tr else 15)}min'
    cifra(l,nombre+' rangos ordinales',t,int(x[0]),*x[2:5])
    cifra(l,nombre+' bruto pb',t,int(x[6]),*x[7:10])
    cifra(l,nombre+' neto histórico 11 pb',t,int(x[6]),x[7]-11,x[8]-11,x[9]-11)
write(hip,'HIPOTESIS')
write(cif,'CIFRAS')
