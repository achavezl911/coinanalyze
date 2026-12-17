create table q15 as
with m as (select time_bucket(interval '15 minutes',ts) t, arg_min(open,ts) o, arg_max(close,ts) c,count(*) n from ohlcv
 where symbol='BTCUSDT_PERP.A' and "interval"='5min' and ts>='2026-08-18' group by 1),
s as (select time_bucket(interval '15 minutes',ts) t,sum(buy_vol_usd-sell_vol_usd)/1e6 sn from spot_trades_agg where symbol='BTC' and exchange='combined' and "interval"='1min' group by 1),
l as (select time_bucket(interval '15 minutes',ts) t,sum(long_liq)/1e6 ll,sum(short_liq)/1e6 sl,count(*) nl from liquidations where symbol='BTCUSDT_PERP.A' and "interval"='5min' group by 1),
oi as (select time_bucket(interval '15 minutes',p.ts) t,arg_max(oi_close/p.close,p.ts) oi from open_interest i join ohlcv p using(ts,symbol,"interval") where p.symbol='BTCUSDT_PERP.A' and p."interval"='5min' group by 1)
select * from m left join s using(t) left join l using(t) left join oi using(t) order by t;
create table q5 as
with s as (select time_bucket(interval '5 minutes',ts) ts,sum(buy_vol_usd-sell_vol_usd) sn from spot_trades_agg where symbol='BTC' and exchange='combined' and "interval"='1min' group by 1)
select p.ts t,p.open o,high h,low l,p.close c,delta*p.close dl,sn,long_liq ll,short_liq sl,oi_close/p.close oi
from ohlcv p left join s using(ts) left join liquidations using(ts,symbol,"interval") left join open_interest using(ts,symbol,"interval")
where p.symbol='BTCUSDT_PERP.A' and p."interval"='5min' order by t;
