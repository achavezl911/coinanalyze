"""Los cinco puntos del remate de la cinta: hueco que tiene diario, episodios de OI, meses sin tablas, exceso sin cuenta de
operaciones y las dos velas de cada dia; y precio_vela, la tabla aparte con el precio de los minutos sin dato."""

import datetime as dt
import gzip
import json
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from investigacion.historia import contraste, derivar, lista_cambios, verificar
from investigacion.historia import velas as V
from investigacion.historia.tests.cinta_util import (
    DIA,
    MIN,
    T0,
    _agg,
    _deriva,
    _dia,
    _en,
    _lee,
    _manifiesto,
    _okx,
    _velas,
    _velas_de,
)

DIARIO = 'binance-futuros/BTCUSDT/BTCUSDT-aggTrades-2024-03-01.zip'


def _tsv(p: Path) -> list[dict]:
    cab, *filas = (x.split('\t') for x in p.read_text().splitlines())
    return [dict(zip(cab, f, strict=True)) for f in filas]


def _cinta(d: Path, vol, n=None, cobertura=None, bolsa='binance', mercado='perpetuo', diarios=None):
    """velas_1m del 2024-03-01. diarios: los ficheros que dice _hecho que leyo la derivacion (None = no hay marca)."""
    n = np.ones(1440, np.int64) if n is None else n
    t = pa.table({'ts': pa.array([(T0 + k * MIN) * 1000 for k in range(1440)], pa.timestamp('us', 'UTC')),
                  'volumen_base': np.asarray(vol, float), 'n_operaciones': n, 'n_partes': n,
                  'cobertura': np.ones(1440, np.int8) if cobertura is None else cobertura, 'oi_base': np.full(1440, 100.0)})
    p = d / f'velas_1m/bolsa={bolsa}/mercado={mercado}/simbolo=BTC/mes=2024-03/datos.parquet'
    p.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(t, p)
    if diarios is not None:
        (d / '_hecho').mkdir(exist_ok=True)
        (d / f'_hecho/{bolsa}_{mercado}_BTC_2024-03.json').write_text(json.dumps({'ficheros': diarios}))


def _contrasta(tmp_path, *extra, bolsa='binance', mercado='perpetuo'):
    raiz, d = tmp_path / 'h', tmp_path / 'd'
    raiz.mkdir(exist_ok=True)
    _manifiesto(raiz)
    verificar.verifica(raiz, d / '_control', procesos=1)
    rc = contraste.main(['--derivados', str(d), '--velas', str(tmp_path / 'v'), '--salida', str(tmp_path / 's'), '--raiz', str(raiz),
                         '--desde', '2024-03-01', '--hasta', '2024-03-01', '--serie', f'{bolsa}/{mercado}', '--simbolo', 'BTC',
                         '--procesos', '1', *extra])
    return rc, _tsv(tmp_path / 's/dias_no_validos.tsv')


# ---------- 1. un hueco que la vela desmiente pide el fichero diario ----------
def _hueco(*minutos):
    c = np.ones(1440, np.int8)
    c[list(minutos)] = 0
    return c


def test_dia_que_falta_entero_falla_y_baja_su_diario(tmp_path, monkeypatch):
    """SOL 2022-10-29: el mensual no lo trae. Sin esto la corrida lo dejaba como hueco y no bajaba nada."""
    _cinta(tmp_path / 'd', np.zeros(1440), np.zeros(1440, np.int64), np.zeros(1440, np.int8),
           diarios={'binance-futuros/BTCUSDT/BTCUSDT-aggTrades-2024-03.zip': {}})
    _velas(tmp_path / 'v', _velas_de(_dia()))
    pedido = []
    monkeypatch.setattr(contraste, 'baja_con_suma', lambda url: pedido.append(url) or b'zip')
    rc, f = _contrasta(tmp_path, '--baja-diarios', str(tmp_path / 'c'))
    assert rc == 1 and [(x['dia'], x['causa'], x['culpable']) for x in f] == [('2024-03-01', 'hueco_con_vela', 'cinta')]
    assert [u.rsplit('/', 1)[1] for u in pedido] == ['BTCUSDT-aggTrades-2024-03-01.zip'] and (tmp_path / 'c' / DIARIO).exists()
    assert derivar.pedidas(tmp_path / 's/dias_no_validos.tsv') == [('binance', 'perpetuo', 'BTC', '2024-03')]
    _contrasta(tmp_path, '--baja-diarios', str(tmp_path / 'c'))
    assert len(pedido) == 1  # ya esta en su manifiesto: no se vuelve a bajar


@pytest.mark.parametrize('ficheros,bolsa,vela,falla', [
    ({}, 'binance', 0.5, True),
    ({DIARIO: {}}, 'binance', 0.5, False),  # el diario ya se uso y tampoco lo trae: queda dicho y no se repite siempre
    ({DIARIO: {'excluido': 'sin verificar o verificacion fallida'}}, 'binance', 0.5, True),
    ({DIARIO.replace('03-01', '03-02'): {}}, 'binance', 0.5, True),  # el diario de otro dia no vale
    ({}, 'binance', 0.0, False),  # la vela tampoco tiene volumen: ahi no falta nada
    ({}, 'bybit', 0.5, False),  # no hay otro fichero que pedir
])
def test_un_minuto_sin_dato_con_volumen_en_la_vela(tmp_path, ficheros, bolsa, vela, falla):
    vol = np.full(1440, 0.5)
    vol[700] = 0
    _cinta(tmp_path / 'd', vol, cobertura=_hueco(700), bolsa=bolsa, diarios=ficheros)
    _velas(tmp_path / 'v', [(T0 + k * MIN, 60, vela if k == 700 else 0.5, 1) for k in range(1440)], bolsa=bolsa)
    rc, f = _contrasta(tmp_path, bolsa=bolsa)
    assert (rc, [x['causa'] for x in f]) == ((1, ['hueco_con_vela']) if falla else (0, []))
    dicho = _tsv(tmp_path / 's/contraste_dias.tsv')[0]['detalle']
    assert ('el fichero diario tampoco los trae' in dicho) == (DIARIO in ficheros and not falla)


# ---------- 2. OI de Binance por episodios ----------
def _oi(lecturas):
    """{minuto: oi} -> (minutos que quedan, los que se quitan con oi > 0)."""
    t = pa.table({'t_us': pa.array([m * 60_000_000 for m in reversed(lecturas)], pa.int64()),  # el orden del fichero no manda
                  'oi_base': pa.array(list(reversed(lecturas.values())), pa.float64())})
    q, ceros, parciales = getattr(derivar, 'episodios_oi', derivar.limpia_oi)(t)
    assert [x // 60_000_000 for x in ceros] == sorted(m for m, v in lecturas.items() if v is None or v <= 0)
    return [x // 60_000_000 for x in q.column('t_us').to_pylist()], [x // 60_000_000 for x in parciales]


@pytest.mark.parametrize('lecturas,fuera', [
    ({0: 100, 5: 0, 10: 101, 15: 99}, []),  # ceros sueltos: solo los ceros
    ({0: 100, 5: 85, 10: 84, 15: 84}, []),  # caida en un solo sentido: es del mercado (2025-10-10)
    ({0: 100, 5: 85, 10: 70, 15: 70}, []),  # dos saltos en el mismo sentido, tambien
    ({0: 100, 5: 80, 10: 81, 15: 100, 20: 101}, [5, 10]),  # va y vuelve: lo de en medio, y la vuelta se queda
    ({0: 100, 5: 80, 10: 82, 15: 0, 20: 100}, [5, 10]),  # bajos ANTES del primer cero: 2026-10-15
    ({0: 100, 5: 80, 10: 0, 15: 101, 20: 102, 25: 0, 30: 103}, [5, 15, 20]),  # hasta el ultimo cero, buenas incluidas
    ({0: 100, 5: 0, 10: 10, 15: 40, 20: 99}, [10, 15]),  # vuelve a trozos: 2021-05-22
    ({0: 100, 5: 0, 10: None, 15: 99}, []),
    ({0: 100, 5: 0, 10: 80, 15: 0, 20: 99}, [10]),  # el salto se mide contra la ultima buena, de antes del cero
    ({0: 100, 5: 110, 10: 99}, []),  # justo el 10 % no es salto
    ({0: 100, 5: 110.1, 10: 99}, [5]),
    ({0: 100, 5: 0, 65: 80, 125: 80}, []),  # a 60 min: mismo episodio, pero la lectura del salto ya es la de despues
    ({0: 100, 5: 80, 65: 100}, [5]),
    ({0: 100, 5: 80, 66: 100}, []),  # a 61 son dos episodios de un salto cada uno
])
def test_episodios_de_oi(lecturas, fuera):
    queda, quitadas = _oi(lecturas)
    assert quitadas == fuera
    assert queda == sorted(m for m, v in lecturas.items() if v is not None and v > 0 and m not in fuera)


def test_oi_de_2026_10_15(tmp_path):
    """Las lecturas de verdad de Binance ETH, en miles: todo fuera de 10:55 a 14:25Z y nada mas."""
    baja, alta = 1900.0, 2310.0
    x = {0: alta, 5: baja, 10: alta, **dict.fromkeys(range(15, 105, 5), baja), 45: alta, 75: alta, 100: alta, 105: baja, 110: 0, 115: 0,
         120: alta, 125: alta, 130: 0, 135: alta, 140: 0, **dict.fromkeys(range(145, 185, 5), alta), 185: 0, 190: alta, 195: alta, 200: alta,
         205: alta, 210: 0, 215: 0, 220: 2355.0, 225: 2355.0}
    queda, _ = _oi(x)
    assert queda == [0, 220, 225]


def test_un_episodio_de_oi_cruza_el_cambio_de_mes(tmp_path):
    """El salto del ultimo dia solo se sabe malo por los ceros del dia 1 del mes siguiente."""
    fin = 31 * 1440
    ext = tmp_path / 'e'
    for d, lecturas in ((31, {1430: 100, 1435: 80}), (32, {0: 0, 5: 100})):
        dia = dt.datetime(2024, 3, 1) + dt.timedelta(days=d - 1)
        from investigacion.historia.tests.cinta_util import _zip
        _zip(ext / f'binance-vision/metrics/BTCUSDT-metrics-{dia:%Y-%m-%d}.zip',
             'create_time,symbol,sum_open_interest,sum_open_interest_value\n' + ''.join(
                 f'{dia + dt.timedelta(minutes=m)},BTCUSDT,{v},{v}\n' for m, v in lecturas.items()))
    _agg(tmp_path / 'h', '2024-03', _dia())
    r = _deriva(tmp_path / 'h', tmp_path / 'd', externo=ext)
    v = _lee(tmp_path / 'd')
    assert _en(v, T0 + (fin - 6) * MIN).oi_base == 100 and pd.isna(_en(v, T0 + (fin - 1) * MIN).oi_base)
    assert r['oi_parcial'] == ['2024-03-31T23:55:00Z'] and v.ts.max() == pd.Timestamp('2024-03-31 23:59', tz='UTC')


# ---------- 3. un mes con menos del 90 % de sus horas no lleva histograma ni grandes ----------
@pytest.mark.parametrize('sin,escaso', [(74, False), (75, True)])  # de 744 horas: 670 (90,05 %) y 669 (89,9 %)
def test_mes_con_pocas_horas_no_lleva_histograma_ni_grandes(tmp_path, sin, escaso):
    f = [(i, t, p, 1.0, m) for i, t, p, _, m in _dia()]  # 60.000 USD cada una: todas son grandes
    vel = _velas_de(f) + [(T0 + DIA + h * 60 * MIN, 60, 1.0, 1) for h in range(sin)]  # un minuto malo por hora
    _agg(tmp_path / 'h', '2024-03', f)
    r = _deriva(tmp_path / 'h', tmp_path / 'd', velas=_velas(tmp_path / 'v', vel))
    h, g = _lee(tmp_path / 'd', 'histograma'), _lee(tmp_path / 'd', 'grandes')
    assert (len(h) == 0, len(g) == 0) == (escaso, escaso)
    assert {'ts', 'cubo', 'n', 'usd'} <= set(h.columns) and {'ts_ms', 'lado', 'usd'} <= set(g.columns)  # vacia, pero con su forma
    assert _lee(tmp_path / 'd').volumen_base.sum() == 1440  # las velas no se tocan
    assert (r.get('horas_completas'), r.get('sin_histograma_ni_grandes')) == (744 - sin, escaso)
    espera = [('binance', 'perpetuo', 'BTC', '2024-03', 744 - sin, 744)] if escaso else []
    assert derivar.meses_sin_dato(tmp_path / 'd') == espera


def test_dos_corridas_dejan_los_mismos_bytes(tmp_path):
    """Muchas grandes en el mismo milisegundo y del mismo lado: el orden no puede depender del reparto entre hilos."""
    f = [(k, T0 + k // 40, 60000 + k % 7, 1 + (k * 7919 % 1000) / 1000, False) for k in range(300_000)]
    _agg(tmp_path / 'h', '2024-03', f)
    for d in ('a', 'b'):
        _deriva(tmp_path / 'h', tmp_path / d)
    g = duckdb.sql(f"SELECT ts_ms, tipo, lado, usd, base, partes FROM '{tmp_path}/a/grandes/*/*/*/*/datos.parquet'").fetchall()
    assert len(g) > 300_000 and g == sorted(g)
    ficheros = [p.relative_to(tmp_path / 'a') for p in (tmp_path / 'a').rglob('*') if p.suffix in ('.parquet', '.json')]
    assert len(ficheros) == 5 and all((tmp_path / 'a' / p).read_bytes() == (tmp_path / 'b' / p).read_bytes() for p in ficheros)


def test_contraste_escribe_la_lista_de_meses_sin_dato_y_entra_en_el_cambio(tmp_path):
    _cinta(tmp_path / 'd', np.full(1440, 0.5))
    _velas(tmp_path / 'v', _velas_de(_dia()))
    p = tmp_path / 'd/velas_1h/bolsa=bybit/mercado=spot/simbolo=ETH/mes=2023-06/datos.parquet'
    p.parent.mkdir(parents=True)
    pq.write_table(pa.table({'cobertura': [1.0] * 8 + [0.5, 0.99]}), p)
    _contrasta(tmp_path)
    assert (tmp_path / 's/meses_sin_dato.tsv').read_text() == (
        'bolsa\tmercado\tsimbolo\tmes\thoras_completas\thoras\nbybit\tspot\tETH\t2023-06\t8\t10\n')
    (tmp_path / 'n/_control').mkdir(parents=True)
    for n in ('meses_sin_dato.tsv', 'precio_vela.tsv', 'dias_por_minuto.tsv'):
        (tmp_path / 'n/_control' / n).write_text(n)
    (tmp_path / 'n/precio_vela').mkdir()
    (tmp_path / 'n/precio_vela/datos.parquet').write_text('x')
    (tmp_path / 'v2').mkdir()
    assert [x[0] for x in lista_cambios.lista(tmp_path / 'n', tmp_path / 'v2')] == [
        '_control/meses_sin_dato.tsv', '_control/precio_vela.tsv', 'precio_vela/datos.parquet']


# ---------- 4. OKX no publica cuantas operaciones hay en la vela ----------
def _okx_dia(tmp_path, veces, n_vela=None):
    """La cinta con el tamano multiplicado y los ids del fichero seguidos."""
    raiz = tmp_path / 'h'
    for d in ('2024-02-29', '2024-03-01', '2024-03-02', '2024-03-03'):
        ini = int(pd.Timestamp(d, tz='UTC').timestamp() * 1000) - 8 * 60 * MIN
        id0 = (ini - T0) // MIN + 100_000
        _okx(raiz, d, [(id0 + k, ini + k * MIN + 1, 60000, 50, 'buy') for k in range(1440)])
    _cinta(tmp_path / 'd', np.full(1440, 0.5 * veces), bolsa='okx')
    _velas(tmp_path / 'v', [(T0 + h * 60 * MIN, 3600, 30.0, n_vela) for h in range(24)], bolsa='okx')
    return _contrasta(tmp_path, bolsa='okx')


@pytest.mark.parametrize('veces,causa,culpable,rc', [
    (1.0, None, None, 0), (1.005, None, None, 0), (1.0053, 'sobran_operaciones', 'vela', 0),
    (1.01, 'sobran_operaciones', 'vela', 0), (1.0101, 'sobran_operaciones', 'cinta', 1), (1.1, 'sobran_operaciones', 'cinta', 1),
    (2.0, 'sobran_operaciones', 'cinta', 1), (10.0, 'sobran_operaciones', 'cinta', 1), (100.0, 'unidad', 'cinta', 1)])
def test_sin_numero_de_operaciones_la_vela_solo_paga_hasta_un_uno_por_ciento(tmp_path, veces, causa, culpable, rc):
    r, f = _okx_dia(tmp_path, veces)
    assert (r, [(x['causa'], x['culpable']) for x in f]) == (rc, [(causa, culpable)] if causa else [])


@pytest.mark.parametrize('veces,causa', [(0.01, 'unidad'), (100.0, 'unidad'), (0.5, 'faltan_operaciones')])
def test_la_unidad_equivocada_se_llama_unidad(tmp_path, veces, causa):
    """Que «unidad» no se marque nunca es un mutante que antes pasaba: el dia fallaba igual, con otra causa."""
    rc, f = _okx_dia(tmp_path, veces)
    assert rc == 1 and [(x['causa'], x['culpable']) for x in f] == [(causa, 'cinta')]


# ---------- 5. un dia tiene que pasar la vela de 1 min y la de 1 h ----------
def _dos_velas(tmp_path, r_min, r_hora):
    """Cinta de 1 por minuto; las velas se separan de ella en la primera hora hasta que el dia da esas razones."""
    _cinta(tmp_path / 'd', np.ones(1440), bolsa='bybit')
    falta = lambda r: 1440 / r - 1440  # noqa: E731
    v = [(T0 + k * MIN, 60, 1 + (falta(r_min) / 10 if k < 10 else 0), None) for k in range(1440)] if r_min else []
    v += [(T0 + h * 60 * MIN, 3600, 60 + (falta(r_hora) if h == 0 else 0), None) for h in range(24)]
    _velas(tmp_path / 'v', v, bolsa='bybit')
    return _contrasta(tmp_path, bolsa='bybit')


@pytest.mark.parametrize('r_min,r_hora,falla', [
    (1.0, 1.0, False), (0.9954, 0.9868, True), (1.00097, 0.9909, True),  # BTC 2021-02-23 y 2021-03-22
    (0.99452, 0.99547, True),  # ETH 2021-11-15, al reves
    (0.9950, 0.9950, False), (0.9950, 0.9949, True), (0.9949, 0.9950, True), (1.0, 1.0051, True), (1.0, 1.0050, False),
    (1.0116, 1.0051, True)])
def test_el_dia_tiene_que_pasar_las_dos_velas(tmp_path, r_min, r_hora, falla):
    rc, f = _dos_velas(tmp_path, r_min, r_hora)
    assert (rc, [x['culpable'] for x in f]) == ((1, ['cinta']) if falla else (0, []))
    if falla and abs(r_min - 1) <= 0.005:
        assert 'no la de 1 h' in f[0]['detalle']


def test_si_la_de_1_h_casa_la_corta_es_la_de_1_min(tmp_path):
    """ETH 2021-03-29 y otros 81 dias de 2021-02..04: a la vela de 1 min de Bybit le falta un 1 % y la de 1 h casa."""
    rc, f = _dos_velas(tmp_path, 1.01156, 1.0014)
    assert rc == 0 and [(x['causa'], x['culpable']) for x in f] == [('sobran_operaciones', 'vela')]
    assert 'a la de 1 min le faltan' in f[0]['detalle']


@pytest.mark.parametrize('r_hora,pide', [(1.0, False), (0.9991, False), (0.9989, True), (1.0011, True), (0.98, True)])
def test_que_dias_piden_la_vela_de_1_min(tmp_path, r_hora, pide):
    _dos_velas(tmp_path, None, r_hora)
    p = tmp_path / 's/dias_por_minuto.tsv'
    assert p.read_text().splitlines()[1:] == (['bybit\tperpetuo\tBTC\t2024-03-01'] if pide else [])


def test_el_dia_que_ya_tiene_la_de_1_min_no_la_vuelve_a_pedir(tmp_path):
    _dos_velas(tmp_path, 0.98, 0.98)
    assert len((tmp_path / 's/dias_por_minuto.tsv').read_text().splitlines()) == 1


def _nulos(cinta, v1=None, v60=None, con_ids=False):
    """Minutos del dia que _nulos quita. cinta y v1: 1440 volumenes; v60: 24."""
    vela = [(k * 60, 60, x) for k, x in enumerate(v1 if v1 is not None else [])]
    vela += [(h * 3600, 3600, x) for h, x in enumerate(v60 if v60 is not None else [])]
    t = tuple(np.array(x) for x in zip(*vela, strict=True))
    kw = {'con_ids': con_ids} if 'con_ids' in derivar._nulos.__annotations__ else {}
    return sorted(derivar._nulos(np.arange(1440), np.asarray(cinta, float), [], set(), (t[0] * 1_000_000, t[1], t[2].astype(float)),
                                 lambda m: 0 <= m < 1440, **kw))


def test_si_falla_la_de_1_h_se_compara_por_minuto():
    c, v1 = np.ones(1440), np.ones(1440)
    v1[600:640] = 1.1  # 4 de 1.444: la de 1 min pasa (0,9972)
    v60 = v1.reshape(24, 60).sum(1)
    assert _nulos(c, v1, v60) == []
    v60[10] += 6  # y la de 1 h no (0,9931): a la hora 10 le faltan mas que a la suma de sus minutos
    assert _nulos(c, v1, v60) == list(range(600, 640))
    v60[20] = 75  # una hora que la de 1 min da por buena: al quitar los minutos el dia sigue sin pasar, fuera la hora
    assert _nulos(c, v1, v60) == [*range(600, 640), *range(1200, 1260)]


def test_sin_vela_de_1_min_no_se_quitan_horas_a_ciegas():
    """La primera pasada solo tiene la de 1 h: quitar horas ahi taparia el dia y contraste.py ya no pediria la de 1 min."""
    assert _nulos(np.ones(1440), None, np.full(24, 62.0)) == []


def test_el_exceso_solo_se_perdona_con_prueba():
    c, v1 = np.ones(1440), np.ones(1440)
    v1[100:120] = 0.5  # la cinta trae un 0,7 % mas
    assert _nulos(c, v1, con_ids=True) == []
    assert _nulos(c, v1, con_ids=False) == list(range(100, 120))
    assert _nulos(c, v1, np.full(24, 60.0)) == []  # sin ids, pero la de 1 h casa: la corta es la de 1 min
    fuera = _nulos(c, v1, np.where(np.arange(24) == 1, 50.0, 60.0))  # y si a la hora tambien le sobra, no hay prueba
    assert fuera == list(range(100, 120))
    v1[114:120] = 1.0  # 7 de mas sobre 1.433: 0,49 %, dentro
    assert _nulos(c, v1, con_ids=False) == []


def test_bybit_corto_en_la_de_1_h_sale_nulo_de_la_derivacion(tmp_path):
    p = tmp_path / 'h/bybit-perp/BTCUSDT/BTCUSDT2024-03-01.csv.gz'
    p.parent.mkdir(parents=True)
    p.write_bytes(gzip.compress(('timestamp,symbol,side,size,price,tickDirection,trdMatchID,grossValue,homeNotional,foreignNotional\n' + ''.join(
        f'{T0 / 1000 + k * 60 + 0.5:.4f},BTCUSDT,Buy,1,60000,PlusTick,x{k},0,1,60000\n' for k in range(1440))).encode()))
    vel = _velas(tmp_path / 'v', [(T0 + k * MIN, 60, 1.1 if k < 40 else 1.0, None) for k in range(1440)]
                 + [(T0 + h * 60 * MIN, 3600, 74.0 if h == 0 else 60.0, None) for h in range(24)], bolsa='bybit')
    manifiesto = f'bybit-perp/BTCUSDT/{p.name}\t{p.stat().st_size}\t{__import__("hashlib").sha256(p.read_bytes()).hexdigest()}\n'
    (tmp_path / 'h/_manifiesto.tsv').write_text(manifiesto)
    d = tmp_path / 'd'
    verificar.verifica(tmp_path / 'h', d / '_control', procesos=1)
    rels = [manifiesto.split('\t')[0]]
    derivar.tarea('bybit', 'perpetuo', 'BTC', '2024-03', tmp_path / 'h', d, rels, set(rels), velas=vel)
    v = _lee(d, bolsa='bybit')[:1440]
    assert (v.cobertura[:40] == 0).all() and v.volumen_base[:40].isna().all() and (v.cobertura[40:] == 1).all()


# ---------- la tabla de precios, aparte ----------
def _precio(tmp_path, monkeypatch, filas_bybit=None, diario=None):
    from investigacion.historia import precio_vela
    pedido = []

    def bybit(mercado, simbolo, a, b, seg):
        pedido.append((mercado, simbolo, a, seg))
        yield from ([filas_bybit] if filas_bybit else [])

    def baja(url):
        pedido.append(url.rsplit('/', 1)[1])
        return diario if 'daily' in url else None
    monkeypatch.setattr(V, 'filas_bybit', bybit)
    monkeypatch.setattr(V, 'baja_con_suma', baja)
    rc = precio_vela.main(['--derivados', str(tmp_path / 'd')])
    con = duckdb.connect()
    t = con.sql(f"SELECT epoch_us(ts) // 60000000 - {T0 // MIN} m, * EXCLUDE (ts) FROM '{tmp_path}/d/precio_vela/datos.parquet'").fetchall()
    return rc, t, pedido, _tsv(tmp_path / 'd/_control/precio_vela.tsv')


def _kline(k, o, h, l, c, v):  # noqa: E741
    return [str(T0 + k * MIN), str(o), str(h), str(l), str(c), str(v), '1']


def test_precio_vela_solo_minutos_sin_dato_y_lo_que_no_existe(tmp_path, monkeypatch):
    _cinta(tmp_path / 'd', np.full(1440, 0.5), cobertura=_hueco(5, 6, 7, 8), bolsa='bybit', mercado='spot')
    antes = (tmp_path / 'd/velas_1m/bolsa=bybit/mercado=spot/simbolo=BTC/mes=2024-03/datos.parquet').read_bytes()
    # de la mas nueva a la mas vieja, como la API; el 7 repetido, el 8 imposible (precio 0), el 4 no se ha pedido, el 6 sin volumen
    filas = [_kline(8, 1, 2, 0, 1, 1), _kline(7, 10, 12, 9, 11, 3), _kline(7, 99, 99, 99, 99, 3), _kline(6, 8, 8, 8, 8, 0),
             _kline(5, 7, 8, 6, 8, 2), _kline(4, 7, 8, 6, 8, 2)]
    rc, t, pedido, cuenta = _precio(tmp_path, monkeypatch, filas)
    k = ('bybit', 'spot', 'BTC')
    assert rc == 0 and t == [(5, *k, 7, 8, 6, 8, 'bybit_kline_1m'), (6, *k, 8, 8, 8, 8, 'bybit_kline_1m_sin_operaciones'),
                             (7, *k, 10, 12, 9, 11, 'bybit_kline_1m')]
    assert [cuenta[0][c] for c in ('minutos_sin_dato', 'con_precio', 'de_ellos_sin_operaciones', 'sin_precio')] == ['4', '3', '1', '1']
    p = tmp_path / 'd/precio_vela/datos.parquet'
    uno = p.read_bytes()
    _, t2, _, _ = _precio(tmp_path, monkeypatch, None)  # la segunda vez la bolsa no da nada: lo que ya habia no se pierde
    assert t2 == t and p.read_bytes() == uno
    assert (tmp_path / 'd/velas_1m/bolsa=bybit/mercado=spot/simbolo=BTC/mes=2024-03/datos.parquet').read_bytes() == antes


def test_precio_vela_de_binance_sale_del_fichero_diario(tmp_path, monkeypatch):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        z.writestr('x.csv', ''.join(f'{T0 + k * MIN},{100 + k},{110 + k},{90 + k},{105 + k},2,0,1,1,1,1,0\n' for k in range(1440)))
    _cinta(tmp_path / 'd', np.full(1440, 0.5), cobertura=_hueco(3))
    _cinta(tmp_path / 'd', np.full(1440, 0.5), cobertura=_hueco(3), bolsa='okx')  # OKX no entra
    rc, t, pedido, _ = _precio(tmp_path, monkeypatch, diario=b.getvalue())
    assert (rc, t, pedido) == (0, [(3, 'binance', 'perpetuo', 'BTC', 103, 113, 93, 108, 'binance_klines_1m')], ['BTCUSDT-1m-2024-03-01.zip'])
