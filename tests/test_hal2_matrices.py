"""HAL-2 · SLA-N6 y SLA-N7: las dos matrices contestan lo mismo con el canal parado, y las bolsas y el combinado salen de los
mismos cubos de 5 s cuando el corte cae dentro de uno. Con las tablas de verdad (tests/sla_base.py)."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sla_base import (
    CONTADO,
    CORTE,
    FUTUROS,
    MIN,
    SEG,
    S,
    cubo,
    cubos,
    mercado,
    minutos,
    ms,
    perdida,
)

from app.scalp_logic import cvd_matrix, delta_matrix

VENTANAS = [("1m", 60), ("5m", 300), ("15m", 900)]
MILI = timedelta(milliseconds=1)


async def _las_dos(c, corte):
    filas = {f["window"]: f for f in await delta_matrix(c, S, VENTANAS, as_of=corte)}
    cvd = (await cvd_matrix(c, S, corte))["windows"]
    return filas, {w: cvd[w] for w, _ in VENTANAS}


# ---------------------------------------------------------------------------------------------- SLA-N6 · la cola
@pytest.mark.parametrize(("callado", "hay"), [
    (timedelta(seconds=5), True), (timedelta(seconds=30), False), (timedelta(seconds=30) + MILI, False), (timedelta(seconds=70), False),
    (timedelta(seconds=106), False)])
async def test_n6_con_el_canal_parado_las_dos_dicen_lo_mismo(callado, hay):
    """El canal calla y el ultimo cubo abrio hace `callado` (30 s: la regla de siempre de delta_matrix y del contado).
    CAP-3: esta lectura es del pasado, y ahi los cinco cubos que faltan a los 30 s ya tenian que estar; en vivo es test_cap3 quien lo mira."""
    corte = CORTE - 5 * SEG + callado
    async with mercado() as c:
        for pata in (FUTUROS, CONTADO):
            await cubos(c, CORTE - 20 * MIN, CORTE, 20, 10, pata=pata)
        filas, cvd = await _las_dos(c, corte)
        for w, _ in VENTANAS:
            assert cvd[w]["futures"] == filas[w]["fut_delta"] and cvd[w]["spot"] == filas[w]["spot_delta"], w
            assert (cvd[w]["futures"] is not None) is hay, w
            estado = cvd[w]["futures_status"]
            assert estado["available"] is hay
            if not hay:  # sin dato no es cero, ni un lado, ni una edad
                assert (estado["reason"], estado["freshness"], estado["end_gap_seconds"]) == ("internal_gap" if callado == timedelta(seconds=30) else "missing_recent_bucket", "unavailable", None)
                assert cvd[w]["fut_imbalance"] is cvd[w]["fut_net_rate_usd_per_min"] is cvd[w]["diff_spot_futures"] is None
                assert {v["futures"] for v in cvd[w]["by_venue"].values()} == {None}


async def test_n6_vuelve_en_cuanto_llega_un_cubo_y_la_perdida_declarada_manda_en_el_motivo():
    corte = CORTE + 65 * SEG
    async with mercado() as c:
        await cubos(c, CORTE - 20 * MIN, CORTE, 20, 10)
        gid = await perdida(c, CORTE, CORTE + MIN)
        assert (await _las_dos(c, corte))[1]["5m"]["futures_status"]["reason"] == "data_gap"
        await c.execute("DELETE FROM data_gap WHERE id=$1", gid)
        for ts in (corte - 5 * SEG, corte - 10 * SEG, corte - 5 * SEG):  # tarde, en desorden y repetido
            await cubo(c, ts, 20, 10)
        filas, cvd = await _las_dos(c, corte)
        # 75 s sin cubos por medio: es el hueco interno, que ya median las dos con la misma vara
        assert cvd["15m"]["futures"] == filas["15m"]["fut_delta"] is None
        assert cvd["15m"]["futures_status"]["reason"] == "internal_gap"


# ------------------------------------------------------------------------------------------- SLA-N7 · el cubo del corte
C = CORTE + 2 * SEG


async def _bolsas_y_combinado(c, corte=C) -> dict:
    cvd = (await cvd_matrix(c, S, corte))["windows"]
    return {(w, p): (cvd[w][p], sum(v[p] for v in cvd[w]["by_venue"].values())) for w in ("1m", "5m", "1h") for p in ("spot", "futures")}


async def _venue(c, pata, venue: str, compra: float, evento: int) -> None:
    """El cubo del corte de UNA bolsa, como lo escribe el colector."""
    nombre, simbolo, grande = pata
    await c.execute(
        f"INSERT INTO {nombre}_trades_realtime (ts,symbol,exchange,venue_count,buy_vol_usd,sell_vol_usd,{grande}_buy_usd,{grande}_sell_usd,"
        "trade_count,last_px,last_event_ms) VALUES ($1,$2,$3,$4,$5,0,0,0,1,100,$6)", CORTE, simbolo, venue, 1 + (venue == "combined"), compra, evento)


async def _dia(c) -> None:
    """20 y 10 por cubo en cada bolsa y su suma en el combinado; una hora de agregado y diez minutos de cubos."""
    for pata in (FUTUROS, CONTADO):
        await minutos(c, CORTE - 70 * MIN, CORTE - 10 * MIN, 240, 120, pata=pata)
        await cubos(c, CORTE - 10 * MIN, CORTE, 20, 10, pata=pata)
        for t in ("realtime", "agg"):
            await c.execute(f"UPDATE {pata[0]}_trades_{t} SET buy_vol_usd=2*buy_vol_usd, sell_vol_usd=2*sell_vol_usd WHERE exchange='combined'")


@pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
@pytest.mark.parametrize(("bybit", "entra"), [(-1, True), (0, True), (1, False), (2500, False)])
async def test_n7_el_corte_dentro_de_un_cubo_suma_lo_mismo_por_bolsas_y_combinado(pata, bybit, entra):
    """Binance opero solo antes del corte; Bybit, `bybit` ms despues de el. El combinado lleva la ultima de las dos."""
    async with mercado() as c:
        await _dia(c)
        limpio = await _bolsas_y_combinado(c)
        await _venue(c, pata, "combined", 1007, ms(C) + bybit)
        await _venue(c, pata, "bybit", 1000, ms(C) + bybit)
        await _venue(c, pata, "binance", 7, ms(C) - 1500)
        d = await _bolsas_y_combinado(c)
        assert {k: a - b for k, (a, b) in d.items()} == dict.fromkeys(d, 0), d
        for (w, p), (a, _) in d.items():
            assert a - limpio[w, p][0] == (1007 if entra and (p == "futures") is (pata is FUTUROS) else 0), (w, p)


@pytest.mark.parametrize("pata", [FUTUROS, CONTADO], ids=["futuros", "contado"])
async def test_n7_en_vivo_la_bolsa_que_ya_opero_espera_a_la_otra(pata):
    """El mismo cubo leido en el corte: Bybit aun no ha operado en el y su fila combinada no existe."""
    async with mercado() as c:
        await _dia(c)
        limpio = await _bolsas_y_combinado(c)
        await _venue(c, pata, "binance", 7, ms(C) - 1500)
        assert await _bolsas_y_combinado(c) == limpio


async def test_n7_un_cubo_cerrado_de_una_sola_bolsa_no_es_un_total():
    """Fuera del cubo del corte: el que abrio 5 s justos antes ya esta cerrado y entra con lo que tenga. CAP-3: si la fila del total no esta,
    de la otra bolsa no se sabe nada, y la ventana del futuro va sin cifra (antes, el total sin ese cubo). El contado, entero, no se toca."""
    async with mercado() as c:
        await _dia(c)
        for pata in (FUTUROS, CONTADO):
            await cubos(c, CORTE, CORTE + 5 * SEG, 20, 10, pata=pata)
        limpio = (await cvd_matrix(c, S, CORTE + 5 * SEG))["windows"]["5m"]
        await c.execute("DELETE FROM futures_trades_realtime WHERE ts=$1 AND exchange <> 'binance'", CORTE)
        d = (await cvd_matrix(c, S, CORTE + 5 * SEG))["windows"]["5m"]
        assert d["futures"] is d["by_venue"]["bybit"]["futures"] is d["by_venue"]["binance"]["futures"] is None
        assert d["futures_status"]["reason"] == "internal_gap"
        assert d["spot"] == limpio["spot"] and limpio["futures"] is not None
        antes = await _bolsas_y_combinado(c, CORTE + 5 * SEG - MILI)  # un milisegundo antes sigue siendo el del corte
        assert antes["5m", "futures"][0] == antes["5m", "futures"][1]
