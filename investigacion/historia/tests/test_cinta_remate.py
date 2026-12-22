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
