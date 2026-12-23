"""LR7 (LR5-N3) · sin CVD spot en la ultima sesion, la racha y la pendiente del setup son null, con su motivo, y no 0."""

from __future__ import annotations

from datetime import date

import pytest
import test_l35_diario_mascara as l35
from test_lr5_diario import LECTORES, leidas  # noqa: F401 -- leidas es una fixture

from app.interpretation import evaluate_setups

SPOT = {"feed": "spot_trades", "market": "spot", "symbol": "BTC"}


@pytest.mark.parametrize("lector", LECTORES)
async def test_sin_spot_en_la_ultima_la_racha_y_la_pendiente_son_null(leidas, lector) -> None:  # noqa: F811
    async with l35.base() as c:
        await l35.siembra(c)
        antes = await LECTORES[lector](c)
        assert (antes["daily_streak"], antes["daily_flow_source"]) == (1, "cvd_spot_usd (Binance+Bybit)")
        await l35.hueco(c, *l35.dentro(l35.ULTIMA), **SPOT)
        r = await LECTORES[lector](c)
        assert (r["daily_streak"], r["daily_slope"]) == (None, None)
        assert r["daily_flow_source"].endswith(f"sin dato: la última sesión ({l35.ULTIMA}) no tiene CVD spot")
        # lo que vota no cambia: ni el 0 ni el null cumplen una condicion de racha o de pendiente
        textos = {t for s in r["setups"] for t in s["matched"]}
        assert not {t for t in textos if "Racha" in t or "acumulado" in t}


async def test_los_tres_lectores_dicen_lo_mismo(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await l35.siembra(c)
        for cual in (None, 2, 4, 5):
            if cual is not None:
                await l35.hueco(c, *l35.dentro(l35.SESIONES[cual]), **SPOT)
            dichos = [{k: (await LECTORES[x](c))[k] for k in ("daily_streak", "daily_slope", "daily_flow_source")} for x in LECTORES]
            assert dichos[0] == dichos[1] == dichos[2]


def fila(spot, cum, dia=11) -> dict:
    return {"session_date": date(2026, 12, dia), "cvd_spot_usd": spot, "cumulative_spot": cum}


@pytest.mark.parametrize("filas,racha,pendiente", [
    ([fila(1.0, 1.0, 10), fila(0.0, 1.0)], 0, 0.0),  # un cero MEDIDO sigue siendo plano
    ([fila(1.0, 1.0, 10), fila(None, None)], None, None),
    ([fila(1.0, 1.0, 10), fila(float("nan"), None)], None, None),
    ([fila(None, None, 10), fila(5.0, 5.0)], 1, None),  # una sola sesion no tiene pendiente
    ([fila(5.0, 5.0)], 1, None),
    ([fila(3.0, 3.0, 9), fila(None, None, 10), fila(5.0, 5.0)], 1, None),
    ([], None, None),
])
def test_plano_es_un_cero_medido(filas, racha, pendiente) -> None:
    r = evaluate_setups({}, filas)
    assert (r["daily_streak"], r["daily_slope"]) == (racha, pendiente)
    assert ("sin dato" in r["daily_flow_source"]) is (racha is None or pendiente is None)


@pytest.mark.parametrize("como", ["tabla", "hueco"])
async def test_la_racha_de_daily_es_null_con_su_motivo(como) -> None:
    async with l35.base() as c:
        await l35.siembra(c)
        antes = await l35.pide(c)
        assert (antes["streak"], antes["streak_source"]) == (1, "cvd_spot_usd")
        if como == "tabla":
            await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=NULL WHERE session_date=$1", l35.ULTIMA)
        else:
            await l35.hueco(c, *l35.dentro(l35.ULTIMA), **SPOT)
        r = await l35.pide(c)
        assert r["streak"] is None and set(r) == set(antes)
        assert r["streak_source"] == f"cvd_spot_usd · racha sin dato: la última sesión ({l35.ULTIMA}) va sin CVD spot"
        await c.execute("DELETE FROM data_gap")
        await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=0 WHERE session_date=$1", l35.ULTIMA)
        r = await l35.pide(c)
        assert (r["streak"], r["streak_source"]) == (0, "cvd_spot_usd"), "un cero medido sigue siendo plano"


async def test_sin_sesiones_la_racha_de_daily_no_es_cero() -> None:
    async with l35.base() as c:
        r = await l35.pide(c)
        assert (r["streak"], r["streak_source"]) == (None, "cvd_spot_usd · racha sin dato: no hay sesiones")
