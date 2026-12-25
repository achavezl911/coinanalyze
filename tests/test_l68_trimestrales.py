"""L68 · los futuros trimestrales en derivados_vivo (app/derivados.py, clase Trimestrales).

Las respuestas REALES de los venues (tests/fixtures/trimestrales_20261222.json, grabadas por el operador el 2026-12-22
01:53Z) pasan enteras por el colector en la seccion 5; las demas estan construidas aqui a mano con los campos que se leen.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import uuid
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest

from app import derivados as d

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
REAL = json.loads((ROOT / "tests/fixtures/trimestrales_20261222.json").read_text(encoding="utf-8"))


def ms(texto: str) -> int:
    return int(datetime.fromisoformat(texto).replace(tzinfo=UTC).timestamp() * 1000)


V1, V2, V3 = ms("2026-12-25T08:00:00"), ms("2027-03-26T08:00:00"), ms("2027-06-25T08:00:00")
VENCE = V1 / 1000
BI, BL, BV = "binance_usdm", "bybit_linear", "bybit_inverse"
C1, C2, C3 = "BTCUSDT_261225", "BTCUSDT_270326", "BTCUSDT_270625"


def b(symbol: str, vence, tipo: str = "CURRENT_QUARTER", **k) -> dict:
    base = symbol[:3]
    return {"symbol": symbol, "pair": f"{base}USDT", "contractType": tipo, "deliveryDate": vence, "status": "TRADING",
            "baseAsset": base, "quoteAsset": "USDT", "marginAsset": "USDT", **k}


def y(symbol: str, vence, tipo: str = "LinearFutures", settle: str = "USDT", **k) -> dict:
    return {"symbol": symbol, "contractType": tipo, "status": "Trading", "baseCoin": symbol[:3], "settleCoin": settle,
            "deliveryTime": str(vence), **k}


PERPETUO_B = b("BTCUSDT", 4133404800000, "PERPETUAL")
PERPETUO_Y = y("BTCUSDT", 0, "LinearPerpetual")


def info(*contratos) -> dict:
    return {"timezone": "UTC", "symbols": [PERPETUO_B, *contratos]}


def instrumentos(*contratos) -> dict:
    return {"retCode": 0, "retMsg": "OK", "time": 1, "result": {"category": "linear", "nextPageCursor": "",
                                                                "list": [PERPETUO_Y, *contratos]}}


def vencimientos(ahora: float) -> tuple[int, int]:
    """Los dos primeros vencimientos trimestrales (ultimo viernes, 08:00Z) a mas de un dia de `ahora`. Para las pruebas que
    corren con el reloj de verdad, de la base o de la maquina: con una fecha fija caducarian ese dia."""
    dia, fechas = datetime.fromtimestamp(ahora, UTC), []
    for i in range(4):
        trimestre = (dia.month - 1) // 3 + i
        siguiente = datetime(dia.year + (trimestre + 1) // 4, (trimestre + 1) % 4 * 3 + 1, 1, 8, tzinfo=UTC)
        ultimo = siguiente - timedelta(days=1)
        viernes = ultimo - timedelta(days=(ultimo.weekday() - 4) % 7)
        if viernes.timestamp() > ahora + 86400:
            fechas.append(int(viernes.timestamp() * 1000))
    return fechas[0], fechas[1]


def nombres(resultado) -> list[str]:
    return [c.symbol for c in resultado[0]]


# ------------------------------------------------------------------------------------------------ 1 · la lista
def test_binance_solo_los_dos_trimestrales_de_los_activos_en_negociacion():
    r = d.lista_binance(info(
        b(C1, V1), b(C2, V2, "NEXT_QUARTER"), b("ETHUSDT_261225", V1), b("XRPUSDT_261225", V1),
        b("SOLUSDT_270326", V2, "NEXT_QUARTER"), b("ETHUSDT_270326", V2, "NEXT_QUARTER", status="PENDING_TRADING"),
        b("BTCUSDT_270129", ms("2027-01-29T08:00:00"), "CURRENT_MONTH"), None, "x"))
    assert (nombres(r), r[1]) == ([C1, C2, "ETHUSDT_261225", "SOLUSDT_270326"], [])
    assert r[0][0] == d.Contrato(BI, C1, "BTC", "USDT", V1)
    assert nombres(d.lista_binance(info())) == []


@pytest.mark.parametrize("fecha", ["2027-03-26", "2027-03-26T08:00:00Z", V2 // 1000, V2 * 1000, None, True, 0, "",
                                   float(V2), d.FECHA_MIN_MS - 1, d.FECHA_MAX_MS + 1])
def test_una_fecha_en_otro_formato_se_dice_y_no_quita_a_los_demas(fecha):
    buenos, malos = d.lista_binance(info(b(C1, V1), b(C2, fecha, "NEXT_QUARTER")))
    assert [c.symbol for c in buenos] == [C1]
    assert len(malos) == 1 and malos[0].startswith(f"{C2}: deliveryDate")
    buenos, malos = d.lista_bybit(instrumentos(y("BTCUSDT-25DEC26", V1), y("BTCUSDT-26MAR27", 1, deliveryTime=fecha)), BL)
    assert [c.symbol for c in buenos] == ["BTCUSDT-25DEC26"] and len(malos) == 1


def test_fecha_en_texto_de_digitos_y_en_los_bordes_vale():
    for fecha in (str(V2), d.FECHA_MIN_MS, d.FECHA_MAX_MS):
        buenos, malos = d.lista_binance(info(b(C2, fecha)))
        assert [c.vence_ms for c in buenos] == [int(fecha)] and not malos


def test_bybit_se_queda_con_el_ultimo_vencimiento_del_trimestre():
    r = d.lista_bybit(instrumentos(
        y("BTCUSDT-25DEC26", V1), y("BTCUSDT-01JAN27", ms("2027-01-01T08:00:00")), y("BTCUSDT-26MAR27", V2),
        y("BTCUSDT-29JAN27", ms("2027-01-29T08:00:00")), y("BTCUSDT-19MAR27", ms("2027-03-19T08:00:00")),
        y("BTCUSDT-25MAR27", ms("2027-03-25T08:00:00")), y("BTC-26MAR27", V2, settle="USDC"),
        y("BTCUSDT-25JUN27", V3, status="PreLaunch"), y("XRPUSDT-25DEC26", V1), None), BL)
    assert (sorted(nombres(r)), r[1]) == (["BTC-26MAR27", "BTCUSDT-25DEC26", "BTCUSDT-26MAR27"], [])
    # el borde de los siete ultimos dias de un mes de 31: el 25 entra y el 24, no
    assert nombres(d.lista_bybit(instrumentos(y("BTCUSDT-A1", ms("2026-12-25T00:00:00"))), BL)) == ["BTCUSDT-A1"]
    assert nombres(d.lista_bybit(instrumentos(y("BTCUSDT-A1", ms("2026-12-24T23:59:59"))), BL)) == []
    inverso = y("BTCUSDH27", V2, "InverseFutures", "BTC")
    assert nombres(d.lista_bybit(instrumentos(inverso), BV)) == ["BTCUSDH27"]
    assert nombres(d.lista_bybit(instrumentos(inverso), BL)) == []


@pytest.mark.parametrize("resp", [None, [], {}, {"symbols": None}, {"symbols": []}, {"symbols": {}}])
def test_lista_de_binance_rota(resp):
    with pytest.raises(d.Rota):
        d.lista_binance(resp)


@pytest.mark.parametrize("resp", [None, {}, {"retCode": 10006}, {"retCode": 0, "result": None},
                                  {"retCode": 0, "result": {"list": None}},
                                  {"retCode": 0, "result": {"list": [PERPETUO_Y] * 1000, "nextPageCursor": "z"}}])
def test_lista_de_bybit_rota(resp):
    with pytest.raises(d.Rota):
        d.lista_bybit(resp, BL)


def test_los_vencimientos_contados_desde_el_reloj():
    """Los de las pruebas con reloj de verdad, dia a dia durante 500: por venir, y trimestrales para el lector de Bybit."""
    for dia in range(500):
        ahora = VENCE - 86400 * 4 + dia * 86400
        vigente, siguiente = vencimientos(ahora)
        assert ahora + 86400 < vigente / 1000 < siguiente / 1000 < ahora + 200 * 86400
        lista = d.lista_bybit(instrumentos(y("BTCUSDT-A", vigente), y("BTCUSDT-B", siguiente)), BL)
        assert (nombres(lista), lista[1]) == (["BTCUSDT-A", "BTCUSDT-B"], [])
    assert vencimientos(VENCE - 86401) == (V1, V2) and vencimientos(VENCE - 86400) == (V2, V3)  # el borde del dia


# --------------------------------------------------------------------------------------------- 2 · la muestra
OI = {"symbol": C2, "openInterest": "1234.5", "time": V2 - 5000}
PRIMA = {"symbol": C2, "markPrice": "48000.10", "indexPrice": "47000.20", "lastFundingRate": "", "interestRate": "",
         "nextFundingTime": 0, "time": V2 - 1000}
CON2 = d.Contrato(BI, C2, "BTC", "USDT", V2)


def tick(simbolo: str, hora: int, **k) -> dict:
    return {"retCode": 0, "retMsg": "OK", "time": hora, "result": {"list": [
        {"symbol": simbolo, "markPrice": "50000", "indexPrice": "49000", "openInterest": "1000001",
         "openInterestValue": "20.00", "fundingRate": "", "nextFundingTime": "0", **k}]}}


def test_un_trimestral_no_tiene_funding_y_no_se_escribe_cero():
    m = d.binance_contrato(OI, PRIMA, CON2, 9.0)
    assert (m.symbol, m.ts_ms, m.oi_base, m.marca, m.indice) == (C2, V2 - 1000, Decimal("1234.5"), Decimal("48000.10"),
                                                                Decimal("47000.20"))
    assert m.fila()[8:] == (None, None) and m.oi_usd == Decimal("59256123.45")


def test_bybit_lineal_en_monedas_e_inverso_en_usd():
    lineal = d.bybit_contrato(tick("BTCUSDT-26MAR27", V2 - 1, openInterest="7.5"),
                              d.Contrato(BL, "BTCUSDT-26MAR27", "BTC", "USDT", V2), 9.0)
    assert (lineal.oi_base, lineal.oi_usd) == (Decimal("7.5"), Decimal("375000.00"))
    inverso = d.bybit_contrato(tick("BTCUSDH27", V2 - 1, markPrice="47385.61"),
                               d.Contrato(BV, "BTCUSDH27", "BTC", "BTC", V2), 9.0)
    assert inverso.oi_usd == Decimal("1000001.00") and inverso.oi_base == Decimal("21.10347424")
    assert inverso.fila()[8:] == (None, None)


@pytest.mark.parametrize(("pieza", "campo"), [("oi", "openInterest"), ("oi", "time"), ("oi", "symbol"), ("prima", "time"),
                                              ("prima", "markPrice"), ("prima", "indexPrice"), ("prima", "symbol")])
def test_un_nulo_no_da_muestra(pieza, campo):
    partes = {"oi": dict(OI), "prima": dict(PRIMA)}
    partes[pieza][campo] = None
    with pytest.raises(d.Rota):
        d.binance_contrato(partes["oi"], partes["prima"], CON2, 9.0)
    c = d.Contrato(BL, C2, "BTC", "USDT", V2)
    if campo != "time":
        with pytest.raises(d.Rota):
            d.bybit_contrato(tick(C2, V2 - 1, **{campo: None}), c, 9.0)


def test_borde_del_vencimiento_en_la_hora_del_dato():
    c = d.Contrato(BL, C2, "BTC", "USDT", V2)
    assert d.bybit_contrato(tick(C2, V2 - 1), c, 9.0).ts_ms == V2 - 1
    with pytest.raises(d.Rota):  # el precio de despues de vencer es el de la entrega
        d.bybit_contrato(tick(C2, V2), c, 9.0)


# ----------------------------------------------------------------------------------------- 3 y 4 · el colector
class Venue:
    """Binance y Bybit de mentira. `trata` recibe la peticion antes que nadie y puede contestar o reventar."""

    def __init__(self, ahora: float, vencen: tuple[int, int] = (V1, V2)) -> None:
        self.ahora = ahora
        self.vigente, siguiente = vencen
        self.binance = [b(C1, self.vigente), b(C2, siguiente, "NEXT_QUARTER")]
        self.bybit = {"linear": [y("BTCUSDT-25DEC26", self.vigente), y("BTCUSDT-26MAR27", siguiente)],
                      "inverse": [y("BTCUSDZ26", self.vigente, "InverseFutures", "BTC"),
                                  y("BTCUSDH27", siguiente, "InverseFutures", "BTC")]}
        self.pedidas: list[tuple[str, str]] = []
        self.trata = lambda ruta, simbolo: None
        self.congelado = False
        self.filas: list[tuple] = []

    def listas(self) -> int:
        return sum(ruta.endswith("exchangeInfo") for ruta, _ in self.pedidas)

    async def __call__(self, req: httpx.Request) -> httpx.Response:
        ruta, simbolo = req.url.path, req.url.params.get("symbol", "")
        self.pedidas.append((ruta, simbolo))
        r = self.trata(ruta, simbolo)
        if asyncio.iscoroutine(r):
            r = await r
        if r is not None:
            return r
        hora, k = int(self.ahora * 1000), 0 if self.congelado else int(self.ahora) % 10000
        if ruta.endswith("exchangeInfo"):
            return httpx.Response(200, json=info(*self.binance))
        if ruta.endswith("instruments-info"):
            activo = req.url.params["baseCoin"]
            return httpx.Response(200, json=instrumentos(*(
                c for c in self.bybit[req.url.params["category"]] if c["baseCoin"] == activo)))
        if ruta.endswith("openInterest"):
            return httpx.Response(200, json={"symbol": simbolo, "openInterest": str(100 + k), "time": hora - 500})
        if ruta.endswith("premiumIndex"):
            f = {"lastFundingRate": "0.0001", "nextFundingTime": self.vigente} if "_" not in simbolo else {}
            return httpx.Response(200, json={**PRIMA, "symbol": simbolo, "markPrice": str(48000 + k), "time": hora, **f})
        f = {"fundingRate": "0.0001", "nextFundingTime": str(self.vigente)} if simbolo.endswith("USDT") else {}
        return httpx.Response(200, json=tick(simbolo, hora, markPrice=str(48000 + k), **f))


@asynccontextmanager
async def banco(ahora: float, vencen: tuple[int, int] = (V1, V2)):
    v = Venue(ahora, vencen)
    async with httpx.AsyncClient(transport=httpx.MockTransport(v)) as uno, \
            httpx.AsyncClient(transport=httpx.MockTransport(v)) as otro:
        perp = d.Colector(uno, ahora)
        yield v, perp, d.Trimestrales(otro, ahora, perp)


async def minutos(v: Venue, tri: d.Trimestrales, desde: float, n: int, cada: dict | None = None,
                  escribe: bool = True) -> None:
    """n vueltas, una por minuto. Con `escribe`, las filas salen del colector a v.filas, como con la base al dia."""
    for i in range(n):
        v.ahora = desde + 60 * i
        if cada and i in cada:
            cada[i]()
        await tri.vuelta(lambda: v.ahora)
        if escribe:
            v.filas += tri.filas
            tri.filas.clear()


def de(v: Venue, symbol: str) -> list[tuple]:
    return [f for f in v.filas if f[3] == symbol]


def saltos(filas: list[tuple]) -> float:
    return max((q[0] - p[0]).total_seconds() for p, q in zip(filas, filas[1:], strict=False))


async def test_una_fila_por_minuto_y_contrato_y_las_peticiones_que_cuesta():
    async with banco(VENCE - 86400) as (v, _, tri):
        await minutos(v, tri, v.ahora, 10)
        assert sorted(tri.series) == [(BI, C1), (BI, C2), (BV, "BTCUSDH27"), (BV, "BTCUSDZ26"), (BL, "BTCUSDT-25DEC26"),
                                      (BL, "BTCUSDT-26MAR27")]
        assert {k: len(de(v, k[1])) for k in tri.series} == dict.fromkeys(tri.series, 10)
        assert all(f[8] is None and f[9] is None for f in v.filas) and not tri.huecos
        # 7 listas al arrancar y, por minuto, dos peticiones por contrato de Binance y una por contrato de Bybit
        assert len(v.pedidas) == 7 + 10 * (2 * 2 + 4)
        assert d.estado_trimestrales(tri, v.ahora) == (
            "ok", "contratos=6/6 filas=0 pendientes=0 descartadas=0 fallos=0")


async def test_valores_sin_cambiar_o_respuesta_mas_vieja_no_dan_fila():
    async with banco(VENCE - 86400) as (v, _, tri):
        v.congelado = True
        await minutos(v, tri, v.ahora, 3)
        # REV-3: la misma fila, escrita en cada corte con la hora de la ultima respuesta; antes, una sola escritura
        assert len({f[0] for f in de(v, C2)}) == 1 and not tri.huecos
        antes = de(v, C2)
        v.congelado = False
        await minutos(v, tri, VENCE - 86400 - 60, 1)  # fuera de orden: hora anterior a la que ya hay
        assert de(v, C2) == antes


async def test_relevo_al_vencer_a_las_08_con_tres_contratos_listados():
    async with banco(VENCE - 600) as (v, _, tri):
        v.binance.append(b(C3, V3, "NEXT_QUARTER"))
        await minutos(v, tri, VENCE - 600 + 31, 5)
        assert (BI, C3) not in tri.series  # el tercero espera
        assert tri.vigentes().keys() >= {(BI, C1), (BI, C2)}
        await minutos(v, tri, VENCE - 600 + 31 + 300, 15, {5: lambda: v.binance.pop(0)})
        assert (BI, C1) not in tri.series and {(BI, C2), (BI, C3)} <= tri.series.keys()
        assert max(f[0] for f in de(v, C1)) == datetime.fromtimestamp(VENCE - 29, UTC)
        assert len(de(v, C2)) == 20 and saltos(de(v, C2)) == 60  # el siguiente no pierde ninguna
        assert min(f[0] for f in de(v, C3)) == datetime.fromtimestamp(VENCE + 31, UTC)
        assert not tri.huecos and not tri.fuera
        assert d.estado_trimestrales(tri, v.ahora)[1].startswith("contratos=4/4")  # los de Bybit, sin tercero en la lista


async def test_borde_exacto_del_vencimiento():
    async with banco(VENCE - 60) as (v, _, tri):
        await minutos(v, tri, VENCE - 60, 1)
        await minutos(v, tri, VENCE - 0.001, 1)
        assert (BI, C1) in tri.series and len(de(v, C1)) == 2
        await minutos(v, tri, VENCE, 1)
        assert (BI, C1) not in tri.series and len(de(v, C1)) == 2 and len(de(v, C2)) == 3


async def test_vence_a_mitad_de_la_vuelta():
    async with banco(VENCE - 60) as (v, _, tri):
        await minutos(v, tri, VENCE - 60, 1)

        def cruza(ruta, simbolo):
            v.ahora = VENCE + 0.5

        v.trata = cruza
        await minutos(v, tri, VENCE - 1, 1)
        assert (BI, C1) not in tri.series and len(de(v, C1)) == 1  # la respuesta de despues de vencer no entra
        assert len(de(v, C2)) == 2 and not tri.huecos


async def test_la_lista_se_lee_al_arrancar_cada_hora_y_al_vencer():
    async with banco(VENCE - 9000) as (v, _, tri):  # la hora de la lista no cae en el vencimiento
        await minutos(v, tri, v.ahora, 121)
        assert v.listas() == 3
        await minutos(v, tri, VENCE - 60, 1)
        n = v.listas()
        await minutos(v, tri, VENCE, 1)
        assert v.listas() == n + 1
        # el venue tarda en poner el nuevo: entra en la lectura de la hora siguiente, sin reiniciar
        await minutos(v, tri, VENCE + 60, 70, {30: lambda: v.binance.__setitem__(0, b(C3, V3, "NEXT_QUARTER"))})
        assert v.listas() == n + 2 and (BI, C3) in tri.series and not tri.fuera


async def test_uno_que_desaparece_antes_de_su_fecha_se_dice_y_se_sigue_leyendo():
    async with banco(VENCE - 4 * 3600) as (v, _, tri):
        await minutos(v, tri, v.ahora, 2)
        contrato = v.binance.pop()
        await minutos(v, tri, v.ahora + 60, 60)
        estado, texto = d.estado_trimestrales(tri, v.ahora)
        assert estado == "degraded"
        assert texto.startswith(f"binance_usdm {C2} ya no sale en negociacion en su lista y vence el 2027-03-26T08:00Z")
        assert len(de(v, C2)) == 62
        v.binance.append(contrato)  # vuelve: el error se va
        await minutos(v, tri, v.ahora + 60, 61)
        assert v.ahora < VENCE and d.estado_trimestrales(tri, v.ahora)[0] == "ok"
        assert not tri.fuera and len(de(v, C2)) == 123 and saltos(de(v, C2)) == 60


async def test_un_desaparecido_deja_de_ser_error_al_llegar_su_fecha():
    async with banco(VENCE - 4000) as (v, _, tri):
        await minutos(v, tri, v.ahora, 1)
        v.binance.pop(0)
        await minutos(v, tri, v.ahora + 60, 62)
        assert list(tri.fuera) == [(BI, C1)]
        await minutos(v, tri, VENCE, 1)
        assert not tri.fuera and (BI, C1) not in tri.series and d.estado_trimestrales(tri, v.ahora)[0] == "ok"


async def test_un_venue_que_no_lista_ninguno_se_dice():
    async with banco(VENCE - 7200) as (v, _, tri):
        v.binance.clear()
        await minutos(v, tri, v.ahora, 1)
        estado, texto = d.estado_trimestrales(tri, v.ahora)
        assert estado == "degraded" and "binance_usdm no lista ningun trimestral" in texto
        assert len(tri.series) == 4  # Bybit sigue


async def test_fecha_ilegible_de_uno_conocido_conserva_la_anterior():
    async with banco(VENCE - 7200) as (v, _, tri):
        await minutos(v, tri, v.ahora, 1)
        v.binance[1] = b(C2, "26/03/2027", "NEXT_QUARTER")
        await minutos(v, tri, v.ahora + 60, 61)
        assert "contrato ilegible en la lista de binance_usdm: " + C2 in d.estado_trimestrales(tri, v.ahora)[1]
        assert len(de(v, C2)) == 62


@pytest.mark.parametrize("respuesta", [
    lambda: httpx.Response(200, content=b'{"symbols": [{"symbol": "BTCUS'), lambda: httpx.Response(500),
    lambda: httpx.Response(200, json=None), lambda: httpx.Response(200, json={"symbols": []})])
async def test_una_lista_cortada_no_quita_contratos_y_se_reintenta_al_minuto(respuesta):
    async with banco(VENCE - 7200) as (v, _, tri):
        v.trata = lambda ruta, s: respuesta() if ruta.endswith("exchangeInfo") else None
        await minutos(v, tri, v.ahora, 2)
        assert v.listas() == 2 and (BI, C1) not in tri.series
        assert "lista de binance_usdm: " in d.estado_trimestrales(tri, v.ahora)[1]
        v.trata = lambda ruta, s: None
        await minutos(v, tri, v.ahora + 60, 1)
        assert (BI, C1) in tri.series and d.estado_trimestrales(tri, v.ahora)[0] == "ok"
        v.trata = lambda ruta, s: respuesta() if ruta.endswith("exchangeInfo") else None
        await minutos(v, tri, v.ahora + 60, 61)
        assert not tri.fuera and len(de(v, C1)) == 62  # con la lista anterior


@pytest.mark.parametrize(("perdidas", "hueco"), [(1, False), (2, True)])
async def test_una_muestra_perdida_no_es_hueco_y_dos_si(perdidas, hueco):
    async with banco(VENCE - 7200) as (v, _, tri):
        t = v.ahora
        await minutos(v, tri, t, 1)
        v.trata = lambda ruta, s: httpx.Response(200, content=b"{roto") if s == C1 else None
        await minutos(v, tri, t + 60, perdidas)
        v.trata = lambda ruta, s: None
        await minutos(v, tri, t + 60 + 60 * perdidas, 1)
        assert {k: h[0] for k, h in tri.huecos.items()} == ({(BI, C1, t): t + 180} if hueco else {})
        assert len(de(v, C1)) == 2 and len(de(v, C2)) == 2 + perdidas


@pytest.mark.parametrize(("segundos", "hueco"), [(150.0, False), (150.1, True)])
async def test_umbral_del_hueco(segundos, hueco):
    async with banco(VENCE - 7200) as (v, _, tri):
        t = v.ahora
        await minutos(v, tri, t, 1)
        await minutos(v, tri, t + segundos, 1)
        assert bool(tri.huecos) is hueco


async def test_el_hueco_de_uno_que_no_contesta_acaba_en_su_vencimiento():
    async with banco(VENCE - 600) as (v, _, tri):
        await minutos(v, tri, VENCE - 600, 1)
        v.trata = lambda ruta, s: httpx.Response(404) if s == C1 else None
        await minutos(v, tri, VENCE - 540, 15)
        (k, h), = tri.huecos.items()
        assert k == (BI, C1, VENCE - 600) and h[:2] == (VENCE, "source_failure") and "HTTPStatusError" in h[2]


async def test_lento_un_contrato_no_retiene_a_los_demas(monkeypatch):
    async with banco(VENCE - 7200) as (v, _, tri):
        await minutos(v, tri, v.ahora, 1)
        # medio segundo de plazo y no menos: con la maquina cargada, los que contestan tienen que llegar
        monkeypatch.setattr(d, "PLAZO_TRIM_S", 0.5)
        monkeypatch.setattr(d, "PLAZO_LISTA_S", 0.5)
        v.trata = lambda ruta, s: asyncio.sleep(600) if s == C1 or ruta.endswith("exchangeInfo") else None
        tri.proxima[(BI, "")] = v.ahora
        async with asyncio.timeout(60):
            await minutos(v, tri, v.ahora + 60, 4)
        assert len(de(v, C1)) == 1 and len(de(v, C2)) == 5
        texto = d.estado_trimestrales(tri, v.ahora)[1]
        assert "lista de binance_usdm: TimeoutError" in texto and f"mal={BI}:{C1}=viejo" in texto


# ---- 3 · los perpetuos no se enteran
async def corre_perpetuos(v: Venue, perp: d.Colector, tri: d.Trimestrales | None, segundos: int = 200):
    t = v.ahora
    for s in range(segundos):
        v.ahora = t + s
        if s % 2 == 0:
            await perp.sondea(BI, lambda: v.ahora)
        if s % 5 == 0:
            await perp.sondea(BL, lambda: v.ahora)
        if s % 5 == 2:
            perp.corte(v.ahora + 0.5)
        if tri is not None and s % 60 == 31:
            await tri.vuelta(lambda: v.ahora)
    return perp.filas, perp.huecos, perp.avisos(v.ahora), d.estado(perp, {"avisos": 0, "avisos_fallidos": 0}, v.ahora)


def _429(ruta, simbolo):
    trimestral = "_" in simbolo or "-" in simbolo or ruta.endswith(("exchangeInfo", "instruments-info"))
    return httpx.Response(429, headers={"Retry-After": "600"}) if trimestral else None


@pytest.mark.parametrize("trata", [lambda r, s: None, _429])
async def test_los_perpetuos_dan_lo_mismo_con_y_sin_los_trimestrales(trata):
    async with banco(VENCE - 86400) as (v, perp, _):
        solo = await corre_perpetuos(v, perp, None)
    async with banco(VENCE - 86400) as (v, perp, tri):
        v.trata = trata
        juntos = await corre_perpetuos(v, perp, tri)
        assert bool(tri.filas) is (trata is not _429)
    assert repr(juntos) == repr(solo) and len(solo[0]) == 6 * 40


@pytest.mark.parametrize(("venue", "simbolo", "de_la_otra"), [
    (BI, C1, "BTCUSDT-26MAR27"), (BL, "BTCUSDT-25DEC26", C2), (BV, "BTCUSDZ26", C2)])
async def test_un_429_de_un_solo_contrato_no_frena_a_los_perpetuos(venue, simbolo, de_la_otra):
    """Las listas y los demas contestan; solo el dato de UN contrato da 429 (_429 rechaza tambien las listas y con el no se
    llega a pedir ningun contrato)."""
    async with banco(VENCE - 86400) as (v, perp, _):
        solo = await corre_perpetuos(v, perp, None)
    async with banco(VENCE - 86400) as (v, perp, tri):
        v.trata = lambda ruta, s: httpx.Response(429, headers={"Retry-After": "600"}) if s == simbolo else None
        juntos = await corre_perpetuos(v, perp, tri)  # tres vueltas de los trimestrales
        assert repr(juntos) == repr(solo) and perp.frena == dict.fromkeys(d.VENUES, 0.0)
        # el 429 llego (se pidio una vez, y no mas) y frena a los trimestrales de esa casa, no a los de la otra
        veces = [s for _, s in v.pedidas].count
        assert len(tri.leidas) == len(d.Trimestrales.FUENTES) and veces(simbolo) == (2 if venue == BI else 1)
        filas = [f[3] for f in tri.filas].count
        assert (filas(simbolo), filas(de_la_otra)) == (0, 3)
        hasta = VENCE - 86400 + 31 + 600
        assert tri.frena[venue] == hasta and tri.frenado(venue, hasta - 0.001) and not tri.frenado(venue, hasta)


async def test_un_freno_de_los_perpetuos_para_tambien_a_los_trimestrales():
    async with banco(VENCE - 7200) as (v, perp, tri):
        perp.frena[BL] = v.ahora + 90
        await minutos(v, tri, v.ahora, 2)
        assert not [p for p in v.pedidas if p[0].startswith("/v5")]
        assert "lista de bybit_inverse BTC: sin leer" in d.estado_trimestrales(tri, v.ahora)[1]
        await minutos(v, tri, v.ahora + 60, 1)
        assert len(tri.series) == 6


# ------------------------------------------------------------------------------- 5 · las respuestas reales grabadas
def _grabada(req: httpx.Request) -> httpx.Response:
    fin, q = req.url.path.rsplit("/", 1)[1], req.url.params
    if fin == "exchangeInfo":
        return httpx.Response(200, json=REAL["binance"][fin])
    if fin == "instruments-info":
        return httpx.Response(200, json=REAL["bybit"]["instruments"][q["baseCoin"]])
    r = REAL["bybit"]["tickers"] if fin == "tickers" else REAL["binance"][fin]
    return httpx.Response(200, json=r[q["symbol"]]) if q["symbol"] in r else httpx.Response(404)  # no se grabaron todos


async def una_vuelta_real(venue: str) -> tuple[list[str], dict[str, tuple]]:
    """Los contratos que el colector adopta de ese venue y sus filas, a la hora de la grabacion."""
    async with httpx.AsyncClient(transport=httpx.MockTransport(_grabada)) as cliente:
        ahora = REAL["hora_ms"] / 1000 + 1
        tri = d.Trimestrales(cliente, ahora, d.Colector(cliente, ahora))
        await tri.vuelta(lambda: ahora)
        assert len(tri.series) == 13 and not tri.lista_mal and not any(tri.ilegibles.values())
        filas = {f[3]: f for f in tri.filas if f[2] == venue}
        assert all(f[8:] == (None, None) for f in filas.values())
        return sorted(s for v, s in tri.series if v == venue), filas


def no_trimestrales(tipo: str) -> set[str]:
    """Los futuros de ese tipo que Bybit daba en negociacion y que el lector deja fuera."""
    venue, todos, buenos = {"LinearFutures": BL, "InverseFutures": BV}[tipo], set(), set()
    for lista in REAL["bybit"]["instruments"].values():
        todos |= {x["symbol"] for x in lista["result"]["list"] if (x["contractType"], x["status"]) == (tipo, "Trading")}
        buenos |= set(nombres(d.lista_bybit(lista, venue)))
    return todos - buenos


async def test_lo_que_binance_contesto_de_verdad():
    contratos, filas = await una_vuelta_real(BI)
    assert contratos == [C1, C2, "ETHUSDT_261225", "ETHUSDT_270326"] == sorted(filas)
    for s, f in filas.items():
        oi, prima = REAL["binance"]["openInterest"][s], REAL["binance"]["premiumIndex"][s]
        assert prima["lastFundingRate"] == "0.00000000"  # el venue manda un cero, no un vacio: ni se lee ni se escribe
        assert (f[4], f[6], f[7]) == tuple(map(Decimal, (oi["openInterest"], prima["markPrice"], prima["indexPrice"])))
        assert f[0] == datetime.fromtimestamp(prima["time"] / 1000, UTC) and oi["time"] < prima["time"]


async def test_lo_que_bybit_lineal_contesto_de_verdad():
    contratos, filas = await una_vuelta_real(BL)
    assert contratos == ["BTCUSDT-25DEC26", "BTCUSDT-26MAR27", "ETHUSDT-25DEC26", "ETHUSDT-26MAR27", "SOLUSDT-25DEC26"]
    # semanales y mensuales fuera; los de junio y septiembre son trimestrales y esperan su turno
    assert no_trimestrales("LinearFutures") == {f"{a}USDT-{f}" for a in d.ACTIVOS for f in ("01JAN27", "08JAN27", "29JAN27")} | {
        "BTCUSDT-26FEB27", "ETHUSDT-26FEB27"}
    assert sorted(filas) == ["BTCUSDT-25DEC26", "BTCUSDT-26MAR27", "ETHUSDT-25DEC26", "SOLUSDT-25DEC26"]
    for s, f in filas.items():
        x, = REAL["bybit"]["tickers"][s]["result"]["list"]
        assert (f[4], f[5]) == (Decimal(x["openInterest"]), Decimal(x["openInterestValue"]))  # su propia cifra en USD


async def test_lo_que_bybit_inverso_contesto_de_verdad():
    contratos, filas = await una_vuelta_real(BV)
    assert contratos == ["BTCUSDH27", "BTCUSDZ26", "ETHUSDH27", "ETHUSDZ26"] and no_trimestrales("InverseFutures") == set()
    assert sorted(filas) == ["BTCUSDH27", "BTCUSDZ26", "ETHUSDZ26"]
    for s, f in filas.items():
        x, = REAL["bybit"]["tickers"][s]["result"]["list"]
        assert (f[4].quantize(d.CENTIMO), f[5]) == (Decimal(x["openInterestValue"]), Decimal(x["openInterest"]))
    assert filas["BTCUSDZ26"][4].quantize(d.CENTIMO) == Decimal("411.21")  # en monedas, la del venue


# ------------------------------------------------------------------------------------------------ con base
class Pool:
    def __init__(self, conn) -> None:
        self.conn = conn

    @asynccontextmanager
    async def acquire(self, timeout=None):
        yield self.conn


def _dsn() -> str:
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    return os.environ["TEST_DATABASE_URL"]


@asynccontextmanager
async def esquema(sql: str, reloj=None):
    schema = f"l68_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(_dsn())
    await conn.execute(f'CREATE SCHEMA "{schema}"; SET search_path TO "{schema}", public; SET TIME ZONE \'UTC\'')
    try:
        if reloj:
            await reloj.en(conn)  # antes de cargarlo: las particiones que crea salen de now()
        await conn.execute(sql)
        yield conn
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        await conn.close()


@pytest.fixture
async def base():
    async with esquema(SCHEMA_SQL) as conn:
        yield conn


def fila(venue: str, symbol: str, ahora: float, perpetuo: bool = False, marca: str = "47385.6") -> tuple:
    m = d.Muestra(venue, symbol, int(ahora * 1000), ahora, Decimal("10.5"), Decimal(marca), Decimal("47405.14"),
                  Decimal("0.0001") if perpetuo else None, int(ahora * 1000) + 3_600_000 if perpetuo else None)
    return m.fila()


async def reloj_base(conn) -> float:
    return await conn.fetchval("SELECT extract(epoch FROM now())::float8")


NUEVAS = ((BI, C1), (BI, C2), (BL, "BTCUSDT-26MAR27"), (BL, "BTC-26MAR27"), (BV, "BTCUSDH27"))


async def test_lectores_byte_a_byte_iguales_con_y_sin_las_filas_nuevas(base, monkeypatch):
    import app.api as api

    monkeypatch.setattr(api.app.state, "pool", SimpleNamespace(acquire=lambda: nullcontext(base)), raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    ruta = "/".join(("", "api", "derivados", "vivo"))
    async with base.transaction(), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
            headers={"X-Internal-Token": "t"}) as cliente:  # una transaccion: now() no se mueve entre las dos lecturas
        ahora = await reloj_base(base)
        await base.executemany(d.FILA_SQL, [fila(v, a, ahora - 60 - i, True) for v in d.VENUES for a in ("BTC", "ETH")
                                            for i in range(3)])

        async def lee():
            return [(r.status_code, r.content) for a in (*d.ACTIVOS, "BTCUSDT_PERP.A", C1, "BTCUSDH27")
                    for r in [await cliente.get(ruta, params={"symbol": a})]]

        async def paradas():
            async with base.transaction():
                n = await d.declara_parada_anterior(Pool(base), None, ahora)
                filas = await base.fetch("SELECT exchange, market, symbol, granularity, start_ts, end_ts, evidence_type,"
                                         " detection_reason FROM data_gap ORDER BY id")
                await base.execute("DELETE FROM data_gap")
            return n, [tuple(f) for f in filas]

        antes = await lee(), await paradas()
        await base.executemany(d.FILA_SQL, [fila(v, s, ahora - i, marca="1") for v, s in NUEVAS for i in (0, 1, 30)])
        assert await base.fetchval("SELECT count(*) FROM derivados_vivo") == 12 + 15
        assert (await lee(), await paradas()) == antes
        assert [r[0] for r in antes[0]] == [200, 200, 200, 200, 422, 422] and antes[1][0] == 4


async def test_el_funding_sigue_siendo_obligatorio_en_un_perpetuo_y_prohibido_en_un_trimestral(base):
    ahora = await reloj_base(base)
    proximo = fila(BI, "BTC", ahora, True)[9]
    a_medias = [(*fila(BI, s, ahora)[:8], *funding) for s in ("BTC", C1)
                for funding in ((Decimal("0.0001"), None), (None, proximo))]
    for mala in (*a_medias, fila(BI, "BTC", ahora), fila(BI, C1, ahora, True), fila(BI, "XRPUSDT_261225", ahora),
                 fila("okx_swap", C1, ahora), fila(BI, "BTC USDT", ahora)):
        with pytest.raises(asyncpg.CheckViolationError):
            await base.execute(d.FILA_SQL, *mala)
    await base.execute(d.FILA_SQL, *fila(BI, "BTC", ahora, True))
    await base.execute(d.FILA_SQL, *fila(BI, C1, ahora))


VIEJA = """-- T30A >>>
CREATE TABLE IF NOT EXISTS derivados_vivo (
    ts timestamptz NOT NULL,
    recibido timestamptz NOT NULL,
    venue text NOT NULL CHECK (venue IN ('binance_usdm', 'bybit_linear')),
    symbol text NOT NULL CHECK (symbol IN ('BTC', 'ETH', 'SOL')),
    oi_base numeric NOT NULL CHECK (oi_base >= 0),
    oi_usd numeric NOT NULL CHECK (oi_usd >= 0),
    marca numeric NOT NULL CHECK (marca > 0),
    indice numeric NOT NULL CHECK (indice > 0),
    funding_previsto numeric NOT NULL,
    funding_proximo timestamptz NOT NULL,
    PRIMARY KEY (symbol, ts, venue)
) PARTITION BY RANGE (ts);
-- <<< T30A
"""
FORMA_SQL = """
SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull FROM pg_class c
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0
 WHERE c.relnamespace = current_schema()::regnamespace AND c.relname LIKE 'derivados_vivo%' AND c.relkind IN ('r','p')
 ORDER BY 1, a.attnum"""
RESTRICCIONES_SQL = """
SELECT c.relname, k.conname, pg_get_constraintdef(k.oid), k.convalidated FROM pg_constraint k
  JOIN pg_class c ON c.oid = k.conrelid
 WHERE c.relnamespace = current_schema()::regnamespace AND c.relname LIKE 'derivados_vivo%' ORDER BY 1, 2"""


async def test_la_base_de_antes_acaba_igual_que_una_nueva_y_sin_tocar_sus_filas(reloj):
    async with esquema(SCHEMA_SQL, reloj) as base:  # con el mismo dia que la de abajo: son las mismas particiones
        nueva = [[tuple(f) for f in await base.fetch(q)] for q in (FORMA_SQL, RESTRICCIONES_SQL)]
    antiguo = re.sub(r"-- T30A >>>\n.*?-- <<< T30A\n", lambda _: VIEJA, SCHEMA_SQL, flags=re.S)
    async with esquema(antiguo, reloj) as conn:
        ahora = await reloj_base(conn)
        await conn.execute(d.FILA_SQL, *fila(BI, "BTC", ahora, True))
        filas = await conn.fetch("SELECT ctid, xmin, * FROM derivados_vivo")
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute(d.FILA_SQL, *fila(BI, C1, ahora))
        avisos: list[str] = []
        conn.add_log_listener(lambda _, m: avisos.append(m.message))
        await conn.execute(SCHEMA_SQL)
        assert [[tuple(f) for f in await conn.fetch(q)] for q in (FORMA_SQL, RESTRICCIONES_SQL)] == nueva
        await asyncio.sleep(0)
        assert len([a for a in avisos if "derivados_vivo" in a and "aplica" in a]) == 5
        avisos.clear()
        await conn.execute(SCHEMA_SQL)  # la segunda vez no toca la tabla
        await asyncio.sleep(0)
        assert not [a for a in avisos if "derivados_vivo" in a and "aplica" in a]
        assert await conn.fetch("SELECT ctid, xmin, * FROM derivados_vivo") == filas
        await conn.execute(d.FILA_SQL, *fila(BI, C1, ahora))


async def test_guarda_filas_huecos_y_la_parada_antes_de_la_primera_fila(base):
    ahora = await reloj_base(base)
    await base.execute(d.FILA_SQL, *fila(BI, C1, ahora - 1000))
    await base.execute(d.FILA_SQL, *fila(BI, C2, ahora - 149))  # por debajo del umbral: no es una parada
    async with banco(ahora, vencimientos(ahora)) as (v, _, tri):
        await minutos(v, tri, ahora, 1, escribe=False)
        await d.guarda_trimestrales(Pool(base), None, tri)
        assert not tri.filas and not tri.sin_declarar
        v.trata = lambda ruta, s: httpx.Response(503) if s == C2 else None
        await minutos(v, tri, ahora + 60, 4, escribe=False)
        await d.guarda_trimestrales(Pool(base), None, tri)
        await minutos(v, tri, ahora + 300, 1, escribe=False)
        await d.guarda_trimestrales(Pool(base), None, tri)
    huecos = [tuple(h) for h in await base.fetch(
        "SELECT feed, exchange, market, symbol, granularity, evidence_type, status, extract(epoch FROM end_ts-start_ts)::int"
        " FROM data_gap ORDER BY id")]
    assert huecos == [("derivados", BI, "trimestral", C1, "1min", "collector_outage", "unrecoverable", 1000),
                      ("derivados", BI, "trimestral", C2, "1min", "source_failure", "unrecoverable", 300)]
    assert await base.fetchval("SELECT count(*) FROM derivados_vivo WHERE symbol = $1", C1) == 7


async def test_los_huecos_que_declara_una_parada_los_reconoce_k04(base, tmp_path):
    """Los 13 contratos y las 6 series de los perpetuos, declarados por el codigo y juzgados por K04 contra la tabla. A la
    hora de la grabacion, no a la de hoy: de ahi la particion por defecto."""
    ahora = REAL["hora_ms"] / 1000
    contratos = [(v, s) for v in d.VENUES_TRIM for s in (await una_vuelta_real(v))[0]]
    await base.execute("CREATE TABLE l68_resto PARTITION OF derivados_vivo DEFAULT")
    await base.executemany(d.FILA_SQL, [fila(v, s, ahora) for v, s in contratos]
                           + [fila(v, a, ahora, True) for v in d.VENUES for a in d.ACTIVOS])
    prodsql = tmp_path / "bin/prodsql"
    prodsql.parent.mkdir()
    prodsql.write_text('#!/bin/sh\nexec psql -X -q -At -v ON_ERROR_STOP=1 -d "$TEST_DATABASE_URL" -c "$1"\n')
    prodsql.chmod(0o755)
    esq = await base.fetchval("SELECT current_schema()")

    def k04() -> tuple[int, str]:
        p = subprocess.run(["bash", str(ROOT / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
            **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={esq},public -c timezone=UTC"})
        return p.returncode, p.stdout + p.stderr

    assert await d.declara_parada_anterior(Pool(base), None, ahora + 150, contratos, d.Trimestrales) == 0
    assert await d.declara_parada_anterior(Pool(base), None, ahora + 150.1, contratos, d.Trimestrales) == 13
    assert await d.declara_parada_anterior(Pool(base), None, ahora + 150.1) == 6
    rc, texto = k04()
    assert (rc, texto.split(":")[0]) == (0, "VERDE sobre 19 fila(s) de data_gap"), texto
    await base.execute(d.FILA_SQL, *fila(BI, C1, ahora + 60))  # alguien si leyo ese contrato: su hueco es falso
    assert k04() == (1, "sobre 19 fila(s) de data_gap: 1 archivados cuya prueba no se sostiene al re-derivarla\n")


def test_el_control_de_k04():
    p = subprocess.run(["bash", str(ROOT / "harness/checks/K04-control.bash")], capture_output=True, text=True,
                       env={**os.environ, "K04_CTL_DSN": _dsn()})
    assert p.returncode == 0 and "FALLA" not in p.stdout and p.stdout.count("  PASA  ") == 112, p.stdout + p.stderr


async def test_una_base_que_no_acepta_no_pierde_filas_hasta_el_tope(base):
    class Caida:
        @asynccontextmanager
        async def acquire(self, timeout=None):
            raise OSError("base caida")
            yield

    async with banco(VENCE - 86400) as (v, _, tri):
        await minutos(v, tri, v.ahora, 2, escribe=False)
        with pytest.raises(OSError, match="base caida"):
            await d.guarda_trimestrales(Caida(), None, tri)
        assert len(tri.filas) == 12 and tri.sin_declarar
        tri.recorta()
        assert len(tri.filas) == 12
        await minutos(v, tri, v.ahora + 60, 119, escribe=False)
        tri.recorta()
        assert len(tri.filas) == d.PENDIENTES_TOPE_TRIM and tri.descartadas == 6
        assert {h[1] for h in tri.huecos.values()} == {"queue_full"} and len(tri.huecos) == 6


async def test_el_archivo_y_la_poda_los_tratan_como_al_resto(base):
    ahora = await reloj_base(base)
    hora = ahora - ahora % 3600
    await base.execute(d.FILA_SQL, *fila(BI, "BTC", hora, True))
    for v, s in NUEVAS:
        await base.execute(d.FILA_SQL, *fila(v, s, hora))
    texto = f"{datetime.fromtimestamp(hora, UTC):%Y-%m-%dT%H:%M:%SZ}"
    p = subprocess.run(["bash", str(ROOT / "tools/archivo/archiva.sh"), "tramo", "derivados_vivo", texto],
                       capture_output=True, text=True, check=True)
    fuente, ts, _, filtro, _ = p.stdout.rstrip("\n").split("\t")
    volcado: list[bytes] = []

    async def recibe(datos: bytes) -> None:
        volcado.append(datos)

    await base.copy_from_query(f"SELECT a.* FROM {fuente} WHERE {filtro} ORDER BY {ts}", output=recibe)
    lineas = b"".join(volcado).decode().splitlines()
    assert len(lineas) == 6 and sum(x.endswith("\t\\N\t\\N") for x in lineas) == 5
    antes = await base.fetch("SELECT * FROM derivados_vivo ORDER BY symbol, venue")
    await base.execute("DELETE FROM derivados_vivo")
    columnas = [r["attname"] for r in await base.fetch(
        "SELECT attname FROM pg_attribute WHERE attrelid='derivados_vivo'::regclass AND attnum>0 ORDER BY attnum")]
    esq = await base.fetchval("SELECT current_schema()")

    async def manda():
        yield b"".join(volcado)

    await base.copy_to_table("derivados_vivo", source=manda(), columns=columnas, schema_name=esq)  # restaura.sh
    assert await base.fetch("SELECT * FROM derivados_vivo ORDER BY symbol, venue") == antes
    ayer = ahora - 86400
    await base.execute(d.FILA_SQL, *fila(BI, C1, ayer - ayer % 86400))
    await d.apply_temporal_retention(base, "derivados_vivo", 24)
    assert await base.fetch("SELECT * FROM derivados_vivo ORDER BY symbol, venue") == antes


@asynccontextmanager
async def servicio(monkeypatch):
    """_corre de verdad, con los venues de mentira: (conexion, tarea, latidos). Al salir no deja filas."""
    dsn = _dsn()
    conn = await asyncpg.connect(dsn)
    ahora = datetime.now(UTC).timestamp()
    v = Venue(ahora, vencimientos(ahora))
    real = httpx.AsyncClient

    class Reloj:
        def __call__(self, req):
            v.ahora = datetime.now(UTC).timestamp()
            return v(req)

    monkeypatch.setattr(d.httpx, "AsyncClient", lambda **k: real(transport=httpx.MockTransport(Reloj()), **k))

    latidos: list[tuple] = []

    async def late(conn, own, servicio, *, status, detail):
        latidos.append((servicio, status, detail))

    monkeypatch.setattr(d, "heartbeat_owned", late)
    guardia = SimpleNamespace(progreso=lambda: None, intento=lambda *a: None)
    ajustes = SimpleNamespace(pg_dsn=dsn, PG_DB=await conn.fetchval("SELECT current_database()"), PG_POOL_MIN=1, PG_POOL_MAX=4)
    try:
        await conn.execute("DELETE FROM derivados_vivo")
        tarea = asyncio.create_task(d._corre(ajustes, guardia))
        try:
            yield conn, tarea, latidos
        finally:
            tarea.cancel()
            await asyncio.gather(tarea, return_exceptions=True)
    finally:
        await conn.execute("DELETE FROM derivados_vivo")
        await conn.execute("DELETE FROM data_gap WHERE feed = 'derivados'")
        await conn.execute("DELETE FROM service_ownership WHERE service = 'derivados'")
        await conn.close()


async def test_el_servicio_entero_con_los_trimestrales_rotos(monkeypatch):
    """Escribe los perpetuos y late por los dos lados aunque la vuelta de los trimestrales reviente."""
    async def revienta(self, reloj=None):
        raise RuntimeError("vuelta rota")

    monkeypatch.setattr(d.Trimestrales, "vuelta", revienta)
    async with servicio(monkeypatch) as (conn, tarea, latidos), asyncio.timeout(30):
        while await conn.fetchval("SELECT count(DISTINCT (venue, symbol)) FROM derivados_vivo") < 6:
            assert not tarea.done(), tarea
            await asyncio.sleep(0.2)
        assert {x[:2] for x in latidos} == {(d.SERVICIO_TRIM, "degraded")}  # dos si pasa por el segundo 31


@pytest.mark.parametrize("entro", [False, True])
async def test_al_parar_se_escribe_lo_que_ya_se_habia_leido_de_los_trimestrales(monkeypatch, entro):
    """La escritura de la vuelta falla y llega el SIGTERM: la ultima escritura guarda las seis filas pendientes. Con `entro`,
    la base las habia aceptado y solo se perdio la respuesta: no se duplican."""
    guarda, pendientes = d.guarda_trimestrales, []

    async def falla(pool, own, tri):
        if pendientes:
            return await guarda(pool, own, tri)
        filas = tri.filas[:]
        if entro:
            await guarda(pool, own, tri)
            tri.filas[:] = filas
        pendientes.extend(filas)
        raise OSError("base caida")

    monkeypatch.setattr(d, "guarda_trimestrales", falla)
    monkeypatch.setattr(d, "SONDEO_TRIM_S", 3600.0)  # sin segunda vuelta: lo que haya lo escribio la parada
    leidas = "SELECT symbol, ts, recibido, oi_base FROM derivados_vivo WHERE symbol NOT IN ('BTC','ETH','SOL')"
    async with servicio(monkeypatch) as (conn, tarea, latidos), asyncio.timeout(30):
        while not latidos:  # el latido va detras de la escritura
            assert not tarea.done(), tarea
            await asyncio.sleep(0.05)
        assert len(pendientes) == 6 and len(await conn.fetch(leidas)) == (6 if entro else 0)
        assert "pendientes=6" in latidos[0][2]
        assert signal.getsignal(signal.SIGTERM) is not signal.SIG_DFL  # el servicio ya lo atiende
        os.kill(os.getpid(), signal.SIGTERM)
        await tarea
        assert sorted(tuple(f) for f in await conn.fetch(leidas)) == sorted((f[3], f[0], f[1], f[4]) for f in pendientes)
        assert not await conn.fetchval("SELECT count(*) FROM data_gap WHERE feed = 'derivados'")


def test_el_latido_propio_es_informativo_en_healthz():
    from app.rutas.operacion import HEALTHZ_INFORMATIVOS

    assert d.SERVICIO_TRIM != d.SERVICIO and d.SERVICIO_TRIM.split(":", 1)[0] in HEALTHZ_INFORMATIVOS


def test_una_vuelta_cabe_en_su_minuto_y_no_cae_con_los_perpetuos():
    assert d.PLAZO_LISTA_S + d.PLAZO_TRIM_S + 2 * d.PLAZO_BASE_S < d.SONDEO_TRIM_S
    assert all(d.DESFASE_TRIM_S % s for s in d.SONDEO_S.values()) and d.DESFASE_TRIM_S % d.FILA_S != d.CORTE_S
    assert timedelta(seconds=d.HUECO_TRIM_S) > timedelta(minutes=2)
    assert json.dumps(sorted(d.VENUES)) == json.dumps([BI, BL])  # la ruta no gana venues
