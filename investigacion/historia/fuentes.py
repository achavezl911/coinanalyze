"""Fuentes publicas de operaciones: que fichero cubre que tramo y como se lee cada formato.

Cada fichero se convierte en lotes con columnas normalizadas (ESQUEMA_OPERACIONES): instante en
microsegundos UTC, precio, tamano en moneda base, valor en USD(T), lado AGRESOR (True = compra,
False = venta, nulo = la fuente no lo dice), numero de partes y orden dentro del fichero.
Las unidades y los cambios de formato por epoca estan en ESQUEMA.md.

Defectos de la fuente que se arreglan aqui, por causa (ESQUEMA.md, «Defectos de la fuente»): ids repetidos (cuenta
la primera aparicion), dias que el mensual de Binance no trae (manda el diario), unidad del tamano de OKX (se prueba
con la vela, fichero a fichero) y tamanos con un factor de mas (TAMANOS_CON_FACTOR). Lo que falta en la cadena de
ids (Binance y OKX los dan seguidos) queda en Estadistica.tramos para que derivar.py lo marque como hueco.
"""

from __future__ import annotations

import datetime as dt
import gzip
import io
import re
import zipfile
from dataclasses import dataclass, field, replace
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

# Tramos en los que el fichero publicado trae el tamano multiplicado: {nombre: [(primer id, ultimo id, factor)]}.
# El diario trae lo mismo que el mensual. derivar.py solo da por buenos esos minutos si la vela lo confirma.
_SOL_20250716 = [(926014053, 926014272, 100.0), (926023494, 926026963, 100.0)]  # 16:42:38-16:43:03Z y 17:00:26-17:05:49Z
TAMANOS_CON_FACTOR: dict[str, list[tuple[int, int, float]]] = {
    'SOLUSDT-aggTrades-2025-07.zip': _SOL_20250716,
    'SOLUSDT-aggTrades-2025-07-16.zip': _SOL_20250716,
}
TOLERANCIA_UNIDAD = 0.02  # la mediana horaria de vela / tamano tiene que caer a menos del 2 % de un factor posible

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
    sin: tuple = ()  # tramos (desde, hasta) de esa ventana que trae otro fichero mas fino (el diario)
    raiz: Path | None = None  # carpeta de la que cuelga rel; None = la que diga quien lee

    def ventanas(self) -> list[tuple[dt.datetime, dt.datetime]]:
        """La ventana del fichero menos lo que trae otro."""
        sal, a = [], self.desde
        for d, h in sorted(self.sin):
            if d > a:
                sal.append((a, d))
            a = max(a, h)
        return sal + ([(a, self.hasta)] if a < self.hasta else [])


@dataclass
class Estadistica:
    filas: int = 0
    duplicados: int = 0  # filas con un id ya visto en el fichero: no se cuentan
    repetidos_dia: dict = field(default_factory=dict)  # dia UTC -> filas repetidas que se quitaron
    dobles_lado: int = 0  # OKX antiguo: cada operacion aparece una vez como BUY y otra como SELL
    fuera_de_ventana: int = 0
    resolucion: str = ''  # 'us', 'ms', '100us' o '1s' (Bybit 2021-12..2022-12)
    unidad_tiempo: set = field(default_factory=set)
    huecos_id: int = 0  # ids que faltan dentro del fichero (Binance y OKX)
    tramos: list = field(default_factory=list)  # [primer id, ultimo id, t_us del primero, t_us del ultimo] seguidos
    dudosos: set = field(default_factory=set)  # minutos con algun tamano corregido (TAMANOS_CON_FACTOR)
    unidad: str = ''  # OKX perpetuo: 'contratos' o 'base', y con que prueba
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


def ficheros(rels, bolsa: str, mercado: str, simbolo: str, complemento: Path | None = None,
             rels_complemento=()) -> list[Fichero]:
    """Los ficheros de rels (rutas del manifiesto) que son de esa serie, con su ventana, en orden.

    complemento: otra carpeta con la misma forma; un fichero suyo sustituye al del mismo nombre. Un diario manda
    en su dia sobre el mensual que lo contiene: el mensual de Binance pierde o repite dias enteros."""
    pre = f'{CARPETAS[(bolsa, mercado)]}/{simbolo}USDT/'
    de = {r: None for r in rels if r.startswith(pre)}
    de.update((r, complemento) for r in rels_complemento if r.startswith(pre))
    sal = [Fichero(bolsa, mercado, simbolo, r, *ventana(bolsa, r), raiz=c) for r, c in de.items()]
    dias = [f for f in sal if f.hasta - f.desde <= dt.timedelta(days=1)]
    for i, f in enumerate(sal):
        if f.hasta - f.desde > dt.timedelta(days=1):
            sal[i] = replace(f, sin=tuple((d.desde, d.hasta) for d in dias if f.desde <= d.desde < f.hasta))
    return sorted(sal, key=lambda f: f.desde)


class Vistos:
    """Ids ya leidos, como tramos seguidos [primero, ultimo] con el instante de sus dos extremos."""

    def __init__(self):
        self.t = np.zeros((0, 4), np.int64)

    def nuevos(self, ids: np.ndarray, t_us: np.ndarray) -> np.ndarray:
        """Mascara de las filas cuyo id aparece por primera vez; las apunta."""
        n = len(ids)
        if n and (n == 1 or (np.diff(ids) > 0).all()):  # camino rapido: lote en orden
            u, pos = ids, np.arange(n)
        else:
            u, pos = np.unique(ids, return_index=True)
        k = np.searchsorted(self.t[:, 0], u, side='right') - 1
        ya = (k >= 0) & (u <= self.t[k, 1]) if len(self.t) else np.zeros(len(u), bool)
        m = np.zeros(n, bool)
        m[pos[~ya]] = True
        u, pos = u[~ya], pos[~ya]
        if len(u):
            corte = np.flatnonzero(np.diff(u) != 1)
            a, b = np.r_[0, corte + 1], np.r_[corte, len(u) - 1]
            self.t = une_tramos(np.concatenate([self.t, np.stack([u[a], u[b], t_us[pos[a]], t_us[pos[b]]], 1)]))
        return m


def une_tramos(t: np.ndarray) -> np.ndarray:
    """Tramos de ids en orden, juntando los que se tocan (o se pisan: ficheros con ids que vuelven a empezar)."""
    if len(t) < 2:
        return t
    t = t[np.argsort(t[:, 0], kind='stable')]
    tope = np.maximum.accumulate(t[:, 1])
    corte = np.flatnonzero(t[1:, 0] > tope[:-1] + 1)
    a, b = np.r_[0, corte + 1], np.r_[corte, len(t) - 1]
    ultimo = np.array([i + int(np.argmax(t[i:j + 1, 1])) for i, j in zip(a, b, strict=True)])
    return np.stack([t[a, 0], t[ultimo, 1], t[a, 2], t[ultimo, 3]], 1)


def faltan(tramos: np.ndarray) -> list[tuple[int, int, int]]:
    """(instante del ultimo id antes, instante del primero despues, cuantos ids faltan), por cada salto."""
    return [(int(min(a[3], b[2])), int(max(a[3], b[2])), int(b[0] - a[1] - 1))
            for a, b in zip(tramos[:-1], tramos[1:], strict=True)]


def _anota(est: Estadistica, t_us: np.ndarray, unicos: np.ndarray):
    """Cuenta por dia las filas repetidas que se quitan."""
    if unicos.all():
        return
    for d, k in zip(*np.unique(t_us[~unicos] // 86_400_000_000, return_counts=True), strict=True):
        dia = str(np.datetime64(int(d), 'D'))
        est.repetidos_dia[dia] = est.repetidos_dia.get(dia, 0) + int(k)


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
    vistos = Vistos()
    factores = TAMANOS_CON_FACTOR.get(Path(f.rel).name, [])
    orden0 = 0
    for b in lector:
        ids = b.column('agg_trade_id').to_numpy()
        if len(ids) == 0:
            continue
        t_us, uni = _a_us(b.column('transact_time').to_numpy())
        est.unidad_tiempo |= uni
        # repetido = id YA VISTO, no «id que baja»: SOL 2023-11 y 2023-12 traen dos tramos intercalados sin repetir nada
        unicos = vistos.nuevos(ids, t_us)
        if not unicos.all():
            est.duplicados += int((~unicos).sum())
            _anota(est, t_us, unicos)
            b, ids, t_us = b.filter(pa.array(unicos)), ids[unicos], t_us[unicos]
            if len(ids) == 0:
                continue
        # is_buyer_maker = true: el comprador ponia la orden en el libro -> la agresora es la VENTA
        compra = pc.invert(b.column('is_buyer_maker'))
        partes = (b.column('last_trade_id').to_numpy() - b.column('first_trade_id').to_numpy() + 1)
        n = len(ids)
        base = b.column('quantity').to_numpy()
        for id0, id1, factor in factores:
            con_factor = (ids >= id0) & (ids <= id1)
            base = np.where(con_factor, base / factor, base)
            est.dudosos |= set((t_us[con_factor] // 60_000_000).tolist())
        yield _lote(t_us, b.column('price').to_numpy(), base, compra, partes, np.arange(orden0, orden0 + n))
        orden0 += n
    est.tramos = vistos.t.tolist()
    est.huecos_id = sum(x[2] for x in faltan(vistos.t))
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


def _unidad_okx(simbolo: str, t_us: np.ndarray, tam: np.ndarray, vela) -> tuple[float | None, str]:
    """Factor de tamano a moneda base de UN fichero del perpetuo, y su prueba.

    La vela horaria publicada trae el volumen en moneda base: la mediana de vela / tamano de las horas del fichero
    dice si venia en contratos o ya en base (el fichero de 2022-07-22 venia en base). Sin vela, vale el valor del
    contrato y se dice; con vela que no casa con ninguna de las dos unidades, no hay factor (el fichero no entra)."""
    valor = OKX_VALOR_CONTRATO[simbolo]
    if vela is None:
        return valor, 'contratos (sin vela que lo pruebe)'
    t_v, seg, base_v = vela
    hora = seg == 3600
    t_v, base_v = t_v[hora], base_v[hora]
    h, i = np.unique(t_us // 3_600_000_000, return_inverse=True)
    suma = np.bincount(i, weights=tam)
    _, a, b = np.intersect1d(h, t_v // 3_600_000_000, return_indices=True)
    a, b = a[(base_v[b] > 0) & (suma[a] > 0)], b[(base_v[b] > 0) & (suma[a] > 0)]
    if not len(a):
        return valor, 'contratos (sin vela que lo pruebe)'
    razon = float(np.median(base_v[b] / suma[a]))
    for factor, nombre in ((valor, 'contratos'), (1.0, 'base')):
        if abs(razon / factor - 1) < TOLERANCIA_UNIDAD:
            return factor, f'{nombre} (vela / tamano = {razon:.6g} en {len(a)} h)'
    return None, f'desconocida (vela / tamano = {razon:.6g} en {len(a)} h)'


def _diario(f: Fichero, ruta: Path, est: Estadistica, bloque: int, vela=None):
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
    if f.bolsa == 'okx' and n and pa.types.is_integer(ids.type):
        vistos = Vistos()
        vistos.nuevos(ids.to_numpy(), t_us)
        est.tramos = vistos.t.tolist()
        est.huecos_id = sum(x[2] for x in faltan(vistos.t))
    if f.bolsa == 'okx' and f.mercado == 'perpetuo' and n:
        factor, est.unidad = _unidad_okx(f.simbolo, t_us[unicos], base[unicos], vela)
        if factor is None:
            return
        base = base * factor
    if f.bolsa == 'okx' and n and repetidos * 2 >= n * 0.9:
        # epoca antigua: cada id dos veces, BUY y SELL con el mismo tamano: el agresor no se sabe
        est.dobles_lado = repetidos
        compra_arr = pa.nulls(int(unicos.sum()), pa.bool_())
    else:
        est.duplicados = repetidos
        _anota(est, t_us, unicos)
        compra_arr = pa.array(compra_np[unicos])
    t_us, precio, base = t_us[unicos], precio[unicos], base[unicos]
    idx = _ordena(t_us)
    compra_arr = compra_arr.take(pa.array(idx))
    yield _lote(t_us[idx], precio[idx], base[idx], compra_arr, np.ones(len(idx), np.int64),
                np.arange(len(idx)))


def lee(f: Fichero, raiz: Path = HISTORIA, bloque: int = 64 << 20, est: Estadistica | None = None, vela=None):
    """Lotes normalizados del fichero, SOLO los de su ventana [desde, hasta) menos lo que trae otro. Rellena est.
    vela: (t_us, seg, base) de las velas publicadas; solo la usa el perpetuo de OKX, para probar su unidad."""
    est = est if est is not None else Estadistica()
    ruta = (f.raiz or raiz) / f.rel
    lotes = _binance(f, ruta, est, bloque) if f.bolsa == 'binance' else _diario(f, ruta, est, bloque, vela)
    d0 = int(f.desde.timestamp() * 1e6)
    d1 = int(f.hasta.timestamp() * 1e6)
    sin = [(int(a.timestamp() * 1e6), int(b.timestamp() * 1e6)) for a, b in f.sin]
    for b in lotes:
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
        for a, h in sin:
            t = b.column('t_us')
            b = b.filter(pc.or_(pc.less(t, a), pc.greater_equal(t, h)))
        if b.num_rows:  # un lote entero puede caer en el dia que trae otro fichero
            yield b


def leer_operaciones(bolsa: str, mercado: str, simbolo: str, desde: dt.datetime, hasta: dt.datetime,
                     raiz: Path = HISTORIA, rels=None, vela=None):
    """Operaciones originales (una fila por ejecucion o aggTrade) de [desde, hasta), ordenadas por
    tiempo. Abre SOLO los ficheros cuya ventana toca el tramo. Devuelve un DataFrame con ts (UTC),
    t_us, precio, base, usd, compra (nulo si la fuente no da el lado), partes y fichero.
    vela: como en lee; sin ella, el tamano del perpetuo de OKX se toma siempre como contratos."""
    import pandas as pd

    if rels is None:
        rels = [line.split('\t')[0] for line in (raiz / '_manifiesto.tsv').read_text().splitlines()]
    trozos = []
    a, b = int(desde.timestamp() * 1e6), int(hasta.timestamp() * 1e6)
    for f in ficheros(rels, bolsa, mercado, simbolo):
        if f.hasta <= desde or f.desde >= hasta:
            continue
        for lote in lee(f, raiz, vela=vela):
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
