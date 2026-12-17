"""C2 y C6: informe por serie, inicios reales, liquidaciones propias y contraste de dCVD.

Lee los derivados (velas_1m, _hecho), las velas publicas de 1 min de Binance y el corte de produccion
(que se comprueba antes contra su MANIFIESTO). Escribe TSV en <salida>/_informe/ y un resumen por stdout.
dCVD = 2 x volumen comprador - volumen total, por minuto, en moneda base.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path

import duckdb

from investigacion.historia import fuentes as F
from investigacion.historia.verificar import manifiesto

CORTE = Path('/datos/corte-produccion-20261215')
# inicio declarado por el dueno (brief del 16-12, seccion 1)
DECLARADO = {('binance', 'perpetuo'): '2020-01', ('binance', 'spot'): '2020-01', ('bybit', 'perpetuo'): '2020-03',
             ('bybit', 'spot'): '2022-12', ('okx', 'perpetuo'): '2021-06', ('okx', 'spot'): '2021-06'}
# venue de orderflow_minuto (produccion) para cada serie publica
VENUE = {('binance', 'perpetuo'): 'binance_usdm', ('binance', 'spot'): 'binance_spot',
         ('bybit', 'perpetuo'): 'bybit_linear', ('bybit', 'spot'): 'bybit_spot',
         ('okx', 'perpetuo'): 'okx_swap', ('okx', 'spot'): 'okx_spot'}


def _con(memoria: str = '6GB', temporal: Path | None = None):
    """temporal: donde DuckDB vuelca lo que no cabe en memoria (en /datos, no en /tmp, que es RAM)."""
    conf = {'threads': 4, 'memory_limit': memoria}
    if temporal is not None:
        conf['temp_directory'] = str(temporal)
    con = duckdb.connect(config=conf)
    con.execute("SET timezone = 'UTC'")
    return con


def _tsv(con, sql: str, ruta: Path):
    con.sql(f"COPY ({sql}) TO '{ruta}' (HEADER, DELIMITER '\t')")
    return con.sql(f"SELECT * FROM read_csv('{ruta}', delim = '\t', header = true)")


def comprueba_corte(corte: Path = CORTE) -> dict:
    """Cada tabla del corte: sha256 del csv.gz y numero de filas contra MANIFIESTO.tsv."""
    sal = {}
    con = _con()
    for linea in (corte / 'MANIFIESTO.tsv').read_text().splitlines()[1:]:
        tabla, filas, ts0, ts1, nbytes, sha = linea.split('\t')
        p = corte / f'{tabla}.csv.gz'
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        n = con.execute(f"SELECT count(*) FROM read_csv('{p}', header = true, all_varchar = true)").fetchall()[0][0]
        sal[tabla] = {'sha_ok': h == sha, 'filas_ok': n == int(filas), 'bytes_ok': p.stat().st_size == int(nbytes),
                      'filas': n, 'ts_min': ts0, 'ts_max': ts1}
    return sal


def series(con, v1: Path, inf: Path):
    """Por serie: fechas, cobertura, duplicados, mayor hueco y huecos > 1 h (hueco = cobertura 0).
    Se calcula serie a serie (las ventanas de todas las velas de 1 min juntas no caben en memoria)."""
    hechos, vacias = [], []
    for p in sorted((v1 / '_hecho').glob('*.json')):
        r = json.loads(p.read_text())
        vacias += [(r['bolsa'], r['mercado'], r['simbolo'], r['mes'], f) for f in r.get('fuentes_vacias', [])]
        for rel, e in r['ficheros'].items():
            hechos.append({'bolsa': r['bolsa'], 'mercado': r['mercado'], 'simbolo': r['simbolo'], 'mes': r['mes'],
                           'rel': rel, 'filas': e.get('filas', 0), 'duplicados': e.get('duplicados', 0),
                           'dobles_lado': e.get('dobles_lado', 0), 'fuera': e.get('fuera_de_ventana', 0),
                           'huecos_id': e.get('huecos_id', 0), 'resolucion': e.get('resolucion', ''),
                           'excluido': e.get('excluido', '')})
    import pandas as pd
    fich = pd.DataFrame(hechos)  # noqa: F841 (duckdb lo lee por nombre)
    con.execute("CREATE OR REPLACE TEMP TABLE fich AS SELECT * FROM fich")
    _tsv(con, 'SELECT * FROM fich ORDER BY ALL', inf / 'ficheros.tsv')
    con.register('vac', pd.DataFrame(vacias, columns=['bolsa', 'mercado', 'simbolo', 'mes', 'fichero'], dtype=str))
    _tsv(con, 'SELECT * FROM vac ORDER BY ALL', inf / 'fuentes_vacias.tsv')
    print(f'fuentes vacias (sin datos, no es error): {len(vacias)}', *(' '.join(v) for v in vacias), sep='\n  ')
    claves = sorted(tuple(x.split('=', 1)[1] for x in d.parts[-3:])
                    for d in (v1 / 'velas_1m').glob('bolsa=*/mercado=*/simbolo=*')) or [None]
    for i, k in enumerate(claves):
        filtro = '' if k is None else "WHERE bolsa = '{}' AND mercado = '{}' AND simbolo = '{}'".format(*k)
        con.sql(f"""CREATE OR REPLACE TEMP VIEW m AS SELECT bolsa, mercado, simbolo, ts, cobertura, n_operaciones
            FROM read_parquet('{v1}/velas_1m/*/*/*/*/*.parquet', hive_partitioning = 1) {filtro}""")
        con.execute(('CREATE OR REPLACE TEMP TABLE ser AS ' if i == 0 else 'INSERT INTO ser ') + _SQL_SERIES)
    return _tsv(con, 'SELECT * FROM ser ORDER BY ALL', inf / 'series.tsv')


_SQL_SERIES = """
      WITH h AS (  -- islas de minutos con cobertura 0
        SELECT bolsa, mercado, simbolo, min(ts) desde, max(ts) + INTERVAL 1 minute hasta, count(*) minutos FROM (
          SELECT *, row_number() OVER (PARTITION BY bolsa, mercado, simbolo ORDER BY ts)
                  - row_number() OVER (PARTITION BY bolsa, mercado, simbolo, cobertura ORDER BY ts) isla
          FROM m) WHERE cobertura = 0 GROUP BY bolsa, mercado, simbolo, isla
      ), z AS (  -- rachas sin operaciones dentro de lo cubierto (no son hueco; se informan aparte)
        SELECT bolsa, mercado, simbolo, max(n) racha FROM (
          SELECT bolsa, mercado, simbolo, count(*) n FROM (
            SELECT *, row_number() OVER (PARTITION BY bolsa, mercado, simbolo ORDER BY ts)
                    - row_number() OVER (PARTITION BY bolsa, mercado, simbolo, n_operaciones = 0 ORDER BY ts) isla
            FROM m WHERE cobertura = 1) WHERE n_operaciones = 0 GROUP BY bolsa, mercado, simbolo, isla) GROUP BY ALL
      ), s AS (
        SELECT bolsa, mercado, simbolo, min(ts) FILTER (n_operaciones > 0) primera,
          max(ts) FILTER (n_operaciones > 0) ultima, count(*) minutos, round(100 * avg(cobertura), 3) cobertura_pct
        FROM m GROUP BY ALL
      ), d AS (
        SELECT bolsa, mercado, simbolo, sum(filas) filas_fuente, sum(duplicados) duplicados,
          sum(dobles_lado) dobles_lado, sum(fuera) fuera_de_ventana, sum(huecos_id) ids_que_faltan,
          count(*) FILTER (excluido <> '') ficheros_excluidos,
          string_agg(DISTINCT resolucion, ',' ORDER BY resolucion) resoluciones FROM fich GROUP BY ALL
      )
      SELECT s.*, d.* EXCLUDE (bolsa, mercado, simbolo),
        (SELECT max(minutos) FROM h WHERE h.bolsa = s.bolsa AND h.mercado = s.mercado AND h.simbolo = s.simbolo)
          mayor_hueco_min,
        (SELECT arg_max(desde, minutos) FROM h WHERE h.bolsa = s.bolsa AND h.mercado = s.mercado
          AND h.simbolo = s.simbolo) mayor_hueco_desde,
        (SELECT count(*) FROM h WHERE h.bolsa = s.bolsa AND h.mercado = s.mercado AND h.simbolo = s.simbolo
          AND minutos > 60) huecos_mas_1h,
        coalesce(z.racha, 0) mayor_racha_sin_operaciones_min
      FROM s LEFT JOIN d USING (bolsa, mercado, simbolo) LEFT JOIN z USING (bolsa, mercado, simbolo)"""


def inicios(raiz: Path, externo: Path, inf: Path, con):
    """C2: inicio declarado frente al primer fichero que existe, y los 404 clasificados."""
    rels = [r for r, _, _ in manifiesto(raiz)]
    filas = []
    for bolsa, mercado in F.CARPETAS:
        for sim in F.SIMBOLOS:
            fs = F.ficheros(rels, bolsa, mercado, sim)
            filas.append({'bolsa': bolsa, 'mercado': mercado, 'simbolo': sim, 'declarado': DECLARADO[(bolsa, mercado)],
                          'primer_fichero': fs[0].rel.rsplit('/', 1)[1] if fs else '',
                          'ventana_desde': fs[0].desde.isoformat() if fs else '',
                          'ultimo_fichero_hasta': fs[-1].hasta.isoformat() if fs else '',
                          'ficheros': len(fs)})
    import pandas as pd
    ini = pd.DataFrame(filas)
    con.register('ini', ini)
    _tsv(con, 'SELECT * FROM ini', inf / 'inicios.tsv')
    oi = []
    for sim in F.SIMBOLOS:
        p = externo / 'oficiales' / f'bybit_oi_5min_{sim}USDT.csv'
        if p.exists():
            oi.append(con.execute(f"""SELECT 'bybit' bolsa, '{sim}' simbolo, make_timestamptz(min(ts_ms) * 1000) oi_desde,
                make_timestamptz(max(ts_ms) * 1000) oi_hasta, count(*) filas FROM read_csv('{p}')""").fetchall()[0])
        ms = sorted((externo / 'binance-vision' / 'metrics').glob(f'{sim}USDT-metrics-*.zip'))
        if ms:
            oi.append(('binance', sim, ms[0].name[-14:-4], ms[-1].name[-14:-4], len(ms)))
    return ini, oi


def liquidaciones_propias(con, corte: Path, inf: Path):
    """Inicio real de liquidations_realtime y sus huecos > 1 h por bolsa (todas las monedas juntas)."""
    p = corte / 'liquidations_realtime.csv.gz'
    return _tsv(con, f"""
      WITH l AS (SELECT exchange, ts::TIMESTAMPTZ ts FROM read_csv('{p}', header = true)),
      g AS (SELECT exchange, lag(ts) OVER (PARTITION BY exchange ORDER BY ts) desde, ts hasta FROM l)
      SELECT exchange, desde, hasta, round(epoch(hasta - desde) / 3600, 2) horas FROM g
      WHERE hasta - desde > INTERVAL 1 hour
      UNION ALL SELECT exchange, NULL, min(ts), NULL FROM l GROUP BY exchange
      ORDER BY exchange, desde NULLS FIRST""", inf / 'liquidaciones_propias.tsv')


def _stats(con, sql: str):
    """mediana, P95 y maximo del error absoluto por minuto (base y en % del volumen del minuto)."""
    return con.execute(f"""SELECT count(*) minutos, median(abs(e)) mediana, quantile_cont(abs(e), 0.95) p95, max(abs(e)) maximo,
        median(abs(e) / nullif(v, 0)) * 100 mediana_pct_vol, quantile_cont(abs(e) / nullif(v, 0), 0.95) * 100 p95_pct_vol,
        sum(e) suma_error, sum(abs(v)) volumen FROM ({sql})""").fetchall()[0]


def dcvd(con, v1: Path, externo: Path, corte: Path, inf: Path):
    """(a) velas publicas con taker_buy, (b) aggTrades derivados, (c) produccion en el solape."""
    filas = []
    kl = externo / 'binance-vision' / 'klines'

    def velas(sim, meses):
        """Velas publicas de 1 min del perpetuo (zip mensual o diario; con o sin cabecera) como tabla k."""
        import zipfile

        import pyarrow as pa
        import pyarrow.csv as pcsv
        trozos = []
        for m in meses:
            for z in sorted(kl.glob(f'{sim}USDT-1m-{m}*.zip')):
                with zipfile.ZipFile(z) as zf:
                    crudo = zf.read(zf.namelist()[0])
                t = pcsv.read_csv(io.BytesIO(crudo), read_options=pcsv.ReadOptions(
                    column_names=[f'c{i}' for i in range(12)], skip_rows=0 if crudo[:1].isdigit() else 1),
                    convert_options=pcsv.ConvertOptions(include_columns=['c0', 'c5', 'c8', 'c9'], column_types={
                        'c0': pa.int64(), 'c5': pa.float64(), 'c8': pa.int64(), 'c9': pa.float64()}))
                trozos.append(t)
        if not trozos:
            return False
        con.register('k_crudo', pa.concat_tables(trozos))
        con.execute("""CREATE OR REPLACE TEMP TABLE k AS SELECT DISTINCT make_timestamptz(c0 * 1000) ts,
            c5::DOUBLE v, c9::DOUBLE tb, c8::BIGINT nk FROM k_crudo""")
        return True

    for sim in F.SIMBOLOS:
        base = v1 / 'velas_1m' / 'bolsa=binance' / 'mercado=perpetuo' / f'simbolo={sim}'
        for mes in sorted(p.name[4:] for p in base.glob('mes=*')) if base.exists() else []:
            if not velas(sim, [mes]):
                continue
            con.sql(f"""CREATE OR REPLACE TEMP VIEW a AS SELECT ts, volumen_base v, compra_base cb, n_partes
                FROM read_parquet('{base}/mes={mes}/*.parquet') WHERE cobertura = 1""")
            s = _stats(con, 'SELECT (2 * a.cb - a.v) - (2 * k.tb - k.v) e, k.v FROM a JOIN k USING (ts)')
            # causa: un aggTrade lleva el instante de su primera parte; si sus partes cruzan el minuto, la vela las
            # reparte y el aggTrade no: la diferencia de un minuto se cancela con la del siguiente
            nd = con.execute("""WITH j AS (SELECT a.ts, a.v - k.v dv, a.n_partes - k.nk dn FROM a JOIN k USING (ts)),
                x AS (SELECT *, lead(dv) OVER (ORDER BY ts) dv1 FROM j)
                SELECT count(*) FILTER (dn <> 0), count(*) FILTER (abs(dv) > 1e-6),
                  count(*) FILTER (abs(dv) > 1e-6 AND abs(dv + dv1) < 1e-6) FROM x""").fetchall()[0]
            filas.append(('a_velas_vs_b_aggtrades', 'binance', 'perpetuo', sim, mes, *s,
                          f'minutos con n distinto={nd[0]}; con volumen distinto={nd[1]}, de ellos {nd[2]} '
                          'compensados exactamente por el minuto siguiente'))
    # (c) produccion: ohlcv 1min (perpetuo Binance) desde 08-18 contra las velas publicas y contra los aggTrades
    pc = corte / 'ohlcv.csv.gz'
    for sim in F.SIMBOLOS:
        if not velas(sim, ['2026-08', '2026-09', '2026-10', '2026-11']):
            continue
        con.sql(f"""CREATE OR REPLACE TEMP VIEW p AS SELECT ts::TIMESTAMPTZ ts, volume v, buy_volume bv
            FROM read_csv('{pc}', header = true) WHERE symbol = '{sim}USDT_PERP.A' AND interval = '1min'
            AND ts::TIMESTAMPTZ < TIMESTAMPTZ '2026-11-13'""")
        s = _stats(con, 'SELECT (2 * p.bv - p.v) - (2 * k.tb - k.v) e, k.v FROM p JOIN k USING (ts)')
        nv = con.execute('SELECT count(*) FILTER (abs(p.v - k.v) > 1e-6 * k.v), median(p.v / nullif(k.v, 0)) '
                     'FROM p JOIN k USING (ts)').fetchall()[0]
        filas.append(('c_ohlcv_1min_vs_a_velas', 'binance', 'perpetuo', sim, '2026-08-18..2026-11-12', *s,
                      f'minutos con volumen distinto={nv[0]}; mediana volumen prod/publico={nv[1]}'))
    # (c) orderflow_minuto (por venue) contra los derivados, 2026-11-10 18:00Z .. fin de lo publico
    po = corte / 'orderflow_minuto.csv.gz'
    for (bolsa, mercado), venue in VENUE.items():
        for sim in F.SIMBOLOS:
            b = v1 / 'velas_1m' / f'bolsa={bolsa}' / f'mercado={mercado}' / f'simbolo={sim}' / 'mes=2026-11'
            if not b.exists():
                continue
            s = _stats(con, f"""SELECT (o.compra_base - o.venta_base) - (2 * d.compra_base - d.volumen_base) e,
                    d.volumen_base v FROM read_csv('{po}', header = true) o
                JOIN read_parquet('{b}/*.parquet') d ON d.ts = o.ts::TIMESTAMPTZ
                WHERE o.venue = '{venue}' AND o.symbol = '{sim}' AND d.cobertura = 1 AND d.compra_base IS NOT NULL""")
            r = con.execute(f"""SELECT median((o.compra_base + o.venta_base) / nullif(d.volumen_base, 0)),
                    median((o.compra_usd + o.venta_usd) / nullif(d.volumen_usd, 0)),
                    median((o.compras + o.ventas) / nullif(d.n_operaciones, 0))
                FROM read_csv('{po}', header = true) o JOIN read_parquet('{b}/*.parquet') d ON d.ts = o.ts::TIMESTAMPTZ
                WHERE o.venue = '{venue}' AND o.symbol = '{sim}' AND d.cobertura = 1""").fetchall()[0]
            # causa: los minutos con error son los de una reconexion de produccion (cobertura < 60 s) o el anterior
            c = con.execute(f"""WITH e AS (SELECT o.ts::TIMESTAMPTZ ts FROM read_csv('{po}', header = true) o
                    JOIN read_parquet('{b}/*.parquet') d ON d.ts = o.ts::TIMESTAMPTZ
                    WHERE o.venue = '{venue}' AND o.symbol = '{sim}' AND d.cobertura = 1 AND abs((o.compra_base
                    - o.venta_base) - (2 * d.compra_base - d.volumen_base)) > 1e-6 * d.volumen_base),
                c AS (SELECT ts::TIMESTAMPTZ ts FROM read_csv('{corte}/orderflow_cobertura.csv.gz', header = true)
                    WHERE venue = '{venue}' AND symbol = '{sim}' AND (segundos < 60 OR reconexiones > 0))
                SELECT count(*), count(*) FILTER (ts IN (SELECT ts FROM c)
                    OR ts + INTERVAL 1 minute IN (SELECT ts FROM c)) FROM e""").fetchall()[0]
            filas.append(('c_orderflow_minuto_vs_b', bolsa, mercado, sim, '2026-11-10T18Z..fin publico', *s,
                          f'mediana prod/publico: volumen base={r[0]:.6f}, usd={r[1]:.6f}, n={r[2]:.3f}; '
                          f'minutos con error={c[0]}, junto a una reconexion de produccion={c[1]}'))
    import pandas as pd
    cols = ['contraste', 'bolsa', 'mercado', 'simbolo', 'tramo', 'minutos', 'mediana_abs', 'p95_abs', 'max_abs',
            'mediana_pct_vol', 'p95_pct_vol', 'suma_error', 'volumen', 'nota']
    out = pd.DataFrame(filas, columns=cols)
    out.to_csv(inf / 'dcvd.tsv', sep='\t', index=False)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--salida', type=Path, required=True)
    ap.add_argument('--raiz', type=Path, default=F.HISTORIA)
    ap.add_argument('--externo', type=Path, default=Path('/datos/externo'))
    ap.add_argument('--corte', type=Path, default=CORTE)
    ap.add_argument('--memoria', default='6GB', help='memory_limit de DuckDB (p. ej. 6GB, 64MB)')
    ap.add_argument('--informe', type=Path, help='donde se escriben los TSV; por omision <salida>/_informe')
    a = ap.parse_args(argv)
    inf = a.informe or a.salida / '_informe'
    inf.mkdir(parents=True, exist_ok=True)
    con = _con(a.memoria, inf / '.duckdb_tmp')
    import pandas as pd
    pd.set_option('display.width', 250)
    pd.set_option('display.max_columns', 30)
    corte = comprueba_corte(a.corte)
    (inf / 'corte.json').write_text(json.dumps(corte, indent=1))
    malos = [t for t, r in corte.items() if not (r['sha_ok'] and r['filas_ok'] and r['bytes_ok'])]
    print('corte de produccion contra su manifiesto:', 'todo cuadra' if not malos else f'NO CUADRA: {malos}')
    print(series(con, a.salida, inf).df().to_string())
    ini, oi = inicios(a.raiz, a.externo, inf, con)
    print(ini.to_string())
    print('OI:', oi)
    if not malos:
        print(liquidaciones_propias(con, a.corte, inf).df().to_string())
        print(dcvd(con, a.salida, a.externo, a.corte, inf).to_string())
    return 0


if __name__ == '__main__':
    sys.exit(main())
