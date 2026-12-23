"""T57 · lo que sirven las tres rutas (app/funding_bolsas.py) y la cifra anual de carry/matriz (app/carry.py).

(a) funding por bolsa; (b) trimestrales y perpetuo; (c) carry; (d) ninguna respuesta en T usa nada de despues de T;
(e) carry/matriz: identica byte a byte con pagos de 8 h y bien con 4 h; (f) las rutas."""

from __future__ import annotations

import json
import re
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from t57_bolsas import H, base_que_se_deshace, en_punto, planta, serie

from app import funding_bolsas as fb
from app.carry import matriz_de_carry
from app.derivados import HUECO_TRIM_S

BI, BY, OK = fb.VENUES
T0 = datetime(2026, 12, 14, 8, tzinfo=UTC)
AHORA = T0 + timedelta(minutes=5)
S = timedelta(seconds=1)


@pytest.fixture
async def conn():
    async with base_que_se_deshace() as c:
        yield c


def de(cuerpo, venue, lista="bolsas"):
    return next(b for b in cuerpo[lista] if b["venue"] == venue)


# --------------------------------------------------------------------------------------------- (a)
@pytest.mark.parametrize(("horas", "ocho"), [(8, 0.01), (4, 0.02), (2, 0.04), (1, 0.08)])
async def test_a_por_8_h_con_el_intervalo_real(conn, horas, ocho):
    await planta(conn, BI, "SOL", serie(T0, 24 * 4 // horas, horas), horas=horas)
    b = de(await fb.funding_bolsas(conn, "SOL", AHORA), BI)
    assert (b["ultimo_pago_8h_pct"], b["media_3d_8h_pct"], b["intervalo_h"], b["media_3d_n"]) == (ocho, ocho, horas, 72 // horas)
    assert b["hora"] == "2026-12-14T08:00:00Z"


async def test_a_la_media_con_un_cambio_de_intervalo_en_medio(conn):
    """36 h de pagos de 8 h y 36 de 4 h con la misma tasa: lo pagado entre las 72 h, no la media de los pagos."""
    viejos, nuevos = serie(T0 - 40 * H, 6, 8, "0.0001"), serie(T0, 10, 4, "0.0001")
    await planta(conn, BI, "SOL", viejos)
    await planta(conn, BI, "SOL", nuevos, horas=4)
    b = de(await fb.funding_bolsas(conn, "SOL", AHORA), BI)
    dentro = [t for t in viejos | nuevos if t > AHORA - timedelta(days=3)]
    assert len(dentro) == 14 and b["media_3d_n"] == 14
    assert b["media_3d_8h_pct"] == round(14 * 0.0001 * 800 / (10 * 4 + 4 * 8), 6)


async def test_a_el_intervalo_que_al_recibirlo_no_se_sabia_lo_completa_quien_lee(conn):
    await planta(conn, BI, "BTC", serie(T0 - 8 * H, 20, 4), horas=4)
    await planta(conn, BI, "BTC", {T0: "0.0001"}, horas=None)
    b = de(await fb.funding_bolsas(conn, "BTC", AHORA), BI)
    assert b["ultimo_pago_8h_pct"] is None and b["media_3d_8h_pct"] is None and "no se sabe su intervalo" in b["motivos"][0]
    await planta(conn, BI, "BTC", {T0 - 4 * H: "0.0003"}, horas=4, recibido=T0 + 6 * S)  # el que faltaba, tarde
    b = de(await fb.funding_bolsas(conn, "BTC", AHORA), BI)
    assert b["ultimo_pago_8h_pct"] == 0.02 and b["intervalo_h"] == 4 and b["media_3d_n"] == 18 and not b["motivos"][0].startswith("media")


async def test_a_el_percentil_y_su_borde_de_90_pagos(conn):
    pagos = {t: f"0.000{k:03d}" for k, t in enumerate(sorted(serie(T0, 90)))}
    primero = min(pagos)
    await planta(conn, BI, "BTC", {t: x for t, x in pagos.items() if t != primero})
    b = de(await fb.funding_bolsas(conn, "BTC", AHORA), BI)
    assert (b["percentil_90d"], b["n"], b["clase"]) == (None, 89, "SIN CALIBRAR")
    assert any("sin calibrar: 89 pagos" in m for m in b["motivos"])
    await planta(conn, BI, "BTC", {primero: pagos[primero]})
    b = de(await fb.funding_bolsas(conn, "BTC", AHORA), BI)
    assert (b["percentil_90d"], b["n"], b["clase"]) == (99.4, 90, "DESCRIPTIVO")


def test_a_el_borde_de_las_ventanas_es_semiabierto():
    pagos = [fb.Cobro(T0 - k * 8 * H, 0.0001, 8) for k in range(271, -1, -1)]
    assert len(fb.ventana(pagos, T0, 3)[0]) == 9 and len(fb.ventana(pagos, T0 - S, 3)[0]) == 9
    assert fb.ventana(pagos, T0, 3)[0][0].ts == T0 - 64 * H  # el de hace 72 h justas es de la ventana anterior
    assert fb.percentil(pagos, T0) == (50.0, 270, None)


async def test_a_signo_distinto_y_ninguna_media_del_mercado(conn):
    await planta(conn, BI, "ETH", serie(T0, 10))
    await planta(conn, BY, "ETH", serie(T0, 10, 8, "-0.00005"))
    c = await fb.funding_bolsas(conn, "ETH", AHORA)
    assert c["signo_distinto"] is True and c["diferencia_8h_pct"] == 0.015
    assert "signo distinto" in c["frase"] and "Binance 0,0100 % y Bybit -0,0050 %" in c["frase"]
    assert c["sin_dato"] == [{"venue": OK, "motivo": "ningún pago guardado en funding_pago"}]
    assert not [k for k in c if "media" in k] and "media" not in c["frase"]


@pytest.mark.parametrize("otra", ["0", "0.0002"])
async def test_a_cero_no_es_un_signo(conn, otra):
    await planta(conn, BI, "ETH", serie(T0, 10))
    await planta(conn, BY, "ETH", serie(T0, 10, 8, otra))
    assert (await fb.funding_bolsas(conn, "ETH", AHORA))["signo_distinto"] is False


async def test_a_el_pago_que_no_llega_saca_a_la_bolsa_de_la_comparacion(conn):
    await planta(conn, BI, "BTC", serie(T0, 10))
    await planta(conn, BY, "BTC", serie(T0 - 8 * H, 10, 8, "-0.0001"))
    antes = await fb.funding_bolsas(conn, "BTC", T0 + timedelta(minutes=10) - S)
    assert antes["signo_distinto"] is True and len(antes["sin_dato"]) == 1
    c = await fb.funding_bolsas(conn, "BTC", T0 + timedelta(minutes=10))
    assert c["signo_distinto"] is None and c["diferencia_8h_pct"] is None
    assert c["sin_dato"][0] == {"venue": BY, "motivo": "falta el pago de 2026-12-14T08:00:00Z"}
    assert de(c, BY)["media_3d_8h_pct"] is None and "Bybit -" not in c["frase"]


async def test_a_base_vacia_todo_sin_dato(conn):
    c = await fb.funding_bolsas(conn, "BTC", AHORA)
    assert c["bolsas"] == [] and c["signo_distinto"] is None and [s["venue"] for s in c["sin_dato"]] == [BI, BY, OK]
    assert (await fb.carry_bolsas(conn, "BTC", 7, AHORA))["bolsas"] == []
    t = await fb.base_trimestrales(conn, "BTC", AHORA)
    assert t["contratos"] == [] and t["desde"] is None and t["funding_anual_pct"] == {BI: None, BY: None, OK: None}
    assert all(p["base_indice_pct"] is None and p["motivos"] for p in t["perpetuo"])


# --------------------------------------------------------------------------------------------- (b)
async def vivo(conn, ts: datetime, venue: str, symbol: str, marca="101", indice="100", previsto="0.0001",
               proximo: datetime | None = None, recibido: datetime | None = None) -> None:
    perpetuo = symbol in ("BTC", "ETH", "SOL")
    await conn.execute(
        "INSERT INTO derivados_vivo(ts,recibido,venue,symbol,oi_base,oi_usd,marca,indice,funding_previsto,funding_proximo)"
        " VALUES ($1,$2,$3,$4,1000,101000,$5,$6,$7,$8)", ts, recibido or ts, venue, symbol, Decimal(marca), Decimal(indice),
        Decimal(previsto) if perpetuo else None, (proximo or en_punto(ts) + 8 * H) if perpetuo else None)


async def contado(conn, ts: datetime, precio: float) -> None:
    await conn.execute(
        "INSERT INTO spot_trades_realtime(ts,symbol,exchange,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,trade_count,"
        "last_px,last_event_ms,venue_count) VALUES ($1,'BTC','combined',1,1,0,0,2,$2,$3,2)",
        ts.replace(microsecond=0), precio, int(ts.timestamp() * 1000))


@pytest.fixture
async def ahora(conn):
    return (await conn.fetchval("SELECT now()")).replace(microsecond=0)


@pytest.mark.parametrize(("nombre", "vence"), [
    ("BTCUSDT_261225", (2026, 12, 25)), ("BTCUSDT-25DEC26", (2026, 12, 25)), ("BTCUSDZ26", (2026, 12, 25)),
    ("ETHUSDH27", (2027, 3, 26)), ("SOLUSDT_270326", (2027, 3, 26)), ("BTCUSDM27", (2027, 6, 25)), ("BTCUSDU27", (2027, 9, 24)),
    ("BTC", None), ("BTCUSDT", None), ("BTCUSDT_271332", None), ("BTCUSDT-32DEC26", None), ("BNBUSDT_261225", None)])
def test_b_el_vencimiento_sale_del_nombre(nombre, vence):
    assert fb.vencimiento(nombre) == (vence and datetime(*vence, 8, tzinfo=UTC))


async def test_b_base_anual_con_los_dias_reales_y_los_bordes(conn, ahora, monkeypatch):
    dia = timedelta(days=1)
    vencen = {"BTCUSDT_A": 73 * dia, "BTCUSDT_B": 3 * dia, "BTCUSDT_C": 3 * dia - S, "BTCUSDT_D": S, "BTCUSDT_E": 0 * S,
              "BTCUSDT_F": None}
    monkeypatch.setattr(fb, "vencimiento", lambda s: None if vencen[s] is None else ahora + vencen[s])
    for nombre in vencen:
        await vivo(conn, ahora - 5 * S, BI, nombre)
    await vivo(conn, ahora - 5 * S, BI, "ETHUSDT_A", "500")  # de otra moneda: no entra
    c = await fb.base_trimestrales(conn, "BTC", ahora)
    assert [(x["symbol"][-1], x["base_pct"], x["base_anual_pct"]) for x in c["contratos"]] == [
        ("D", 1.0, None), ("C", 1.0, None), ("B", 1.0, round(365 / 3, 2)), ("A", 1.0, 5.0), ("F", 1.0, None)]  # E vencio
    motivos = {x["symbol"][-1]: x["motivo"] for x in c["contratos"]}
    assert "vence en 0,0 días" in motivos["D"] and "se dispara" in motivos["C"] and motivos["B"] is None and "no se reconoce" in motivos["F"]
    assert c["clase"] == "SIN CALIBRAR" and c["n_dias"] == 0 and all(x["edad_s"] == 5.0 for x in c["contratos"])


@pytest.mark.parametrize(("edad", "base"), [(150, 1.0), (151, None)])
async def test_b_un_trimestral_viejo_no_da_base(conn, ahora, edad, base):
    assert fb.VIEJO_TRIM_S == HUECO_TRIM_S
    await vivo(conn, ahora - edad * S, BY, "BTCUSDT-26MAR27")
    (x,) = (await fb.base_trimestrales(conn, "BTC", ahora))["contratos"]
    assert x["base_pct"] == base and (x["base_anual_pct"] is None) == (base is None) and (base is not None or "tope 150" in x["motivo"])


@pytest.mark.parametrize(("edad_fila", "edad_contado", "indice", "spot"), [
    (30, 0, 1.0, 2.0202), (31, 0, None, None), (0, 30, 1.0, 2.0202), (0, 31, 1.0, None)])
async def test_b_el_perpetuo_y_el_limite_de_cada_pata(conn, ahora, edad_fila, edad_contado, indice, spot):
    await vivo(conn, ahora - edad_fila * S, BI, "BTC")
    await contado(conn, ahora - edad_contado * S, 99.0)
    p = de(await fb.base_trimestrales(conn, "BTC", ahora), BI, "perpetuo")
    assert (p["base_indice_pct"], p["base_contado_pct"]) == (indice, spot)
    assert (p["edad_s"], p["contado_edad_s"]) == (edad_fila, edad_contado)
    assert len(p["motivos"]) == (indice is None) + (spot is None)


async def test_b_los_desvios_son_tiempo_medido_y_no_una_ley(conn, ahora):
    d = (await fb.base_trimestrales(conn, "BTC", ahora))["desvios_del_perpetuo"]
    assert [(b["mediana_h"], b["sin_volver_24h_pct"]) for b in d["bolsas"]] == [(3, 8.63), (3, 11.83), (3, 12.5)]
    assert "no una ley" in d["nota"] and all(b["n"] > 11000 for b in d["bolsas"])
    d = (await fb.base_trimestrales(conn, "SOL", ahora))["desvios_del_perpetuo"]
    assert d["bolsas"] == [] and d["motivo"].startswith("sin dato")


async def test_a_el_previsto_con_las_horas_hasta_su_pago(conn, ahora):
    ultimo = en_punto(ahora)
    await planta(conn, BI, "BTC", serie(ultimo - 4 * H, 20, 4) | {ultimo: "0.0001"}, horas=4, recibido=ahora - 9 * H)
    await vivo(conn, ahora - 5 * S, BI, "BTC", proximo=ultimo + 8 * H)
    if ultimo + 4 * H + fb.GRACIA > ahora:
        b = de(await fb.funding_bolsas(conn, "BTC", ahora), BI)
        assert b["previsto_8h_pct"] == 0.01 and b["falta_min"] == round((ultimo + 8 * H - ahora).total_seconds() / 60, 1)
    f = {"ts": ahora - 5 * S, "previsto": 0.0001, "funding_proximo": ultimo + 8 * H}
    pagos = [fb.Cobro(ultimo, 0.0001, 8)]
    assert fb._previsto(f, pagos, ahora)[0]["previsto_8h_pct"] == 0.01
    assert fb._previsto({**f, "ts": ultimo + H, "funding_proximo": ultimo + 4 * H}, pagos, ultimo + H)[0]["previsto_8h_pct"] == 0.02
    for cambia, cuando in (({"ts": ahora - 601 * S}, ahora), ({"funding_proximo": ahora}, ahora), ({"funding_proximo": ultimo + 16 * H}, ahora)):
        d, motivo = fb._previsto({**f, **cambia}, pagos, cuando)
        assert d["previsto_8h_pct"] is None and motivo.startswith("previsto: ")
    assert fb._previsto({**f, "ts": ahora - 600 * S}, pagos, ahora)[1] is None
    assert fb._previsto(None, pagos, ahora)[0] == {"previsto_8h_pct": None, "previsto_hora": None, "falta_min": None}


# --------------------------------------------------------------------------------------------- (c)
async def test_c_lo_cobrado_lo_que_cuesta_y_lo_que_queda(conn):
    await planta(conn, BI, "SOL", serie(T0, 60, 8, "0.0003"))
    await planta(conn, BY, "SOL", serie(T0, 60, 4, "-0.0001"), horas=4)
    c = await fb.carry_bolsas(conn, "SOL", 7, AHORA)
    b = de(c, BI)
    assert (b["cobrado_pct"], b["coste_pb"], b["neto_pb"], b["n"]) == (0.63, 33.0, 30.0, 21)
    assert b["anual_sobre_capital_pct"] == round(0.30 / 1.33 * 365 / 7, 2) and b["regla_activa"] is True and b["media_3d_8h_pct"] == 0.03
    y = de(c, BY)
    assert (y["cobrado_pct"], y["neto_pb"], y["n"], y["regla_activa"]) == (-0.42, -75.0, 42, False)  # el corto pago
    assert [p["pb"] for p in c["coste"]["partes"]] == [20.0, 11.0, 2.0] and all(p["origen"] for p in c["coste"]["partes"])
    assert c["frase"].endswith("SIN CALIBRAR: en el estudio la regla tuvo 3 episodios de 2024-01 a 2025-06 y 0 en la última muestra, desde 2025-07.")
    assert {b["clase"], y["clase"], c["clase"]} == {"SIN CALIBRAR"} and "SIN CALIBRAR" in c["frase"] and c["sin_dato"][0]["venue"] == OK


async def test_c_si_falta_un_pago_no_hay_suma(conn):
    pagos = serie(T0, 60, 8, "0.0003")
    del pagos[T0 - 40 * H]
    await planta(conn, BI, "SOL", {t: x for t, x in pagos.items() if t != T0 - 32 * H})
    await planta(conn, BI, "SOL", {T0 - 32 * H: "0.0003"}, horas=None)
    c = await fb.carry_bolsas(conn, "SOL", 7, AHORA)
    b = de(c, BI)
    assert b["cobrado_pct"] is None and b["neto_pb"] is None and b["regla_activa"] is None and b["n"] == 20
    assert c["sin_dato"][0] == {"venue": BI, "motivo": "1 de 20 pagos sin intervalo sabido: puede faltar alguno en la ventana"}
    assert de(await fb.carry_bolsas(conn, "SOL", 1, AHORA), BI)["cobrado_pct"] == 0.09  # la ventana de despues esta entera


@pytest.mark.parametrize(("tasa", "activa"), [("0.0002", True), ("0.0001999", False)])
async def test_c_el_borde_de_la_regla(conn, tasa, activa):
    await planta(conn, BI, "BTC", serie(T0, 40, 8, tasa))
    assert de(await fb.carry_bolsas(conn, "BTC", 7, AHORA), BI)["regla_activa"] is activa


def test_c_ventanas_que_no_se_pisan_y_episodios():
    def corre(tramos):
        """(dias, tasa)... -> los casos."""
        pagos, t = [], T0
        for dias, tasa in tramos:
            for _ in range(dias * 3):
                pagos.append(fb.Cobro(t, tasa, 8))
                t += 8 * H
        c = fb.casos_de_la_regla(pagos)
        return c["pagos_con_regla"], c["ventanas"], c["episodios"]

    alta, baja = 0.0002, 0.0
    assert corre([(10, baja)]) == (0, 0, 0)
    assert corre([(5, baja), (3, alta), (5, baja)]) == (1, 1, 1)
    assert corre([(5, baja), (18, alta)]) == (46, 3, 1)  # un episodio largo: 3 ventanas, un caso
    assert corre([(5, baja), (3, alta), (4, baja), (3, alta), (5, baja)]) == (2, 2, 1)  # a 7 dias justos: el mismo episodio
    assert corre([(5, baja), (3, alta), (5, baja), (3, alta), (5, baja)]) == (2, 2, 2)


# --------------------------------------------------------------------------------------------- (d)
async def test_d_en_t_no_se_usa_nada_de_despues(conn, ahora):
    """Se responde en T, llega todo lo de despues (y lo de antes recibido despues) y se vuelve a responder en T: identico."""
    t = ahora - 90 * S
    ultimo = en_punto(t)
    faltaba = ultimo - 24 * H
    pagos = serie(ultimo, 100)
    await planta(conn, BI, "BTC", {k: x for k, x in pagos.items() if k != faltaba}, recibido=t - S)
    await planta(conn, BY, "BTC", pagos, recibido=t - S)
    for venue, symbol in ((BI, "BTC"), (BY, "BTCUSDT-26MAR27")):
        await vivo(conn, t - 5 * S, venue, symbol)
    await contado(conn, t - 5 * S, 99.0)

    async def todo():
        return json.dumps([await fb.funding_bolsas(conn, "BTC", t), await fb.base_trimestrales(conn, "BTC", t),
                           await fb.carry_bolsas(conn, "BTC", 7, t)])

    antes = await todo()
    assert '"base_contado_pct": 2.0202' in antes
    await planta(conn, BI, "BTC", {faltaba: "0.0090"}, recibido=t + S)
    await planta(conn, OK, "BTC", pagos, recibido=t + S)
    await planta(conn, BY, "BTC", {ultimo + 8 * H: "-0.0090"}, recibido=t - S)  # con la hora de la bolsa por delante
    for venue, symbol in ((BI, "BTC"), (BY, "BTCUSDT-26MAR27"), (BY, "BTCUSDT-25JUN27")):
        await vivo(conn, t + S, venue, symbol, "300")
        await vivo(conn, t - 2 * S, venue, symbol, "400", recibido=t + S)  # de antes, recibido despues
        await vivo(conn, t - 60 * S, venue, symbol, "500", recibido=t + S)  # la primera de todas, recibida despues
        await vivo(conn, t + 3 * S, venue, symbol, "600", recibido=t - S)  # con el reloj de la bolsa por delante
    await contado(conn, t + S, 77.0)
    assert await todo() == antes
    assert de(await fb.funding_bolsas(conn, "BTC", ahora), OK)["n"] == 100  # y despues si se ve


# --------------------------------------------------------------------------------------------- (e)
async def _matriz(conn) -> str:
    cuerpo = await matriz_de_carry(conn, simbolos=["BTCUSDT_PERP.A", "SOLUSDT_PERP.A"], dias=10)
    return json.dumps({k: v for k, v in cuerpo.items() if k != "as_of"})


async def test_e_la_matriz_igual_con_8_h_y_por_el_doble_con_4_h(conn):
    hoy: date = await conn.fetchval("SELECT current_date")
    for k in range(6):
        for s, fr in (("BTCUSDT_PERP.A", 0.0071 + k / 7000), ("SOLUSDT_PERP.A", -0.0123 - k / 9000)):
            await conn.execute("INSERT INTO daily_session_agg(session_date, symbol, fr_avg, funding_5m_samples, oi_open, oi_close,"
                               " oi_5m_samples) VALUES ($1,$2,$3,288,1,2,288)", hoy - timedelta(days=k + 1), s, fr)
    sin_pagos = await _matriz(conn)
    fin = en_punto(datetime.combine(hoy, datetime.min.time(), UTC))
    await planta(conn, BI, "BTC", serie(fin, 60))
    assert await _matriz(conn) == sin_pagos  # byte a byte
    await planta(conn, BY, "SOL", serie(fin, 60, 1), horas=1)  # la de otra bolsa no cuenta: fr_avg es de Binance
    assert await _matriz(conn) == sin_pagos
    await planta(conn, BI, "SOL", serie(fin, 120, 4), horas=4)
    antes, despues = json.loads(sin_pagos), json.loads(await _matriz(conn))
    assert despues["coste"][0] == antes["coste"][0]
    for cifra in ("pct_8h", "anual_pct"):
        if cifra in antes["coste"][1]:
            assert despues["coste"][1][cifra] == pytest.approx(2 * antes["coste"][1][cifra], abs=0.011)
    assert despues["coste"][1] != antes["coste"][1]
    assert {k: v for k, v in despues.items() if k != "coste"} == {k: v for k, v in antes.items() if k != "coste"}


# --------------------------------------------------------------------------------------------- (f)
RUTAS = ("funding/bolsas", "base/trimestrales", "carry/bolsas")


@pytest.fixture
async def cliente(conn, monkeypatch):
    import app.api as api

    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(conn)), raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost/api/",
                                 headers={"X-Internal-Token": "t"}) as c:
        yield c


async def test_f_las_rutas_y_lo_que_no_dicen(conn, cliente, ahora):
    for v, tasa in ((BI, "0.0003"), (BY, "-0.0001")):
        await planta(conn, v, "BTC", serie(en_punto(ahora), 100, 8, tasa), recibido=ahora - 9 * H)
        await vivo(conn, ahora - 5 * S, v, "BTC")
    await vivo(conn, ahora - 5 * S, BI, "BTCUSDT_270326")
    for ruta in RUTAS:
        r = await cliente.get(ruta, params={"symbol": "BTC"})
        assert r.status_code == 200, r.text
        c = r.json()
        assert c["symbol"] == "BTC" and c["fuente"] and c["hora"].endswith("Z") and c["frase"] and "sin_dato" in c
        assert not re.search(r"\b(compra|vende|abre|abrir|cierra|cerrar|recomend\w*|aprovecha|conviene|sube|bajará|subirá|alcista|bajista)\b",
                             c["frase"], re.I), c["frase"]
        for malo in ({}, {"symbol": "BNB"}, {"symbol": "NADA"}, {"symbol": "BTC", "x": "1"}):
            assert (await cliente.get(ruta, params=malo)).status_code in (404, 422), (ruta, malo)
    for dias, estado in ((0, 422), (1, 200), (90, 200), (91, 422), ("x", 422)):
        assert (await cliente.get(RUTAS[2], params={"symbol": "BTC", "dias": dias})).status_code == estado
