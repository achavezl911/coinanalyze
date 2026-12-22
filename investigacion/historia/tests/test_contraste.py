"""contraste.py: cada causa plantada en una cinta mala cae, y un dia sano pasa. Y velas.py, de donde sale la referencia."""

import zipfile
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from investigacion.historia import contraste, verificar
from investigacion.historia import velas as V
from investigacion.historia.tests.cinta_util import (
    DIA,
    MIN,
    T0,
    _agg,
    _dia,
    _manifiesto,
    _velas,
    _velas_de,
)


# ---------- contraste.py: cada causa plantada en una cinta mala ----------
def _cinta(d: Path, filas, **cambios):
    """velas_1m de un dia como la escribiria una derivacion sin reparar; cambios: {columna: {minuto: valor}}."""
    n, vol = np.zeros(1440, np.int64), np.zeros(1440)
    for _, t, _, q, _ in filas:
        k = (t - T0) // MIN
        n[k] += 1
        vol[k] += q
    c = {'ts': pa.array([(T0 + k * MIN) * 1000 for k in range(1440)], pa.timestamp('us', 'UTC')), 'volumen_base': vol,
         'n_operaciones': n, 'n_partes': n.copy(), 'cobertura': np.ones(1440, np.int8), 'oi_base': np.full(1440, 100.0)}
    for col, x in cambios.items():
        for k, val in x.items():
            c[col][k] = val
    p = d / 'velas_1m/bolsa=binance/mercado=perpetuo/simbolo=BTC/mes=2024-03/datos.parquet'
    p.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table(c), p)


def _mira(tmp_path, crudo, cinta, velas=None, antes=(), **cambios):
    """rc y filas de dias_no_validos.tsv de contraste.main sobre un solo dia."""
    raiz, d = tmp_path / 'h', tmp_path / 'd'
    _agg(raiz, '2024-02', [(500, T0 - DIA, 1, 1, True)])  # la serie no empieza este mes
    _agg(raiz, '2024-03', [*crudo, *antes])
    _manifiesto(raiz)
    verificar.verifica(raiz, d / '_control', procesos=1)
    _cinta(d, cinta, **cambios)
    _velas(tmp_path / 'v', velas if velas is not None else _velas_de(crudo))
    rc = contraste.main(['--derivados', str(d), '--velas', str(tmp_path / 'v'), '--salida', str(tmp_path / 's'), '--raiz', str(raiz),
                         '--desde', '2024-03-01', '--hasta', '2024-03-01', '--serie', 'binance/perpetuo', '--simbolo', 'BTC',
                         '--procesos', '1'])
    x = [y.split('\t') for y in (tmp_path / 's/dias_no_validos.tsv').read_text().splitlines()]
    return rc, [dict(zip(x[0], y, strict=True)) for y in x[1:]]


def test_contraste_dia_sano_pasa(tmp_path):
    assert _mira(tmp_path, _dia(), _dia()) == (0, [])


def test_contraste_ids_repetidos(tmp_path):
    rc, f = _mira(tmp_path, [x for x in _dia() for _ in (0, 1)], [x for x in _dia() for _ in (0, 1)])
    assert rc == 1 and (f[0]['causa'], f[0]['culpable'], f[0]['ids_repetidos'], f[0]['razon_volumen']) == ('ids_repetidos', 'cinta', '1440', '2')


def test_contraste_ids_repetidos_que_no_se_contaron_pasan(tmp_path):
    assert _mira(tmp_path, [x for x in _dia() for _ in (0, 1)], _dia()) == (0, [])


@pytest.mark.parametrize('de_mas,falla', [(0.0050, False), (0.0051, True), (-0.0050, False), (-0.0051, True)])
def test_contraste_tolerancia_del_volumen(tmp_path, de_mas, falla):
    v = [(t, s, b / (1 + de_mas), n) for t, s, b, n in _velas_de(_dia())]
    rc, f = _mira(tmp_path, _dia(), _dia(), velas=v)
    # las mismas operaciones con otro volumen: tamano, y es la cinta, se separe hacia donde se separe
    assert (rc, [(x['causa'], x['culpable']) for x in f]) == ((1, [('tamano', 'cinta')]) if falla else (0, []))


@pytest.mark.parametrize('ceros,falla', [(7, False), (8, True)])
def test_contraste_minutos_a_cero_con_vela(tmp_path, ceros, falla):
    d = [(i, t, p, 0.001 if 100 <= k < 100 + ceros else q, m) for k, (i, t, p, q, m) in enumerate(_dia())]
    rc, f = _mira(tmp_path, d, d[:100] + d[100 + ceros:])
    assert (rc, [x['causa'] for x in f]) == ((1, ['minutos_sin_operaciones']) if falla else (0, []))


def test_contraste_dia_vacio_cubierto(tmp_path):
    rc, f = _mira(tmp_path, _dia(), [])
    assert rc == 1 and (f[0]['causa'], f[0]['minutos_a_cero_con_vela']) == ('sin_operaciones', '1440')


@pytest.mark.parametrize('oi,falla', [(0.0, True), (-1.0, True), (1e-9, False)])
def test_contraste_oi_no_positivo(tmp_path, oi, falla):
    rc, f = _mira(tmp_path, _dia(), _dia(), oi_base={7: oi})
    assert (rc, [x['causa'] for x in f]) == ((1, ['oi_no_positivo']) if falla else (0, []))


def test_contraste_faltan_operaciones_con_ids_seguidos_no_es_la_vela(tmp_path):
    """SOL 2026-06: la bolsa cuenta en la vela operaciones que no mete en aggTrades."""
    v = [(t, s, b * 1.2, n + 1) if (t - T0) // MIN < 60 else (t, s, b, n) for t, s, b, n in _velas_de(_dia())]
    rc, f = _mira(tmp_path, _dia(), _dia(), velas=v)
    assert rc == 1 and (f[0]['causa'], f[0]['culpable']) == ('faltan_operaciones', 'cinta')
    assert 'no lista esas operaciones' in f[0]['detalle']


def test_contraste_tamano(tmp_path):
    c = [(i, t, p, q * 100 if k < 5 else q, m) for k, (i, t, p, q, m) in enumerate(_dia())]
    rc, f = _mira(tmp_path, c, c, velas=_velas_de(_dia()))
    assert rc == 1 and (f[0]['causa'], f[0]['culpable']) == ('tamano', 'cinta')


def test_contraste_vela_mala_se_dice_y_no_es_fallo(tmp_path):
    v = [(t, s, 0 if 300 <= (t - T0) // MIN < 330 else b, 0 if 300 <= (t - T0) // MIN < 330 else n) for t, s, b, n in _velas_de(_dia())]
    rc, f = _mira(tmp_path, _dia(), _dia(), velas=v)
    assert rc == 0 and (f[0]['causa'], f[0]['culpable']) == ('sobran_operaciones', 'vela')


def test_contraste_sin_vela_es_sin_comparar(tmp_path):
    rc, f = _mira(tmp_path, _dia(), _dia(), velas=[(T0 + 5 * DIA, 60, 1.0, 1)])
    assert rc == 0 and (f[0]['causa'], f[0]['culpable']) == ('sin_vela', 'sin_comparar')


def test_contraste_hueco_declarado_no_falla(tmp_path):
    """Con el fichero diario ya leido, o si la vela tampoco tiene volumen; si no, hueco_con_vela (test_cinta_remate.py)."""
    c = _dia()
    v = [(t, s, 0 if 100 <= (t - T0) // MIN < 300 else b, n) for t, s, b, n in _velas_de(c)]
    rc, f = _mira(tmp_path, c, c[:100] + c[300:], velas=v, cobertura=dict.fromkeys(range(100, 300), 0))
    assert (rc, f) == (0, [])
    _agg(tmp_path / 'h', '2024-03-01', c)
    rc, f = _mira(tmp_path, c, c[:100] + c[300:], cobertura=dict.fromkeys(range(100, 300), 0))
    assert (rc, f) == (0, [])


def test_contraste_sin_fichero_de_velas_no_da_por_bueno(tmp_path):
    _cinta(tmp_path / 'd', _dia())
    with pytest.raises(FileNotFoundError, match='sin velas publicadas'):
        contraste.contrasta_mes(tmp_path / 'd', tmp_path / 'v', 'binance', 'perpetuo', 'BTC', '2024-03', 0, 10**6)


# ---------- velas.py ----------
def test_velas_mensual_con_hueco_se_completa_con_el_diario(tmp_path, monkeypatch):
    def zipa(minutos):
        import io
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('x.csv', ''.join(f'{T0 + k * MIN},1,1,1,1,{k},0,{k},3,1,1,0\n' for k in minutos))
        return b.getvalue()
    pedidas = []

    def baja(url):
        pedidas.append(url.rsplit('/', 1)[1])
        if 'monthly' in url:
            return zipa(k for k in range(2880) if not 100 <= k < 200)
        return zipa(range(1440)) if url.endswith('2024-03-01.zip') else None
    monkeypatch.setattr(V, 'baja_con_suma', baja)
    tope = (T0 + 3 * DIA) * 1000
    assert V.baja_mes(tmp_path, 'binance', 'perpetuo', 'BTC', '2024-03', tope) == 2880
    assert pedidas == ['BTCUSDT-1m-2024-03.zip', 'BTCUSDT-1m-2024-03-01.zip', 'BTCUSDT-1m-2024-03-03.zip']
    assert V.baja_mes(tmp_path, 'binance', 'perpetuo', 'BTC', '2024-03', tope) is None  # ya esta hasta ese tope
    t = V.lee_velas(tmp_path, 'binance', 'perpetuo', 'BTC', '2024-03')
    assert t.column('base').to_pylist()[150] == 150 and t.column('n').to_pylist()[0] == 3
