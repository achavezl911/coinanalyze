"""LR7-S (5) · los minutos que faltan se buscan una vez por sesion y moneda, para la tarjeta, el sobre y /api/daily. Lo de una
sesion cerrada se recuerda hasta que se rellena un hueco: ninguna respuesta puede decir lo de antes de rellenarlo."""

from __future__ import annotations

import json
import random
import sys
from datetime import datetime, timedelta

import pytest
import test_l34_series as l34
import test_l35_diario_mascara as l35
import test_lr7_lectura_90 as l90
from test_lr5_diario import leidas  # noqa: F401 -- fixture: una foto cualquiera
from test_lr7_lectura_90 import (
    BTC,
    HOY,
    MIN,
    SIMBOLOS,
    aviso,
    calla,
    lee,
    minutos,
    quita_minuto,
    sesion,
    siembra,
)

from app import metrics
from app.config import WS_SYMBOL_MAP
from app.metrics import session_bounds
from app.rutas import estructura


async def daily(c, simbolo=BTC) -> dict:
    return await estructura.daily(l34.peticion(c), WS_SYMBOL_MAP[simbolo], days=91)


@pytest.fixture
def busquedas(monkeypatch) -> list[tuple]:
    """Cada sesion por la que se pregunta a las tablas de minutos: (que se busca, ventana). Todas pasan por aqui."""
    vistas: list[tuple] = []
    pide = metrics._de_un_feed

    def cuenta(pedidos, feed):
        que = {"cobertura_para_leer": "minutos", "_pone_margenes": "margen"}[sys._getframe(1).f_code.co_name]
        vistas.extend((que, feed, ventana[1].date()) for _, de, ventana in pedidos if de == feed)
        return pide(pedidos, feed)

    monkeypatch.setattr(metrics, "_de_un_feed", cuenta)
    return vistas


async def les_falta_a_tres(c) -> None:
    """A la primera sin declarar, a la segunda declarado, y a la tercera, sin declarar, uno de los fuertes."""
    for atras in (30, 20, 10):
        await minutos(c, sesion(atras))
    await quita_minuto(c, sesion(30), 100)
    await calla(c, sesion(20), 4)
    await quita_minuto(c, sesion(10), 31)  # a y 01


async def test_se_busca_una_vez_para_los_tres(leidas, busquedas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await les_falta_a_tres(c)
        antes = json.dumps([await lee(c), (await daily(c))["coverage_note"]])
        assert sorted(busquedas) == sorted([("minutos", "spot_trades", sesion(k)) for k in (30, 10)] + [
            ("margen", feed, sesion(k)) for k in (30, 20, 10) for feed in ("spot_trades", "ohlcv_1min")])
        busquedas.clear()
        assert json.dumps([await lee(c), (await daily(c))["coverage_note"]]) == antes and busquedas == []
        # y si el primero es /api/daily, la tarjeta y el sobre solo miden el margen
        metrics._BUSCADO.clear()
        await daily(c)
        assert {que for que, _, _ in busquedas} == {"minutos"}
        busquedas.clear()
        assert json.dumps([await lee(c), (await daily(c))["coverage_note"]]) == antes
        assert {que for que, _, _ in busquedas} == {"margen"}


async def test_sin_nada_que_falte_la_nota_de_daily_no_dice_nada(leidas, busquedas) -> None:  # noqa: F811
    """La sesion del 2026-11-01 dura 25 h: entera son 1.500 minutos, y con 1.440 guardados si le faltan 60."""
    async with l35.base() as c:
        await siembra(c)
        nota = (await daily(c))["coverage_note"]
        assert "no cuentan todas" not in nota and busquedas == []
        await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=1440 WHERE session_date='2026-11-01'")
        assert (await daily(c))["coverage_note"] == nota + (
            " De las 91 sesiones servidas, en la lectura de 90 sesiones no cuentan todas: a 1 sesión le faltan minutos"
            " (60 de 1.500, el 2026-11-01).")


async def test_rellenar_el_hueco_se_ve_en_la_respuesta_siguiente(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        entera = json.dumps([await lee(c), (await daily(c))["coverage_note"]])
        await les_falta_a_tres(c)
        assert "a 3 de las 91 sesiones les falta algo" in aviso(await lee(c))
        # el declarado: se cierra su hueco
        await c.execute("UPDATE data_gap SET status='recovered', resolved_at=now(), recovered_at=now()")
        r = aviso(await lee(c))
        assert "a 2 de las 91" in r and "faltan 2 minutos, de 2 sesiones, y uno de ellos" in r
        # el que nadie declaro: vuelve el minuto y se rehace la fila
        for atras, k in ((10, 31), (30, 100)):
            await repone(c, sesion(atras), k)
            r = aviso(await lee(c))
            assert ("a 1 de las 91" in r) is (atras == 10) and "entre los 5" not in r
        assert json.dumps([await lee(c), (await daily(c))["coverage_note"]]) == entera, "todo relleno, byte a byte la entera"
        # y un hueco nuevo en una sesion ya buscada tambien se ve
        await calla(c, sesion(10), 15)
        assert f"van sin dato 1 ({sesion(10)})" in aviso(await lee(c))
        assert f"el {sesion(10)}" in (await daily(c))["coverage_note"]


async def repone(c, dia, k: int, simbolo=BTC) -> None:
    await c.execute(
        """INSERT INTO spot_trades_agg(ts,symbol,exchange,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,
             mid_buy_usd,mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds,venue_count)
           VALUES($1,$2,'combined','1min',4000,4000,0,0,0,0,0,0,1,60,2)""", session_bounds(dia)[0] + k * MIN, WS_SYMBOL_MAP[simbolo])
    await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=spot_2v_minutes+1 WHERE session_date=$1 AND symbol=$2", dia, simbolo)


@pytest.mark.parametrize("atras_del_relleno,otra_vez", [(19, True), (20, False)])
async def test_el_relleno_de_otra_sesion_cuenta_si_su_hora_pesa(leidas, busquedas, atras_del_relleno, otra_vez) -> None:  # noqa: F811
    """El minuto que falta en las dos patas pesa como el mas fuerte de esa hora en 20 sesiones: si a una le vuelve la vela
    mas fuerte, el margen es otro."""
    async with l35.base() as c:
        await siembra(c)
        otra = sesion(30 + atras_del_relleno)
        for dia in (sesion(30), otra):
            await minutos(c, dia)
        for tabla in ("spot_trades_agg", "ohlcv"):
            await quita_minuto(c, sesion(30), 700, tabla)
        await quita_minuto(c, otra, 715, "ohlcv")
        antes = await l90.su_margen(c, 30)
        busquedas.clear()
        assert await l90.su_margen(c, 30) == antes and busquedas == []
        await c.execute("""INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)
                           VALUES($1,$2,'1min',100,101,99,100,1e6,0,1,0)""", session_bounds(otra)[0] + 715 * MIN, BTC)
        await c.execute("UPDATE daily_session_agg SET futures_ohlcv_minutes=futures_ohlcv_minutes+1 WHERE session_date=$1", otra)
        despues = await l90.su_margen(c, 30)
        assert (despues["cvd_spot_usd"] > 100 * antes["cvd_spot_usd"]) is otra_vez
        assert (despues == antes) is not otra_vez


async def test_la_hora_del_cambio_de_sesion_es_de_las_dos(leidas, busquedas) -> None:  # noqa: F811
    """A y 25, la vela que falta es la sexta de su hora en el contado, contando los minutos de la sesion siguiente."""
    async with l35.base() as c:
        await siembra(c)
        for atras in (30, 29):
            await minutos(c, sesion(atras))
        corte = session_bounds(sesion(30))[1]
        await c.execute("UPDATE spot_trades_agg SET buy_vol_usd=9000 WHERE ts=ANY($1)", [corte - k * MIN for k in (1, 2, 3, 4)])
        await c.execute("UPDATE spot_trades_agg SET buy_vol_usd=8000 WHERE ts=$1", corte - 5 * MIN)
        await c.execute("UPDATE spot_trades_agg SET buy_vol_usd=9000 WHERE ts=$1", corte + 5 * MIN)
        await calla(c, sesion(30), 1, desde=1435, feed="ohlcv_1min")
        assert "entre los 5" not in aviso(await lee(c))
        await quita_minuto(c, sesion(29), 5)  # el fuerte de la siguiente se pierde: ahora es la quinta
        r = aviso(await lee(c))
        assert "faltan 2 minutos, de 2 sesiones, y 2 de ellos estuvieron" not in r and "y uno de ellos estuvo" in r


@pytest.mark.parametrize("abierta", [False, True])
async def test_la_sesion_que_no_ha_acabado_no_se_recuerda(leidas, busquedas, monkeypatch, abierta) -> None:  # noqa: F811
    fin = session_bounds(HOY)[1]

    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return (fin - timedelta(microseconds=1) if abierta else fin).astimezone(tz)

    async with l35.base() as c:
        await siembra(c)
        await minutos(c, HOY)
        await quita_minuto(c, HOY, 100)
        monkeypatch.setattr(metrics, "datetime", Reloj)
        await l90.con_cobertura(c)
        assert bool(metrics._BUSCADO) is not abierta
        busquedas.clear()
        await l90.con_cobertura(c)
        assert bool(busquedas) is abierta


async def test_lo_que_no_se_pudo_medir_se_intenta_otra_vez(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        await siembra(c)
        await calla(c, sesion(30), 3)
        assert "ya no se guardan" in aviso(await lee(c))
        await minutos(c, sesion(30))  # los minutos vuelven sin que cambie ni el hueco ni la fila
        assert "dejan el score entre" in aviso(await lee(c))


async def test_la_memoria_no_crece_con_las_peticiones_ni_mezcla_monedas(leidas) -> None:  # noqa: F811
    async with l35.base() as c:
        for simbolo in SIMBOLOS:
            await siembra(c, simbolo)
        await calla(c, sesion(20), 3)
        await minutos(c, sesion(20))
        for k in range(1, 6):
            await c.execute("UPDATE daily_session_agg SET spot_2v_minutes=$2 WHERE session_date=$1 AND symbol=$3", sesion(20), 1440 - k, BTC)
            await lee(c)
            assert set(metrics._BUSCADO) == {("minutos", BTC, sesion(20)), ("margen", BTC, sesion(20))}
        assert "Cobertura" not in aviso(await lee(c, SIMBOLOS[1]))


@pytest.mark.parametrize("semilla", range(8))
async def test_doscientos_estados_los_tres_dicen_lo_mismo_con_memoria_y_sin_ella(leidas, semilla) -> None:  # noqa: F811
    """25 estados por semilla, encadenados: se abren y se rellenan huecos al azar sin borrar nunca lo recordado. En cada uno, la
    tarjeta y el sobre (lee los compara) dicen lo que /api/daily, y los tres lo mismo que un proceso recien arrancado."""
    azar, simbolo, n = random.Random(20261223 + semilla), SIMBOLOS[semilla % 3], 0
    habla = mudo = 0
    async with l35.base() as c:
        await siembra(c, simbolo)
        dias = [sesion(k) for k in sorted(azar.sample(range(91), 7))]
        for dia in dias:
            await minutos(c, dia, simbolo)
        quitados: list[tuple] = []
        for _ in range(25):
            for _ in range(azar.randint(1, 3)):
                que, dia = azar.choice(["quita", "quita", "repone", "calla", "calla", "cierra", "sin_cifra"]), azar.choice(dias)
                if que == "quita" and (dia, k := azar.randrange(1440)) not in quitados:
                    quitados.append((dia, k))
                    assert await c.execute("DELETE FROM spot_trades_agg WHERE ts=$1", session_bounds(dia)[0] + k * MIN) == "DELETE 1"
                    # la fila se rehace con los minutos que hay: cambian su cuenta y su cifra
                    await c.execute("""UPDATE daily_session_agg SET spot_2v_minutes=spot_2v_minutes-1, cvd_spot_usd=cvd_spot_usd-$2
                                       WHERE session_date=$1""", dia, 1.0 + k)
                elif que == "repone" and quitados:
                    dia, k = quitados.pop(azar.randrange(len(quitados)))
                    await repone(c, dia, k, simbolo)
                    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=cvd_spot_usd+$2 WHERE session_date=$1", dia, 1.0 + k)
                elif que == "calla":
                    await calla(c, dia, azar.choice([1, 2, 5, 9, 14, 15]), desde=azar.randrange(1420), simbolo=simbolo,
                                feed=azar.choice(["spot_trades", "ohlcv_1min"]))
                elif que == "cierra":
                    await c.execute("""UPDATE data_gap SET status='recovered', resolved_at=now(), recovered_at=now()
                                       WHERE id IN (SELECT id FROM data_gap WHERE status='unresolved' ORDER BY id LIMIT 3)""")
                elif que == "sin_cifra":
                    await c.execute("UPDATE daily_session_agg SET cvd_spot_usd=CASE WHEN cvd_spot_usd IS NULL THEN 5e5 END WHERE session_date=$1", dia)
            con = [await lee(c, simbolo), await daily(c, simbolo)]
            recordado = dict(metrics._BUSCADO)
            metrics._BUSCADO.clear()
            sin = [await lee(c, simbolo), await daily(c, simbolo)]
            assert json.dumps(con, default=str) == json.dumps(sin, default=str), n
            metrics._BUSCADO.clear()
            metrics._BUSCADO.update(recordado)
            lectura, nota = con[0], con[1]["coverage_note"]
            _, _, dicho = nota.partition("no cuentan todas: ")
            if lectura["available"]:
                habla += 1
                assert (f"): {dicho} Una sesión cuenta si" in lectura["warning"]) if dicho else "No cuentan" not in lectura["warning"]
            else:
                mudo += 1
                assert lectura["reason"].split(" Vuelve con")[0] == f"La ventana contiene datos incompletos: {dicho}"
            n += 1
    assert n == 25 and habla + mudo == 25
