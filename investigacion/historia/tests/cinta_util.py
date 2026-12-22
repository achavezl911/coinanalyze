"""Ficheros diminutos con la forma de cada bolsa, y las velas que publicaria, para las pruebas de la cinta."""

import datetime as dt
import hashlib
import inspect
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from investigacion.historia import derivar, verificar

UTC = dt.UTC
MIN = 60_000
DIA = 1440 * MIN


def _ms(*a) -> int:
    return int(dt.datetime(*a, tzinfo=UTC).timestamp() * 1000)


T0 = _ms(2024, 3, 1)


def _zip(p: Path, texto: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(p, 'w') as z:
        z.writestr(p.stem + '.csv', texto)


def _agg(raiz: Path, fecha: str, filas, sim='BTC', carpeta='binance-futuros'):
    """filas: (id, ms, precio, cantidad, vendedor_agresor)."""
    cab = 'agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker\n'
    if carpeta == 'binance-spot':
        cab = ''
    fin = ',true' if carpeta == 'binance-spot' else ''
    txt = ''.join(f'{i},{p},{q},{i},{i},{t},{"true" if m else "false"}{fin}\n' for i, t, p, q, m in filas)
    _zip(raiz / carpeta / f'{sim}USDT' / f'{sim}USDT-aggTrades-{fecha}.zip', cab + txt)


def _okx(raiz: Path, fecha: str, filas, sim='BTC'):
    """filas: (id, ms, precio, tamano, lado); fichero de 16:00Z de la vispera a 16:00Z."""
    _zip(raiz / f'okx-swap/{sim}USDT/{sim}-USDT-SWAP-trades-{fecha}.zip',
         'instrument_name,trade_id,side,price,size,created_time\n'
         + ''.join(f'{sim}-USDT-SWAP,{i},{s},{p},{q},{t}\n' for i, t, p, q, s in filas))


def _manifiesto(raiz: Path):
    filas = []
    for p in sorted(raiz.rglob('*.zip')):
        b = p.read_bytes()
        filas.append(f'{p.relative_to(raiz)}\t{len(b)}\t{hashlib.sha256(b).hexdigest()}\n')
    (raiz / '_manifiesto.tsv').write_text(''.join(filas))


def _deriva(raiz, salida, bolsa='binance', mercado='perpetuo', sim='BTC', mes='2024-03', **kw):
    _manifiesto(raiz)
    verificar.verifica(raiz, salida / '_control', procesos=1)
    rels = [x.split('\t')[0] for x in (raiz / '_manifiesto.tsv').read_text().splitlines()]
    ok = verificar.validos(salida / '_control')
    if comp := kw.get('complemento'):
        _manifiesto(comp)
        verificar.verifica(comp, comp / '_control', procesos=1)
        kw['rels_complemento'] = sorted(verificar.validos(comp / '_control'))
        ok = ok | set(kw['rels_complemento'])
    admite = inspect.signature(derivar.tarea).parameters
    return derivar.tarea(bolsa, mercado, sim, mes, raiz, salida, rels, ok, **{k: v for k, v in kw.items() if k in admite})


def _lee(salida, tabla='velas_1m', bolsa='binance', mercado='perpetuo', sim='BTC', mes='2024-03'):
    con = duckdb.connect()
    con.sql("SET timezone = 'UTC'")
    return con.sql(f"SELECT * FROM '{salida}/{tabla}/bolsa={bolsa}/mercado={mercado}/simbolo={sim}/mes={mes}/datos.parquet'"
                   ' ORDER BY ALL').df()


def _en(df, ms):
    return df[df.ts == pd.Timestamp(ms, unit='ms', tz='UTC')].iloc[0]


def _velas(carpeta: Path, filas, bolsa='binance', mercado='perpetuo', sim='BTC', mes='2024-03'):
    """filas: (ms, seg, base, n)."""
    carpeta.mkdir(parents=True, exist_ok=True)
    t = pa.table({'t_us': pa.array([f[0] * 1000 for f in filas], pa.int64()), 'seg': pa.array([f[1] for f in filas], pa.int32()),
                  'base': pa.array([float(f[2]) for f in filas]), 'usd': pa.array([float(f[2]) for f in filas]),
                  'n': pa.array([f[3] for f in filas], pa.int64()), 'compra_base': pa.array([None] * len(filas), pa.float64()),
                  'cierre': pa.array([None] * len(filas), pa.float64())})
    pq.write_table(t, carpeta / f'{bolsa}_{mercado}_{sim}_{mes}.parquet')
    return carpeta


def _dia(d=0, id0=1000, cada=1, q=0.5):
    """Un dia entero con una operacion por minuto, ids seguidos."""
    return [(id0 + k, T0 + d * DIA + k * MIN + 500, 60000 + k % 7, q, k % 2 == 0) for k in range(0, 1440, cada)]


def _velas_de(filas):
    """La vela de 1 min que publicaria la bolsa con esas operaciones (cada id una vez), con ceros en lo demas."""
    por = {}
    for _, t, _, q, _ in {f[0]: f for f in filas}.values():
        a = por.setdefault(t // MIN * MIN, [0.0, 0])
        a[0] += q
        a[1] += 1
    dias = sorted({t // DIA for t in por})
    return [(m, 60, *por.get(m, (0.0, 0))) for d in dias for m in range(d * DIA, (d + 1) * DIA, MIN)]
