"""C3 y C4: velas de 1 min y 1 h, operaciones grandes e histograma de tamanos, por bolsa, mercado,
simbolo y mes, en Parquet. Una tarea = (bolsa, mercado, simbolo, mes); reanudable por marca _hecho.

Reglas (detalle en ESQUEMA.md):
- ts = inicio del intervalo (UTC); conocido_ts = ts + duracion: todo valor de la fila se conocia ya
  entonces (el OI de 5 min va en la fila del minuto en que cierra su cubo; el funding, en la del pago).
- cobertura = 1 si el minuto cae en la ventana de un fichero VERIFICADO y ese fichero lo trae; si no, 0 y todo
  nulo (hueco). Un minuto cubierto sin operaciones es volumen 0 y n 0, con precios nulos (no hubo precio).
- Un fichero verificado puede venir incompleto: lo dicen los saltos de sus ids y las velas publicadas (_nulos).
- Antes de la primera operacion de la serie no hay filas. Un OI <= 0 es un fallo de la fuente: nulo (limpia_oi, episodios_oi).
- Un mes con menos del 90 % de sus horas completas no lleva filas en histograma ni en grandes (MIN_HORAS).
- Lado agresor desconocido (OKX con cada operacion como BUY y SELL): compra y venta nulas.
"""

from __future__ import annotations

import argparse
import datetime as dt
import gzip
import io
import json
import os
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from investigacion.historia import fuentes as F
from investigacion.historia.velas import lee_velas
from investigacion.historia.verificar import validos, verifica

UMBRAL_GRANDE_USD = 50_000
CUBOS_POR_DECADA = 20  # histograma: cubo = floor(log10(usd) * 20), ~12 % de ancho
US_MIN = 60_000_000
TOLERANCIA = 0.005  # lo que puede faltarle a un minuto dudoso frente a su vela para seguir siendo bueno
OI_VENTANA_US = 30 * US_MIN  # Bybit: tras un OI <= 0, cuanto dura la sospecha
OI_SALTO = 0.10  # cuanto puede separarse una lectura de la buena anterior
OI_EPISODIO_US = 60 * US_MIN  # Binance: dos rupturas a esta distancia o menos son del mismo episodio
MIN_HORAS = 0.90  # con menos parte de horas completas, el mes no lleva histograma ni grandes (meses_sin_dato.tsv)


def _mes(mes: str) -> tuple[dt.datetime, dt.datetime]:
    a, m = map(int, mes.split('-'))
    return dt.datetime(a, m, 1, tzinfo=F.UTC), dt.datetime(a + m // 12, m % 12 + 1, 1, tzinfo=F.UTC)


def _us(x: dt.datetime) -> int:
    return int(x.timestamp()) * 1_000_000


class Acumulador:
    """Agregados parciales por lote; se combinan al final (los lotes no se solapan en el tiempo)."""

    def __init__(self):
        self.con = duckdb.connect(config={'threads': 1, 'memory_limit': '2GB'})
        self.minutos, self.grandes, self.hist = [], [], []
        self.resto = None  # filas del ultimo ms de un lote: su grupo puede seguir en el siguiente

    def _q(self, sql: str, tabla: pa.Table) -> pa.Table:
        self.con.register('lote', tabla)
        try:
            return self.con.sql(sql).to_arrow_table()
        finally:
            self.con.unregister('lote')

    def lote(self, b: pa.RecordBatch, nfich: int, grupos: bool):
        t = pa.Table.from_batches([b])
        clave = f'({nfich}::BIGINT << 40) + orden'
        self.minutos.append(self._q(f"""
            SELECT t_us // {US_MIN} AS m, arg_min(precio, {clave}) ap, min({clave}) k0,
              arg_max(precio, {clave}) ci, max({clave}) k1, max(precio) hi, min(precio) lo,
              sum(base) vb, sum(usd) vu, sum(base) FILTER (compra) cb, sum(usd) FILTER (compra) cu,
              sum(base) FILTER (NOT compra) sb, sum(usd) FILTER (NOT compra) su,
              count(*) n, sum(partes)::BIGINT np, count(*) FILTER (compra IS NULL) nx
            FROM lote GROUP BY m""", t))
        self.grandes.append(self._q(f"""
            SELECT 'ejecucion' tipo, t_us // 1000 ts_ms, compra, base, usd, partes
            FROM lote WHERE usd >= {UMBRAL_GRANDE_USD}""", t))
        self.hist.append(self._q(self._sql_hist('ejecucion'), t))
        if grupos:
            if self.resto is not None:
                t = pa.concat_tables([self.resto, t])
            ultimo = t.column('t_us')[-1].as_py() // 1000
            corte = self._q(f'SELECT * FROM lote WHERE t_us // 1000 = {ultimo}', t)
            t = self._q(f'SELECT * FROM lote WHERE t_us // 1000 <> {ultimo}', t)
            self.resto = corte
            self._grupos(t)

    def cierra_fichero(self):
        if self.resto is not None and self.resto.num_rows:
            self._grupos(self.resto)
        self.resto = None

    @staticmethod
    def _sql_hist(tipo: str) -> str:
        return f"""SELECT t_us // 3600000000 AS h, compra, '{tipo}' tipo,
            floor(log10(usd) * {CUBOS_POR_DECADA})::INTEGER cubo, count(*) n, sum(usd) usd
            FROM lote WHERE usd > 0 AND compra IS NOT NULL GROUP BY ALL"""

    def _grupos(self, t: pa.Table):
        if not t.num_rows:
            return
        g = self._q("""SELECT (t_us // 1000) * 1000 AS t_us, compra, sum(base) base, sum(usd) usd,
                sum(partes)::BIGINT partes FROM lote WHERE compra IS NOT NULL GROUP BY 1, 2""", t)
        self.hist.append(self._q(self._sql_hist('grupo_1ms'), g))
        self.grandes.append(self._q(f"""SELECT 'grupo_1ms' tipo, t_us // 1000 ts_ms, compra, base, usd,
            partes FROM lote WHERE usd >= {UMBRAL_GRANDE_USD}""", g))


def _concat(tablas):
    tablas = [t for t in tablas if t.num_rows]
    return pa.concat_tables(tablas) if tablas else None


def _lee_csv_zip(ruta: Path, vacias: list | None = None) -> pa.Table | None:
    """La tabla del fichero; None si esta vacio (sin una sola linea), que se anota en vacias."""
    import pyarrow.csv as pcsv
    if ruta.suffix == '.zip':
        z = zipfile.ZipFile(ruta)
        datos = z.open(z.namelist()[0]).read()
    elif ruta.suffix == '.gz':
        datos = gzip.decompress(ruta.read_bytes())
    else:
        datos = ruta.read_bytes()
    if not datos.strip():
        if vacias is not None:
            vacias.append(str(ruta))
        return None
    return pcsv.read_csv(io.BytesIO(datos))


def limpia_oi(t: pa.Table | None) -> tuple[pa.Table | None, list[int], list[int]]:
    """Bybit: quita las lecturas de OI <= 0 y, en los 30 minutos siguientes (incluidos), las que se separan mas de un 10 %
    del ultimo OI valido (la fuente vuelve a medias). Devuelve la tabla y los instantes de unas y otras."""
    if t is None or not t.num_rows:
        return t, [], []
    t = t.sort_by('t_us')
    ts, oi = t.column('t_us').to_pylist(), t.column('oi_base').to_pylist()
    ceros, parciales, queda = [], [], []
    ultimo, hasta = None, None
    for x, v in zip(ts, oi, strict=True):
        bueno = False
        if v is None or v <= 0:
            ceros.append(x)
            hasta = x + OI_VENTANA_US
        elif hasta is not None and x <= hasta and ultimo is not None and abs(v / ultimo - 1) > OI_SALTO:
            parciales.append(x)
        else:
            bueno, ultimo = True, v
        queda.append(bueno)
    return t.filter(pa.array(queda)), ceros, parciales


def episodios_oi(t: pa.Table | None) -> tuple[pa.Table | None, list[int], list[int]]:
    """Como limpia_oi, con la regla de Binance: su fuente oscila entre dos niveles antes y despues de los ceros.

    Ruptura = lectura <= 0, o salto de mas de un 10 % entre dos lecturas > 0 seguidas (los ceros de en medio no cuentan).
    Las que se llevan 60 minutos o menos (incluidos) son un episodio. Si en el hay un salto Y ademas un cero o un salto de
    vuelta (en sentido contrario), se quita entero, de la primera ruptura a la ultima; si la ultima es un salto, la lectura
    en la que cae ya es la de despues y se queda. Ceros sueltos: solo los ceros. Un salto en un solo sentido se queda."""
    if t is None or not t.num_rows:
        return t, [], []
    t = t.sort_by('t_us')
    ts, oi = t.column('t_us').to_pylist(), t.column('oi_base').to_pylist()
    episodios, previa = [], None  # episodio: [(posicion, 0 = cero, 1 = sube, -1 = baja)]
    for i, v in enumerate(oi):
        if v is None or v <= 0:
            tipo = 0
        else:
            razon = v / previa if previa is not None else 1.0
            previa = v
            if abs(razon - 1) <= OI_SALTO:
                continue
            tipo = 1 if razon > 1 else -1
        if episodios and ts[i] - ts[episodios[-1][-1][0]] <= OI_EPISODIO_US:
            episodios[-1].append((i, tipo))
        else:
            episodios.append([(i, tipo)])
    fuera = {i for i, v in enumerate(oi) if v is None or v <= 0}
    ceros = [ts[i] for i in sorted(fuera)]
    for e in episodios:
        tipos = {tipo for _, tipo in e}
        if tipos & {1, -1} and len(tipos) > 1:
            fuera.update(range(e[0][0], e[-1][0] + (e[-1][1] == 0)))
    parciales = [ts[i] for i in sorted(fuera) if oi[i] is not None and oi[i] > 0]
    return t.filter(pa.array([i not in fuera for i in range(len(oi))])), ceros, parciales


def externos(bolsa, mercado, simbolo, m0, m1, externo: Path | None, liquidaciones: Path | None,
             vacias: list | None = None):
    """OI, funding y liquidaciones del mes, como tablas (t_us, valores...) para colocar en las velas.
    Un fichero vacio (el proveedor de liquidaciones da gz sin nada para Bybit 2020) no es error: no aporta datos y va a vacias."""
    oi = fu = liq = None
    dias_liq = []
    if mercado != 'perpetuo' or externo is None:
        return oi, fu, liq, dias_liq
    par = f'{simbolo}USDT'
    if bolsa == 'binance':
        trozos = []
        d = m0 - dt.timedelta(days=1)  # la vispera y el dia siguiente: un episodio de OI puede cruzar el cambio de mes
        while d <= m1:
            p = externo / 'binance-vision' / 'metrics' / f'{par}-metrics-{d:%Y-%m-%d}.zip'
            if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None:
                trozos.append(t.select(['create_time', 'sum_open_interest',
                                                      'sum_open_interest_value']))
            d += dt.timedelta(days=1)
        if trozos:
            t = pa.concat_tables(trozos, promote_options='permissive')  # noqa: F841 (duckdb lo lee por nombre)
            # el fichero repite filas con la misma create_time: una por instante
            oi = duckdb.sql("""SELECT epoch_us(create_time::TIMESTAMP) t_us, any_value(sum_open_interest::DOUBLE)
                oi_base, nullif(greatest(any_value(sum_open_interest_value::DOUBLE), 0), 0) oi_usd FROM t GROUP BY 1""").to_arrow_table()
        # el pago de las 00:00 del dia 1 cierra el ultimo minuto del mes anterior: se lee tambien el siguiente
        ps = [externo / 'binance-vision' / 'funding' / f'{par}-fundingRate-{x:%Y-%m}.zip' for x in (m0, m1)]
        trozos = [t for p in ps if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None]
        if trozos:
            t = pa.concat_tables(trozos, promote_options='permissive')  # noqa: F841
            fu = duckdb.sql('SELECT DISTINCT calc_time * 1000 t_us, last_funding_rate::DOUBLE tasa FROM t').to_arrow_table()
    elif bolsa == 'bybit':
        p = externo / 'oficiales' / f'bybit_oi_5min_{par}.csv'
        if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None:
            oi = duckdb.sql('SELECT DISTINCT ts_ms * 1000 t_us, open_interest::DOUBLE oi_base, '
                            'NULL::DOUBLE oi_usd FROM t').to_arrow_table()
        p = externo / 'oficiales' / f'bybit_funding_{par}.csv'
        if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None:
            fu = duckdb.sql('SELECT DISTINCT ts_ms * 1000 t_us, funding_rate::DOUBLE tasa FROM t').to_arrow_table()
    if liquidaciones is not None and bolsa in ('binance', 'bybit'):
        nombre = 'binance-futures' if bolsa == 'binance' else 'bybit'
        p = liquidaciones / f'{nombre}_liquidations_{m0:%Y_%m}_01_{par}.csv.gz'
        if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None:
            # side = lado de la orden forzada: 'sell' liquida un LARGO, 'buy' un CORTO
            liq = duckdb.sql("""SELECT timestamp::BIGINT t_us, side, price::DOUBLE * amount::DOUBLE usd
                FROM t""").to_arrow_table()
            dias_liq.append(m0)
    return oi, fu, liq, dias_liq


SQL_1M = """
WITH g AS (
  SELECT range AS t_us FROM range({g0}, {g1}, {us_min})
), cub AS (
  SELECT g.t_us, max(CASE WHEN v.d IS NULL OR nu.m IS NOT NULL THEN 0 ELSE 1 END)::TINYINT cobertura
  FROM g LEFT JOIN ventanas v ON g.t_us >= v.d AND g.t_us < v.h
  LEFT JOIN nulos nu ON nu.m * {us_min} = g.t_us GROUP BY g.t_us
), p AS (
  SELECT m, arg_min(ap, k0) ap, arg_max(ci, k1) ci, max(hi) hi, min(lo) lo, sum(vb) vb, sum(vu) vu,
    sum(cb) cb, sum(cu) cu, sum(sb) sb, sum(su) su, sum(n)::BIGINT n, sum(np)::BIGINT np, sum(nx)::BIGINT nx
  FROM parciales GROUP BY m
), oi AS (  -- el cubo de 5 min que empieza en t se conoce al cerrar (t + 5 min): fila t + 4 min
  SELECT t_us + 4 * {us_min} AS fila, oi_base, oi_usd, t_us AS oi_t FROM oi_t
), fu AS (  -- pago en el instante T: fila del minuto que cierra en T o despues
  SELECT (ceil(t_us / {us_min}) * {us_min} - {us_min})::BIGINT AS fila, tasa, t_us AS fu_t FROM fu_t
), lq AS (
  SELECT (t_us // {us_min}) * {us_min} AS fila,
    sum(usd) FILTER (side = 'sell') largos, sum(usd) FILTER (side = 'buy') cortos, count(*) n
  FROM liq_t GROUP BY 1
)
SELECT make_timestamptz(c.t_us) AS ts, make_timestamptz(c.t_us + {us_min}) AS conocido_ts,
  CASE WHEN c.cobertura = 1 THEN p.ap END apertura, CASE WHEN c.cobertura = 1 THEN p.hi END maximo,
  CASE WHEN c.cobertura = 1 THEN p.lo END minimo, CASE WHEN c.cobertura = 1 THEN p.ci END cierre,
  CASE WHEN c.cobertura = 1 THEN coalesce(p.vb, 0) END volumen_base,
  CASE WHEN c.cobertura = 1 THEN coalesce(p.vu, 0) END volumen_usd,
  CASE WHEN c.cobertura = 1 AND coalesce(p.nx, 0) = 0 THEN coalesce(p.cb, 0) END compra_base,
  CASE WHEN c.cobertura = 1 AND coalesce(p.nx, 0) = 0 THEN coalesce(p.cu, 0) END compra_usd,
  CASE WHEN c.cobertura = 1 AND coalesce(p.nx, 0) = 0 THEN coalesce(p.sb, 0) END venta_base,
  CASE WHEN c.cobertura = 1 AND coalesce(p.nx, 0) = 0 THEN coalesce(p.su, 0) END venta_usd,
  CASE WHEN c.cobertura = 1 THEN coalesce(p.n, 0) END n_operaciones,
  CASE WHEN c.cobertura = 1 THEN coalesce(p.np, 0) END n_partes,
  c.cobertura,
  oi.oi_base, oi.oi_usd, make_timestamptz(oi.oi_t) oi_ts,
  fu.tasa funding_tasa, make_timestamptz(fu.fu_t) funding_ts,
  CASE WHEN cl.d IS NOT NULL THEN coalesce(lq.largos, 0) END liq_largos_usd,
  CASE WHEN cl.d IS NOT NULL THEN coalesce(lq.cortos, 0) END liq_cortos_usd,
  CASE WHEN cl.d IS NOT NULL THEN coalesce(lq.n, 0) END n_liq,
  (cl.d IS NOT NULL)::TINYINT cobertura_liq
FROM cub c
LEFT JOIN p ON p.m * {us_min} = c.t_us
LEFT JOIN oi ON oi.fila = c.t_us
LEFT JOIN fu ON fu.fila = c.t_us
LEFT JOIN lq ON lq.fila = c.t_us
LEFT JOIN dias_liq cl ON c.t_us >= cl.d AND c.t_us < cl.d + 86400000000
ORDER BY c.t_us
"""

# una hora con algun minuto hueco no da cifras de operaciones (completa = false): NULL, nunca NaN
_CIFRAS_1H = ['apertura', 'maximo', 'minimo', 'cierre', 'volumen_base', 'volumen_usd', 'compra_base',
              'compra_usd', 'venta_base', 'venta_usd', 'n_operaciones', 'n_partes']
SQL_1H = 'SELECT * EXCLUDE (completa) REPLACE ({}) FROM ({}) ORDER BY ts'.format(
    ', '.join(f'CASE WHEN completa THEN {c} END AS {c}' for c in _CIFRAS_1H), """
SELECT time_bucket(INTERVAL 1 hour, ts) AS ts, time_bucket(INTERVAL 1 hour, ts) + INTERVAL 1 hour AS conocido_ts,
  avg(cobertura) AS cobertura, min(cobertura) = 1 AS completa,
  arg_min(apertura, ts) FILTER (apertura IS NOT NULL) apertura, max(maximo) maximo, min(minimo) minimo,
  arg_max(cierre, ts) FILTER (cierre IS NOT NULL) cierre,
  sum(volumen_base) volumen_base, sum(volumen_usd) volumen_usd,
  CASE WHEN count(compra_base) = count(*) THEN sum(compra_base) END compra_base,
  CASE WHEN count(compra_usd) = count(*) THEN sum(compra_usd) END compra_usd,
  CASE WHEN count(venta_base) = count(*) THEN sum(venta_base) END venta_base,
  CASE WHEN count(venta_usd) = count(*) THEN sum(venta_usd) END venta_usd,
  sum(n_operaciones) n_operaciones, sum(n_partes) n_partes,
  arg_max(oi_base, ts) FILTER (oi_base IS NOT NULL) oi_base,
  arg_max(oi_usd, ts) FILTER (oi_base IS NOT NULL) oi_usd,
  arg_max(oi_ts, ts) FILTER (oi_base IS NOT NULL) oi_ts,
  arg_max(funding_tasa, ts) FILTER (funding_tasa IS NOT NULL) funding_tasa,
  arg_max(funding_ts, ts) FILTER (funding_tasa IS NOT NULL) funding_ts,
  CASE WHEN min(cobertura_liq) = 1 THEN sum(liq_largos_usd) END liq_largos_usd,
  CASE WHEN min(cobertura_liq) = 1 THEN sum(liq_cortos_usd) END liq_cortos_usd,
  CASE WHEN min(cobertura_liq) = 1 THEN sum(n_liq) END n_liq,
  min(cobertura_liq)::TINYINT cobertura_liq
FROM v1m GROUP BY 1, 2""")
# lado agresor: NULL si la fuente no lo da (no se inventa «venta»)
_LADO = "CASE WHEN compra THEN 'compra' WHEN NOT compra THEN 'venta' END"


def _escribe(tabla: pa.Table, salida: Path, nombre: str, part: str):
    d = salida / nombre / part
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f'.datos.parquet.{os.getpid()}'
    pq.write_table(tabla, tmp, compression='zstd')
    os.replace(tmp, d / 'datos.parquet')


def _vacia(nombre: str, columnas: dict) -> pa.Table:
    return pa.table({k: pa.array([], v) for k, v in columnas.items()})


def _nulos(minutos: np.ndarray, base: np.ndarray, saltos: list, dudosos: set[int], vela, cubierto,
           con_ids: bool = True) -> set[int]:
    """Minutos (n.º desde 1970) que los ficheros cubren de nombre pero no traen enteros.

    minutos, base: lo que hay en la cinta. saltos: (t_us antes, t_us despues, ids que faltan). Los minutos de dentro
    del salto no los trae nadie; los de sus bordes, y los dudosos, valen solo si la vela publicada dice que no les
    falta mas de TOLERANCIA (sin vela, no se sabe: fuera). vela = (t_us, seg, base) o None. Donde la vela tiene
    volumen y la cinta ni una operacion en todo su tramo, tampoco la trae nadie (fuentes sin ids seguidos).
    Y en un dia al que aun asi le falta mas de TOLERANCIA frente a la vela de 1 min O a la de 1 h (tiene que pasar las
    dos: Bybit BTC 2021-02-23 pasaba la de 1 min y le faltaban 854 BTC de la de 1 h), fuera los minutos que no casan con
    su vela de 1 min: al fichero le faltan operaciones sueltas (Bybit 2021-10..12 y spot 2023). Si las horas que quedan
    enteras siguen sin pasar la de 1 h, fuera tambien las que no casan. Sin velas de 1 min del dia no se decide aqui:
    contraste.py lo da por malo y las pide.
    Un dia con MAS volumen que la vela no se toca si se prueba que es la vela la que viene corta: por los ids (con_ids) o,
    sin ellos (Bybit), porque la de 1 h si casa con la cinta. A la de 1 min del perpetuo de Bybit le falta entre un 0,5 y un
    1,7 % en 82 dias de 2021-02 a 2021-04 (BTC y ETH), y la de 1 h casa."""
    sal, dudosos = set(), set(dudosos)
    for a, b, _ in saltos:
        a, b = a // US_MIN, b // US_MIN
        dudosos |= {a, b}
        sal.update(range(a + 1, b))
    if vela is None:
        return sal | dudosos
    orden = np.argsort(minutos)
    minutos, base = minutos[orden], base[orden]
    acum = np.r_[0.0, np.cumsum(base)]

    def cinta(m0, m1):
        i, j = np.searchsorted(minutos, m0), np.searchsorted(minutos, m1)
        return j - i, acum[j] - acum[i]
    de = {}
    for t, seg, v in zip(*(x.tolist() for x in vela), strict=True):
        m0, m1 = t // US_MIN, t // US_MIN + seg // 60
        if m1 - m0 == 1 or m0 not in de:
            de[m0, m1 - m0] = v
        if v > 0 and cinta(m0, m1)[0] == 0 and cubierto(m0) and cubierto(m1 - 1):
            sal.update(range(m0, m1))
    por_minuto = dict(zip(minutos.tolist(), base.tolist(), strict=True))
    for m in dudosos - sal:
        tramo = next(((m0, n) for m0, n in ((m, 1), (m // 60 * 60, 60)) if (m0, n) in de), None)
        if tramo is None:
            sal.add(m)
            continue
        m0, n = tramo
        if abs(de[tramo] - cinta(m0, m0 + n)[1]) > TOLERANCIA * por_minuto.get(m, 0.0) + 1e-9 * de[tramo]:
            sal.add(m)
    dias, horas = {}, {}
    for (m, n), v in de.items():
        if n == 1 and m not in sal and cubierto(m):
            dias.setdefault(m // 1440, []).append((m, v, por_minuto.get(m, 0.0)))
        elif n == 60:
            horas.setdefault(m // 1440, []).append((m, v))

    def enteras(d):  # las horas del dia con vela de 1 h y sin ningun minuto fuera: (minuto, vela, cinta)
        return [(m, v, cinta(m, m + 60)[1]) for m, v in horas.get(d, ())
                if not any(k in sal or not cubierto(k) for k in range(m, m + 60))]

    def razon(x):  # cinta / vela; 1 si no hay con que comparar
        v = sum(v for _, v, _ in x)
        return sum(c for _, _, c in x) / v if v > 0 else 1.0

    def falla(minuto, hora):
        de_mas = razon(hora or minuto) > 1 + TOLERANCIA
        return min(razon(minuto), razon(hora)) < 1 - TOLERANCIA or (de_mas and not con_ids)
    for d, x in dias.items():
        if falla(x, enteras(d)):
            sal.update(m for m, v, c in x if abs(c - v) > TOLERANCIA * v)
            if falla([], quedan := enteras(d)):
                sal.update(k for m, v, c in quedan if abs(c - v) > TOLERANCIA * v for k in range(m, m + 60))
    return sal


def tarea(bolsa, mercado, simbolo, mes, raiz: Path, salida: Path, rels, ok: set[str],
          externo: Path | None = None, liquidaciones: Path | None = None, velas: Path | None = None,
          complemento: Path | None = None, rels_complemento=()) -> dict | None:
    """velas: carpeta de velas.py; sin ella no se puede probar la unidad de OKX ni salvar los minutos de borde.
    complemento: carpeta con ficheros que faltan en raiz (los diarios de Binance), ya verificados."""
    t0 = time.time()
    m0, m1 = _mes(mes)
    todos = F.ficheros(rels, bolsa, mercado, simbolo, complemento, rels_complemento)
    if not todos:
        return None
    g0 = max(m0, todos[0].desde)
    g1 = min(m1, F.CORTE_PUBLICO)
    if g0 >= g1:
        return None
    a, b = _us(m0), _us(m1)
    vela = _vela(velas, bolsa, mercado, simbolo, m0) if velas is not None else None
    acc = Acumulador()
    stats, ventanas, tramos, dudosos = {}, [], [], set()
    for i, f in enumerate(todos):
        if f.hasta <= m0 or f.desde >= m1:
            continue
        if f.rel not in ok:
            stats[f.rel] = {'excluido': 'sin verificar o verificacion fallida'}
            continue
        est = F.Estadistica()
        for lote in F.lee(f, raiz, est=est, vela=vela):
            t = lote.column('t_us').to_numpy()
            if t[0] < a or t[-1] >= b:
                lote = lote.filter(pa.array((t >= a) & (t < b)))
            if lote.num_rows:
                acc.lote(lote, i, grupos=est.resolucion != '1s')
        acc.cierra_fichero()
        stats[f.rel] = {k: (sorted(v) if isinstance(v, set) else v) for k, v in vars(est).items()
                        if k not in ('tramos', 'dudosos')}
        if est.unidad.startswith('desconocida'):
            stats[f.rel]['excluido'] = 'unidad del tamano sin probar'
            continue
        ventanas += [(_us(d), _us(h)) for d, h in f.ventanas()]
        tramos += est.tramos
        dudosos |= est.dudosos

    p = _concat(acc.minutos)
    con_op = p.group_by('m').aggregate([('vb', 'sum')]) if p is not None else None
    minutos = con_op.column('m').to_numpy() if p is not None else np.zeros(0, np.int64)
    if len(minutos) and g0 == todos[0].desde and 'excluido' not in stats[todos[0].rel]:
        # la serie empieza en su primera operacion (o en la primera vela con volumen, si el fichero llega tarde)
        ini = int(minutos.min()) * US_MIN
        if vela is not None:
            antes = (vela[2] > 0) & (vela[0] + vela[1] * 1_000_000 <= ini) & (vela[0] >= _us(g0))
            ini = int(min(ini, vela[0][antes].min())) if antes.any() else ini
        g0 = dt.datetime.fromtimestamp(ini // 1_000_000, F.UTC)
    saltos = F.faltan(F.une_tramos(np.array(tramos, np.int64).reshape(-1, 4)))
    saltos = [x for x in saltos if x[1] >= a and x[0] < b]
    d = [v[0] // US_MIN for v in ventanas], [v[1] // US_MIN for v in ventanas]

    def cubierto(m):
        return any(i <= m < j for i, j in zip(*d, strict=True))
    nulos = _nulos(minutos, con_op.column('vb_sum').to_numpy() if p is not None else np.zeros(0),
                   saltos, dudosos, vela, cubierto, con_ids=bool(tramos))
    nulos = sorted(m for m in nulos if _us(g0) <= m * US_MIN < _us(g1) and cubierto(m))

    con = duckdb.connect(config={'threads': 1, 'memory_limit': '3GB'})  # con dos hilos, el ultimo digito de una suma baila
    con.sql("SET timezone = 'UTC'")
    vac = {'m': pa.int64(), 'ap': pa.float64(), 'k0': pa.int64(), 'ci': pa.float64(), 'k1': pa.int64(),
           'hi': pa.float64(), 'lo': pa.float64(), 'vb': pa.float64(), 'vu': pa.float64(),
           'cb': pa.float64(), 'cu': pa.float64(), 'sb': pa.float64(), 'su': pa.float64(),
           'n': pa.int64(), 'np': pa.int64(), 'nx': pa.int64()}
    con.register('parciales', p or _vacia('p', vac))
    con.register('nulos', pa.table({'m': pa.array(nulos, pa.int64())}))
    con.register('ventanas', pa.table({'d': pa.array([v[0] for v in ventanas], pa.int64()),
                                       'h': pa.array([v[1] for v in ventanas], pa.int64())}))
    vacias = []
    oi, fu, liq, dias = externos(bolsa, mercado, simbolo, m0, m1, externo, liquidaciones, vacias)
    oi, oi_cero, oi_parcial = (episodios_oi if bolsa == 'binance' else limpia_oi)(oi)
    con.register('oi_t', oi if oi is not None else _vacia('oi', {'t_us': pa.int64(), 'oi_base': pa.float64(),
                                                                'oi_usd': pa.float64()}))
    con.register('fu_t', fu if fu is not None else _vacia('fu', {'t_us': pa.int64(), 'tasa': pa.float64()}))
    con.register('liq_t', liq if liq is not None else _vacia('lq', {'t_us': pa.int64(), 'side': pa.string(),
                                                                    'usd': pa.float64()}))
    con.register('dias_liq', pa.table({'d': pa.array([_us(d) for d in dias], pa.int64())}))
    v1m = con.sql(SQL_1M.format(g0=_us(g0), g1=_us(g1), us_min=US_MIN)).to_arrow_table()
    con.register('v1m', v1m)
    v1h = con.sql(SQL_1H).to_arrow_table()

    completas = int(np.sum(v1h.column('cobertura').to_numpy() == 1))
    escaso = completas / v1h.num_rows < MIN_HORAS
    grandes = _concat(acc.grandes) if not escaso else None  # lo que queda son los minutos tranquilos: sesgado, no un mes
    hist = _concat(acc.hist) if not escaso else None
    con.register('gr', grandes if grandes is not None else _vacia('g', {
        'tipo': pa.string(), 'ts_ms': pa.int64(), 'compra': pa.bool_(), 'base': pa.float64(),
        'usd': pa.float64(), 'partes': pa.int64()}))
    grandes = con.sql(f"""SELECT tipo, ts_ms, {_LADO} lado,
        base, usd, partes FROM gr WHERE ts_ms // 60000 NOT IN (SELECT m FROM nulos)
        ORDER BY ts_ms, tipo, lado, usd, base, partes""").to_arrow_table()
    con.register('hi', hist if hist is not None else _vacia('h', {
        'h': pa.int64(), 'compra': pa.bool_(), 'tipo': pa.string(), 'cubo': pa.int32(), 'n': pa.int64(),
        'usd': pa.float64()}))
    hist = con.sql(f"""SELECT make_timestamptz(h * 3600000000) ts,
        make_timestamptz((h + 1) * 3600000000) conocido_ts, tipo,
        {_LADO} lado, cubo,
        pow(10, cubo / {CUBOS_POR_DECADA}) usd_desde, pow(10, (cubo + 1) / {CUBOS_POR_DECADA}) usd_hasta,
        sum(n)::BIGINT n, sum(usd) usd FROM hi
        WHERE h NOT IN (SELECT m // 60 FROM nulos) GROUP BY ALL ORDER BY 1, 3, 4, 5""").to_arrow_table()

    part = f'bolsa={bolsa}/mercado={mercado}/simbolo={simbolo}/mes={mes}'
    _escribe(v1m, salida, 'velas_1m', part)
    _escribe(v1h, salida, 'velas_1h', part)
    _escribe(grandes, salida, 'grandes', part)
    _escribe(hist, salida, 'histograma', part)
    res = {'bolsa': bolsa, 'mercado': mercado, 'simbolo': simbolo, 'mes': mes, 'filas_1m': v1m.num_rows,
           'filas_1h': v1h.num_rows, 'horas_completas': completas, 'sin_histograma_ni_grandes': escaso,
           'grandes': grandes.num_rows,
           'ficheros': stats, 'fuentes_vacias': vacias,
           'desde': f'{g0:%Y-%m-%dT%H:%MZ}', 'saltos_de_id': [[_iso(x), _iso(y), n] for x, y, n in saltos],
           'minutos_sin_dato': _juntos(nulos),
           'oi_no_positivo': [_iso(x) for x in oi_cero if a <= x < b],
           'oi_parcial': [_iso(x) for x in oi_parcial if a <= x < b]}
    hecho = salida / '_hecho' / f'{bolsa}_{mercado}_{simbolo}_{mes}.json'
    hecho.parent.mkdir(parents=True, exist_ok=True)
    hecho.write_text(json.dumps(res, indent=1))  # sin lo que tardo: dos corridas dejan los mismos bytes
    return {**res, 'segundos': round(time.time() - t0, 1)}


def meses_sin_dato(derivados: Path) -> list[tuple[str, str, str, str, int, int]]:
    """(bolsa, mercado, simbolo, mes, horas completas, horas) de los meses que no llevan histograma ni grandes.
    Es la lista que un lector de esas dos tablas tiene que quitar antes de contar nada (ESQUEMA.md)."""
    sal = []
    con = duckdb.connect(config={'threads': 1})
    for p in sorted((derivados / 'velas_1h').glob('*/*/*/*/datos.parquet')):
        n, k = con.execute('SELECT count(*), count(*) FILTER (cobertura = 1) FROM read_parquet(?)', [str(p)]).fetchall()[0]
        if n and k / n < MIN_HORAS:
            sal.append((*(x.split('=', 1)[1] for x in p.parts[-5:-1]), k, n))
    return sal


def _iso(t_us: int) -> str:
    return f'{dt.datetime.fromtimestamp(t_us / 1e6, F.UTC):%Y-%m-%dT%H:%M:%SZ}'


def _juntos(minutos: list[int]) -> list[list[str]]:
    """[primero, ultimo] de cada racha de minutos seguidos."""
    if not minutos:
        return []
    x = np.array(minutos)
    c = np.flatnonzero(np.diff(x) != 1)
    return [[_iso(int(x[i]) * US_MIN), _iso(int(x[j]) * US_MIN)]
            for i, j in zip(np.r_[0, c + 1], np.r_[c, len(x) - 1], strict=True)]


def _vela(velas: Path, bolsa: str, mercado: str, simbolo: str, m0: dt.datetime):
    """(t_us, seg, base) del mes y del anterior (un fichero de OKX empieza a las 16:00Z de la vispera); None si no hay."""
    t = [x for m in (m0 - dt.timedelta(days=1), m0)
         if (x := lee_velas(velas, bolsa, mercado, simbolo, f'{m:%Y-%m}')) is not None]
    if not t:
        return None
    t = pa.concat_tables([x.replace_schema_metadata(None) for x in t])
    return tuple(t.column(c).to_numpy().astype(k) for c, k in (('t_us', np.int64), ('seg', np.int64), ('base', float)))


def meses(desde: str, hasta: str):
    a, m = map(int, desde.split('-'))
    while f'{a}-{m:02d}' <= hasta:
        yield f'{a}-{m:02d}'
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def pedidas(tsv: Path) -> list[tuple[str, str, str, str]]:
    """Los meses de un tsv con cabecera. De dias_no_validos.tsv, solo donde falla la cinta (no la vela)."""
    cab, *filas = (x.split('\t') for x in tsv.read_text().splitlines())
    malas = [f for f in filas if 'culpable' not in cab or f[cab.index('culpable')] == 'cinta']
    return list(dict.fromkeys((f[0], f[1], f[2], f[3][:7]) for f in malas))


def _tarea(args):
    try:
        return tarea(*args)
    except Exception as e:  # una tarea rota no para el lote: queda sin _hecho y se repite al relanzar
        return {'error': repr(e), 'tarea': args[:4]}


def main(argv=None):
    ap = argparse.ArgumentParser(description='velas 1m/1h, grandes e histograma por bolsa/mercado/simbolo/mes')
    ap.add_argument('--raiz', type=Path, default=F.HISTORIA)
    ap.add_argument('--salida', type=Path, required=True)
    ap.add_argument('--control', type=Path, required=True, help='carpeta con verificacion.tsv')
    ap.add_argument('--externo', type=Path, default=None)
    ap.add_argument('--liquidaciones', type=Path, default=None)
    ap.add_argument('--velas', type=Path, default=None, help='carpeta de velas.py (velas publicadas)')
    ap.add_argument('--complemento', type=Path, default=None,
                    help='carpeta con los ficheros que faltan en --raiz (contraste.py --baja-diarios) y su _manifiesto.tsv')
    ap.add_argument('--tareas', type=Path, default=None,
                    help='tsv con bolsa, mercado, simbolo y mes o dia (vale dias_no_validos.tsv): solo esos meses, rehechos')
    ap.add_argument('--desde', default='2020-01')
    ap.add_argument('--hasta', default='2026-11')
    ap.add_argument('--serie', action='append', help='bolsa/mercado (repetible); por omision las seis')
    ap.add_argument('--simbolo', action='append')
    ap.add_argument('--procesos', type=int, default=4)
    ap.add_argument('--rehacer', action='store_true')
    a = ap.parse_args(argv)
    rels = [linea.split('\t')[0] for linea in (a.raiz / '_manifiesto.tsv').read_text().splitlines()]
    ok = validos(a.control)
    rels_c = []
    if a.complemento is not None:
        verifica(a.complemento, a.complemento / '_control', procesos=1)
        rels_c = sorted(validos(a.complemento / '_control'))
        ok = ok | set(rels_c)
    resto = (a.raiz, a.salida, rels, ok, a.externo, a.liquidaciones, a.velas, a.complemento, rels_c)
    series = [tuple(s.split('/')) for s in a.serie] if a.serie else list(F.CARPETAS)
    tareas = []
    if a.tareas is not None:
        tareas = [(*t, *resto) for t in pedidas(a.tareas)]
    for mes in meses(a.desde, a.hasta) if a.tareas is None else ():
        for bolsa, mercado in series:
            for sim in a.simbolo or F.SIMBOLOS:
                if not a.rehacer and (a.salida / '_hecho' / f'{bolsa}_{mercado}_{sim}_{mes}.json').exists():
                    continue
                tareas.append((bolsa, mercado, sim, mes, *resto))
    # las tareas mas pesadas (Binance, meses mensuales enteros) primero para equilibrar
    tareas.sort(key=lambda t: (t[0] != 'binance', t[3]))
    print(f'{time.strftime("%FT%TZ", time.gmtime())} tareas: {len(tareas)}', flush=True)
    errores = 0
    # sin max_tasks_per_child: con 3.13 el pool se cuelga cuando un hijo se retira (90 tareas, 2 procesos)
    with ProcessPoolExecutor(a.procesos) as ex:
        for r in ex.map(_tarea, tareas):
            if r is None:
                continue
            if 'error' in r:
                errores += 1
                print('ERROR', r['tarea'], r['error'], flush=True)
            else:
                print(f'{time.strftime("%FT%TZ", time.gmtime())} {r["bolsa"]}/{r["mercado"]}/{r["simbolo"]}/'
                      f'{r["mes"]} 1m={r["filas_1m"]} grandes={r["grandes"]} {r["segundos"]}s', flush=True)
    return 1 if errores else 0


if __name__ == '__main__':
    sys.exit(main())
