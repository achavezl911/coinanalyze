"""REV-4 · N3: la vela de un dia o de 4 h que se quedo a medias la gana la rehecha con todos nuestros minutos, aunque traiga menos volumen; y
solo se cuenta la que la tabla acepto (app/daily_agg.py asienta, app/datos/ohlcv.py). El caso de la revision externa, en test_rev_31."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import pytest
import test_l39q_vela_cerrada as q
from slc_base import DIA, HORA, MIN, S, mercado
from test_l39q_vela_cerrada import b, c  # noqa: F401

from app.daily_agg import asienta
from app.datos import ohlcv
from app.ingest import upsert_ohlcv

A = datetime(2026, 9, 1, tzinfo=UTC)
DUR = {"daily": DIA, "4hour": 4 * HORA}
IV = list(DUR)
BUENO, VIEJO = 61000.0, 60000.0        # el cierre de verdad, y el de una hora antes


def corre(f) -> None:
    asyncio.run(f())


def vela(ts: datetime, volumen: float, cierre: float = VIEJO, alto: float | None = None, bajo: float = VIEJO) -> dict:
    return {"t": int(ts.timestamp()), "o": VIEJO, "h": alto or max(cierre, VIEJO), "l": bajo, "c": cierre, "v": volumen, "bv": volumen / 2,
            "tx": 100, "btx": 50}


class Banco:
    """Una vela A del intervalo, sus minutos y las pasadas de `daily` a los 45 s de cada cierre, sin red."""

    def __init__(self, con, intervalo: str) -> None:
        self.c, self.iv, self.dur, self.n = con, intervalo, DUR[intervalo], DUR[intervalo] // MIN
        self.suma = self.n - 60 + 60 * 0.1                                  # el volumen de nuestros minutos

    async def escribe(self, filas: list[dict], corte: datetime, intervalo: str | None = None, **k) -> None:
        await upsert_ohlcv(self.c, {S: filas}, {S: S}, int((A - DIA).timestamp()), int(corte.timestamp()), intervalo or self.iv, **k)

    async def minutos(self, sin: tuple[int, ...] = (), mecha: float = 0.0) -> None:
        """`mecha`: lo que el sexto minuto subio por encima de todos y bajo por debajo."""
        filas = [vela(A + i * MIN, 1 if i < self.n - 60 else 0.1, BUENO if i == self.n - 1 else VIEJO) for i in range(self.n)]
        filas[5] |= {"h": BUENO + mecha, "l": VIEJO - mecha} if mecha else {}
        await self.escribe([f for i, f in enumerate(filas) if i not in sin], A + self.dur, "1min")

    async def a_medias(self, volumen: float) -> None:
        await self.escribe([vela(A, volumen)], A + self.dur - HORA + timedelta(seconds=45))

    async def pasada(self, n: int = 1, *dadas: dict) -> int:
        """La de despues del cierre n: el proveedor da `dadas` y la vela en curso."""
        corte = A + n * self.dur + timedelta(seconds=45)
        async with self.c.transaction():
            propias, recibidas = {S: await ohlcv.rehechas(self.c, S, self.iv, corte)}, {}
            await self.escribe([*dadas, vela(A + n * self.dur, 1)], corte, guardadas=recibidas)
            return await asienta(self.c, self.iv, corte, propias, recibidas)

    async def guardada(self, ts: datetime = A) -> tuple | None:
        f = await self.c.fetchrow("SELECT close, volume FROM ohlcv WHERE symbol=$1 AND interval=$2 AND ts=$3", S, self.iv, ts)
        return tuple(f) if f else None

    async def servida(self, corte: datetime) -> float | None:
        return await self.c.fetchval(f"SELECT close FROM {ohlcv.tabla_finales('$1', self.iv, '$2')} WHERE ts=$3", S, corte, A)

    async def del_fichero(self) -> None:
        """La marca de tools/archivo/repone_velas.py: esa vela salio del fichero de la bolsa."""
        await self.c.execute("""INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,
            detection_reason,detection_source,status,resolved_at,recovered_at,expected_cadence) VALUES('ohlcv_' || $1::text,'cadence','binance',
            'perpetual',$2,$1::text,$3,$4,'missing_interval','x','tools.archivo.repone_velas','recovered',now(),now(),$5)""",
                             self.iv, S, A, A + self.dur, self.dur)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("aparta", [-60, -1, -1e-6, 0, 1e-6, 1, 60])
def test_n3_la_de_a_medias_traiga_el_volumen_que_traiga(intervalo, aparta, caplog):
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.a_medias(b.suma + aparta)
            await b.minutos()
            with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
                assert await b.pasada() == 1
            assert await b.guardada() == (BUENO, pytest.approx(b.suma)) and caplog.text.count("vela_rehecha") == 1
            assert await b.pasada(2) == 0 and await b.guardada() == (BUENO, pytest.approx(b.suma))    # repetida, nada
            for n in (1, 2, 3):                                             # y ya fuera de la ventana que las lectoras comprueban
                assert await b.servida(A + n * b.dur + timedelta(seconds=45)) == BUENO
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("final", [-1, 0, 1])
@pytest.mark.parametrize("con_minutos", [True, False])
def test_n3_el_proveedor_da_la_entera_en_esa_pasada(intervalo, final, con_minutos):
    """Con igual o mas volumen que la de a medias entra, y manda la suya. Con menos la tabla la rechaza: gana la nuestra, y sin nuestros
    minutos no queda la de a medias, que con otra detras pasaria por definitiva; la siguiente pasada pone la suya."""
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.a_medias(b.suma + 5)
            await b.minutos(sin=() if con_minutos else (7,))
            suya = vela(A, b.suma + 5 + final, BUENO)
            hechas = await b.pasada(1, suya)
            if final >= 0:
                assert hechas == 0 and await b.guardada() == (BUENO, suya["v"])
                return
            assert hechas == con_minutos and await b.guardada() == ((BUENO, pytest.approx(b.suma)) if con_minutos else None)
            await b.pasada(2, suya)
            assert await b.guardada() == (BUENO, suya["v"])
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("sin", [0, 100, -1])
def test_n3_con_un_minuto_de_menos_no_hay_con_que_rehacerla(intervalo, sin, caplog):
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.a_medias(b.suma + 1)
            await b.minutos(sin=(sin % b.n,))
            with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
                assert await b.pasada() == 0
            assert await b.guardada() is None and "vela_a_medias_quitada" in caplog.text and "vela_rehecha" not in caplog.text
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize("minutos", [True, False])
def test_n3_la_del_fichero_de_la_bolsa_ni_se_cambia_ni_se_quita_ni_se_dice(intervalo, minutos, caplog):
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.a_medias(b.suma + 1)
            await b.del_fichero()
            await b.minutos(sin=() if minutos else (7,))
            with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
                assert await b.pasada() == 0
            assert await b.guardada() == (VIEJO, b.suma + 1) and "vela_" not in caplog.text
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize(("suya", "gana"), [
    ({}, False),                                   # cierra como nuestro ultimo minuto y nos cabe: terminada, y su volumen se queda
    ({"cierre": BUENO - 0.1}, True), ({"alto": BUENO + 49.9}, True), ({"bajo": VIEJO - 49.9}, True),
    ({"alto": BUENO + 50.1}, False), ({"bajo": VIEJO - 50.1}, False),
    ({"menos": True}, True)])                      # la misma con menos volumen que la nuestra: la regla de siempre
def test_n3_que_distingue_a_la_terminada_de_la_de_a_medias(intervalo, suya, gana):
    """Es la ultima guardada: `daily` la vio entera, el proveedor aun no daba la siguiente, y en la pasada de despues ya no la da."""
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            volumen = b.suma + (-1 if suya.get("menos") else 9)
            await b.minutos(mecha=50)
            await b.escribe([vela(A, volumen, suya.get("cierre", BUENO), suya.get("alto", BUENO + 50), suya.get("bajo", VIEJO - 50))],
                            A + b.dur + timedelta(seconds=45))
            assert await b.pasada() == gana
            assert (await b.guardada())[1] == (pytest.approx(b.suma) if gana else volumen)
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
def test_n3_las_de_mas_atras_no_se_tocan(intervalo):
    """La de hace meses y la de dos antes de la ultima siguen con lo suyo aunque nuestros minutos digan otra cosa."""
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.minutos()
            await b.a_medias(b.suma + 1)
            for i in (1, 2):
                await b.escribe([vela(A + i * b.dur, 5)], A + (i + 1) * b.dur + timedelta(seconds=45))
            assert await b.pasada(3) == 0
            assert await b.guardada() == (VIEJO, b.suma + 1)
    corre(caso)


def test_n3_entraron_dice_las_que_quedaron_tal_cual():
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, "4hour")
            corte = A + 9 * b.dur
            await b.escribe([vela(A, 10), vela(A + b.dur, 10)], corte)
            validas, entraron = {}, {}
            filas = [vela(A, 9), vela(A + b.dur, 10), vela(A + 2 * b.dur, 3), vela(A + 2 * b.dur, 2), vela(A + 3 * b.dur, -1)]
            await b.escribe(filas, corte, observed=validas, guardadas=entraron)
            assert validas == {S: {A, A + b.dur, A + 2 * b.dur}} and entraron == validas     # la A guardada es la misma, con mas volumen
            for otra in ({"cierre": VIEJO + 1}, {"alto": VIEJO + 1}, {"bajo": VIEJO - 1}):   # la guardada no es esa: esta a medias
                entraron = {}
                await b.escribe([vela(A, 9, **otra)], corte, guardadas=entraron)
                assert entraron == {}
    corre(caso)


# --------------------------------------------------------------------------------------- la terminada que era la ultima guardada
CORTA = {"cierre": VIEJO, "alto": VIEJO}                                    # una respuesta corta: sin su ultima hora


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize(("suya", "faltan", "queda"), [
    ({}, (7,), True), ({}, "todos", True), ({}, (-1,), True),               # la misma con menos volumen: basta la suya
    (CORTA, (7,), True), (None, (7,), True),                                # corta, o no la da: lo prueba nuestro ultimo tramo
    (CORTA, "todos", False), (CORTA, (-1,), False), (None, (-1,), False)])  # sin el, no se sabe cual de las dos esta a medias: fuera
def test_n3_la_terminada_no_se_quita_por_una_respuesta_con_menos_volumen(intervalo, suya, faltan, queda, caplog):
    """`daily` la vio entera en una pasada en que el proveedor aun no daba la siguiente; en la de despues la da con menos volumen, y a
    nosotros nos falta un minuto (o todos: del contado no tenemos)."""
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            if faltan != "todos":
                await b.minutos(sin=tuple(i % b.n for i in faltan))
            await b.escribe([vela(A, b.suma + 9, BUENO)], A + b.dur + timedelta(seconds=45))
            dadas = [] if suya is None else [vela(A, b.suma + 8, suya.get("cierre", BUENO), suya.get("alto"))]
            with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
                assert await b.pasada(1, *dadas) == 0
            assert await b.guardada() == ((BUENO, b.suma + 9) if queda else None) and ("quitada" in caplog.text) is not queda
    corre(caso)


@pytest.mark.parametrize("intervalo", IV)
@pytest.mark.parametrize(("suya", "queda"), [
    ({}, True), ({"cierre": BUENO - 0.1}, False), ({"alto": BUENO + 49.9}, False), ({"bajo": VIEJO - 49.9}, False), ({"corta": True}, False)])
def test_n3_la_que_nuestros_minutos_desmienten_si_se_quita(intervalo, suya, queda):
    """Falta un minuto y el proveedor no la da. Los que hay deciden, con la prueba de las lectoras: cierre, recorrido y el 95 % del volumen."""
    async def caso():
        async with mercado("ohlcv", "data_gap") as con:
            b = Banco(con, intervalo)
            await b.minutos(sin=(b.n - 100,), mecha=50)
            await con.execute("""INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
                SELECT date_bin('5 minutes', ts, 'epoch'), symbol, '5min', 60000, max(high), min(low), (array_agg(close ORDER BY ts DESC))[1],
                       sum(volume), 0, 0, 0 FROM ohlcv WHERE interval = '1min' GROUP BY 1, 2 HAVING count(*) = 5""")
            volumen = b.suma * (0.9 if suya.get("corta") else 1.01)
            await b.escribe([vela(A, volumen, suya.get("cierre", BUENO), suya.get("alto", BUENO + 50), suya.get("bajo", VIEJO - 50))],
                            A + b.dur + timedelta(seconds=45))
            await b.pasada()
            assert await b.guardada() == ((suya.get("cierre", BUENO), volumen) if queda else None)
    corre(caso)


# ------------------------------------------------------------------------------------------------- la pasada entera
@pytest.mark.parametrize("intervalo", IV)
async def test_n3_la_pasada_entera_con_la_del_proveedor_rechazada_por_volumen(b, caplog, intervalo):  # noqa: F811
    """La de a medias guardada trae mas volumen que la entera que el proveedor da al cerrar: la tabla rechaza la buena."""
    cierre = q.DONDE[intervalo]
    ts = cierre - q.DUR[intervalo]
    await b.hasta_el(cierre - q.S)
    for s in q.PERPS + q.SPOT:
        o, h, lo, cl, v, bv = await b.guardada(s, intervalo, ts)
        await ohlcv.repone(b.c, [(ts, s, intervalo, o, h, lo, cl, q._verdad(s, intervalo, ts)[4] + 1, bv, 10, 5)])
    with caplog.at_level(logging.WARNING, logger="app.daily_agg"):
        await b.hasta_el(cierre + 2 * MIN)
    for s in q.PERPS + q.SPOT:                                              # del contado no tenemos minutos: una hora sin ella, y no a medias
        assert await b.guardada(s, intervalo, ts) == (q._verdad(s, intervalo, ts) if s in q.PERPS else None)
        assert f"interval={intervalo} symbol={s} ts={ts.isoformat()}" in caplog.text
    await b.hasta_el(cierre + HORA + 2 * MIN)
    for s in q.PERPS + q.SPOT:
        assert await b.guardada(s, intervalo, ts) == q._verdad(s, intervalo, ts)
