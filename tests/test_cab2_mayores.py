"""CAB-2 (CAP6-N3) · al reparar velas de 1 min, las de 5 min, 4 horas y del dia y las sesiones que las contienen quedan con su suma, por poco que
se aparten. Contra un Postgres de verdad y una bolsa falsa por HTTP."""
from __future__ import annotations

import json

import pytest
import ses1_mercado as M
import test_vel1_velas as V1
from test_vel1_velas import (  # noqa: F401  (_hoy y web, fixtures)
    BTC,
    UN_DIA,
    _hoy,
    corre,
    esquema,
    filas,
    lotes,
    pisa,
    siembra,
    todo,
    verdad,
    web,
)

from app.metrics import session_bounds
from tools.archivo import repone_velas as V

MAYORES = {"5min": 300, "4hour": 14_400, "daily": 86_400}


async def _sesiones(c) -> list[str]:
    return [f[0] for f in await c.fetch("SELECT row_to_json(d)::text FROM daily_session_agg d ORDER BY session_date")]


async def _monta(c, monkeypatch, *, mal: float = .97):
    """Tres dias buenos, con una sesion entera dentro; un minuto con el volumen `mal` y las velas que lo contienen sumadas con el."""
    monkeypatch.setenv("DAILY_LOOKBACK_DAYS", "2")
    V.get_settings.cache_clear()
    a, b = V1.DIA, V1.DIA + 3 * UN_DIA
    for i in ("1min", *MAYORES):
        await siembra(c, i, a, b)
    sesion = a + UN_DIA
    t = int(session_bounds(sesion)[0].timestamp()) + 3600
    if (t - V._seg(a)) // 60 == V1.CALMA:
        t += 60
    # La bolsa falsa calla un minuto al dia; aqui la sesion se quiere entera.
    for d in (a, sesion):
        x = V._seg(d) + V1.CALMA * 60
        await pisa(c, "1min", x, verdad(x - 60, 60))
    buena = verdad(t, 60)
    dv = round(buena[4] * (1 - mal), 3) or .001
    corta = (*buena[:4], round(buena[4] - dv, 3), min(buena[5], round(buena[4] - dv, 3)), buena[6], buena[7])
    await pisa(c, "1min", t, corta)
    for i, paso in MAYORES.items():
        g = t - t % paso
        v = verdad(g, paso)
        await pisa(c, i, g, (*v[:4], round(v[4] - dv, 3), round(v[5] - (buena[5] - corta[5]), 3), v[6], v[7]))
    ini, fin = session_bounds(sesion)
    f = await c.fetchrow("""SELECT (array_agg(open ORDER BY ts))[1] AS o, (array_agg(close ORDER BY ts DESC))[1] AS c, max(high) AS h, min(low) AS l,
        sum(volume * close) AS v, sum((2 * buy_volume - volume) * close) AS cvd, sum(tx) AS tx, count(*) AS n
        FROM ohlcv WHERE interval = '1min' AND ts >= $1 AND ts < $2""", ini, fin)
    assert f["n"] == 1440
    nombres = ("price_open", "price_close", "price_high", "price_low", "volume_usd", "cvd_fut_usd", "tx_count")
    await M.nueva(c, BTC, sesion, 1, **dict(zip(nombres, tuple(f)[:7], strict=True)))
    return a, b, t, sesion, buena


def _vale(v):
    return pytest.approx(v, abs=1e-6)


@pytest.fixture(autouse=True)
def _ajustes():
    yield
    V.get_settings.cache_clear()


async def test_por_debajo_del_uno_por_ciento_tambien_se_reparan_y_se_deshacen(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        a, b, t, sesion, _ = await _monta(c, monkeypatch, mal=.97)
        antes, dia = await todo(c), await _sesiones(c)
        rc, dicho = await corre(c, a, b, "1min", tmp_path)               # el ensayo las lista y no toca nada
        assert rc == 0, dicho
        assert (await todo(c), await _sesiones(c), list(tmp_path.glob("*.gz"))) == (antes, dia, [])
        for i, paso in MAYORES.items():
            assert f"distinta {BTC} {i} {V._dice(t - t % paso)} " in dicho, dicho
        assert f"sesion {sesion} {BTC} volume_usd=" in dicho and "sesiones que los contienen=1 cambiarian=1 sin_mirar=0 ensayo" in dicho
        # El umbral de una corrida suya no las ve: por eso se quedaban.
        for i in ("4hour", "daily"):
            assert "distintas=0 " in (await corre(c, a, b, i, tmp_path))[1].splitlines()[-1]

        rc, dicho = await corre(c, a, b, "1min", tmp_path, escribe=True)
        assert rc == 0 and len(lotes(dicho)) == 5, dicho
        for i, paso in MAYORES.items():
            ahora = await filas(c, i)
            assert ahora[t - t % paso] == _vale(verdad(t - t % paso, paso))
        ini, fin = session_bounds(sesion)
        vela = await c.fetchrow("SELECT sum(volume * close) AS v, sum((2 * buy_volume - volume) * close) AS cvd FROM ohlcv"
                                " WHERE interval = '1min' AND ts >= $1 AND ts < $2", ini, fin)
        hay = json.loads((await _sesiones(c))[0])
        assert (hay["volume_usd"], hay["cvd_fut_usd"]) == pytest.approx(tuple(vela), rel=1e-12) and hay["volume_usd"] != json.loads(dia[0])["volume_usd"]
        assert {k for k, x in json.loads(dia[0]).items() if hay[k] != x} <= {"volume_usd", "cvd_fut_usd", "cvd_diff_usd", "updated_at"}

        quedo = await todo(c), await _sesiones(c)
        rc, otra = await corre(c, a, b, "1min", tmp_path, escribe=True)  # la segunda no escribe
        assert rc == 0 and not lotes(otra) and (await todo(c), await _sesiones(c)) == quedo
        for lote in reversed(lotes(dicho)):
            assert await V.deshace(c, tmp_path / f"{lote}.json.gz", escribe=True, retencion=V1.RET)
        assert (await todo(c), await _sesiones(c)) == (antes, dia)       # los mismos bytes


async def test_las_de_un_minuto_ya_reparado_otro_dia_tambien_salen(web, tmp_path, monkeypatch):  # noqa: F811
    """Lo de VEL-1: los minutos ya estan bien y llevan su marca; lo que los contiene se quedo atras."""
    async with esquema() as c:
        a, b, t, sesion, _ = await _monta(c, monkeypatch, mal=.97)
        with monkeypatch.context() as m:                                 # la orden como era
            m.setattr(V, "MAYORES", ())
            m.setattr(V, "_sesiones", lambda *x, **k: _cero())
            assert len(lotes((await corre(c, a, b, "1min", tmp_path, escribe=True))[1])) == 1
        rc, dicho = await corre(c, a, b, "1min", tmp_path)
        assert rc == 0 and dicho.count("distinta ") == 3 and "cambiarian=1 sin_mirar=0" in dicho


async def _cero() -> int:
    return 0


async def test_sin_minutos_cambiados_no_se_mira_nada_mas(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        await siembra(c, "1min", V1.DIA, V1.DIA + UN_DIA)
        g = V._seg(V1.DIA)
        await siembra(c, "5min", V1.DIA, V1.DIA + UN_DIA)
        await pisa(c, "5min", g, (*verdad(g, 300)[:4], 1.0, .5, 1, 1))   # mal, pero ningun minuto suyo se ha tocado
        rc, dicho = await corre(c, V1.DIA, V1.DIA + UN_DIA, "1min", tmp_path)
        assert rc == 0 and "5min" not in dicho and "sesion" not in dicho


async def test_la_sesion_que_sale_del_tramo_o_le_faltan_velas_no_se_toca_y_se_dice(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        a, b, t, sesion, _ = await _monta(c, monkeypatch)
        dia = await _sesiones(c)
        rc, dicho = await corre(c, a, sesion, "1min", tmp_path)      # falta el dia en que acaba
        assert rc == 2 and f"pide del {a} al {sesion + UN_DIA}" in dicho and "cambiarian=0 sin_mirar=1" in dicho
        # un minuto que no esta y que la bolsa tampoco da
        await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", V._hora(V._seg(sesion) + V1.CALMA * 60))
        rc, dicho = await corre(c, a, b, "1min", tmp_path, escribe=True)
        assert rc == 2 and "sin mirar: tiene 1439 velas de 1440" in dicho and await _sesiones(c) == dia, dicho


async def test_la_que_la_pasada_de_cada_hora_rehace_se_dice_y_no_se_escribe(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        a, b, *_ = await _monta(c, monkeypatch)
        monkeypatch.setenv("DAILY_LOOKBACK_DAYS", "30")
        V.get_settings.cache_clear()
        await c.execute("UPDATE daily_session_agg SET long_liq_usd = NULL")   # incompleta: compute_session vuelve a ella
        dia = await _sesiones(c)
        rc, dicho = await corre(c, a, b, "1min", tmp_path, escribe=True)
        assert rc == 0 and "la rehace la pasada de cada hora: volume_usd=" in dicho and await _sesiones(c) == dia


async def test_si_la_fila_de_la_sesion_esta_ocupada_se_dice_y_lo_demas_queda(web, tmp_path, monkeypatch):  # noqa: F811
    async with esquema() as c:
        a, b, t, sesion, _ = await _monta(c, monkeypatch)
        monkeypatch.setattr(V, "VUELTAS", 1)
        dia = await _sesiones(c)

        async def ocupada(*_):
            raise V.S.Cambio("ocupada")
        monkeypatch.setattr(V.SES, "escribe", ocupada)
        rc, dicho = await corre(c, a, b, "1min", tmp_path, escribe=True)
        assert rc == 2 and "sesiones sin escribir" in dicho and await _sesiones(c) == dia and len(lotes(dicho)) == 4
