"""REV-3 (N7) · cada orden se juzga, y la respuesta dice, con el umbral que se conocia en su momento. Lo vio la revision externa (sus pruebas: test_rev_10.py, test_rev_11.py y test_rev_12.py). Con
PostgreSQL."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from slc_base import HORA, MIN, mercado

from app import orderflow as of
from app import orderflow_lectura as lec

US, MS, DIA = timedelta(microseconds=1), timedelta(milliseconds=1), timedelta(days=1)




LUNES = datetime(2026, 12, 21, tzinfo=UTC)
CREADA = LUNES + 15 * MIN


@pytest.fixture
async def cinta(monkeypatch):
    """El U grande de BTC spot sube el lunes de 131.072 a 262.144, y se calcula a las 00:15. Una compra de 180.000 justo antes y otra
    justo al calcularse."""
    monkeypatch.setattr(lec, "_ahora", lambda: LUNES + HORA)
    async with mercado("orderflow_cinta", "orderflow_umbral", "orderflow_orden", "orderflow_orden_hecha") as c:
        await c.execute("INSERT INTO orderflow_umbral SELECT * FROM public.orderflow_umbral WHERE origen = 'arranque'")
        await sube(c, "spot", 262144, 36, CREADA)
        for i, t in enumerate((LUNES - 2 * HORA, CREADA - MS, CREADA, LUNES + 50 * MIN)):
            await compra(c, t, i, 1000 if i in (0, 3) else 180000)
        yield c


async def sube(c, tipo: str, usd: int, escalon: int, creada: datetime) -> None:
    await c.execute("UPDATE orderflow_umbral SET hasta=$1 WHERE symbol='BTC' AND tipo=$2 AND nivel='grande' AND hasta IS NULL", LUNES, tipo)
    await c.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada,creada)"
                    " VALUES ('BTC',$1,'grande',$2,$3,$4,'semanal',7,true,$5)", tipo, usd, escalon, LUNES, creada)


async def compra(c, t: datetime, n: int, usd: int) -> None:
    await c.execute(of.CINTA_SQL, [f"{int(t.timestamp() * 1000)}\x1fbinance_spot\x1fBTC\x1f90000\x1f{Decimal(usd) / 90000}\x1f{usd}\x1ftrue\x1f{n}"])


async def capa(c, a: datetime, b: datetime) -> dict:
    return await lec.grandes_capa(c, symbol="BTC", desde=a.isoformat(), hasta=b.isoformat(), marco="5m", paso="10", venues="binance_spot")


def grandes(r: dict) -> int:
    return sum(n["compra"]["n"] for v in r["velas"] for n in v["niveles"])


def tramos(filas: list[dict], tipo: str | None = "spot", nivel: str | None = None) -> list[tuple]:
    return [(u["usd"], u["desde"], u["hasta"]) for u in filas if u.get("tipo", tipo) == tipo and u.get("nivel", nivel) == nivel]


async def test_la_capa_juzga_y_dice_el_u_de_cada_momento(cinta) -> None:
    """Un milisegundo antes de calcularse el de la semana, 180.000 es grande; en el mismo instante ya no."""
    r = await capa(cinta, LUNES, LUNES + 20 * MIN)
    assert grandes(r) == 1 and [v["estado"] for v in r["velas"]] == ["HECHO"] * 4
    assert tramos(r["umbrales"], nivel="grande") == [("131072", "2026-12-11T00:00:00.000Z", lec.iso(CREADA)),
                                                     ("262144", lec.iso(CREADA), lec.iso(LUNES + 20 * MIN))]
    assert r["estado"]["umbral"] == lec.SIN_CALIBRAR  # una parte de la ventana la rigio el de arranque
    antes, desde = await capa(cinta, LUNES, CREADA), await capa(cinta, CREADA, LUNES + 20 * MIN)
    assert (grandes(antes), grandes(desde)) == (1, 0)
    assert [t[0] for t in tramos(antes["umbrales"], nivel="grande")] == ["131072"]
    assert [t[0] for t in tramos(desde["umbrales"], nivel="grande")] == ["262144"]


async def test_un_u_que_baja_no_se_adelanta(cinta) -> None:
    """El suelo de la cinta es el menor que rigio: con uno mas bajo aun sin calcular, una orden entre los dos no es grande."""
    await sube(cinta, "perp", 1024, 20, CREADA)
    await cinta.execute(of.CINTA_SQL, [f"{int(t.timestamp() * 1000)}\x1fbinance_usdm\x1fBTC\x1f90000\x1f0.1\x1f9000\x1ftrue\x1f{i}"
                                       for i, t in enumerate((CREADA - MS, CREADA))])
    r = await lec.grandes_capa(cinta, symbol="BTC", desde=LUNES.isoformat(), hasta=(LUNES + 20 * MIN).isoformat(), marco="5m", paso="10",
                               venues="binance_usdm")
    assert [sum(n["compra"]["n"] for n in v["niveles"]) for v in r["velas"]] == [0, 0, 0, 1]


async def test_los_tramos_son_los_de_umbral_vigente_instante_a_instante(cinta) -> None:
    """Contra la funcion de la base, en cada borde y una unidad a cada lado, tambien con un segundo cambio la semana siguiente."""
    sig = LUNES + 7 * DIA
    await cinta.execute("UPDATE orderflow_umbral SET hasta=$1 WHERE symbol='BTC' AND tipo='spot' AND nivel='grande' AND hasta IS NULL", sig)
    await cinta.execute("INSERT INTO orderflow_umbral(symbol,tipo,nivel,usd,escalon,desde,origen,dias,calibrada,creada)"
                        " VALUES ('BTC','spot','grande',131072,34,$1,'semanal',7,true,$2)", sig, sig + 3 * MIN)
    arranque = datetime(2026, 12, 11, tzinfo=UTC)
    for borde in (arranque, LUNES, CREADA, sig, sig + 3 * MIN):
        for t in (borde - US, borde, borde + US):
            suya = await cinta.fetch("SELECT usd FROM umbral_vigente('BTC','spot','grande',$1)", t)
            filas = await cinta.fetch(lec.UMBRALES_RANGO_SQL, "BTC", ["spot"], ["grande"], t, t + US)
            assert [f["usd"] for f in filas] == [f["usd"] for f in suya], t
            assert all(f["desde"] <= t and (f["hasta"] is None or t < f["hasta"]) for f in filas), t


async def test_los_hermanos_dicen_el_mismo_tramo(cinta, monkeypatch) -> None:
    dos = [("131072", "2026-12-11T00:00:00.000Z", lec.iso(CREADA)), ("262144", lec.iso(CREADA), lec.iso(LUNES + HORA))]
    z = await lec.grandes_zona(cinta, symbol="BTC", desde=LUNES.isoformat(), hasta=(LUNES + HORA).isoformat(), paso="10")
    assert tramos(z["umbrales"]) == dos
    s = await lec.grandes_spot(cinta, symbol="BTC", horas=1)
    assert tramos(s["umbrales"]) == [dos[0], ("262144", lec.iso(CREADA), None)]
    # «ahora» a las 01:05: la hora empieza a las 00:05 y hasta las 00:15 la rigio el de arranque, sin calibrar
    await cinta.execute("DELETE FROM orderflow_umbral WHERE NOT (symbol = 'BTC' AND tipo = 'spot' AND nivel = 'grande')")
    monkeypatch.setattr(lec, "_ahora", lambda: LUNES + 65 * MIN)
    a = await lec.grandes_ahora(cinta, symbol="BTC")
    assert a["estado"]["umbral"] == lec.SIN_CALIBRAR
    assert (a["umbrales"]["spot"]["grande"]["usd"], a["umbrales"]["spot"]["grande"]["desde"]) == ("262144", lec.iso(CREADA))
    monkeypatch.setattr(lec, "_ahora", lambda: CREADA + HORA + MIN)
    assert (await lec.grandes_ahora(cinta, symbol="BTC"))["estado"]["umbral"] == lec.CALIBRADA


async def test_sin_cambio_de_umbral_la_capa_es_la_de_siempre(cinta) -> None:
    """Domingo: un solo U, el de arranque, con su `desde` y su fin en el de la ventana."""
    r = await capa(cinta, LUNES - 3 * HORA, LUNES - HORA)
    assert tramos(r["umbrales"], nivel="grande") == [("131072", "2026-12-11T00:00:00.000Z", lec.iso(LUNES - HORA))]


async def test_sin_el_de_arranque_no_hay_dato_hasta_que_se_calculo_el_primero(cinta) -> None:
    """Antes de `creada` nadie sabia que era una orden grande: FALTA DATO, y no un cero."""
    await cinta.execute("DELETE FROM orderflow_umbral WHERE symbol = 'BTC' AND origen = 'arranque'")
    r = await capa(cinta, LUNES, LUNES + 20 * MIN)
    assert [v["estado"] for v in r["velas"]] == ["FALTA DATO"] * 3 + ["HECHO"] and r["dato_desde"] == lec.iso(CREADA)
    assert r["tramos_sin_dato"] == [{"desde": lec.iso(LUNES), "hasta": lec.iso(CREADA), "estado": "FALTA DATO", "motivo": lec.SIN_U}]
