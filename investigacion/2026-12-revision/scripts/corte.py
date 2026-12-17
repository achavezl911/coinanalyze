from base import *
import hashlib,zipfile
from scipy.stats import rankdata
C=Path('/datos/corte-produccion-20261215')
con=db()
control=pd.read_csv(D/'_control/verificacion.tsv',sep='\t')
print('fuentes',len(control),control.bytes_disco.sum(),control.estado.value_counts(),(control.bytes_disco!=control.bytes_manifiesto).sum(),(control.sha_calculado!=control.sha_manifiesto).sum())
print(pd.read_csv(D/'_control/no_existe.tsv',sep='\t').clase.value_counts())
filas=[]
for r in pd.read_csv(C/'MANIFIESTO.tsv',sep='\t').itertuples():
    t=r.tabla
    f=C/(t+'.csv.gz')
    assert f.stat().st_size==r.bytes_gz and hashlib.file_digest(f.open('rb'),'sha256').hexdigest()==r.sha256_gz
    con.execute(f"""create table {t} as select * from read_csv('{f}',types={{'ts':'TIMESTAMPTZ'}},sample_size=-1)""")
    assert con.sql(f'select count(*) from {t}').fetchall()[0][0]==r.filas
    cols=con.table(t).columns
    g=','.join('"'+i+'"' for i in ['symbol','interval','venue','exchange'] if i in cols)
    filas.append(con.sql(f"""select '{t}' tabla,{g},min(ts) inicio,max(ts) fin,count(*) N,count(*)-count(distinct ts) repeticion_ts,max(d) salto_min,countif(d>60) saltos_1h,countif(d>360) saltos_6h from (select *,epoch(ts-lag(ts) over(partition by {g} order by ts))/60 d from {t}) group by all""").df())
write(pd.concat(filas).sort_values(['tabla','symbol','interval','venue','exchange']),'COBERTURA')
for t in ['liquidations_realtime','orderflow_minuto']:
    print(t,con.sql(f"""select count(*),min(ts),max(ts),max(d),countif(d>60) from (select ts,epoch(ts-lag(ts) over(order by ts))/60 d from (select distinct ts from {t}))""").fetchall()[0])
con.execute(Path('sql/produccion.sql').read_text())
def df(q):
    return con.sql(q).df().set_index('t').tz_localize(None)
for t in ['q15','q5']:
    df('from '+t+' order by t').to_parquet(P/(t+'.parquet'))
print(con.sql("""select m.symbol,count(*) N,countif(abs(delta-(compra_base-venta_base))<0.01)/count(*) fraccion,corr(delta,compra_base-venta_base) rho,sum(abs(volume-compra_base-venta_base))/sum(volume) err,max(abs(delta-2*buy_volume+volume)) identidad from ohlcv p join orderflow_minuto m on m.symbol=left(p.symbol,3) and p.ts=m.ts where p."interval"='1min' and venue='binance_usdm' group by 1""").df().to_string())
print(con.sql("""select k,count(*),corr(s.buy_vol_usd-s.sell_vol_usd,o.close-o.open) from spot_trades_agg s cross join range(-1,2) a(k) join ohlcv o on o.symbol='BTCUSDT_PERP.A' and o."interval"='1min' and o.ts=s.ts+k*interval '1 minute' where s.symbol='BTC' and s.exchange='combined' and s."interval"='1min' and s.ts>='2026-12-01' and s.ts<'2026-12-08' group by k""").fetchall())
o=df("""select ts t,close,volume,buy_volume,delta from ohlcv where symbol='BTCUSDT_PERP.A' and "interval"='1min' and ts>='2026-08-18' order by ts""")
f=V/'klines/BTCUSDT-1m-2026-11.zip'
v=pd.read_csv(f,header=None,skiprows=1,usecols=[0,4,5,9])
v.index=pd.to_datetime(v[0],unit='ms')
c=o.join(v,how='inner')
print('nov',len(v),len(o.loc['2026-11']),len(c),[(abs(c[x]-c[y])<1e-7).mean() for x,y in [('close',4),('volume',5),('buy_volume',9)]])
u=df(f"""select ts t,apertura,maximo,minimo,cierre,volumen_base,compra_base from '{ruta("BTC")}' where ts>='2026-08-18' and cobertura=1 and conocido_ts=ts+interval '1 minute' order by t""")
c=o.join(u,how='inner').dropna()
print('común',len(u),len(o.loc[:'2026-11-12']),len(c),c.index.min(),c.index.max(),(c.close==c.cierre).mean(),(abs(c.volume-c.volumen_base)<1e-7).mean(),(abs(c.delta-(2*c.compra_base-c.volumen_base))<.01).mean())
a=u.resample('15min').agg(o=('apertura','first'),c=('cierre','last'),n=('cierre','count'))
a[a.n==15].to_parquet(P/'publico.parquet')
