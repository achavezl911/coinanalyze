from base import *
con=db()
# Confirmar denominadores de d2. El numerador solo existe para marcas comunes.
for tab in ['ohlcv','orderflow_minuto','spot_trades_agg','liquidations_realtime']:
    con.execute(f"""create view {tab} as select * from read_csv('/datos/corte-produccion-20261215/{tab}.csv.gz',types={{'ts':'TIMESTAMPTZ'}})""")
out=con.sql("""select left(o.symbol,3) activo,count(*) N_vela,count(m.ts) N_comun,
 countif(abs(delta-(compra_base-venta_base))<.01) igual,corr(delta,compra_base-venta_base) rho,
 sum(abs(o.volume-(compra_base+venta_base)))/sum(o.volume) error_d2,
 sum(abs(o.volume-(compra_base+venta_base)))/sum(o.volume) filter (where m.ts is not null) error_comun
 from ohlcv o left join orderflow_minuto m on m.symbol=left(o.symbol,3) and m.venue='binance_usdm' and o.ts=m.ts
 where o.symbol in ('BTCUSDT_PERP.A','ETHUSDT_PERP.A','SOLUSDT_PERP.A') and o."interval"='1min' and o.ts>='2026-11-10 18:00:00+00'
 group by 1 order by 1""").df()
write(out,'DELTA')
for t,cond in [('spot_trades_agg',"""exchange='combined' and symbol='BTC' and "interval"='1min'"""),('liquidations_realtime','true'),('orderflow_minuto','true'),('ohlcv',"""symbol='BTCUSDT_PERP.A' and "interval"='5min'""")]:
    print(t,con.sql(f"""select ant,ts,epoch(ts-ant)/60 salto from (select ts,lag(ts) over(order by ts) ant from (select distinct ts from {t} where {cond})) order by salto desc limit 1""").fetchall())
q=pd.read_parquet(P/'q15.parquet')
print(q[q.sn.notna()].index.normalize().unique().difference(pd.date_range('2026-08-18','2026-12-15')))
print(pd.date_range('2026-08-18','2026-12-15').difference(q[q.sn.notna()].index.normalize()))
for j in [1,4]:
    print('etiquetas',j,(q.index.to_series().diff(-j)==pd.Timedelta(minutes=-15*j)).sum())
s=pd.read_csv(D/'_informe/series.tsv',sep='\t')
d=pd.read_csv(D/'_informe/dcvd.tsv',sep='\t')
d=d[d.contraste=='c_orderflow_minuto_vs_b']
write(s.merge(d[['bolsa','mercado','simbolo','minutos','mediana_abs','p95_abs','max_abs','volumen','suma_error']],how='left',on=['bolsa','mercado','simbolo'],suffixes=('','_delta')),'T42')
