"""Defectos de la fuente plantados, uno por causa, y lo que la derivacion hace con cada uno (ESQUEMA.md)."""

import datetime as dt
import gzip
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from investigacion.historia import derivar, fuentes
from investigacion.historia.tests.cinta_util import (
    DIA,
    MIN,
    T0,
    UTC,
    _agg,
    _deriva,
    _dia,
    _en,
    _lee,
    _okx,
    _velas,
    _velas_de,
    _zip,
)


# ---------- ids repetidos ----------
@pytest.mark.parametrize('veces', [2, 4])
def test_ids_repetidos_cuentan_una_vez(tmp_path, veces):
    dia = _dia()
    _agg(tmp_path / 'h', '2024-03', [f for f in dia for _ in range(veces)])
    r = _deriva(tmp_path / 'h', tmp_path / 'd')
    v = _lee(tmp_path / 'd')
    assert v.volumen_base.sum() == 720 and v.n_operaciones.sum() == 1440
    assert _en(v, T0).apertura == 60000 and _en(v, T0 + 6 * MIN).cierre == 60006  # los precios no se mueven
    assert _lee(tmp_path / 'd', 'histograma').query("tipo == 'ejecucion'").n.sum() == 1440
    f = next(iter(r['ficheros'].values()))
    assert f['duplicados'] == 1440 * (veces - 1) and f['repetidos_dia'] == {'2024-03-01': 1440 * (veces - 1)}


def test_bloque_repetido_lejos_cuenta_una_vez(tmp_path):
    """Spot BTC 2026-02-11: el bloque vuelve a salir despues de otros ids."""
    dia = _dia()
    _agg(tmp_path / 'h', '2024-03', dia[:900] + dia[300:600] + dia[900:])
    _deriva(tmp_path / 'h', tmp_path / 'd')
    assert _lee(tmp_path / 'd').n_operaciones.sum() == 1440


def test_dos_tramos_intercalados_no_son_repetidos(tmp_path):
    """SOL 2023-11: ids que bajan a cada fila sin repetirse. No se pierde ninguna."""
    a, b = _dia()[:720], _dia()[720:]
    _agg(tmp_path / 'h', '2024-03', [x for par in zip(a, b, strict=True) for x in par])
    r = _deriva(tmp_path / 'h', tmp_path / 'd')
    v = _lee(tmp_path / 'd')
    assert v.n_operaciones.sum() == 1440 and (v.cobertura[:1440] == 1).all()
    f = next(iter(r['ficheros'].values()))
    assert (f['duplicados'], f['huecos_id']) == (0, 0)


def test_vistos_entre_lotes():
    v = fuentes.Vistos()
    t = np.arange(10) * 10
    assert v.nuevos(np.array([5, 6, 7]), t[:3]).tolist() == [True] * 3
    assert v.nuevos(np.array([7, 8, 6, 8, 20]), t[:5]).tolist() == [False, True, False, False, True]
    assert v.nuevos(np.array([4, 9, 5, 19, 21]), t[:5]).tolist() == [True, True, False, True, True]
    assert v.t[:, :2].tolist() == [[4, 9], [19, 21]] and fuentes.faltan(v.t)[0][2] == 9


# ---------- dias que el mensual no trae ----------
def test_dia_vacio_en_el_mensual_no_es_cero(tmp_path):
    _agg(tmp_path / 'h', '2024-03', _dia(0, 1000) + _dia(2, 1000 + 2880))
    _deriva(tmp_path / 'h', tmp_path / 'd')
    v = _lee(tmp_path / 'd')
    dentro = v[(v.ts >= '2024-03-02') & (v.ts < '2024-03-03')]
    assert len(dentro) == 1440 and (dentro.cobertura == 0).all()
    assert dentro.volumen_base.isna().all() and dentro.n_operaciones.isna().all()
    h = _lee(tmp_path / 'd', 'velas_1h')
    assert h[h.ts == '2024-03-02 05:00Z'].volumen_base.isna().all()


def test_dia_que_falta_se_toma_del_diario(tmp_path):
    m = _dia(1, 2440)
    # el mensual trae un trozo del dia 2 (y otra vez repetido): manda el diario
    _agg(tmp_path / 'h', '2024-03', _dia(0, 1000) + m[:30] + m[:30] + _dia(2, 3880))
    _agg(tmp_path / 'c', '2024-03-02', m)
    r = _deriva(tmp_path / 'h', tmp_path / 'd', complemento=tmp_path / 'c')
    v = _lee(tmp_path / 'd')
    d2 = v[(v.ts >= '2024-03-02') & (v.ts < '2024-03-03')]
    assert (d2.cobertura == 1).all() and d2.volumen_base.sum() == 720 and d2.n_operaciones.sum() == 1440
    assert r['saltos_de_id'] == [] and (v[v.ts < '2024-03-04'].cobertura == 1).all()


def test_lote_entero_en_el_dia_del_diario(tmp_path):
    """Binance 2022-09: con el dia sustituido mas grande que un lote de lectura no se devuelve ningun lote vacio."""
    _agg(tmp_path, '2024-03', _dia(0, 1000) + _dia(1, 2440) + _dia(2, 3880))
    _agg(tmp_path / 'c', '2024-03-02', _dia(1, 2440))
    rel = 'binance-futuros/BTCUSDT/BTCUSDT-aggTrades-2024-03.zip'
    fs = fuentes.ficheros([rel], 'binance', 'perpetuo', 'BTC', tmp_path / 'c', [rel.replace('.zip', '-02.zip')])
    lotes = [b for f in fs for b in fuentes.lee(f, tmp_path, bloque=8192)]
    assert len(lotes) > 8 and all(b.num_rows for b in lotes) and sum(b.num_rows for b in lotes) == 4320


@pytest.mark.parametrize('en_vela,vale', [(0.5, True), (0.5025, True), (0.5026, False), (9.0, False)])
def test_borde_del_hueco_segun_la_vela(tmp_path, en_vela, vale):
    """Faltan 4 ids entre 10:00 y 10:03: lo de dentro es hueco; cada borde vale si a la vela no le falta mas del 0,5 %."""
    dia = _dia()
    quita = {601, 602}
    filas = [(i + (2 if k > 602 else 0), *r) for k, (i, *r) in enumerate(dia) if k not in quita]
    vel = [(t, s, (en_vela if t == T0 + 600 * MIN else 0.7 if (t - T0) // MIN in quita else b), n) for t, s, b, n in _velas_de(dia)]
    _agg(tmp_path / 'h', '2024-03', filas)
    _deriva(tmp_path / 'h', tmp_path / 'd', velas=_velas(tmp_path / 'v', vel))
    v = _lee(tmp_path / 'd')
    assert [_en(v, T0 + k * MIN).cobertura for k in (599, 600, 601, 602, 603, 604)] == [1, int(vale), 0, 0, 1, 1]
    assert pd.isna(_en(v, T0 + 601 * MIN).volumen_base)
    # la hora con un hueco no da cifras ni histograma; grandes no trae nada de los minutos sin dato
    assert not (_lee(tmp_path / 'd', 'histograma').ts == pd.Timestamp('2024-03-01 10:00', tz='UTC')).any()


def test_sin_vela_el_borde_no_se_da_por_bueno(tmp_path):
    f = _dia()
    _agg(tmp_path / 'h', '2024-03', f[:600] + f[603:])
    _deriva(tmp_path / 'h', tmp_path / 'd')
    v = _lee(tmp_path / 'd')
    assert [_en(v, T0 + k * MIN).cobertura for k in range(598, 605)] == [1, 0, 0, 0, 0, 0, 1]


def test_fuente_sin_ids_la_vela_dice_el_hueco(tmp_path):
    """Una hora sin operaciones con volumen en la vela es hueco; con vela a 0, es un cero de verdad."""
    dia = [f for f in _dia() if not 300 <= (f[1] - T0) // MIN < 420]
    dia = [(1000 + k, *f[1:]) for k, f in enumerate(dia)]  # ids seguidos: la cadena no dice nada
    vel = [(T0 + h * 60 * MIN, 3600, 30 if h != 6 else 0, None) for h in range(24)]
    _agg(tmp_path / 'h', '2024-03', dia)
    _deriva(tmp_path / 'h', tmp_path / 'd', velas=_velas(tmp_path / 'v', vel))
    v = _lee(tmp_path / 'd')
    assert {_en(v, T0 + k * MIN).cobertura for k in range(300, 360)} == {0}
    cero = _en(v, T0 + 380 * MIN)
    assert (cero.cobertura, cero.volumen_base) == (1, 0)


def test_operaciones_sueltas_que_faltan(tmp_path):
    """Bybit 2023: el dia queda corto; salen solo los minutos que no casan. Si es la vela la corta, no se toca nada."""
    vel = _velas_de(_dia())
    larga = [(t, s, b * 3 if k % 100 == 0 else b, n) for k, (t, s, b, n) in enumerate(vel)]
    corta = [(t, s, 0 if k % 100 == 0 else b, 0) for k, (t, s, b, n) in enumerate(vel)]
    _agg(tmp_path / 'h', '2024-03', _dia())
    _deriva(tmp_path / 'h', tmp_path / 'd', velas=_velas(tmp_path / 'v', larga))
    v = _lee(tmp_path / 'd')[:1440]
    assert (v.cobertura == 0).sum() == 15 and v[v.cobertura == 0].ts.dt.minute.iloc[1] == 40
    _deriva(tmp_path / 'h', tmp_path / 'd2', velas=_velas(tmp_path / 'v2', corta))
    assert (_lee(tmp_path / 'd2')[:1440].cobertura == 1).all()


# ---------- antes de cotizar ----------
def test_sin_filas_antes_de_la_primera_operacion(tmp_path):
    _agg(tmp_path / 'h', '2024-03', [f for f in _dia() if f[1] >= T0 + 420 * MIN])
    _deriva(tmp_path / 'h', tmp_path / 'd')
    v = _lee(tmp_path / 'd')
    assert v.ts.min() == pd.Timestamp('2024-03-01 07:00', tz='UTC') and _en(v, T0 + 420 * MIN).cobertura == 1


# ---------- unidad de OKX ----------
@pytest.mark.parametrize('en_fichero,base_vela,espera', [(500, 5.0, 5.0), (5.0, 5.0, 5.0), (500, 3.0, None)])
def test_unidad_de_okx_por_fichero(tmp_path, en_fichero, base_vela, espera):
    """500 contratos o 5 BTC son lo mismo: lo dice la vela. Si no casa con ninguna unidad, el fichero no entra."""
    ini = T0 + 16 * 60 * MIN
    _okx(tmp_path / 'h', '2024-03-02', [(10 + k, ini + k * 60 * MIN + 1, 60000, en_fichero, 'buy') for k in range(24)])
    vel = _velas(tmp_path / 'v', [(ini + k * 60 * MIN, 3600, base_vela, None) for k in range(24)], bolsa='okx')
    _deriva(tmp_path / 'h', tmp_path / 'd', bolsa='okx', velas=vel)
    f = _en(_lee(tmp_path / 'd', bolsa='okx'), ini)
    assert pd.isna(f.volumen_base) if espera is None else f.volumen_base == pytest.approx(espera)


# ---------- tamanos con un factor de mas ----------
@pytest.mark.parametrize('vela_ok', [True, False])
def test_tamano_por_cien_solo_si_la_vela_lo_confirma(tmp_path, monkeypatch, vela_ok):
    dia = _dia()
    malo = [(i, t, p, q * 100 if 600 <= k < 606 else q, m) for k, (i, t, p, q, m) in enumerate(dia)]
    monkeypatch.setattr(fuentes, 'TAMANOS_CON_FACTOR', {'BTCUSDT-aggTrades-2024-03.zip': [(1600, 1605, 100.0)]}, raising=False)
    vel = [(t, s, b if vela_ok or (t - T0) // MIN != 602 else 7.0, n) for t, s, b, n in _velas_de(dia)]
    _agg(tmp_path / 'h', '2024-03', malo)
    _deriva(tmp_path / 'h', tmp_path / 'd', velas=_velas(tmp_path / 'v', vel))
    v = _lee(tmp_path / 'd')
    assert [_en(v, T0 + k * MIN).volumen_base for k in (599, 600, 605, 606)] == [0.5] * 4
    medio = _en(v, T0 + 602 * MIN).volumen_base
    assert medio == 0.5 if vela_ok else pd.isna(medio)
    assert _lee(tmp_path / 'd', 'grandes').empty  # 0,5 BTC son 30.000 USD; x100 daria seis «grandes»


# ---------- OI ----------
def _metricas(ext: Path, lecturas):
    """lecturas: {minuto del 1 de marzo: oi}; la vispera cierra con 100."""
    for d, filas in ((T0 - DIA, {1435: 100}), (T0, lecturas)):
        dia = dt.datetime.fromtimestamp(d / 1000, UTC)
        _zip(ext / f'binance-vision/metrics/BTCUSDT-metrics-{dia:%Y-%m-%d}.zip',
             'create_time,symbol,sum_open_interest,sum_open_interest_value\n' + ''.join(
                 f'{dia + dt.timedelta(minutes=m):%Y-%m-%d %H:%M:%S},BTCUSDT,{v},{v * 10}\n' for m, v in lecturas_orden(filas)))


def lecturas_orden(f):
    return sorted(f.items(), reverse=True)  # al reves: el orden del fichero no manda


def test_oi_no_positivo_y_lecturas_parciales(tmp_path):
    """En Binance manda el episodio (test_cinta_remate.py): de las 00:05 a las 01:40, sin una hora buena entre dos rupturas."""
    _agg(tmp_path / 'h', '2024-03', _dia())
    _metricas(tmp_path / 'e', {5: 0, 10: 50, 55: 100, 60: 0, 65: 50, 70: 89.9, 75: 90, 80: 95, 90: 50, 95: 50, 100: -1, 200: 60})
    r = _deriva(tmp_path / 'h', tmp_path / 'd', externo=tmp_path / 'e')
    v = _lee(tmp_path / 'd')
    oi = {m: _en(v, T0 + (m + 4) * MIN).oi_base for m in (5, 10, 55, 60, 65, 70, 75, 80, 90, 95, 100, 200)}
    nulos = {m for m, x in oi.items() if pd.isna(x)}
    assert nulos == {5, 10, 55, 60, 65, 70, 75, 80, 90, 95, 100}
    assert not (v.oi_base <= 0).any() and not (v.oi_usd <= 0).any()
    assert (len(r['oi_no_positivo']), len(r['oi_parcial'])) == (3, 8)


def test_oi_de_bybit_sigue_con_su_regla(tmp_path):
    # 0 a las 01:00; despues 50 (parcial), 89,9 y 90 (borde del 10 %), y 50 justo a los 30 min y uno de 5 min mas tarde
    x = {0: 100, 5: 0, 10: 50, 55: 100, 60: 0, 65: 50, 70: 89.9, 75: 90, 80: 95, 90: 50, 95: 50, 100: -1, 200: 60}
    p = tmp_path / 'e/oficiales/bybit_oi_5min_BTCUSDT.csv'
    p.parent.mkdir(parents=True)
    p.write_text('ts_ms,open_interest\n' + ''.join(f'{T0 + m * MIN},{v}\n' for m, v in lecturas_orden(x)))
    b = tmp_path / 'h/bybit-perp/BTCUSDT/BTCUSDT2024-03-01.csv.gz'
    b.parent.mkdir(parents=True)
    b.write_bytes(gzip.compress(('timestamp,symbol,side,size,price,tickDirection,trdMatchID\n' + ''.join(
        f'{T0 / 1000 + k * 60 + 0.5:.4f},BTCUSDT,Buy,1,60000,PlusTick,x{k}\n' for k in range(1440))).encode()))
    rel = f'bybit-perp/BTCUSDT/{b.name}'
    r = derivar.tarea('bybit', 'perpetuo', 'BTC', '2024-03', tmp_path / 'h', tmp_path / 'd', [rel], {rel}, externo=tmp_path / 'e')
    v = _lee(tmp_path / 'd', bolsa='bybit')
    assert {m for m in x if pd.isna(_en(v, T0 + (m + 4) * MIN).oi_base)} == {5, 10, 60, 65, 70, 90, 100}
    assert (len(r['oi_no_positivo']), len(r['oi_parcial'])) == (3, 4)


# ---------- con datos sanos nada cambia ----------
def test_mes_sano_igual_con_y_sin_lo_nuevo(tmp_path):
    f = _dia() + _dia(1, 2440, q=1.5)
    _agg(tmp_path / 'h', '2024-03', f)
    _deriva(tmp_path / 'h', tmp_path / 'a')
    _deriva(tmp_path / 'h', tmp_path / 'b', velas=_velas(tmp_path / 'v', _velas_de(f)))
    for t in ('velas_1m', 'velas_1h', 'grandes', 'histograma'):
        pd.testing.assert_frame_equal(_lee(tmp_path / 'a', t), _lee(tmp_path / 'b', t))
    v = _lee(tmp_path / 'b')
    assert (v.cobertura[:2880] == 1).all() and v.volumen_base.sum() == 720 + 2160


def test_hecho_dice_lo_que_se_quito(tmp_path):
    f = _dia()
    _agg(tmp_path / 'h', '2024-03', f[:600] + f[603:])
    _deriva(tmp_path / 'h', tmp_path / 'd')
    r = json.loads((tmp_path / 'd/_hecho/binance_perpetuo_BTC_2024-03.json').read_text())
    assert r['saltos_de_id'] == [['2024-03-01T09:59:00Z', '2024-03-01T10:03:00Z', 3]]
    assert r['minutos_sin_dato'] == [['2024-03-01T09:59:00Z', '2024-03-01T10:03:00Z']]
