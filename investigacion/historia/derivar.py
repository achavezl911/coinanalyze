"""C3 y C4: velas de 1 min y 1 h, operaciones grandes e histograma de tamanos, por bolsa, mercado,
simbolo y mes, en Parquet. Una tarea = (bolsa, mercado, simbolo, mes); reanudable por marca _hecho.

Reglas (detalle en ESQUEMA.md):
- ts = inicio del intervalo (UTC); conocido_ts = ts + duracion: todo valor de la fila se conocia ya
  entonces (el OI de 5 min va en la fila del minuto en que cierra su cubo; el funding, en la del pago).
- cobertura = 1 si el minuto cae en la ventana de un fichero VERIFICADO; si no, 0 y todo nulo (hueco).
  Un minuto cubierto sin operaciones es volumen 0 y n 0, con precios nulos (no hubo precio).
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
import pyarrow as pa
import pyarrow.parquet as pq

from investigacion.historia import fuentes as F
from investigacion.historia.verificar import validos

UMBRAL_GRANDE_USD = 50_000
CUBOS_POR_DECADA = 20  # histograma: cubo = floor(log10(usd) * 20), ~12 % de ancho
US_MIN = 60_000_000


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
        d = m0
        while d < m1:
            p = externo / 'binance-vision' / 'metrics' / f'{par}-metrics-{d:%Y-%m-%d}.zip'
            if p.exists() and (t := _lee_csv_zip(p, vacias)) is not None:
                trozos.append(t.select(['create_time', 'sum_open_interest',
                                                      'sum_open_interest_value']))
            d += dt.timedelta(days=1)
        if trozos:
            t = pa.concat_tables(trozos, promote_options='permissive')  # noqa: F841 (duckdb lo lee por nombre)
            # el fichero repite filas con la misma create_time: una por instante
            oi = duckdb.sql("""SELECT epoch_us(create_time::TIMESTAMP) t_us, any_value(sum_open_interest::DOUBLE)
                oi_base, any_value(sum_open_interest_value::DOUBLE) oi_usd FROM t GROUP BY 1""").to_arrow_table()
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
  SELECT g.t_us, max(CASE WHEN v.d IS NULL THEN 0 ELSE 1 END)::TINYINT cobertura
  FROM g LEFT JOIN ventanas v ON g.t_us >= v.d AND g.t_us < v.h GROUP BY g.t_us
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


def tarea(bolsa, mercado, simbolo, mes, raiz: Path, salida: Path, rels, ok: set[str],
          externo: Path | None = None, liquidaciones: Path | None = None) -> dict | None:
    t0 = time.time()
    m0, m1 = _mes(mes)
    todos = F.ficheros(rels, bolsa, mercado, simbolo)
    if not todos:
        return None
    g0 = max(m0, todos[0].desde)
    g1 = min(m1, F.CORTE_PUBLICO)
    if g0 >= g1:
        return None
    a, b = _us(m0), _us(m1)
    acc = Acumulador()
    stats, ventanas = {}, []
    for i, f in enumerate(todos):
        if f.hasta <= m0 or f.desde >= m1:
            continue
        if f.rel not in ok:
            stats[f.rel] = {'excluido': 'sin verificar o verificacion fallida'}
            continue
        ventanas.append((_us(f.desde), _us(f.hasta)))
        est = F.Estadistica()
        for lote in F.lee(f, raiz, est=est):
            t = lote.column('t_us').to_numpy()
            if t[0] < a or t[-1] >= b:
                lote = lote.filter(pa.array((t >= a) & (t < b)))
            if lote.num_rows:
                acc.lote(lote, i, grupos=est.resolucion != '1s')
        acc.cierra_fichero()
        stats[f.rel] = {k: (sorted(v) if isinstance(v, set) else v) for k, v in vars(est).items()}

    con = duckdb.connect(config={'threads': 2, 'memory_limit': '3GB'})
    con.sql("SET timezone = 'UTC'")
    vac = {'m': pa.int64(), 'ap': pa.float64(), 'k0': pa.int64(), 'ci': pa.float64(), 'k1': pa.int64(),
           'hi': pa.float64(), 'lo': pa.float64(), 'vb': pa.float64(), 'vu': pa.float64(),
           'cb': pa.float64(), 'cu': pa.float64(), 'sb': pa.float64(), 'su': pa.float64(),
           'n': pa.int64(), 'np': pa.int64(), 'nx': pa.int64()}
    con.register('parciales', _concat(acc.minutos) or _vacia('p', vac))
    con.register('ventanas', pa.table({'d': pa.array([v[0] for v in ventanas], pa.int64()),
                                       'h': pa.array([v[1] for v in ventanas], pa.int64())}))
    vacias = []
    oi, fu, liq, dias = externos(bolsa, mercado, simbolo, m0, m1, externo, liquidaciones, vacias)
    con.register('oi_t', oi if oi is not None else _vacia('oi', {'t_us': pa.int64(), 'oi_base': pa.float64(),
                                                                'oi_usd': pa.float64()}))
    con.register('fu_t', fu if fu is not None else _vacia('fu', {'t_us': pa.int64(), 'tasa': pa.float64()}))
    con.register('liq_t', liq if liq is not None else _vacia('lq', {'t_us': pa.int64(), 'side': pa.string(),
                                                                    'usd': pa.float64()}))
    con.register('dias_liq', pa.table({'d': pa.array([_us(d) for d in dias], pa.int64())}))
    v1m = con.sql(SQL_1M.format(g0=_us(g0), g1=_us(g1), us_min=US_MIN)).to_arrow_table()
    con.register('v1m', v1m)
    v1h = con.sql(SQL_1H).to_arrow_table()

    grandes = _concat(acc.grandes)
    hist = _concat(acc.hist)
    con.register('gr', grandes if grandes is not None else _vacia('g', {
        'tipo': pa.string(), 'ts_ms': pa.int64(), 'compra': pa.bool_(), 'base': pa.float64(),
        'usd': pa.float64(), 'partes': pa.int64()}))
    grandes = con.sql(f"""SELECT tipo, ts_ms, {_LADO} lado,
        base, usd, partes FROM gr ORDER BY ts_ms, tipo, lado""").to_arrow_table()
    con.register('hi', hist if hist is not None else _vacia('h', {
        'h': pa.int64(), 'compra': pa.bool_(), 'tipo': pa.string(), 'cubo': pa.int32(), 'n': pa.int64(),
        'usd': pa.float64()}))
    hist = con.sql(f"""SELECT make_timestamptz(h * 3600000000) ts,
        make_timestamptz((h + 1) * 3600000000) conocido_ts, tipo,
        {_LADO} lado, cubo,
        pow(10, cubo / {CUBOS_POR_DECADA}) usd_desde, pow(10, (cubo + 1) / {CUBOS_POR_DECADA}) usd_hasta,
        sum(n)::BIGINT n, sum(usd) usd FROM hi GROUP BY ALL ORDER BY 1, 3, 4, 5""").to_arrow_table()

    part = f'bolsa={bolsa}/mercado={mercado}/simbolo={simbolo}/mes={mes}'
    _escribe(v1m, salida, 'velas_1m', part)
    _escribe(v1h, salida, 'velas_1h', part)
    _escribe(grandes, salida, 'grandes', part)
    _escribe(hist, salida, 'histograma', part)
    res = {'bolsa': bolsa, 'mercado': mercado, 'simbolo': simbolo, 'mes': mes, 'filas_1m': v1m.num_rows,
           'filas_1h': v1h.num_rows, 'grandes': grandes.num_rows, 'segundos': round(time.time() - t0, 1),
           'ficheros': stats, 'fuentes_vacias': vacias}
    hecho = salida / '_hecho' / f'{bolsa}_{mercado}_{simbolo}_{mes}.json'
    hecho.parent.mkdir(parents=True, exist_ok=True)
    hecho.write_text(json.dumps(res, indent=1))
    return res


def meses(desde: str, hasta: str):
    a, m = map(int, desde.split('-'))
    while f'{a}-{m:02d}' <= hasta:
        yield f'{a}-{m:02d}'
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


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
    ap.add_argument('--desde', default='2020-01')
    ap.add_argument('--hasta', default='2026-11')
    ap.add_argument('--serie', action='append', help='bolsa/mercado (repetible); por omision las seis')
    ap.add_argument('--simbolo', action='append')
    ap.add_argument('--procesos', type=int, default=4)
    ap.add_argument('--rehacer', action='store_true')
    a = ap.parse_args(argv)
    rels = [linea.split('\t')[0] for linea in (a.raiz / '_manifiesto.tsv').read_text().splitlines()]
    ok = validos(a.control)
    series = [tuple(s.split('/')) for s in a.serie] if a.serie else list(F.CARPETAS)
    tareas = []
    for mes in meses(a.desde, a.hasta):
        for bolsa, mercado in series:
            for sim in a.simbolo or F.SIMBOLOS:
                if not a.rehacer and (a.salida / '_hecho' / f'{bolsa}_{mercado}_{sim}_{mes}.json').exists():
                    continue
                tareas.append((bolsa, mercado, sim, mes, a.raiz, a.salida, rels, ok, a.externo, a.liquidaciones))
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
