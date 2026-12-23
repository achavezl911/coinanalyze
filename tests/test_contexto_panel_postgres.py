"""T56-B · /api/correlacion y /api/estacional sobre sql/schema.sql: iguales a otra cuenta que no importa nada de app/
(tests/contexto_panel_cuenta.py) en más de 500 (día, par, hora) al azar; iguales a la hora T con el futuro quitado; y con lo que llega
tarde, falta en una sola moneda, no se mueve o cambia de hora. NADA REAL: 110 días sembrados, de 2025-12-01 a 2026-03-20."""

from __future__ import annotations

import asyncio
import json
import math
import os
import random
import re
import uuid
from datetime import UTC, date, datetime, timedelta

import asyncpg
import contexto_panel_cuenta as cuenta
import numpy as np
import pytest
from conftest import _borra, _con_base, _copia

from app import correlacion, estacional
from app import correlacion_pasada as pasada
from app.datos import correlacion_dia as datos

MONEDAS = ("BTC", "ETH", "SOL")
D0, D1 = date(2025, 12, 1), date(2026, 3, 21)  # [D0, D1)
DIA, MIN, CINCO = timedelta(days=1), timedelta(minutes=1), timedelta(minutes=5)
CON_MINUTOS = date(2026, 2, 1)  # las velas de 1 min, desde aquí y solo de BTC
FESTIVOS = {date(2025, 12, 25), date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16)}
COLUMNAS = ["ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"]


def simbolo(m: str) -> str:
    return f"{m}USDT_PERP.A"


def en(d: date, h: int = 0, m: int = 0, s: int = 0) -> datetime:
    return cuenta.cero(d) + timedelta(hours=h, minutes=m, seconds=s)


class Mercado:
    """Tres precios con una parte común, volumen con forma de día y de semana, y sus huecos."""

    def __init__(self) -> None:
        rng = np.random.default_rng(56)
        n = (D1 - D0).days * 1440
        t = np.arange(n)
        hora, finde = t // 60 % 24, (t // 1440 + D0.weekday()) % 7 >= 5
        forma = (1 + 0.6 * np.sin((hora - 8) / 24 * 2 * np.pi)) * np.where(finde, 0.5, 1.0)
        comun = rng.standard_normal(n) * 4e-4 * np.sqrt(forma)
        peso = {"BTC": 0.4, "ETH": 0.6, "SOL": 1.1}
        propio = np.repeat(rng.uniform(0.6, 1.6, n // 1440), 1440)  # el parecido cambia de un día a otro
        self.v1: dict[str, dict] = {}
        self.v5: dict[str, dict] = {}
        marcas1 = [en(D0) + MIN * k for k in range(n)]
        for m in MONEDAS:
            precio = 100 * np.exp(np.cumsum(comun + rng.standard_normal(n) * 4e-4 * peso[m] * propio))
            vol = rng.gamma(2.0, 5.0, n) * forma
            self.v5[m] = {marcas1[k]: (float(precio[k + 4]), float(vol[k:k + 5].sum())) for k in range(0, n, 5)}
            if m == "BTC":
                self.v1[m] = {marcas1[k]: (float(precio[k]), float(vol[k])) for k in range((CON_MINUTOS - D0).days * 1440, n)}
        # una vela suelta en una sola moneda; medio día en otra; un día entero en la tercera; minutos sueltos
        del self.v5["SOL"][en(date(2026, 2, 20), 3, 15)]
        for k in range(30):
            del self.v5["BTC"][en(date(2026, 2, 25), 10) + CINCO * k]
        for k in range(288):
            del self.v5["ETH"][en(date(2026, 3, 3)) + CINCO * k]
        for d, h, k in ((date(2026, 3, 5), 14, 7), (date(2026, 3, 12), 14, 0), (date(2026, 3, 19), 15, 30)):
            del self.v1["BTC"][en(d, h, k)]
        dias = [D0 + DIA * k for k in range((D1 - D0).days) if (D0 + DIA * k).weekday() < 5 and D0 + DIA * k not in FESTIVOS]
        self.ext = {s: dict(zip(dias, (float(x) for x in base * np.exp(np.cumsum(rng.standard_normal(len(dias)) * 0.01))), strict=True))
                    for s, base in (("nasdaq", 20000), ("sp500", 6000), ("vix", 18), ("usd_broad", 120))}

    def filas(self):
        for nombre, velas in (("1min", self.v1), ("5min", self.v5)):
            for m, v in velas.items():
                for ts, (c, vol) in v.items():
                    yield (ts, simbolo(m), nombre, c, c, c, c, vol, vol / 2, 2, 1)


@pytest.fixture(scope="module")
def mercado():
    return Mercado()


@pytest.fixture(scope="module")
def dsn(mercado):
    origen = os.environ.get("TEST_DATABASE_URL")
    if not origen:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"contexto_panel_{uuid.uuid4().hex[:10]}"
    destino = _con_base(origen, nombre)

    async def monta() -> None:
        from urllib.parse import urlsplit

        await _copia(origen, urlsplit(origen).path.lstrip("/"), nombre)
        c = await asyncpg.connect(destino, server_settings={"timezone": "UTC"})
        try:
            await c.copy_records_to_table("ohlcv", records=mercado.filas(), columns=COLUMNAS)
            await c.executemany("INSERT INTO external_macro_observation (series, observed_on, value, source, fetched_at) VALUES ($1, $2, $3, 'FRED:X', $4)",
                                [(s, d, x, en(D1)) for s, xs in mercado.ext.items() for d, x in xs.items()])
            await pasada.pasada(c, hoy=D1)
            await c.execute("ANALYZE")
        finally:
            await c.close()
    try:
        asyncio.run(monta())
        yield destino
    finally:
        asyncio.run(_borra(origen, nombre))


@pytest.fixture
async def conn(dsn):
    """Una conexión en la zona de producción del cliente que menos ayuda (-06), y todo lo que la prueba toque, deshecho."""
    c = await asyncpg.connect(dsn, server_settings={"timezone": "America/Mexico_City"})
    tr = c.transaction()
    await tr.start()
    try:
        yield c
    finally:
        await tr.rollback()
        await c.close()


async def corr(conn, t: datetime, symbol: str = "BTC") -> dict:
    return json.loads(json.dumps(await correlacion.respuesta(conn, simbolo(symbol), t), allow_nan=False))


async def esta(conn, t: datetime, variable: str = "volumen", fecha: date | None = None) -> dict:
    return json.loads(json.dumps(await estacional.respuesta(conn, simbolo("BTC"), variable, t, fecha), allow_nan=False))


def casi(a, b, tol=6e-5) -> bool:
    return (a is None) == (b is None) and (a is None or abs(a - b) <= tol)


@pytest.fixture(scope="module")
def dias_contados(mercado):
    return {(a, b): {d: cuenta.dia_de(mercado.v5[a], mercado.v5[b], d, en(D1)) for k in range((D1 - D0).days) for d in [D0 + DIA * k]}
            for a, b in correlacion.PARES}


# ------------------------------------------------------------------------------------------------------- la otra cuenta
async def test_500_dias_pares_y_horas_al_azar(conn, mercado, dias_contados):
    azar, hechas, con_todo = random.Random(56), 0, 0
    fijos = [en(date(2026, 3, 3), 12), en(date(2026, 3, 4), 6), en(date(2026, 2, 25), 23, 59), en(date(2026, 2, 26), 0, 0, 1)]  # los días de los huecos
    while hechas < 510:
        t = fijos.pop() if fijos else en(date(2026, 1, 5)) + timedelta(seconds=azar.randrange(0, 74 * 86400))
        r = await corr(conn, t)
        for p, (a, b) in zip(r["pares"], correlacion.PARES, strict=True):
            e = cuenta.par_de(dias_contados[a, b], cuenta.dia_de(mercado.v5[a], mercado.v5[b], t.date(), t), t.date())
            donde = (t, p["par"])
            assert casi(p["hoy"]["corr"], e["hoy"]) and p["hoy"]["n"] == e["n"], donde
            assert casi(p["media30"]["corr"], e["media30"]) and (p["media30"]["usados"], p["media30"]["enteros"]) == (e["usados"], e["enteros"]), donde
            assert casi(p["beta"]["mediana30"], e["beta30"], 6e-4), donde
            assert casi(p["percentil"]["valor"], e["percentil"], 0.051) and p["percentil"]["n"] == e["dias"], donde
            hechas += 1
            con_todo += e["hoy"] is not None and e["media30"] is not None and e["percentil"] is not None
        for x in r["externas"][:4]:
            e = cuenta.externa_de(x["serie"], mercado.ext[x["serie"]], mercado.v5["BTC"], t)
            assert x["n"] == e["n"] and x["ultimo_dia"] == str(e["ultimo"]), (t, x["serie"])
            if x["motivo"] is None:
                assert casi(x["corr60"], e["corr"]) and x["conocido_en"] == cuenta.sabido(x["serie"], e["ultimo"]).isoformat().replace("+00:00", "Z")
        e = cuenta.ethbtc_de(mercado.v5["BTC"], mercado.v5["ETH"], t.date())
        assert r["externas"][4]["n"] == e["n"] and (r["externas"][4]["motivo"] or casi(r["externas"][4]["corr60"], e["corr"])), t
    assert con_todo > 300


async def test_horas_al_azar_contra_la_otra_cuenta(conn, mercado):
    azar, valores, intervalos = random.Random(65), 0, 0
    for variable in ("volumen", "volatilidad"):
        horas = cuenta.horas_de(mercado.v5["BTC"], variable, en(D0), en(D1))
        for i in range(12):
            t = en(date(2026, 3, 5), 14, 25, 3) if not i else en(date(2026, 3, 4)) + timedelta(seconds=azar.randrange(0, 16 * 86400))
            r, e = await esta(conn, t, variable), cuenta.perfil_de(horas, t)
            for finde, tipo in enumerate(("laborable", "fin_de_semana")):
                for h in range(24):
                    x, y = r["perfiles"][tipo][h], e.get((bool(finde), h), {"valor": None, "n": 0, "semanas": 0, "error": None})
                    assert casi(x["valor"], y["valor"], 6e-4) and (x["n"], x["semanas"], x["hora_utc"]) == (y["n"], y["semanas"], h), (t, tipo, h)
                    assert (x["lo"] is None) == (y["error"] is None)
                    valores += y["valor"] is not None
                    if y["error"] and y["semanas"] - 1 in cuenta.T975:
                        ancho = cuenta.T975[y["semanas"] - 1] * y["error"]
                        assert x["lo"] == pytest.approx(math.exp(y["media"] - ancho), rel=6e-3) and x["hi"] == pytest.approx(math.exp(y["media"] + ancho), rel=6e-3)
                        intervalos += 1
    assert valores > 500 and intervalos > 200


async def test_la_hora_en_curso_contra_la_otra_cuenta(conn, mercado):
    azar, hay = random.Random(66), 0
    fijos = [en(date(2026, 3, 5), 14, 20), en(date(2026, 3, 12), 14, 40), en(date(2026, 3, 19), 15, 45), en(date(2026, 3, 13), 14, 30), en(date(2026, 3, 14), 9, 59, 59)]
    for i in range(80):
        t = fijos.pop() if fijos else en(date(2026, 2, 4)) + timedelta(seconds=azar.randrange(0, 44 * 86400))
        variable = ("volumen", "volatilidad")[i % 2]
        a, e = (await esta(conn, t, variable))["ahora"], cuenta.ahora_de(mercado.v1["BTC"], variable, t)
        assert (a["minutos_usados"], a["n"]) == (e["minutos"], e["n"]) and casi(a["valor"], e["valor"], 6e-4), (t, variable, a, e)
        if e["valor"] is not None:
            assert casi(a["p10"], e["p10"], 6e-4) and casi(a["p90"], e["p90"], 6e-4)
            hay += 1
    assert hay > 60


# ------------------------------------------------------------------------------------------------- nada de lo que viene después
CORTES = [en(date(2026, 3, 9), 13, 7, 41), en(date(2026, 3, 10), 0, 0), en(date(2026, 3, 14), 23, 59, 59), en(date(2026, 2, 17), 0, 0), en(date(2026, 3, 18), 15, 5)]


@pytest.mark.parametrize("t", CORTES)
async def test_a_la_hora_T_da_lo_mismo_con_el_futuro_quitado(conn, t):
    async def todo():
        return [await corr(conn, t), await esta(conn, t), await esta(conn, t, "volatilidad")]
    antes = await todo()
    n = await conn.execute("DELETE FROM ohlcv WHERE ts + CASE interval WHEN '5min' THEN interval '5 minutes' ELSE interval '1 minute' END > $1", t)
    m = [(f["series"], f["observed_on"]) for f in await conn.fetch("SELECT series, observed_on FROM external_macro_observation")]
    fuera = [x for x in m if cuenta.sabido(*x) > t]
    await conn.executemany("DELETE FROM external_macro_observation WHERE series = $1 AND observed_on = $2", fuera)
    await conn.execute("DELETE FROM correlacion_dia")
    await pasada.pasada(conn, hoy=t.date())
    assert int(n.split()[1]) > 1000 and fuera
    assert await todo() == antes


async def test_la_vela_entra_justo_al_cerrar(conn):
    d = date(2026, 3, 10)
    n = [(await corr(conn, en(d, 10) + timedelta(microseconds=x)))["pares"][0]["hoy"] for x in (-1, 0)]
    assert [x["n"] for x in n] == [119, 120] and [x["hasta"] for x in n] == ["2026-03-10T09:55:00Z", "2026-03-10T10:00:00Z"]
    m = [(await esta(conn, en(d, 10, 7) + timedelta(microseconds=x)))["ahora"]["minutos_usados"] for x in (-1, 0)]
    assert m == [6, 7]
    h = [(await esta(conn, en(d, 10) + timedelta(microseconds=x)))["ventana"]["hasta"] for x in (-1, 0)]
    assert h == ["2026-03-10T09:00:00Z", "2026-03-10T10:00:00Z"]


# --------------------------------------------------------------------------------------------------- lo que falta y lo que llega tarde
async def test_una_vela_que_falta_en_una_moneda_falta_en_sus_pares_y_no_en_el_otro(conn):
    t = en(date(2026, 3, 10), 12, 3)
    antes = await corr(conn, t)
    await conn.execute("DELETE FROM ohlcv WHERE symbol = $1 AND interval = '5min' AND ts = $2", simbolo("SOL"), en(date(2026, 3, 10), 6))
    r = await corr(conn, t)
    assert r["pares"][0] == antes["pares"][0]
    for p, q in zip(r["pares"][1:], antes["pares"][1:], strict=True):
        assert (q["hoy"]["n"], q["hoy"]["faltan"]) == (144, 0) and (p["hoy"]["n"], p["hoy"]["esperados"], p["hoy"]["faltan"]) == (142, 144, 2)
        assert p["hoy"]["corr"] != q["hoy"]["corr"] and p["media30"] == q["media30"]


async def test_un_corte_en_las_tres_monedas_a_la_vez_no_junta_lo_de_antes_con_lo_de_despues(conn):
    """Sin ninguna vela a esas horas no queda ni la fila: el retorno de después no puede ir contra la vela de antes del corte."""
    d = date(2026, 3, 10)

    async def horas():
        return [(await esta(conn, en(d, 12, 30), "volatilidad"))["perfiles"]["laborable"][h]["n"] for h in (5, 6, 7, 8)]
    antes = await horas()
    await conn.execute("DELETE FROM ohlcv WHERE interval = '5min' AND ts >= $1 AND ts < $2", en(d, 6), en(d, 7))
    # y el precio vuelve al doble: solo se ve si alguien mide por encima del corte
    await conn.execute("UPDATE ohlcv SET open = open * 2, high = high * 2, low = low * 2, close = close * 2 WHERE interval = '5min' AND ts >= $1", en(d, 7))
    for p in (await corr(conn, en(d, 12)))["pares"]:
        assert (p["hoy"]["n"], p["hoy"]["faltan"]) == (144 - 13, 13) and p["hoy"]["corr"] < 0.95
    assert await horas() == [antes[0], antes[1] - 1, antes[2] - 1, antes[3]]  # la de las 7 tiene 11 retornos: no cuenta


async def test_el_ano_del_percentil_llega_al_dia_365_y_no_al_366(conn):
    t = en(date(2026, 3, 10), 12)
    antes = [p["percentil"]["n"] for p in (await corr(conn, t))["pares"]]
    for k in (365, 366):
        await conn.execute("INSERT INTO correlacion_dia VALUES ($1, 'BTC', 'ETH', 0.5, 1, 288, clock_timestamp())", t.date() - DIA * k)
    assert [p["percentil"]["n"] for p in (await corr(conn, t))["pares"]] == [antes[0] + 1, *antes[1:]]


async def test_un_dia_con_hueco_dice_cuanto_falta_y_si_cuenta(conn):
    r = await corr(conn, en(date(2026, 3, 10), 12))
    huecos = {p["par"]: {x["dia"]: (x["n"], x["faltan"], x["cuenta"]) for x in p["media30"]["con_huecos"]} for p in r["pares"]}
    # la vela que falta quita su retorno y el siguiente; el día entero, también el primero del día de después
    assert huecos["BTC-ETH"] == {"2026-02-25": (257, 31, False), "2026-03-03": (0, 288, False), "2026-03-04": (287, 1, True)}
    assert huecos["BTC-SOL"] == {"2026-02-20": (286, 2, True), "2026-02-25": (257, 31, False)}
    assert huecos["ETH-SOL"] == {"2026-02-20": (286, 2, True), "2026-03-03": (0, 288, False), "2026-03-04": (287, 1, True)}
    m = {p["par"]: (p["media30"]["usados"], p["media30"]["enteros"]) for p in r["pares"]}
    assert m == {"BTC-ETH": (28, 27), "BTC-SOL": (29, 28), "ETH-SOL": (29, 27)}


@pytest.mark.parametrize(("hora", "minuto", "n", "hay"), [(4, 55, 59, False), (5, 0, 60, True)])
async def test_con_59_tramos_sin_dato_y_con_60_se_dice(conn, hora, minuto, n, hay):
    p = (await corr(conn, en(date(2026, 3, 10), hora, minuto)))["pares"][0]
    assert p["hoy"]["n"] == n and (p["hoy"]["corr"] is not None) is hay and (p["percentil"]["valor"] is not None) is hay
    assert (p["hoy"]["motivo"] or "").startswith("sin dato: 59 tramos") is not hay


async def test_una_moneda_con_el_precio_quieto_no_da_ni_0_ni_1(conn):
    d = date(2026, 3, 10)
    await conn.execute("UPDATE ohlcv SET open = 100, high = 100, low = 100, close = 100 WHERE symbol = $1 AND ts >= $2", simbolo("ETH"), en(d - DIA) - CINCO)
    r = await corr(conn, en(d, 12))
    for p, quieta in zip(r["pares"], (True, False, True), strict=True):
        assert (p["hoy"]["corr"] is None) is quieta and p["hoy"]["n"] == 144 and p["hoy"]["faltan"] == 0
        assert (p["beta"]["hoy"] is None) is quieta and (p["percentil"]["valor"] is None) is quieta
        assert ("no se movió" in (p["hoy"]["motivo"] or "")) is quieta
        assert [x["dia"] for x in p["media30"]["con_huecos"]].count(str(d - DIA)) == 0  # ayer está entero, y no cuenta: no existe
        assert p["media30"]["usados"] == {"BTC-ETH": 27, "BTC-SOL": 29, "ETH-SOL": 28}[p["par"]]
    await conn.execute("DELETE FROM correlacion_dia WHERE dia = $1", d - DIA)
    await pasada.pasada(conn, hoy=d)
    assert await conn.fetchval("SELECT count(*) FROM correlacion_dia WHERE dia = $1 AND corr IS NULL AND n = 288", d - DIA) == 2


async def test_volatilidad_de_un_precio_quieto_es_sin_dato(conn):
    await conn.execute("UPDATE ohlcv SET open = 100, high = 100, low = 100, close = 100 WHERE symbol = $1", simbolo("BTC"))
    r = await esta(conn, en(date(2026, 3, 10), 12, 30), "volatilidad")
    assert r["ahora"]["valor"] is None and "no se movió" in r["ahora"]["motivo"] and r["ahora"]["minutos_usados"] == 30
    assert {h["clase"] for hs in r["perfiles"].values() for h in hs} == {"sin dato"} and "sin dato" in r["texto"]


async def test_el_dolar_que_se_publica_tarde(conn, mercado):
    def dolar(r):
        return r["externas"][3]
    viernes, martes = date(2026, 3, 6), en(date(2026, 3, 10))
    antes, justo = [dolar(await corr(conn, martes + timedelta(microseconds=x))) for x in (-1, 0)]
    assert (antes["ultimo_dia"], justo["ultimo_dia"], justo["conocido_en"]) == ("2026-02-27", str(viernes), "2026-03-10T00:00:00Z")
    # el lunes 16 de febrero fue festivo: la semana del 13 sale un día después
    lunes_festivo = [dolar(await corr(conn, en(date(2026, 2, d)) + timedelta(microseconds=x)))["ultimo_dia"] for d, x in ((17, 0), (18, -1), (18, 0))]
    assert lunes_festivo == ["2026-02-06", "2026-02-06", "2026-02-13"]
    # y si además no llega: se queda en la última que hay, sin rellenar, y a los doce días deja de darse
    await conn.execute("DELETE FROM external_macro_observation WHERE series = 'usd_broad' AND observed_on > '2026-02-27'")
    tarde, viejo = dolar(await corr(conn, en(date(2026, 3, 11), 12))), dolar(await corr(conn, en(date(2026, 3, 12))))
    assert (tarde["ultimo_dia"], tarde["conocido_en"], tarde["motivo"]) == ("2026-02-27", "2026-03-03T00:00:00Z", None) and tarde["corr60"] == antes["corr60"]
    assert viejo["corr60"] is None and viejo["motivo"] == "sin dato: el último valor es del 2026-02-27, hace más de 12 días" and viejo["lo"] is None


async def test_eth_btc_deja_de_darse_a_los_tres_dias_sin_vela(conn):
    t = en(date(2026, 3, 10), 12)
    vistas = []
    for medianoche in (date(2026, 3, 10), date(2026, 3, 9)):
        await conn.execute("DELETE FROM ohlcv WHERE symbol = $1 AND interval = '5min' AND ts = $2", simbolo("ETH"), en(medianoche) - CINCO)
        x = (await corr(conn, t))["externas"][4]
        vistas.append((x["ultimo_dia"], x["corr60"] is not None, x["motivo"]))
    assert vistas == [("2026-03-08", True, None), ("2026-03-07", False, "sin dato: el último valor es del 2026-03-07, hace más de 2 días")]


async def test_un_festivo_alarga_el_tramo_y_no_cuenta_como_cero(conn, mercado):
    t = en(date(2026, 3, 20), 12)
    n0 = (await corr(conn, t))["externas"][0]
    # quitar un miércoles es otro festivo: un tramo menos, no un cambio de cero; con un hueco de más de cinco días se pierde el tramo
    await conn.execute("DELETE FROM external_macro_observation WHERE series = 'nasdaq' AND observed_on = '2026-03-11'")
    n1 = (await corr(conn, t))["externas"][0]
    assert (n0["n"], n1["n"], n0["ultimo_dia"], n1["ultimo_dia"]) == (60, 60, "2026-03-19", "2026-03-19") and n1["desde"] < n0["desde"]
    e = cuenta.externa_de("nasdaq", {d: x for d, x in mercado.ext["nasdaq"].items() if d != date(2026, 3, 11)}, mercado.v5["BTC"], t)
    assert casi(n1["corr60"], e["corr"]) and n1["corr60"] != n0["corr60"]
    await conn.execute("DELETE FROM external_macro_observation WHERE series = 'nasdaq' AND observed_on BETWEEN '2026-02-09' AND '2026-02-13'")
    n2 = (await corr(conn, t))["externas"][0]
    assert (n2["n"], n2["faltan"]) == (59, 1)


async def test_el_precio_de_btc_se_toma_al_cierre_de_nueva_york_a_los_dos_lados_del_cambio_de_hora(conn):
    """El viernes 6 de marzo cierra a las 21:00Z y el lunes 9, a las 20:00Z: sin la vela que cierra a esa hora, el tramo falta."""
    t = en(date(2026, 3, 11), 12)
    for ts, falta in ((en(date(2026, 3, 6), 20, 55), 1), (en(date(2026, 3, 9), 19, 55), 1), (en(date(2026, 3, 9), 20, 55), 0), (en(date(2026, 3, 6), 19, 55), 0)):
        tr = conn.transaction()
        await tr.start()
        antes = (await corr(conn, t))["externas"][0]["n"]
        await conn.execute("DELETE FROM ohlcv WHERE symbol = $1 AND interval = '5min' AND ts = $2", simbolo("BTC"), ts)
        ahora = (await corr(conn, t))["externas"][0]["n"]
        assert (antes - ahora > 0) == bool(falta), ts
        await tr.rollback()


async def test_en_fin_de_semana_se_compara_con_fines_de_semana(conn):
    sab, lun = await esta(conn, en(date(2026, 3, 14), 9, 30)), await esta(conn, en(date(2026, 3, 16), 9, 30))
    assert (sab["tipo_de_dia"], sab["ahora"]["tipo"], sab["ahora"]["n"]) == ("fin_de_semana", "fin_de_semana", 8)
    assert (lun["tipo_de_dia"], lun["ahora"]["tipo"], lun["ahora"]["n"]) == ("laborable", "laborable", 20)
    assert sab["apertura_ny"]["utc"] is None and "fin de semana" in sab["apertura_ny"]["motivo"]
    media = {k: np.mean([h["valor"] for h in v]) for k, v in lun["perfiles"].items()}
    assert media["fin_de_semana"] < 0.7 * media["laborable"]
    assert {h["clase"] for h in lun["perfiles"]["fin_de_semana"]} == {"SIN CALIBRAR"} and {h["clase"] for h in lun["perfiles"]["laborable"]} == {"DESCRIPTOR"}
    pedida = await esta(conn, en(date(2026, 3, 16), 9, 30), fecha=date(2026, 3, 15))
    assert pedida["tipo_de_dia"] == "fin_de_semana" and pedida["ahora"] == lun["ahora"] and pedida["perfiles"] == lun["perfiles"]


async def test_lo_normal_de_pocos_dias_lo_dice_en_el_texto(conn):
    """Con menos de 30 días de fin de semana por hora, SIN CALIBRAR también en la frase, no solo en la casilla."""
    lab, fin = [(await esta(conn, en(date(2026, 3, 16), 9, 30), fecha=f))["texto"] for f in (None, date(2026, 3, 15))]
    assert fin.startswith("Lo normal a las 09 UTC, SIN CALIBRAR: ") and lab.startswith("Lo normal a las 09 UTC: ")


async def test_un_minuto_que_falta_en_la_hora_en_curso_no_se_compara(conn):
    t = en(date(2026, 3, 11), 14, 25)
    entera = (await esta(conn, t))["ahora"]
    await conn.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts = $1", en(date(2026, 3, 11), 14, 3))
    v, s = (await esta(conn, t))["ahora"], (await esta(conn, t, "volatilidad"))["ahora"]
    assert (entera["minutos_usados"], entera["faltan"], v["minutos_usados"], v["faltan"], s["minutos_usados"], s["faltan"]) == (25, 0, 24, 1, 23, 2)
    assert v["valor"] != entera["valor"] and 0.3 < v["valor"] < 3
    await conn.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts >= $1", en(date(2026, 3, 11), 14))
    nada = (await esta(conn, t))["ahora"]
    assert (nada["valor"], nada["minutos_usados"], nada["faltan"], nada["motivo"]) == (None, 0, 23, "sin dato: faltan sus 23 minutos")


# ------------------------------------------------------------------------------------------------------------------ los textos
PROHIBIDAS = r"compr|vend|\blarg|\bcort[oa]|\bentr[ae]|\bsal(?:ir|ida|ga)|\bcerr|\bstop|alcista|bajista|\bsub[eai]|\bbaj[ae]|deber|conviene|acierto|gana|probab|espera|MEDIDO|señal"


def _cadenas(x, clave=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _cadenas(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from _cadenas(v, clave)
    elif isinstance(x, str):
        yield clave, x


async def test_los_textos_describen_y_nada_mas(conn):
    """Ni dirección, ni consejo, ni «MEDIDO», ni porcentaje de aciertos: con todo, a medias y sin dato."""
    vistas = []
    for t in (en(date(2026, 3, 10), 12), en(date(2026, 3, 14), 0, 30), en(date(2025, 12, 1), 0, 1), en(date(2027, 3, 1), 9, 30)):
        for r in (await corr(conn, t), await esta(conn, t), await esta(conn, t, "volatilidad")):
            vistas += [(k, x) for k, x in _cadenas(r)]
            assert r["clase"] == "DESCRIPTOR" and r["corte"] and r["fuente"]
    textos = {x for k, x in vistas if k in ("texto", "motivo", "que", "unidad", "nombre")}
    assert not [x for x in textos if re.search(PROHIBIDAS, x, re.IGNORECASE)] and len(textos) > 20
    assert {x for k, x in vistas if k == "clase"} == {"DESCRIPTOR", "SIN CALIBRAR", "sin dato"}
    assert not [x for x in textos if "%" in x and "por cada 1 %" not in x] and max(len(x) for k, x in vistas if k == "texto") < 240
    assert not [x for x in textos if re.search(r"\d\.\d{1,2}(?!\d)", x)]  # la coma decimal


# ------------------------------------------------------------------------------------------------------------------ la pasada
async def test_la_pasada_escribe_lo_que_falta_y_solo_mejora(conn):
    hoy = date(2026, 3, 12)
    await conn.execute("DELETE FROM correlacion_dia")
    n = await pasada.pasada(conn, hoy=hoy)
    filas = await conn.fetch("SELECT * FROM correlacion_dia ORDER BY dia, a, b")
    assert n == len(filas) and max(f["dia"] for f in filas) == hoy - DIA and min(f["dia"] for f in filas) == D0
    assert {f["dia"] for f in filas if f["n"] < 288} == {D0, *(date(2026, *x) for x in ((2, 20), (2, 25), (3, 4)))}
    assert not [f for f in filas if f["dia"] == date(2026, 3, 3) and "ETH" in (f["a"], f["b"])]
    # otra vuelta no cambia nada; llega la vela que faltaba y mejora; se va una y NO empeora
    await pasada.pasada(conn, hoy=hoy)
    assert await conn.fetch("SELECT * FROM correlacion_dia ORDER BY dia, a, b") == filas
    ts = en(date(2026, 2, 20), 3, 15)
    await conn.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) VALUES ($1, $2, '5min', 100, 100, 100, 100, 1, 1, 1, 1)", ts, simbolo("SOL"))
    await pasada.pasada(conn, hoy=hoy)
    assert await conn.fetchval("SELECT min(n) FROM correlacion_dia WHERE dia = '2026-02-20'") == 288
    await conn.execute("DELETE FROM ohlcv WHERE symbol = $1 AND ts = $2 AND interval = '5min'", simbolo("BTC"), en(D0, 5))
    await pasada.pasada(conn, hoy=hoy)
    assert await conn.fetch("SELECT * FROM correlacion_dia WHERE dia = $1 ORDER BY a, b", D0) == [f for f in filas if f["dia"] == D0]


async def test_la_poda_en_su_borde(conn):
    await conn.execute("DELETE FROM correlacion_dia")
    hoy = D1 + DIA * 10
    for k in (datos.RETENCION_DIAS - 1, datos.RETENCION_DIAS, datos.RETENCION_DIAS + 1):
        await conn.execute("INSERT INTO correlacion_dia VALUES ($1, 'BTC', 'ETH', 0.5, 1, 288, clock_timestamp())", hoy - DIA * k)
    await datos.poda(conn, hoy)
    assert [f["dia"] for f in await conn.fetch("SELECT dia FROM correlacion_dia ORDER BY dia")] == [hoy - DIA * datos.RETENCION_DIAS, hoy - DIA * (datos.RETENCION_DIAS - 1)]


async def test_la_tabla_rechaza_lo_que_no_puede_ser(conn):
    for fila in ((date(2026, 3, 1), "ETH", "BTC", 0.5, 1.0, 288), (date(2026, 3, 1), "BTC", "ETH", 1.5, 1.0, 288), (date(2026, 3, 1), "BTC", "ETH", 0.5, math.nan, 288),
                 (date(2026, 3, 1), "BTC", "ETH", 0.5, 1.0, 289), (date(2100, 1, 1), "BTC", "ETH", 0.5, 1.0, 288)):
        tr = conn.transaction()
        await tr.start()
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute("INSERT INTO correlacion_dia VALUES ($1, $2, $3, $4, $5, $6, clock_timestamp())", *fila)
        await tr.rollback()


async def test_sin_la_pasada_hoy_se_dice_y_la_media_no(conn):
    await conn.execute("DELETE FROM correlacion_dia")
    p = (await corr(conn, en(date(2026, 3, 10), 12)))["pares"][0]
    assert p["hoy"]["corr"] is not None and p["media30"]["corr"] is None and p["media30"]["motivo"] == "sin dato: 1 de 30 días valen; hacen falta 25"
    assert p["percentil"]["motivo"] == "sin dato: 1 días guardados; hacen falta 30" and p["beta"]["mediana30"] is None


async def test_vigila_no_lanza_y_lanza_no_repite(dsn):
    class Rota:
        def acquire(self):
            raise OSError("sin base")
    await pasada.vigila(Rota())
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1)
    try:
        t1 = pasada.lanza(None, pool, None)
        assert pasada.lanza(t1, pool, None) is t1
        await t1
        t2 = pasada.lanza(t1, pool, None)
        assert t2 is not t1
        await t2
    finally:
        await pool.close()


def test_los_reloj_de_la_siembra_son_los_de_la_cuenta():
    assert {d for k in range(365) if correlacion.lunes_festivo(d := date(2026, 1, 2) + DIA * k)} == cuenta.LUNES_FESTIVOS and en(D0).tzinfo is UTC
