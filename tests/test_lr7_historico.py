"""LR7 (LR5-N2) · el historico diario del sobre calla las cifras que calla /api/daily, y las calla antes de acumular y de
sacar percentiles."""

from __future__ import annotations

import json
from datetime import date, timedelta

import pytest
import test_l35_diario_mascara as l35
from slc_base import de_la_definicion_de_hoy
from test_lr5_diario import leidas  # noqa: F401 -- fixture: una foto cualquiera

from app import ai_context
from app.config import WS_SYMBOL_MAP
from app.metrics import session_bounds

SPOT = {"feed": "spot_trades", "market": "spot", "symbol": "BTC"}
SIMBOLOS = ["BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"]
# cifra del historico: la de /api/daily que tiene que coincidir con ella
IGUALES = {k: k for k in ("price_open", "price_close", "price_chg_pct", "cvd_spot_usd", "cvd_fut_usd", "cvd_diff_usd", "cvd_fut_2v_usd",
                          "cvd_diff_2v_usd", "oi_close", "oi_chg_usd", "fr_avg", "volume_usd", "long_liq_usd", "short_liq_usd")}
IGUALES |= {"cum_spot": "cumulative_spot", "cum_diff": "cumulative_diff"}


async def historico(c, sesiones=60) -> dict:
    return await ai_context.daily_history(c, l35.SIMBOLO, sesiones)


async def iguales_que_daily(c) -> dict:
    r, daily = await historico(c), (await l35.pide(c))["rows"]
    for s, d in zip(r["series"], daily, strict=True):
        assert s["session_date"] == str(d["session_date"])
        assert {k: s[k] for k in IGUALES} == {k: ai_context.compact_value(d[v]) for k, v in IGUALES.items()}, s["session_date"]
    return r


@pytest.mark.parametrize("cual", [0, 3, 5], ids=["primera", "en-medio", "ultima"])
@pytest.mark.parametrize("feed", ["ohlcv_1min", "spot_trades", "futures_trades", "open_interest_5min", "funding_rate"])
async def test_calla_lo_que_calla_daily(feed, cual) -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        limpio = await iguales_que_daily(c)
        await l35.hueco(c, *l35.dentro(l35.SESIONES[cual]), **({"feed": feed} | (SPOT if feed == "spot_trades" else {})))
        r = await iguales_que_daily(c)
        assert r != limpio and f"en {l35.SESIONES[cual]}" in r["note"] and "hueco declarado" in r["note"]
        assert set(r) == set(limpio) and set(r["series"][0]) == set(limpio["series"][0])  # ninguna clave nueva


async def test_el_acumulado_deja_de_ser_un_numero_desde_el_hueco_y_dice_cual() -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        await l35.hueco(c, *l35.dentro(l35.SESIONES[2]), **SPOT)
        await l35.hueco(c, *l35.dentro(l35.SESIONES[3]), **SPOT)  # dos seguidas
        r = await historico(c)
        assert [s["cum_spot"] for s in r["series"]] == [100.0, -100.0, None, None, None, None]
        assert [s["cum_fut"] for s in r["series"]] == [300.0, 800.0, 700.0, 900.0, 200.0, 3200.0]
        assert r["totals"]["cvd_spot_usd"] is None and r["totals"]["sessions_spot_unmeasured"] == 2
        assert f"cum_spot desde la sesion {l35.SESIONES[2]}" in r["field_notes"]["cum_*"]
        assert f"CVD spot en {l35.SESIONES[2]}, {l35.SESIONES[3]}" in r["note"]
        # la sesion callada que queda fuera de la ventana pedida no toca su acumulado
        dos = await historico(c, 2)
        assert [s["cum_spot"] for s in dos["series"]] == [-900.0, 100.0]
        assert "hueco" not in dos["note"] and "sin las sesiones calladas" in dos["field_notes"]["pct_spot/pct_diff/pct_ret"]


async def test_el_percentil_va_contra_lo_que_hay_y_dice_cuantas() -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        antes = await historico(c)
        assert [s["pct_spot"] for s in antes["series"]] == [40.0, 20.0, 60.0, 80.0, 0.0, 100.0]
        await l35.hueco(c, *l35.dentro(l35.SESIONES[4]), **SPOT)  # la de -900
        r = await historico(c)
        assert [s["pct_spot"] for s in r["series"]] == [25.0, 0.0, 50.0, 75.0, None, 100.0]
        assert r["field_notes"]["pct_spot/pct_diff/pct_ret"].endswith("n de pct_spot 5, pct_diff 5, pct_ret 6")


@pytest.mark.parametrize("de,a,toca", [(0, 1, False), (-1, 0, False), (-1, 1, True)])
async def test_el_borde_de_la_sesion(de, a, toca) -> None:
    """Contra el final de la penultima: el hueco que empieza donde acaba es de la ultima; el que cruza, de las dos."""
    async with l35.base() as c:
        await l35.siembra(c)
        corte = session_bounds(l35.SESIONES[-2])[1]
        await l35.hueco(c, corte + de * l35.MINUTO, corte + a * l35.MINUTO)
        r = await iguales_que_daily(c)
        nulas = [s["session_date"] for s in r["series"] if s["price_close"] is None]
        assert nulas == [str(s) for s in l35.SESIONES[-2:]][0 if de else 1 : 2 if a else 1]
        assert (len(nulas) == 2) is toca


@pytest.mark.parametrize("dia", [date(2026, 3, 8), date(2026, 11, 1)], ids=["23h", "25h"])
async def test_la_sesion_que_cambia_de_hora(dia) -> None:
    async with l35.base() as c:
        sesiones = [dia + timedelta(days=k) for k in range(-2, 4)]
        await l35.siembra(c, sesiones=sesiones)
        await de_la_definicion_de_hoy(c)
        fin = session_bounds(dia)[1]
        await l35.hueco(c, fin - l35.MINUTO, fin)
        r = await iguales_que_daily(c)
        assert [s["session_date"] for s in r["series"] if s["price_close"] is None] == [str(dia)]


@pytest.mark.parametrize("simbolo", SIMBOLOS)
async def test_cada_moneda_con_su_hueco(simbolo) -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        await c.execute("UPDATE daily_session_agg SET symbol=$1", simbolo)
        for otro in SIMBOLOS:
            if otro != simbolo:
                await l35.hueco(c, *l35.dentro(l35.ULTIMA), **(SPOT | {"symbol": WS_SYMBOL_MAP[otro]}))
        assert (await ai_context.daily_history(c, simbolo, 60))["series"][-1]["cvd_spot_usd"] == 1000.0
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), **(SPOT | {"symbol": WS_SYMBOL_MAP[simbolo]}))
        r = await ai_context.daily_history(c, simbolo, 60)
        assert r["series"][-1]["cvd_spot_usd"] is None and r["series"][-1]["cum_spot"] is None


async def test_el_hueco_que_se_cierra_o_se_repite() -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        antes = json.dumps(await historico(c))
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), status="recovered", **SPOT)
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), feed="liquidations")  # el canal en directo no es de estas filas
        assert json.dumps(await historico(c)) == antes, "con el dato entero, byte a byte"
        await c.execute("UPDATE data_gap SET status='unrecoverable', recovered_at=NULL WHERE feed='spot_trades'")
        una = json.dumps(await historico(c))
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), exchange="bybit", **SPOT)
        assert json.dumps(await historico(c)) == una != antes


async def test_los_percentiles_de_la_resta_y_del_precio_tampoco_usan_lo_callado() -> None:
    """Contra una cuenta aparte: la sesion callada ni sale ni ordena a las demas."""
    async with l35.base() as c:
        await l35.siembra(c)
        antes = await historico(c)
        crudas = {k: [f[k] for f in await c.fetch("SELECT * FROM daily_session_agg ORDER BY session_date")]
                  for k in ("cvd_diff_usd", "price_chg_pct")}

        def percentiles(clave: str, sin: int | None) -> list[float | None]:
            quedan = [v for k, v in enumerate(crudas[clave]) if k != sin]
            return [None if k == sin else float(round(sum(o < v for o in quedan) / (len(quedan) - 1) * 100 + 1e-9))
                    for k, v in enumerate(crudas[clave])]

        for clave, pct in (("cvd_diff_usd", "pct_diff"), ("price_chg_pct", "pct_ret")):
            assert [s[pct] for s in antes["series"]] == percentiles(clave, None)
            cual = max(range(5), key=lambda k, clave=clave: abs(crudas[clave][k]))
            await c.execute("DELETE FROM data_gap")
            await l35.hueco(c, *l35.dentro(l35.SESIONES[cual]))  # velas: callan el precio, los futuros y la resta
            despues = [s[pct] for s in (await historico(c))["series"]]
            assert despues == percentiles(clave, cual) != percentiles(clave, None)
            assert [v for k, v in enumerate(despues) if k != cual] != [v for k, v in enumerate(percentiles(clave, None)) if k != cual]


@pytest.mark.parametrize("cual,queda", [(0, False), (1, True), (4, True), (5, False)])
async def test_el_cambio_de_precio_solo_necesita_sus_dos_cierres(cual, queda) -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        entero = (await historico(c))["totals"]["price_change_pct"]
        assert entero is not None
        await l35.hueco(c, *l35.dentro(l35.SESIONES[cual]))
        r = await historico(c)
        assert r["totals"]["price_change_pct"] == (entero if queda else None)
        assert r["totals"]["cvd_fut_usd"] is None and "solo necesita el primer cierre y el ultimo" in r["field_notes"]["totals"]
        await c.execute("DELETE FROM data_gap")
        if queda:  # y sin la fila, tambien
            await c.execute("DELETE FROM daily_session_agg WHERE session_date=$1", l35.SESIONES[cual])
            assert (await historico(c))["totals"]["price_change_pct"] == entero


async def test_el_sobre_lleva_el_corte_de_las_liquidaciones_junto_al_suyo(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await l35.siembra(c)
        sobre = await ai_context._armar_sobre(c, l35.SIMBOLO, profile="lite", bucket_bps=10, corte_modo="none", corte_razon="x")
        dicho = sobre["envelope_cut"]["meaning"]
        assert "long_liq_24h, short_liq_24h, liq_ratio_24h" in dicho and "acaban 5 min antes" in dicho
        assert set(sobre["envelope_cut"]) == {"as_of", "snapshot", "snapshot_reason", "meaning", "same_number_twice"}
