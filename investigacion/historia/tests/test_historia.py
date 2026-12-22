"""Pruebas de T42 con ficheros diminutos fabricados con la forma real de cada fuente."""

import datetime as dt
import gzip
import hashlib
import os
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from investigacion.historia import derivar, fuentes, verificar

UTC = dt.UTC
T0 = int(dt.datetime(2024, 3, 1, tzinfo=UTC).timestamp() * 1000)  # 2024-03-01 00:00Z en ms
MIN = 60_000


@pytest.fixture(autouse=True)
def mes_de_un_dia(monkeypatch):
    """Estas fixtures traen uno o dos dias de un mes: sin esto no llevarian histograma ni grandes (test_cinta_remate.py)."""
    monkeypatch.setattr(derivar, 'MIN_HORAS', 0.0, raising=False)


def _zip(ruta: Path, nombre: str, texto: str):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(ruta, 'w') as z:
        z.writestr(nombre, texto)


def _gz(ruta: Path, texto: str):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(gzip.compress(texto.encode()))


def _manifiesto(raiz: Path, malos: dict | None = None):
    """Escribe _manifiesto.tsv como el descargador; malos = {rel: 'sha'|'tamano'} lo estropea."""
    malos = malos or {}
    filas = []
    for p in sorted(raiz.rglob('*')):
        if p.is_file() and not p.name.startswith('_'):
            rel = str(p.relative_to(raiz))
            n, sha = p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()
            if malos.get(rel) == 'sha':
                sha = '0' * 64
            if malos.get(rel) == 'tamano':
                n += 1
            filas.append(f'{rel}\t{n}\t{sha}\n')
    (raiz / '_manifiesto.tsv').write_text(''.join(filas))
    (raiz / '_no-existe.tsv').write_text('')


def _binance_perp(raiz: Path, dia: str, filas: list[tuple], cabecera=True):
    """filas: (ms, precio, cantidad, is_buyer_maker)."""
    lineas = ['agg_trade_id,price,quantity,first_trade_id,last_trade_id,transact_time,is_buyer_maker'] if cabecera else []
    for i, (t, p, q, m) in enumerate(filas):
        lineas.append(f'{100 + i},{p},{q},{1000 + 2 * i},{1001 + 2 * i},{t},{"true" if m else "false"}')
    nombre = f'BTCUSDT-aggTrades-{dia}'
    _zip(raiz / 'binance-futuros/BTCUSDT' / f'{nombre}.zip', f'{nombre}.csv', '\n'.join(lineas) + '\n')


def _deriva(raiz, salida, bolsa, mercado, sim='BTC', mes='2024-03', **kw):
    control = salida / '_control'
    verificar.verifica(raiz, control, procesos=1)
    rels = [x.split('\t')[0] for x in (raiz / '_manifiesto.tsv').read_text().splitlines()]
    return derivar.tarea(bolsa, mercado, sim, mes, raiz, salida, rels, verificar.validos(control), **kw)


def _lee(salida, tabla, bolsa, mercado, sim='BTC', mes='2024-03'):
    p = salida / tabla / f'bolsa={bolsa}/mercado={mercado}/simbolo={sim}/mes={mes}/datos.parquet'
    con = duckdb.connect()
    con.sql("SET timezone = 'UTC'")
    return con.sql(f"SELECT * FROM '{p}' ORDER BY ALL").df()


def _fila(df, minuto):
    return df[df.ts == dt.datetime(2024, 3, 1, tzinfo=UTC) + dt.timedelta(minutes=minuto)].iloc[0]


# (a) cero frente a hueco
def test_cero_no_es_hueco(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    _binance_perp(raiz, '2024-03-01', [(T0 + 10_000, 60000, 0.5, False), (T0 + 2 * MIN + 1, 60100, 0.25, True)])
    _manifiesto(raiz)
    _deriva(raiz, salida, 'binance', 'perpetuo')
    df = _lee(salida, 'velas_1m', 'binance', 'perpetuo')
    assert len(df) == 31 * 1440  # el mes entero desde el inicio de la serie
    vacio = _fila(df, 1)
    assert vacio.cobertura == 1 and vacio.n_operaciones == 0 and vacio.volumen_base == 0
    assert vacio.compra_usd == 0 and vacio.venta_usd == 0
    assert pd.isna(vacio.apertura)  # sin operaciones no hay precio (nulo), pero no es hueco
    hueco = _fila(df, 1440 + 5)  # 2024-03-02: no hay fichero
    assert hueco.cobertura == 0
    assert all(pd.isna(hueco[c]) for c in ('volumen_base', 'n_operaciones', 'compra_base', 'cierre'))
    assert (df.cobertura == 1).sum() == 1440
    h = _lee(salida, 'velas_1h', 'binance', 'perpetuo')
    assert h.iloc[0].cobertura == 1 and h.iloc[0].volumen_base == pytest.approx(0.75)
    assert h.iloc[24].cobertura == 0 and pd.isna(h.iloc[24].volumen_base)


# (b) unidades
def test_okx_contratos_y_ventana_utc8(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    # el fichero «2024-03-02» de OKX va de 03-01 16:00Z a 03-02 16:00Z
    t = T0 + 16 * 60 * MIN + 5_000
    texto = ('instrument_name,trade_id,side,price,size,created_time\n'
             f'BTC-USDT-SWAP,1,buy,60000,5,{t}\nBTC-USDT-SWAP,2,sell,60000,2.5,{t + 1}\n')
    _zip(raiz / 'okx-swap/BTCUSDT/BTC-USDT-SWAP-trades-2024-03-02.zip', 'x.csv', texto)
    _manifiesto(raiz)
    _deriva(raiz, salida, 'okx', 'perpetuo')
    df = _lee(salida, 'velas_1m', 'okx', 'perpetuo')
    f = _fila(df, 16 * 60)
    assert f.compra_base == pytest.approx(5 * 0.01) and f.venta_base == pytest.approx(2.5 * 0.01)
    assert f.volumen_usd == pytest.approx(7.5 * 0.01 * 60000)
    assert df.ts.min() == dt.datetime(2024, 3, 1, 16, tzinfo=UTC)  # la serie empieza con su primer fichero
    assert _fila(df, 16 * 60).cobertura == 1
    assert _fila(df, 1440 + 16 * 60 - 1).cobertura == 1 and _fila(df, 1440 + 16 * 60).cobertura == 0


def test_bybit_segundos_y_ms_dan_el_mismo_minuto(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    s = (T0 + 3 * MIN + 30_500) / 1000  # 00:03:30.5 en segundos con decimales
    _gz(raiz / 'bybit-perp/BTCUSDT/BTCUSDT2024-03-01.csv.gz',
        'timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional\n'
        f'{s + 1:.4f},BTCUSDT,Sell,0.2,61000,MinusTick,b,0,0.2,12200\n'  # al reves, como en 2020-21
        f'{s:.4f},BTCUSDT,Buy,0.1,61000,PlusTick,a,0,0.1,6100\n')
    _gz(raiz / 'bybit-spot/BTCUSDT/BTCUSDT_2024-03-01.csv.gz',
        f'id,timestamp,price,volume,side\n1,{T0 + 3 * MIN + 30_500},61000,0.1,buy\n'
        f'2,{T0 + 3 * MIN + 31_500},61000,0.2,sell\n')
    _manifiesto(raiz)
    _deriva(raiz, salida, 'bybit', 'perpetuo')
    _deriva(raiz, salida, 'bybit', 'spot')
    for mercado in ('perpetuo', 'spot'):
        f = _fila(_lee(salida, 'velas_1m', 'bybit', mercado), 3)
        assert (f.n_operaciones, f.compra_base, f.venta_base) == (2, pytest.approx(0.1), pytest.approx(0.2))
        assert f.apertura == 61000
    us, unidades = fuentes._a_us(__import__('numpy').array([1709251230.5, 1709251230500.0, 1709251230500000.0]))
    assert len(set(us.tolist())) == 1 and unidades == {'s', 'ms'}


# (c) lado agresor
def test_lado_agresor_por_fuente(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    _binance_perp(raiz, '2024-03-01', [(T0 + 1000, 60000, 1.0, True), (T0 + 2000, 60000, 3.0, False)],
                  cabecera=False)
    _gz(raiz / 'bybit-perp/BTCUSDT/BTCUSDT2024-03-01.csv.gz',
        'timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional\n'
        f'{(T0 + 1000) / 1000:.4f},BTCUSDT,Sell,1.0,60000,MinusTick,a,0,1.0,60000\n'
        f'{(T0 + 2000) / 1000:.4f},BTCUSDT,Buy,3.0,60000,PlusTick,b,0,3.0,180000\n')
    _zip(raiz / 'okx-spot/BTCUSDT/BTC-USDT-trades-2024-03-01.zip', 'x.csv',
         'instrument_name,trade_id,side,price,size,created_time\n'
         f'BTC-USDT,1,sell,60000,1.0,{T0 + 1000}\nBTC-USDT,2,buy,60000,3.0,{T0 + 2000}\n')
    _manifiesto(raiz)
    for bolsa, mercado in (('binance', 'perpetuo'), ('bybit', 'perpetuo'), ('okx', 'spot')):
        _deriva(raiz, salida, bolsa, mercado)
        f = _fila(_lee(salida, 'velas_1m', bolsa, mercado), 0)
        # is_buyer_maker=true es VENTA agresiva; Sell/sell tambien
        assert (f.compra_base, f.venta_base) == (3.0, 1.0), bolsa
        assert 2 * f.compra_base - f.volumen_base == 2.0


def test_okx_antiguo_doble_lado_da_nulo(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    _zip(raiz / 'okx-spot/BTCUSDT/BTC-USDT-trades-2024-03-01.zip', 'x.csv',
         'instrument_name,trade_id,side,price,size,created_time\n'
         f'BTC-USDT,1,SELL,60000,1.0,{T0 + 1000}\nBTC-USDT,1,BUY,60000,1.0,{T0 + 1000}\n')
    _manifiesto(raiz)
    r = _deriva(raiz, salida, 'okx', 'spot')
    f = _fila(_lee(salida, 'velas_1m', 'okx', 'spot'), 0)
    assert f.volumen_base == 1.0 and pd.isna(f.compra_base)
    assert list(r['ficheros'].values())[0]['dobles_lado'] == 1


# (d) grupos de 1 ms
def test_grupos_de_un_ms(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    t = T0 + 5 * MIN + 123
    _binance_perp(raiz, '2024-03-01', [
        (t, 60000, 0.4, False), (t, 60000, 0.4, False), (t, 60001, 0.4, False),  # 3 compras, 72k USD
        (t + 7, 60000, 0.5, False), (t + 7, 60000, 0.5, True),  # compra y venta de 30k: no se juntan
        (t + 9, 60000, 1.0, True),  # una venta suelta de 60k: ejecucion y grupo de una parte
    ])
    _manifiesto(raiz)
    _deriva(raiz, salida, 'binance', 'perpetuo')
    g = _lee(salida, 'grandes', 'binance', 'perpetuo')
    grupos = g[g.tipo == 'grupo_1ms']
    assert len(grupos) == 2
    tres = grupos[grupos.ts_ms == t].iloc[0]
    assert tres.lado == 'compra' and tres.partes == 6 and tres.usd == pytest.approx(72000.4)
    assert grupos[grupos.ts_ms == t + 9].iloc[0].lado == 'venta'
    assert list(g[g.tipo == 'ejecucion'].ts_ms) == [t + 9]
    h = _lee(salida, 'histograma', 'binance', 'perpetuo')
    assert h[(h.tipo == 'ejecucion')].n.sum() == 6 and h[(h.tipo == 'grupo_1ms')].n.sum() == 4
    assert (h.usd_desde <= h.usd / h.n).all() and (h.usd / h.n < h.usd_hasta).all()


def test_grupo_partido_entre_lotes(tmp_path):
    """Un ms repartido entre dos lotes de lectura sigue siendo un grupo."""
    acc = derivar.Acumulador()
    import pyarrow as pa
    filas = [(T0 * 1000 + 5, 60000.0, 0.5, True), (T0 * 1000 + 5, 60000.0, 0.5, True)]
    for i, (t, p, q, c) in enumerate(filas):
        acc.lote(fuentes._lote([t], [p], [q], pa.array([c]), [1], [i]), 0, grupos=True)
    acc.cierra_fichero()
    g = pa.concat_tables([x for x in acc.grandes if x.num_rows]).to_pylist()
    assert [(x['tipo'], x['partes']) for x in g] == [('grupo_1ms', 2)]


# (e) sha o tamano mal: fuera de los derivados
@pytest.mark.parametrize('fallo', ['sha', 'tamano'])
def test_fichero_mal_verificado_no_entra(tmp_path, fallo):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    _binance_perp(raiz, '2024-03-01', [(T0 + 1000, 60000, 1.0, False)])
    _binance_perp(raiz, '2024-03-02', [(T0 + 1440 * MIN + 1000, 60000, 2.0, False)])
    malo = 'binance-futuros/BTCUSDT/BTCUSDT-aggTrades-2024-03-02.zip'
    _manifiesto(raiz, {malo: fallo})
    r = _deriva(raiz, salida, 'binance', 'perpetuo')
    estados = dict(x.rstrip('\n').split('\t')[::6] for x in (salida / '_control/verificacion.tsv').read_text().splitlines())
    assert estados[malo] == fallo
    assert 'excluido' in r['ficheros'][malo]
    df = _lee(salida, 'velas_1m', 'binance', 'perpetuo')
    assert _fila(df, 1440).cobertura == 0 and df.volumen_base.sum() == 1.0


# (f) conocido_ts >= ts + duracion
def test_conocido_ts_nunca_antes_del_cierre(tmp_path):
    raiz, salida, ext = tmp_path / 'h', tmp_path / 'd', tmp_path / 'e'
    _binance_perp(raiz, '2024-03-01', [(T0 + 1000, 60000, 1.0, False), (T0 + 61 * MIN, 60000, 1.0, True)])
    _manifiesto(raiz)
    _zip(ext / 'binance-vision/metrics/BTCUSDT-metrics-2024-03-01.zip', 'x.csv',
         'create_time,symbol,sum_open_interest,sum_open_interest_value\n'
         '2024-03-01 00:05:00,BTCUSDT,10,600000\n2024-03-01 00:05:00,BTCUSDT,10,600000\n')
    _zip(ext / 'binance-vision/funding/BTCUSDT-fundingRate-2024-03.zip', 'x.csv',
         f'calc_time,funding_interval_hours,last_funding_rate\n{T0 + 8 * 60 * MIN + 3},8,0.0001\n')
    _gz(ext / 'liq/binance-futures_liquidations_2024_03_01_BTCUSDT.csv.gz',
        'exchange,symbol,timestamp,local_timestamp,id,side,price,amount\n'
        f'binance-futures,BTCUSDT,{(T0 + 30_000) * 1000},0,,sell,60000,1\n')
    _deriva(raiz, salida, 'binance', 'perpetuo', externo=ext, liquidaciones=ext / 'liq')
    for tabla, dur in (('velas_1m', dt.timedelta(minutes=1)), ('velas_1h', dt.timedelta(hours=1)),
                       ('histograma', dt.timedelta(hours=1))):
        df = _lee(salida, tabla, 'binance', 'perpetuo')
        assert len(df) and (df.conocido_ts >= df.ts + dur).all(), tabla
    for tabla in ('velas_1m', 'velas_1h'):
        df = _lee(salida, tabla, 'binance', 'perpetuo')
        oi, fu = df[df.oi_base.notna()], df[df.funding_tasa.notna()]
        assert len(oi) == 1 and len(fu) == 1
        assert (oi.oi_ts + dt.timedelta(minutes=5) <= oi.conocido_ts).all()
        assert (fu.funding_ts <= fu.conocido_ts).all()
    m = _lee(salida, 'velas_1m', 'binance', 'perpetuo')
    assert _fila(m, 9).oi_base == 10 and _fila(m, 8 * 60).funding_tasa == 0.0001
    assert _fila(m, 0).liq_largos_usd == 60000 and _fila(m, 1).liq_largos_usd == 0
    assert _fila(m, 1440).cobertura_liq == 0 and pd.isna(_fila(m, 1440).liq_largos_usd)


# C5: acceso a lo crudo
def test_leer_operaciones_abre_solo_el_tramo(tmp_path, monkeypatch):
    raiz = tmp_path / 'h'
    for d in range(1, 4):
        t = T0 + (d - 1) * 1440 * MIN
        _binance_perp(raiz, f'2024-03-0{d}', [(t + 1000, 60000, 1.0, False), (t + 2000, 60010, 0.5, True)])
    _manifiesto(raiz)
    abiertos = []
    original = fuentes._abre
    monkeypatch.setattr(fuentes, '_abre', lambda p: abiertos.append(p.name) or original(p))
    df = fuentes.leer_operaciones('binance', 'perpetuo', 'BTC', dt.datetime(2024, 3, 2, tzinfo=UTC),
                                  dt.datetime(2024, 3, 2, 0, 0, 1, 500_000, tzinfo=UTC), raiz=raiz)
    assert abiertos == ['BTCUSDT-aggTrades-2024-03-02.zip']
    assert len(df) == 1 and df.iloc[0].precio == 60000 and bool(df.iloc[0].compra) and df.iloc[0].partes == 2


def test_no_existe_se_clasifica(tmp_path):
    raiz = tmp_path / 'h'
    _gz(raiz / 'bybit-spot/BTCUSDT/BTCUSDT_2024-03-02.csv.gz', 'id,timestamp,price,volume,side\n')
    _gz(raiz / 'bybit-spot/BTCUSDT/BTCUSDT_2024-03-04.csv.gz', 'id,timestamp,price,volume,side\n')
    _manifiesto(raiz)
    (raiz / '_no-existe.tsv').write_text(''.join(
        f'bybit-spot/BTCUSDT/BTCUSDT_2024-03-0{d}.csv.gz\t404\n' for d in (1, 3, 5)))
    r = verificar.clasifica_no_existe(raiz, tmp_path / 'c')
    s = 'bybit-spot/BTCUSDT'
    assert r == {(s, 'antes_del_inicio'): 1, (s, 'hueco'): 1, (s, 'despues_del_final'): 1}


# R1 (a): el pool de derivar termina con muchas tareas (max_tasks_per_child=8 lo colgaba en 3.13)
def test_pool_de_90_tareas_termina(tmp_path):
    raiz = tmp_path / 'h'
    raiz.mkdir()
    (raiz / '_manifiesto.tsv').write_text('')  # sin ficheros: cada tarea acaba al instante
    log = tmp_path / 'derivar.log'
    t0 = time.time()
    with open(log, 'w') as out:
        p = subprocess.Popen([sys.executable, '-m', 'investigacion.historia.derivar', '--raiz', str(raiz),
                              '--salida', str(tmp_path / 'd'), '--control', str(tmp_path / 'c'),
                              '--desde', '2020-01', '--hasta', '2020-05', '--procesos', '2'],
                             cwd=Path(__file__).resolve().parents[3], stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            rc = p.wait(timeout=60)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            rc = None
    assert 'tareas: 90' in log.read_text()
    assert rc == 0, f'colgado o roto tras {time.time() - t0:.0f} s: {log.read_text()[-500:]}'


# R1 (b) y (c): OKX swap 2021-10 sin lado agresor
T21 = int(dt.datetime(2021, 10, 1, 16, tzinfo=UTC).timestamp() * 1000)  # inicio del fichero «2021-10-02»


def _okx_sin_lado(tmp_path):
    raiz, salida = tmp_path / 'h', tmp_path / 'd'
    filas = ['instrument_name,trade_id,side,price,size,created_time']
    for i, (t, q) in enumerate([(T21 + 1000, 100), (T21 + 1000, 90), (T21 + 3 * 60 * MIN, 1)]):
        # cada operacion dos veces, BUY y SELL con el mismo id; 100 y 90 contratos = 60.000 y 54.000 USD
        filas += [f'BTC-USDT-SWAP,{i},BUY,60000,{q},{t}', f'BTC-USDT-SWAP,{i},SELL,60000,{q},{t}']
    _zip(raiz / 'okx-swap/BTCUSDT/BTC-USDT-SWAP-trades-2021-10-02.zip', 'x.csv', '\n'.join(filas) + '\n')
    t = T21 + 1440 * MIN + 5000  # el fichero siguiente si trae lado: una compra de 60.000 USD
    _zip(raiz / 'okx-swap/BTCUSDT/BTC-USDT-SWAP-trades-2021-10-03.zip', 'x.csv',
         f'instrument_name,trade_id,side,price,size,created_time\nBTC-USDT-SWAP,3,buy,60000,100,{t}\n')
    _manifiesto(raiz)
    _deriva(raiz, salida, 'okx', 'perpetuo', mes='2021-10')
    return salida


def _parquet(salida, tabla):
    return f"'{salida}/{tabla}/bolsa=okx/mercado=perpetuo/simbolo=BTC/mes=2021-10/datos.parquet'"


def test_okx_sin_lado_no_inventa_ventas_grandes(tmp_path):
    salida = _okx_sin_lado(tmp_path)
    g = duckdb.sql(f"SELECT tipo, coalesce(lado, 'NULO'), usd FROM {_parquet(salida, 'grandes')} ORDER BY ALL")
    assert g.fetchall() == [('ejecucion', 'NULO', 54000.0), ('ejecucion', 'NULO', 60000.0),
                            ('ejecucion', 'compra', 60000.0), ('grupo_1ms', 'compra', 60000.0)]


def test_okx_sin_lado_da_null_y_nunca_nan(tmp_path):
    salida = _okx_sin_lado(tmp_path)
    for tabla in ('velas_1m', 'velas_1h', 'histograma', 'grandes'):
        rel = duckdb.sql(f'SELECT * FROM {_parquet(salida, tabla)}')
        cols = [c for c, t in zip(rel.columns, rel.types, strict=True) if str(t) in ('DOUBLE', 'FLOAT')]
        nan = duckdb.sql(f"SELECT {', '.join(f'count(*) FILTER (isnan({c}))' for c in cols)} "
                         f'FROM {_parquet(salida, tabla)}').fetchall()[0]
        assert dict(zip(cols, nan, strict=True)) == dict.fromkeys(cols, 0), tabla
    h = duckdb.sql(f"""SELECT volumen_base, n_operaciones, compra_base, venta_usd, apertura
        FROM {_parquet(salida, 'velas_1h')} ORDER BY ts""").fetchall()
    assert len(h) == 31 * 24 - 16  # la serie empieza con su primer fichero (10-01 16:00Z)
    assert h[0][:4] == (pytest.approx(1.9), 2, None, None)  # sin lado: total y n si, compra y venta NULL
    assert h[1] == (0.0, 0, 0.0, 0.0, None)  # hora cubierta sin operaciones: cero, sin precio
    assert h[24][:4] == (1.0, 1, 1.0, 0.0)  # el dia con lado
    assert h[48] == (None,) * 5  # sin fichero: hueco


# R1 (d): reanudar sin recalcular sha
def test_verificar_reanuda_sin_releer(tmp_path, monkeypatch):
    raiz = tmp_path / 'h'
    for d in (1, 2, 3):
        _binance_perp(raiz, f'2024-03-0{d}', [(T0 + 1000, 60000, 1.0, False)])
    _manifiesto(raiz)
    lecturas = tmp_path / 'lecturas'
    original = verificar._sha

    def cuenta(p):  # los hijos del pool heredan el parche (fork): cuentan en un fichero
        with open(lecturas, 'a') as f:
            f.write(p.name + '\n')
        return original(p)
    monkeypatch.setattr(verificar, '_sha', cuenta)

    def n():
        return len(lecturas.read_text().splitlines()) if lecturas.exists() else 0

    # tabla previa en el formato v1 (sin mtime), creada despues del ultimo cambio de los ficheros
    previa = tmp_path / 'v1.tsv'
    filas = ['\t'.join(verificar.COLS[:7])]
    for linea in (raiz / '_manifiesto.tsv').read_text().splitlines():
        rel, b, sha = linea.split('\t')
        filas.append('\t'.join([rel, b, b, sha, sha, 'publicado(.CHECKSUM)', 'ok']))
    previa.write_text('\n'.join(filas) + '\n')
    cota = time.time() + 1
    c = tmp_path / 'c'
    assert verificar.verifica(raiz, c, procesos=2, previa=previa, previa_cota=cota) == {'reutilizado': 3}
    assert n() == 0 and len(verificar.validos(c)) == 3
    assert verificar.verifica(raiz, c, procesos=2) == {} and n() == 0  # segunda pasada: nada
    cambiado = raiz / 'binance-futuros/BTCUSDT/BTCUSDT-aggTrades-2024-03-02.zip'
    os.utime(cambiado, ns=(time.time_ns(), time.time_ns() + 10**9))
    assert verificar.verifica(raiz, c, procesos=2) == {'ok': 1} and n() == 1  # mtime distinto: se relee
    # una previa creada ANTES del ultimo cambio de los ficheros no vale: se lee todo
    assert verificar.verifica(raiz, tmp_path / 'c2', procesos=2, previa=previa, previa_cota=cota - 3600) == {'ok': 3}
    assert n() == 4


# (g) el mes de prueba real (lo deja corre.sh / la corrida de prueba en /datos/derivados/v1)
V1 = Path(os.environ.get('T42_DERIVADOS', '/datos/derivados/v1'))


@pytest.mark.skipif(not (V1 / '_hecho/binance_perpetuo_BTC_2024-03.json').exists(),
                    reason='sin la corrida de prueba de 2024-03')
def test_mes_de_prueba_2024_03():
    con = duckdb.connect()
    r = con.sql(f"""SELECT bolsa, mercado, simbolo, count(*) filas, avg(cobertura) cob, sum(n_operaciones) n
        FROM read_parquet('{V1}/velas_1m/*/*/*/mes=2024-03/*.parquet', hive_partitioning = 1)
        GROUP BY ALL""").fetchall()
    assert len(r) == 18
    for bolsa, mercado, sim, filas, cob, n in r:
        assert filas == 31 * 1440, (bolsa, mercado, sim)
        assert cob > 0.99 and n > 1_000_000, (bolsa, mercado, sim, cob, n)
    # dCVD por minuto: aggTrades derivados contra las velas publicas de 1 min con taker_buy (informe.py: dcvd.tsv)
    d = pd.read_csv(V1 / '_informe/dcvd.tsv', sep='\t')
    d = d[(d.contraste == 'a_velas_vs_b_aggtrades') & (d.tramo == '2024-03')]
    assert sorted(d.simbolo) == ['BTC', 'ETH', 'SOL']
    for _, x in d.iterrows():
        assert x.minutos == 31 * 1440 and x.mediana_abs < 1e-6, x.simbolo
        assert x.p95_pct_vol < 0.5, x.simbolo  # P95 < 0,5 % del volumen del minuto
        assert abs(x.suma_error) < 1e-4 * x.volumen, x.simbolo  # lo que un minuto gana, el vecino lo pierde
