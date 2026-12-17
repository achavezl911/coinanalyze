"""Fuentes publicas de operaciones: que fichero cubre que tramo y como se lee cada formato.

Cada fichero se convierte en lotes con columnas normalizadas (ESQUEMA_OPERACIONES): instante en
microsegundos UTC, precio, tamano en moneda base, valor en USD(T), lado AGRESOR (True = compra,
False = venta, nulo = la fuente no lo dice), numero de partes y orden dentro del fichero.
Las unidades y los cambios de formato por epoca estan en ESQUEMA.md.
"""

from __future__ import annotations

import datetime as dt
import gzip
import io
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pcsv

HISTORIA = Path('/datos/historia')
UTC = dt.UTC
CORTE_PUBLICO = dt.datetime(2026, 11, 13, tzinfo=UTC)  # el 2026-11-12 entero

# (bolsa, mercado) -> carpeta en HISTORIA
CARPETAS = {
    ('binance', 'perpetuo'): 'binance-futuros',
    ('binance', 'spot'): 'binance-spot',
    ('bybit', 'perpetuo'): 'bybit-perp',
    ('bybit', 'spot'): 'bybit-spot',
    ('okx', 'perpetuo'): 'okx-swap',
    ('okx', 'spot'): 'okx-spot',
}
SIMBOLOS = ('BTC', 'ETH', 'SOL')
# Valor de un contrato del perpetuo de OKX en moneda base. Fuente: /api/v5/public/instruments leido el
# 2026-10-17 (app/orderflow.py:420 de main); contrastado con orderflow_minuto de produccion (informe C6).
OKX_VALOR_CONTRATO = {'BTC': 0.01, 'ETH': 0.1, 'SOL': 1.0}
# Los ficheros diarios de OKX van de 16:00Z del dia anterior a 16:00Z del dia del nombre (UTC+8).
OKX_DESFASE = dt.timedelta(hours=8)

ESQUEMA_OPERACIONES = pa.schema([
    ('t_us', pa.int64()), ('precio', pa.float64()), ('base', pa.float64()), ('usd', pa.float64()),
    ('compra', pa.bool_()), ('partes', pa.int64()), ('orden', pa.int64()),
])


@dataclass
class Fichero:
    bolsa: str
    mercado: str
    simbolo: str
    rel: str  # ruta relativa a HISTORIA, la misma del manifiesto
    desde: dt.datetime
    hasta: dt.datetime  # ventana [desde, hasta) que cubre el fichero


@dataclass
class Estadistica:
    filas: int = 0
    duplicados: int = 0  # mismo id de operacion dentro del fichero
    dobles_lado: int = 0  # OKX antiguo: cada operacion aparece una vez como BUY y otra como SELL
    fuera_de_ventana: int = 0
    resolucion: str = ''  # 'us', 'ms', '100us' o '1s' (Bybit 2021-12..2022-12)
    unidad_tiempo: set = field(default_factory=set)
    huecos_id: int = 0  # Binance: ids de aggTrade que faltan dentro del fichero
    t_min: int | None = None
    t_max: int | None = None


_FECHA = re.compile(r'(\d{4}-\d{2})(-\d{2})?\.(zip|csv\.gz)$')


def ventana(bolsa: str, rel: str) -> tuple[dt.datetime, dt.datetime]:
    m = _FECHA.search(rel)
    if not m:
        raise ValueError(f'sin fecha: {rel}')
    if m.group(2) is None:  # mensual
        a, mes = map(int, m.group(1).split('-'))
        desde = dt.datetime(a, mes, 1, tzinfo=UTC)
        hasta = dt.datetime(a + mes // 12, mes % 12 + 1, 1, tzinfo=UTC)
    else:
        desde = dt.datetime.fromisoformat(m.group(1) + m.group(2)).replace(tzinfo=UTC)
        hasta = desde + dt.timedelta(days=1)
    if bolsa == 'okx':
        desde, hasta = desde - OKX_DESFASE, hasta - OKX_DESFASE
    return desde, hasta


def ficheros(rels, bolsa: str, mercado: str, simbolo: str) -> list[Fichero]:
    """Los ficheros de rels (rutas del manifiesto) que son de esa serie, con su ventana, en orden."""
    pre = f'{CARPETAS[(bolsa, mercado)]}/{simbolo}USDT/'
    sal = [Fichero(bolsa, mercado, simbolo, r, *ventana(bolsa, r)) for r in rels if r.startswith(pre)]
    return sorted(sal, key=lambda f: f.desde)


def _abre(ruta: Path):
    if ruta.suffix == '.zip':
        z = zipfile.ZipFile(ruta)
        return z.open(z.namelist()[0])
    return gzip.open(ruta)


def _a_us(t: np.ndarray) -> tuple[np.ndarray, set]:
    """Instantes en s (con decimales), ms o us -> us; la unidad se decide por magnitud, valor a valor."""
    t = np.asarray(t)
    unidades = set()
    if t.dtype.kind == 'f':
        s = t < 1e11
        if s.any():
            unidades.add('s')
        out = np.where(s, np.rint(t * 1e6), np.where(t < 1e14, np.rint(t * 1e3), np.rint(t)))
        return out.astype(np.int64), unidades | ({'ms'} if ((t >= 1e11) & (t < 1e14)).any() else set())
    ms = t < 10**14
    if ms.any():
        unidades.add('ms')
    if (~ms).any():
        unidades.add('us')
    return np.where(ms, t * 1000, t).astype(np.int64), unidades


def _lote(t_us, precio, base, compra, partes, orden) -> pa.RecordBatch:
    precio = np.asarray(precio, dtype=np.float64)
    base = np.asarray(base, dtype=np.float64)
    return pa.RecordBatch.from_arrays([
        pa.array(t_us, pa.int64()), pa.array(precio), pa.array(base), pa.array(precio * base),
        compra if isinstance(compra, pa.Array) else pa.array(compra, pa.bool_()),
        pa.array(partes, pa.int64()), pa.array(orden, pa.int64()),
    ], schema=ESQUEMA_OPERACIONES)


# ---------- Binance (aggTrades mensual o diario; puede llevar cabecera o no) ----------
_BIN_COLS = ['agg_trade_id', 'price', 'quantity', 'first_trade_id', 'last_trade_id', 'transact_time',
             'is_buyer_maker', 'is_best_match']


def _binance(f: Fichero, ruta: Path, est: Estadistica, bloque: int):
    stream = io.BufferedReader(_abre(ruta), 1 << 20)
    cab = stream.peek(64)[:1]
    ncols = 8 if f.mercado == 'spot' else 7
    lector = pcsv.open_csv(
        stream,
        read_options=pcsv.ReadOptions(column_names=_BIN_COLS[:ncols], skip_rows=0 if cab.isdigit() else 1,
                                      block_size=bloque),
        convert_options=pcsv.ConvertOptions(column_types={
            'agg_trade_id': pa.int64(), 'price': pa.float64(), 'quantity': pa.float64(),
            'first_trade_id': pa.int64(), 'last_trade_id': pa.int64(), 'transact_time': pa.int64(),
            'is_buyer_maker': pa.bool_()}))
    ultimo_id = None
    orden0 = 0
    for b in lector:
        ids = b.column('agg_trade_id').to_numpy()
        if len(ids) == 0:
            continue
        previo = np.concatenate([[ultimo_id], ids[:-1]]) if ultimo_id is not None else ids[:-1]
        actual = ids if ultimo_id is not None else ids[1:]
        est.duplicados += int((actual <= previo).sum())
        salto = actual - previo
        est.huecos_id += int((salto[salto > 1] - 1).sum())
        ultimo_id = int(ids[-1])
        t_us, uni = _a_us(b.column('transact_time').to_numpy())
        est.unidad_tiempo |= uni
        # is_buyer_maker = true: el comprador ponia la orden en el libro -> la agresora es la VENTA
        compra = pc.invert(b.column('is_buyer_maker'))
        partes = (b.column('last_trade_id').to_numpy() - b.column('first_trade_id').to_numpy() + 1)
        n = len(ids)
        yield _lote(t_us, b.column('price').to_numpy(), b.column('quantity').to_numpy(),
                    compra, partes, np.arange(orden0, orden0 + n))
        orden0 += n
    est.resolucion = 'us' if 'us' in est.unidad_tiempo else 'ms'


# ---------- ficheros diarios pequenos (Bybit, OKX): se leen enteros ----------
def _tabla(ruta: Path) -> pa.Table:
    with _abre(ruta) as fh:
        return pcsv.read_csv(io.BytesIO(fh.read()))


def _ordena(t_us: np.ndarray) -> np.ndarray:
    """Indices en orden de tiempo, respetando el orden del fichero en empates (Bybit 2020-21 va al reves)."""
    idx = np.arange(len(t_us))
    if len(t_us) > 1 and t_us[0] > t_us[-1]:
        idx = idx[::-1]
    return idx[np.argsort(t_us[idx], kind='stable')]


def _dedup(ids: pa.ChunkedArray) -> np.ndarray:
    """Mascara de la primera aparicion de cada id (camino rapido si no hay repetidos)."""
    if pc.count_distinct(ids).as_py() == len(ids):
        return np.ones(len(ids), dtype=bool)
    _, primera = np.unique(ids.to_numpy(zero_copy_only=False), return_index=True)
    m = np.zeros(len(ids), dtype=bool)
    m[primera] = True
    return m


def _diario(f: Fichero, ruta: Path, est: Estadistica, bloque: int):
    t = _tabla(ruta)
    cols = t.column_names
    if f.bolsa == 'bybit' and f.mercado == 'perpetuo':
        ts = t.column('timestamp').to_numpy().astype(np.float64)
        t_us, uni = _a_us(ts)
        est.resolucion = '1s' if len(ts) and np.all(ts == np.floor(ts)) else '100us'
        ids = t.column('trdMatchID')
        lado = pc.utf8_lower(t.column('side'))
        precio, base = t.column('price'), t.column('size')
    elif f.bolsa == 'bybit':
        t_us, uni = _a_us(t.column('timestamp').to_numpy())
        est.resolucion = 'ms'
        ids = t.column('id')
        lado = pc.utf8_lower(t.column('side'))
        precio, base = t.column('price'), t.column('volume')
    elif f.bolsa == 'okx':
        t_us, uni = _a_us(t.column('created_time').to_numpy())
        est.resolucion = 'ms'
        ids = t.column('trade_id')
        lado = pc.utf8_lower(t.column('side'))
        precio = t.column('price')
        base = t.column('size')
        if f.mercado == 'perpetuo':  # tamano en CONTRATOS
            base = pc.multiply(pc.cast(base, pa.float64()), OKX_VALOR_CONTRATO[f.simbolo])
    else:
        raise ValueError(f'formato desconocido: {f.rel} {cols}')
    est.unidad_tiempo |= uni
    compra = pc.equal(lado, 'buy')
    precio = pc.cast(precio, pa.float64()).to_numpy()
    base = pc.cast(base, pa.float64()).to_numpy()
    compra_np = compra.to_numpy(zero_copy_only=False)
    n = len(t_us)
    unicos = _dedup(ids)
    repetidos = n - int(unicos.sum())
    if f.bolsa == 'okx' and n and repetidos * 2 >= n * 0.9:
        # epoca antigua: cada id dos veces, BUY y SELL con el mismo tamano: el agresor no se sabe
        est.dobles_lado = repetidos
        compra_arr = pa.nulls(int(unicos.sum()), pa.bool_())
    else:
        est.duplicados = repetidos
        compra_arr = pa.array(compra_np[unicos])
    t_us, precio, base = t_us[unicos], precio[unicos], base[unicos]
    idx = _ordena(t_us)
    compra_arr = compra_arr.take(pa.array(idx))
    yield _lote(t_us[idx], precio[idx], base[idx], compra_arr, np.ones(len(idx), np.int64),
                np.arange(len(idx)))


def lee(f: Fichero, raiz: Path = HISTORIA, bloque: int = 64 << 20, est: Estadistica | None = None):
    """Lotes normalizados del fichero, SOLO los de su ventana [desde, hasta). Rellena est."""
    est = est if est is not None else Estadistica()
    lector = _binance if f.bolsa == 'binance' else _diario
    d0 = int(f.desde.timestamp() * 1e6)
    d1 = int(f.hasta.timestamp() * 1e6)
    for b in lector(f, raiz / f.rel, est, bloque):
        t = b.column('t_us')
        if len(t) == 0:
            continue
        est.filas += len(t)
        lo, hi = pc.min(t).as_py(), pc.max(t).as_py()
        est.t_min = lo if est.t_min is None else min(est.t_min, lo)
        est.t_max = hi if est.t_max is None else max(est.t_max, hi)
        dentro = pc.and_(pc.greater_equal(t, d0), pc.less(t, d1))
        fuera = len(t) - pc.sum(dentro).as_py()
        if fuera:
            est.fuera_de_ventana += fuera
            b = b.filter(dentro)
        yield b


def leer_operaciones(bolsa: str, mercado: str, simbolo: str, desde: dt.datetime, hasta: dt.datetime,
                     raiz: Path = HISTORIA, rels=None):
    """Operaciones originales (una fila por ejecucion o aggTrade) de [desde, hasta), ordenadas por
    tiempo. Abre SOLO los ficheros cuya ventana toca el tramo. Devuelve un DataFrame con ts (UTC),
    t_us, precio, base, usd, compra (nulo si la fuente no da el lado), partes y fichero."""
    import pandas as pd

    if rels is None:
        rels = [line.split('\t')[0] for line in (raiz / '_manifiesto.tsv').read_text().splitlines()]
    trozos = []
    a, b = int(desde.timestamp() * 1e6), int(hasta.timestamp() * 1e6)
    for f in ficheros(rels, bolsa, mercado, simbolo):
        if f.hasta <= desde or f.desde >= hasta:
            continue
        for lote in lee(f, raiz):
            t = lote.column('t_us')
            lote = lote.filter(pc.and_(pc.greater_equal(t, a), pc.less(t, b)))
            if lote.num_rows:
                df = lote.to_pandas()
                df['fichero'] = f.rel
                trozos.append(df)
    cols = [c.name for c in ESQUEMA_OPERACIONES] + ['fichero']
    df = pd.concat(trozos, ignore_index=True) if trozos else pd.DataFrame(columns=cols)
    df = df.sort_values(['t_us', 'fichero', 'orden'], kind='stable').reset_index(drop=True)
    df.insert(0, 'ts', pd.to_datetime(df['t_us'].astype('int64'), unit='us', utc=True))
    return df.drop(columns='orden')
