"""T42 R2: el informe no se queda sin memoria (series() serie a serie) y una fuente vacia no es error."""

import datetime as dt
import gzip
import hashlib
import json
from pathlib import Path

import duckdb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

from investigacion.historia import derivar, informe, verificar

UTC = dt.UTC
SERIES = [(b, m, s) for b in ('binance', 'bybit', 'okx') for m in ('perpetuo', 'spot') for s in ('BTC', 'ETH', 'SOL')]


def _historia(v1: Path, dias: int, series: int, semilla: int = 42):
    """velas_1m y _hecho de mentira con la forma de derivar: huecos (cobertura 0) y rachas sin operaciones."""
    rng = np.random.default_rng(semilla)
    t0 = dt.datetime(2024, 1, 1, tzinfo=UTC)
    for bolsa, mercado, sim in SERIES[:series]:
        n = dias * 1440
        ts = np.datetime64('2024-01-01T00:00') + np.arange(n).astype('timedelta64[m]')
        cob = np.ones(n, np.int8)
        for i in rng.integers(0, n, 3 + dias // 10):  # huecos de 1 min a ~3 h
            cob[i:i + int(rng.integers(1, 200))] = 0
        nop = rng.poisson(3, n).astype(np.int64)
        nop[rng.random(n) < 0.2] = 0
        meses = ts.astype('datetime64[M]')
        for mes in np.unique(meses):
            k = meses == mes
            etiqueta = str(mes)
            d = v1 / 'velas_1m' / f'bolsa={bolsa}' / f'mercado={mercado}' / f'simbolo={sim}' / f'mes={etiqueta}'
            d.mkdir(parents=True, exist_ok=True)
            c = cob[k]
            pq.write_table(pa.table({
                'ts': pa.array(ts[k].astype('datetime64[us]'), pa.timestamp('us', tz='UTC')),
                'cobertura': pa.array(c, pa.int8()),
                'n_operaciones': pa.array(np.where(c == 1, nop[k], 0), pa.int64(), mask=c == 0),
            }), d / 'datos.parquet', compression='zstd')
            h = v1 / '_hecho'
            h.mkdir(parents=True, exist_ok=True)
            (h / f'{bolsa}_{mercado}_{sim}_{etiqueta}.json').write_text(json.dumps({
                'bolsa': bolsa, 'mercado': mercado, 'simbolo': sim, 'mes': etiqueta, 'ficheros': {
                    f'x/{sim}-{etiqueta}-a.zip': {'filas': int(nop[k].sum()), 'duplicados': int(rng.integers(0, 3)),
                                                   'resolucion': 'ms'},
                    f'x/{sim}-{etiqueta}-b.zip': {'excluido': 'sin verificar o verificacion fallida'}}}))
    assert t0  # la serie empieza el 2024-01-01


def _series(v1: Path, inf: Path, memoria: str) -> bytes:
    inf.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(config={'threads': 4, 'memory_limit': memoria})
    con.execute("SET timezone = 'UTC'")
    informe.series(con, v1, inf)
    return (inf / 'series.tsv').read_bytes()


# series.tsv que da b3d09cfd con _historia(dias=40, series=3), con resoluciones en orden: en b3d09cfd
# string_agg(DISTINCT ...) no tenia orden y daba «ms,» o «,ms» segun la corrida (20 corridas: 3 variantes)
SERIES_B3D09CFD = (
    'bolsa\tmercado\tsimbolo\tprimera\tultima\tminutos\tcobertura_pct\tfilas_fuente\tduplicados\tdobles_lado\tfuera_de_ventana\tids_que_faltan\tficheros_excluidos\tresoluciones\tmayor_hueco_min\tmayor_hueco_desde\thuecos_mas_1h\tmayor_racha_sin_operaciones_min\n'
    'binance\tperpetuo\tBTC\t2024-01-01 00:00:00+00\t2024-02-09 23:59:00+00\t57600\t98.615\t137586\t2\t0\t0\t0\t2\t,ms\t195\t2024-01-18 07:41:00+00\t5\t6\n'
    'binance\tperpetuo\tETH\t2024-01-01 00:00:00+00\t2024-02-09 23:59:00+00\t57600\t98.807\t137998\t3\t0\t0\t0\t2\t,ms\t144\t2024-01-11 14:27:00+00\t6\t8\n'
    'binance\tperpetuo\tSOL\t2024-01-01 00:01:00+00\t2024-02-09 23:58:00+00\t57600\t99.156\t139015\t2\t0\t0\t0\t2\t,ms\t134\t2024-01-05 14:40:00+00\t3\t7\n'
)


# (a) mismo series.tsv byte a byte que b3d09cfd
def test_series_igual_que_antes(tmp_path):
    _historia(tmp_path / 'v1', dias=40, series=3)
    assert _series(tmp_path / 'v1', tmp_path / 'inf', '6GB').decode() == SERIES_B3D09CFD


DIAS_B, SERIES_B = 120, 6  # b3d09cfd con 64MB: OutOfMemoryException (medido)


# (b) con un tope pequeno, datos que en b3d09cfd lo revientan: acaba y da lo mismo que con memoria holgada
def test_series_con_poca_memoria(tmp_path):
    _historia(tmp_path / 'v1', dias=DIAS_B, series=SERIES_B)
    poca = _series(tmp_path / 'v1', tmp_path / 'poca', '64MB')
    assert poca == _series(tmp_path / 'v1', tmp_path / 'mucha', '6GB')
    assert poca.count(b'\n') == SERIES_B + 1



# (c) un mes con el fichero fuente vacio no es error y el informe lo nombra; otro error sigue dando rc != 0
def _bybit(raiz: Path, ext: Path, liq: bytes) -> list[str]:
    p = raiz / 'bybit-perp/BTCUSDT/BTCUSDT2020-06-01.csv.gz'
    p.parent.mkdir(parents=True, exist_ok=True)
    t = dt.datetime(2020, 6, 1, 0, 3, tzinfo=UTC).timestamp()
    p.write_bytes(gzip.compress((
        'timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional\n'
        f'{t:.4f},BTCUSDT,Buy,0.1,9500,PlusTick,a,0,0.1,950\n').encode()))
    rel = str(p.relative_to(raiz))
    (raiz / '_manifiesto.tsv').write_text(f'{rel}\t{p.stat().st_size}\t{hashlib.sha256(p.read_bytes()).hexdigest()}\n')
    (raiz / '_no-existe.tsv').write_text('')
    (ext / 'liq').mkdir(parents=True, exist_ok=True)
    (ext / 'liq' / 'bybit_liquidations_2020_06_01_BTCUSDT.csv.gz').write_bytes(liq)
    return ['--raiz', str(raiz), '--externo', str(ext), '--desde', '2020-06', '--hasta', '2020-06']


def test_fuente_vacia_no_es_error(tmp_path, capsys):
    raiz, ext, sal, corte = tmp_path / 'h', tmp_path / 'e', tmp_path / 'd', tmp_path / 'corte'
    vacia = ext / 'liq' / 'bybit_liquidations_2020_06_01_BTCUSDT.csv.gz'
    arg = _bybit(raiz, ext, gzip.compress(b''))  # como la fuente de liquidaciones para Bybit 2020: un gz de 20 bytes sin nada
    verificar.verifica(raiz, sal / '_control', procesos=1)
    rc = derivar.main(['--salida', str(sal), '--control', str(sal / '_control'), '--liquidaciones', str(ext / 'liq'),
                       '--serie', 'bybit/perpetuo', '--simbolo', 'BTC', '--procesos', '1', *arg])
    assert rc == 0
    hecho = json.loads((sal / '_hecho/bybit_perpetuo_BTC_2020-06.json').read_text())
    assert hecho['fuentes_vacias'] == [str(vacia)] and hecho['filas_1m'] > 0
    # el informe entero (corte que no cuadra: se salta liquidaciones propias y dCVD)
    corte.mkdir()
    (corte / 't.csv.gz').write_bytes(gzip.compress(b'a\n1\n'))
    (corte / 'MANIFIESTO.tsv').write_text('tabla\tfilas\tts_min\tts_max\tbytes\tsha256\nt\t9\t\t\t0\tx\n')
    capsys.readouterr()
    assert informe.main(['--salida', str(sal), '--corte', str(corte), '--memoria', '64MB', *arg[:4]]) == 0
    out = capsys.readouterr().out
    assert 'fuentes vacias (sin datos, no es error): 1' in out and str(vacia) in out
    tsv = (sal / '_informe/fuentes_vacias.tsv').read_text().splitlines()
    assert tsv == ['bolsa\tmercado\tsimbolo\tmes\tfichero', f'bybit\tperpetuo\tBTC\t2020-06\t{vacia}']
    # otro error (gz roto) sigue subiendo el rc
    _bybit(raiz, ext, b'esto no es gzip')
    rc = derivar.main(['--salida', str(sal), '--control', str(sal / '_control'), '--liquidaciones', str(ext / 'liq'),
                       '--serie', 'bybit/perpetuo', '--simbolo', 'BTC', '--procesos', '1', '--rehacer',
                       *arg])
    assert rc == 1
