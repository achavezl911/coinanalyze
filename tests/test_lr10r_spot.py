"""LR10-R · coin-op repone-spot --enteros: los minutos que dicen 60 segundos y son cortos, y los que no dicen cuantos cubren.

El banco, los ficheros plantados y la red son los de tests/test_lr10_spot.py. Los minutos cortos hechos con ficheros publicos de
verdad (300) y los dias 18 y 25 de agosto se corren aparte: van en la entrega.
"""
from __future__ import annotations

import asyncio
import json
import os
import signal
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from repara_diario_siembra import otra
from test_lr10_spot import (
    CORTE,
    UN_DIA,
    _hora_de,
    a_mano,  # noqa: F401 -- fixture autouse
    banco,
    calcula,
    cuantas,
    fichero,
    filas_de,
    nombre_de,
    ops_de,
    quita,
    sesion,
    todo,
    vivo,
)

from app.datos import spot_trades_agg
from app.ws_collector import Bucket
from scripts import orderflow_repone as R
from scripts import spot_repone as S

ps = S.ps
SUYA = "SELECT row_to_json(s)::text FROM spot_trades_agg s WHERE symbol='BTC' AND exchange=$1 AND ts=$2"


def ops_del(venue: str, dia: date, minuto: int) -> list[tuple]:
    return [o for o in ops_de(venue, dia) if o[0] // 60_000 % 1440 == minuto]


def con_tres(venue: str, dia: date, minutos=range(300, 600)) -> list[int]:
    """Minutos de tres operaciones con compras y ventas: se les puede quitar el principio, el final, la de en medio o una clase."""
    return [m for m in minutos if cuantas(venue, dia, m) == 3 and len({o[3] for o in ops_del(venue, dia, m)}) == 2]


async def pon(c, venue: str, dia: date, minuto: int, ops: list[tuple], cubiertos: int | None = 60) -> None:
    """Ese minuto, como si el colector solo hubiera oido `ops`."""
    await quita(c, dia, [minuto], (venue, "combined"))
    b = Bucket()
    for _, p, q, compra in ops:
        b.add(p * q, compra, S.WHALE_TRADE_THRESHOLD["BTC"])
    ts = _hora_de(dia, minuto)
    await spot_trades_agg.escribe_minuto(
        c, [(ts, "BTC", venue, 1, "1min", *(getattr(b, x) for x in ps.IMPORTES), b.trade_count, cubiertos)], [("BTC", ts)])


async def repone(b, escribe: bool = True, enteros: bool = True, dias: int = 1, c=None) -> int:
    b.log = []
    return await S.repone(c or b.c, b.red, b.dia, b.dia + dias * UN_DIA, escribe=escribe, retencion=365, copias=b.carpeta,
                          log=b.log.append, enteros=enteros)


CORTES = {"el final": lambda o: o[:-1], "el principio": lambda o: o[1:], "la de en medio": lambda o: [o[0], o[2]],
          "una clase": lambda o: [x for x in o if x[3]]}


# ------------------------------------------------------------------------------------------------- (A) dicen 60 y son cortos
def test_un_corto_que_dice_60_vuelve_entero_y_sin_la_opcion_nada_cambia(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            entera, cifras = await todo(b.c), await sesion(b.c, b.dia)
            donde = {}
            for v in ps.VENUES:
                for como, m in zip(CORTES, con_tres(v, b.dia)[1::9], strict=False):
                    await pon(b.c, v, b.dia, m, CORTES[como](ops_del(v, b.dia, m)))
                    donde[v, m] = como
            assert len(donde) == 8
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            antes = await todo(b.c)
            assert await sesion(b.c, b.dia) != cifras

            assert await repone(b, enteros=False) == 0 and await todo(b.c) == antes                 # como hasta ahora
            assert b.log == [f"{b.dia} faltaban=0 cortos=0 minutos=0 filas=0"]

            assert await repone(b, escribe=False) == 0 and await todo(b.c) == antes and not b.lotes()
            minutos = len({m for _, m in donde})
            assert b.log == [f"{b.dia} faltaban=0 cortos=0 cortos_de_60=8 sin_segundos=0 minutos={minutos} ensayo"]
            assert await repone(b) == 0
            hecha = await todo(b.c)
            assert hecha["spot_trades_agg"] == entera["spot_trades_agg"]
            assert [round(x, 6) for x in await sesion(b.c, b.dia)] == [round(x, 6) for x in cifras]
            assert b.log[1].startswith(f"{b.dia} sesion {S.SIMBOLO['BTC']} {b.dia} ") and "cvd_spot_usd=" in b.log[1]
            marcas = await b.c.fetch("SELECT exchange, start_ts, detection_reason, status, recovery_metadata->'repone' AS r FROM data_gap")
            assert {(m["exchange"], (m["start_ts"].hour * 60 + m["start_ts"].minute)) for m in marcas} == set(donde)
            assert {(m["status"], m["detection_reason"]) for m in marcas} == {("recovered", S.data_gap.MOTIVO_SPOT[0])}
            assert all(set(json.loads(m["r"])) == {"lote", "fuente", "fichero", "sha256", "minutos"} for m in marcas)

            assert await repone(b) == 0 and " filas=0" in b.log[0] and len(b.log) == 1              # la segunda: nada
            assert await todo(b.c) == hecha and len(b.lotes()) == 1
            await b.deshace()
            assert await todo(b.c) == antes
    asyncio.run(corre())


@pytest.mark.parametrize("cambio", [
    "trade_count = trade_count + 1",                                                                # tantas como el fichero, otro importe
    "trade_count = trade_count + 2",                                                                # MAS que el fichero
    *(f"{talla}_{lado}_usd = {talla}_{lado}_usd + 1e6, {lado}_vol_usd = {lado}_vol_usd + 1e6"        # menos, y algo que no trae
      for lado in ("buy", "sell") for talla in ("inst", "mid", "retail"))])
def test_con_algo_que_el_fichero_no_trae_no_se_toca_y_se_dice_a_que_hora(tmp_path, cambio):
    async def corre():
        async with banco(tmp_path) as b:
            m = con_tres("binance", b.dia)[4]
            await pon(b.c, "binance", b.dia, m, ops_del("binance", b.dia, m)[:-1])
            await b.c.execute(f"UPDATE spot_trades_agg SET {cambio} WHERE exchange='binance' AND ts=$1",  # noqa: S608 -- los de arriba
                              _hora_de(b.dia, m))
            antes = await todo(b.c)
            assert await repone(b) == 2 and await todo(b.c) == antes
            assert b.log[1:] == [f"{b.dia} sin reponer BTC binance 1: el vivo tiene operaciones que el fichero no trae "
                                 f"({m // 60:02}:{m % 60:02})"]
            assert await repone(b, enteros=False) == 0 and len(b.log) == 1                          # sin la opcion no se mira
    asyncio.run(corre())


@pytest.mark.parametrize(("lejos", "escribe"), [(-5, False), (-6, True), (5, False), (6, True)])
def test_hacen_falta_cinco_vecinos_exactos_a_cada_lado(tmp_path, lejos, escribe):
    async def corre():
        async with banco(tmp_path) as b:
            m = con_tres("bybit", b.dia)[4]
            await pon(b.c, "bybit", b.dia, m, ops_del("bybit", b.dia, m)[1:])
            antes = await b.c.fetchval(SUYA, "bybit", _hora_de(b.dia, m))
            await b.c.execute("UPDATE spot_trades_agg SET trade_count = trade_count + 1 WHERE exchange='bybit' AND ts=$1",
                              _hora_de(b.dia, m + lejos))
            assert await repone(b) == 2                                                             # el alterado se dice siempre
            assert (await b.c.fetchval(SUYA, "bybit", _hora_de(b.dia, m)) != antes) is escribe
            assert any("un minuto entero de al lado no cuadra" in x for x in b.log) is not escribe
    asyncio.run(corre())


def test_dos_cortos_seguidos_junto_a_un_hueco_se_reponen_a_la_vez(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            entera = await todo(b.c)
            a = next(m for m in range(300, 600) if min(cuantas("binance", b.dia, m + i) for i in (0, 1)) > 1)
            await quita(b.c, b.dia, range(a + 2, a + 9))
            for m in (a, a + 1):
                await pon(b.c, "binance", b.dia, m, ops_del("binance", b.dia, m)[:1])
            ini = S._seg(_hora_de(b.dia, 0))
            hueco = await S.data_gap.registra(b.c, "spot_trades", "event_stream", "binance", "spot", "BTC", "event",
                                              S._hora(ini + a * 60 + 40), S._hora(ini + (a + 9) * 60 - 5), None, "collector_outage",
                                              "relevo", "ws_collector.relevo")
            antes = await todo(b.c)
            assert await repone(b) == 0 and "faltaban=14 cortos=0 cortos_de_60=2 sin_segundos=0 minutos=9 " in b.log[0]
            assert (await todo(b.c))["spot_trades_agg"] == entera["spot_trades_agg"]
            de_binance = await b.c.fetch("SELECT id, status, start_ts, end_ts FROM data_gap WHERE exchange='binance' ORDER BY id")
            assert [(f["id"] == hueco, f["status"]) for f in de_binance] == [(True, "recovered"), (False, "recovered")]
            assert de_binance[1]["end_ts"] - de_binance[1]["start_ts"] == 9 * R.MINUTO              # un tramo, una marca
            await b.deshace()
            assert await todo(b.c) == antes
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------- (B) no dicen cuantos segundos
def test_los_que_no_dicen_segundos_pasan_a_60_sin_cambiar_una_cifra_y_la_sesion_se_rehace(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            dias = (b.dia, b.dia + UN_DIA)
            await calcula(b.c, *dias)
            entera, cifras = await todo(b.c), await sesion(b.c, b.dia)
            await b.c.execute("UPDATE spot_trades_agg SET covered_seconds = NULL WHERE ts < $1", _hora_de(b.dia + UN_DIA, 0))
            corto, raro = con_tres("binance", b.dia)[5], con_tres("bybit", b.dia)[20]
            await pon(b.c, "binance", b.dia, corto, ops_del("binance", b.dia, corto)[:1], None)
            await pon(b.c, "bybit", b.dia, raro, [*ops_del("bybit", b.dia, raro), (0, 1.0, 1.0, True)], None)
            await b.c.execute("UPDATE daily_session_agg SET cvd_spot_usd = -cvd_spot_usd WHERE session_date = $1", b.dia)     # la vieja
            await calcula(b.c, b.dia)
            assert (await sesion(b.c, b.dia))[0] == -cifras[0]                                      # NULL no acredita: se queda
            antes = await todo(b.c)
            assert await repone(b, enteros=False) == 2 and "cortos=1 minutos=1 " in b.log[0]        # lo de siempre: el corto, y nada mas
            await b.deshace()
            assert await todo(b.c) == antes

            assert await repone(b) == 2
            hhmm = f"{raro // 60:02}:{raro % 60:02}"
            assert b.log[1] == f"{b.dia} sin reponer BTC bybit 1: el vivo tiene operaciones que el fichero no trae ({hhmm})"
            assert "cortos=1 cortos_de_60=0 sin_segundos=2877 minutos=1439 " in b.log[0]            # 2.879, menos el corto y el raro
            hechas = [json.loads(x) for x in (await todo(b.c))["spot_trades_agg"]]
            viejas = {(f["exchange"], f["ts"]): f for f in map(json.loads, antes["spot_trades_agg"])}
            de_verdad = {(f["exchange"], f["ts"]): f for f in map(json.loads, entera["spot_trades_agg"])}
            ini, fin = (_hora_de(d, 0) for d in dias)
            nulas = []
            for f in hechas:
                k, t = (f["exchange"], f["ts"]), datetime.fromisoformat(f["ts"])
                if not ini <= t < fin:
                    assert f == viejas[k]                                                           # el dia de al lado no se toca
                elif t == _hora_de(b.dia, raro) and f["exchange"] != "binance":
                    assert f == viejas[k]
                    nulas.append(k[0])
                elif t == _hora_de(b.dia, corto) and f["exchange"] != "bybit":
                    assert f == de_verdad[k]
                else:
                    assert f == {**viejas[k], "covered_seconds": 60}
            assert sorted(nulas) == ["bybit", "combined"]                                           # la combinada, con el peor de los dos
            marcas = await b.c.fetch("""SELECT exchange, start_ts, end_ts, detection_reason, recovery_metadata->'repone' AS r FROM data_gap
                                         ORDER BY exchange, start_ts""")
            solo = [m for m in marcas if json.loads(m["r"]).get("solo_segundos") is True]
            assert len(marcas) == 6 and len(solo) == 5                                              # bybit: tambien lo parte su calma
            assert {m["detection_reason"] for m in solo} == {S.data_gap.MOTIVO_SPOT_SIN_SEGUNDOS[0]}
            assert sum(json.loads(m["r"])["minutos"] for m in solo) == 2877

            hecha = await todo(b.c)
            assert await repone(b) == 2 and " filas=0" in b.log[0] and await todo(b.c) == hecha
            await b.deshace()
            assert await todo(b.c) == antes
    asyncio.run(corre())


def test_la_sesion_que_cambia_de_signo_se_dice_la_primera():
    plan = S.Plan(date(2026, 8, 25))
    fila = {"symbol": "A", "session_date": "2026-08-25", "cvd_spot_usd": 5.0, "inst_delta_usd": 1.0, "spot_2v_minutes": 1440,
            "inst_2v_minutes": 1440}
    otra_ = {**fila, "symbol": "B"}
    plan.sesiones = [(fila, {**fila, "cvd_spot_usd": 9.0}), (otra_, {**otra_, "cvd_spot_usd": -2.5}),
                     ({**otra_, "symbol": "C", "cvd_spot_usd": None}, {**otra_, "symbol": "C"})]
    log: list[str] = []
    S._di_sesiones(plan, log.append)
    assert log == ["2026-08-25 sesion B 2026-08-25 CAMBIA DE SIGNO cvd_spot_usd=5.0->-2.5",
                   "2026-08-25 sesion A 2026-08-25 cvd_spot_usd=5.0->9.0", "2026-08-25 sesion C 2026-08-25 cvd_spot_usd=None->5.0"]


def test_sin_un_fichero_solo_pasa_el_otro_mercado_y_al_llegar_se_completa(tmp_path):
    async def corre():
        async with banco(tmp_path, cubiertos=None) as b:
            n = nombre_de("bybit", b.dia)
            guardado, antes = b.red.hay.pop(n), await todo(b.c)
            assert await repone(b) == 2
            assert "sin_segundos=1440 " in b.log[0] and "(00:00-23:59)" in b.log[1] and "sin publicar" in b.log[1]
            cuenta = "SELECT exchange, count(covered_seconds) AS n FROM spot_trades_agg WHERE ts >= $1 AND ts < $2 GROUP BY 1"
            dia = (_hora_de(b.dia, 0), _hora_de(b.dia + UN_DIA, 0))
            assert dict(map(tuple, await b.c.fetch(cuenta, *dia))) == {"binance": 1440, "bybit": 0, "combined": 0}
            filas = filas_de("bybit", ops_de("bybit", b.dia))                                       # llega tarde, y desordenado
            assert guardado
            b.red.pon("bybit", b.dia, fichero("bybit", b.dia, filas=[*filas[:50], filas[51], filas[50], *filas[52:]]))
            assert await repone(b) == 0
            assert dict(map(tuple, await b.c.fetch(cuenta, *dia))) == {"binance": 1440, "bybit": 1439, "combined": 1439}
            for lote in reversed(b.lotes()):
                await b.deshace(lote)
            assert await todo(b.c) == antes
    asyncio.run(corre())


def test_lo_que_pasa_a_60_sigue_sirviendo_de_contraste_y_lo_repuesto_no(tmp_path):
    async def corre():
        async with banco(tmp_path, dias=(0, 1), cubiertos=None) as b:                                # detras de ayer no hay nada
            await quita(b.c, b.dia + UN_DIA, range(0, 3))                                           # sus vecinos de la izquierda son de ayer
            await quita(b.c, b.dia + UN_DIA, range(8, 20))
            assert await repone(b) == 0
            b.dia += UN_DIA
            assert await repone(b) == 0 and "faltaban=30 " in b.log[0]
            b.dia -= UN_DIA                                                                         # deshacer del ultimo al primero
            for lote in reversed(b.lotes()):
                await b.deshace(lote)
            marca = "SELECT count(*) FROM data_gap"
            assert await b.c.fetchval(marca) == 0
    asyncio.run(corre())


def test_una_orden_sola_deja_lo_mismo_que_la_de_siempre_y_despues_la_de_enteros(tmp_path):
    async def corre():
        async with banco(tmp_path) as b:
            entera = await todo(b.c)
            await b.c.execute("UPDATE spot_trades_agg SET covered_seconds = NULL WHERE ts >= $1 AND ts < $2", _hora_de(b.dia, 0),
                              _hora_de(b.dia, 480))
            await quita(b.c, b.dia, CORTE)
            m = next(m for m in range(599, 480, -1) if cuantas("bybit", b.dia, m) > 1)              # el ultimo antes del corte dice 60
            await pon(b.c, "bybit", b.dia, m, ops_del("bybit", b.dia, m)[:-1])
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            antes, cifras = await todo(b.c), []
            for ordenes in ((False, True), (True,)):
                for enteros in ordenes:
                    assert await repone(b, enteros=enteros) == 0
                quedo = [{**json.loads(f), "covered_seconds": 0} for f in (await todo(b.c))["spot_trades_agg"]]
                assert quedo == [{**json.loads(f), "covered_seconds": 0} for f in entera["spot_trades_agg"]]
                assert not await b.c.fetchval("SELECT count(*) FROM spot_trades_agg WHERE covered_seconds IS NULL AND ts >= $1", _hora_de(b.dia, 0))
                cifras.append([z for d in (b.dia, b.dia + UN_DIA) for z in await sesion(b.c, d)])
                for lote in reversed(b.lotes()):
                    await b.deshace(lote)
                    lote.unlink()
                assert await todo(b.c) == antes
            # la misma suma en otro orden de filas cambia en el ultimo bit: redondeada, a veces caia a los dos lados
            assert cifras[0] == pytest.approx(cifras[1], rel=1e-12)
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------- el dueno de la tabla
def test_el_dueno_solo_cambia_la_fila_que_se_comparo(tmp_path):
    async def corre():
        async with banco(tmp_path, dias=(0,)) as b:
            ts, tr = _hora_de(b.dia, 0), _hora_de(b.dia, 1)
            fila = await b.c.fetchval(SUYA, "binance", ts)
            n, otra_ = json.loads(fila)["trade_count"], await b.c.fetchval(SUYA, "binance", tr)
            corto, enteros = spot_trades_agg.repone_cortos_de_60, spot_trades_agg.da_por_enteros
            antes = await todo(b.c)
            for visto, cuenta in ((otra_, n + 1), (fila.replace('"trade_count":', '"trade_count": '), n + 1), (fila, n), (fila, n - 1)):
                assert await corto(b.c, [("BTC", "binance", ts, visto, *[9e9] * 8, cuenta)]) == 0
            assert await enteros(b.c, [("BTC", "binance", ts, fila)]) == 0                          # ya dice 60
            assert await todo(b.c) == antes
            assert await corto(b.c, [("BTC", "binance", ts, fila, 99.0, 99.0, *[7.5] * 6, n + 1), ("BTC", "binance", tr, fila, 99.0, 99.0, *[7.5] * 6, 99)]) == 1
            assert json.loads(await b.c.fetchval(SUYA, "binance", ts))["trade_count"] == n + 1
            assert await b.c.fetchval(SUYA, "binance", tr) == otra_
            for cubiertos in (59, None):
                await b.c.execute("UPDATE spot_trades_agg SET covered_seconds=$1 WHERE exchange='binance' AND ts=$2", cubiertos, tr)
                fila = await b.c.fetchval(SUYA, "binance", tr)
                assert await corto(b.c, [("BTC", "binance", tr, fila, *[9e9] * 8, 99)]) == 0        # ese no decia 60
                assert await enteros(b.c, [("BTC", "binance", tr, otra_)]) == 0
                assert await enteros(b.c, [("BTC", "binance", tr, fila)]) == (cubiertos is None)
            assert await b.c.fetchval(SUYA, "binance", tr) == otra_                                 # solo los segundos
    asyncio.run(corre())


@pytest.mark.parametrize("cual", ["repone_cortos_de_60", "da_por_enteros"])
def test_si_el_dueno_no_los_pone_todos_no_se_escribe_nada(tmp_path, monkeypatch, cual):
    monkeypatch.setattr(S, "VUELTAS", 1)
    bueno = getattr(spot_trades_agg, cual)

    async def uno_menos(conn, filas):
        return await bueno(conn, filas[1:])

    async def corre():
        async with banco(tmp_path, cubiertos=60 if cual == "repone_cortos_de_60" else None) as b:
            for m in con_tres("binance", b.dia)[4:30:9]:
                await pon(b.c, "binance", b.dia, m, ops_del("binance", b.dia, m)[:1])
            antes = await todo(b.c)
            monkeypatch.setattr(spot_trades_agg, cual, uno_menos)
            assert await repone(b) == 2 and b.log[0] == f"{b.dia} sin escribir: la tabla esta ocupada"
            assert await todo(b.c) == antes and not b.lotes()
    asyncio.run(corre())


# ------------------------------------------------------------------------------------------------- a la vez y a medias
def test_el_vivo_escribe_a_la_vez(tmp_path, monkeypatch):
    """Entre mirar y escribir el colector completa uno de los cortos y deja otro minuto a medias: manda lo que haya al escribir."""
    async def corre():
        async with banco(tmp_path) as b:
            entera = await todo(b.c)
            uno, dos = con_tres("binance", b.dia)[4:14:9]
            for m in (uno, dos):
                await pon(b.c, "binance", b.dia, m, ops_del("binance", b.dia, m)[:1])
            await quita(b.c, b.dia, CORTE)
            colector, mira, veces, uno_a_uno = await otra(b.c), S._mira, [], asyncio.Lock()

            async def mira_y_cambia(conn, dia):
                r = await mira(conn, dia)
                if not veces:
                    async with uno_a_uno:
                        await vivo(colector, b.dia, [uno, 610])
                veces.append(dia)
                return r

            async def sigue():
                for i in range(12):                                                                 # el dia de hoy, sin parar
                    async with uno_a_uno:
                        await vivo(colector, b.dia + UN_DIA, [i])
                    await asyncio.sleep(0.05)

            monkeypatch.setattr(S, "_mira", mira_y_cambia)
            sale, _ = await asyncio.gather(repone(b), sigue())
            assert sale == 0 and len(veces) == 2 and "faltaban=78 cortos=0 cortos_de_60=1 " in b.log[0]
            assert (await todo(b.c))["spot_trades_agg"] == entera["spot_trades_agg"]
            await colector.close()
    asyncio.run(corre())


@pytest.mark.filterwarnings("ignore:.*fork.*:DeprecationWarning")
def test_muerto_en_veinte_momentos_esta_entero_o_no_esta_y_se_deshace(tmp_path):
    """kill -9 en la operacion k: un dia de NULL, con cortos que dicen 60, un hueco y las sesiones por rehacer."""
    async def corre():
        async with banco(tmp_path) as b:
            await b.c.execute("UPDATE spot_trades_agg SET covered_seconds = NULL WHERE ts < $1", _hora_de(b.dia, 720))
            for m in con_tres("binance", b.dia, range(800, 1200))[:4]:
                await pon(b.c, "binance", b.dia, m, ops_del("binance", b.dia, m)[:1])
            await quita(b.c, b.dia, CORTE)
            await calcula(b.c, b.dia, b.dia + UN_DIA)
            antes = await todo(b.c)
            donde = await b.c.fetchval("SELECT current_schema()")

            def hijo(k: int) -> int:
                """La salida del proceso; k = 0: sin morir, y deja escrito cuantas operaciones hubo."""
                pid = os.fork()
                if pid:
                    return os.waitpid(pid, 0)[1]
                n = 0

                def cuenta(f):
                    def g(*a, **kw):
                        nonlocal n
                        n += 1
                        if n == k:
                            os.kill(os.getpid(), signal.SIGKILL)
                        return f(*a, **kw)
                    return g

                async def suya():
                    import asyncpg
                    c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
                    await c.execute(f'SET search_path TO "{donde}", public; SET TIME ZONE \'UTC\'')
                    for m in ("execute", "executemany", "fetch", "fetchrow", "fetchval"):
                        setattr(asyncpg.Connection, m, cuenta(getattr(asyncpg.Connection, m)))
                    for m in ("write", "fsync", "replace"):
                        setattr(os, m, cuenta(getattr(os, m)))
                    await repone(b, c=c)

                sale = 9
                try:
                    asyncio.run(suya())
                    (tmp_path / "cuantas").write_text(str(n))
                    sale = 0
                finally:
                    os._exit(sale)

            assert await asyncio.to_thread(hijo, 0) == 0
            total, hecha = int((tmp_path / "cuantas").read_text()), await todo(b.c)
            assert total >= 20 and '"solo_segundos"' in "".join(hecha["data_gap"])
            assert hecha["daily_session_agg"] != antes["daily_session_agg"]
            await b.deshace()
            assert await todo(b.c) == antes
            vistos = set()
            for k in sorted({1 + i * (total - 1) // 19 for i in range(20)}):
                for f in b.carpeta.iterdir():
                    f.unlink()
                assert await asyncio.to_thread(hijo, k) == signal.SIGKILL
                for _ in range(100):                                # el servidor tarda un poco en soltar lo del muerto
                    if not await b.c.fetchval("SELECT count(*) FROM pg_locks WHERE relation = 'spot_trades_agg'::regclass AND granted"):
                        break
                    await asyncio.sleep(0.05)
                ahora = await todo(b.c)
                entero = ahora["spot_trades_agg"] == hecha["spot_trades_agg"]
                assert entero or ahora == antes, k
                vistos.add(entero)
                for lote in b.lotes():
                    if R._sha256(lote).exists():
                        await b.deshace(lote)
                assert await todo(b.c) == antes, k
            assert False in vistos
    asyncio.run(corre())


def test_las_horas_se_dicen_por_tramos_con_el_ultimo_dentro():
    ini = int(datetime(2026, 11, 18, tzinfo=UTC).timestamp())
    assert S._horas([ini + 60 * m for m in (896, 725, 1438, 1439, 0)]) == "00:00 12:05 14:56 23:58-23:59"


def test_enteros_no_va_con_deshace(tmp_path: Path):
    with pytest.raises(SystemExit) as e:
        S.main(["--deshace", "repone-spot-20261223T061500123456Z-2026-12-20", "--enteros"])
    assert e.value.code == 2


@pytest.mark.parametrize(("mas", "pide"), [([], False), (["--escribe"], False), (["--enteros"], True), (["--enteros", "--escribe"], True)])
def test_por_la_linea_de_ordenes_enteros_va_solo_si_se_pide(mas, pide, monkeypatch, tmp_path: Path):
    """LR10-S · vivian dos mutantes: la opcion encendida por defecto en argparse, y `enteros=True` en la llamada."""
    visto = []

    class Conexion:
        async def __aenter__(self):
            return "conn"

        async def __aexit__(self, *_a):
            return False

    async def repone(conn, _red, desde, hasta, **k):
        visto.append((conn, str(desde), str(hasta), k["enteros"], k["escribe"]))
        return 0

    monkeypatch.setenv("STATE_DIRECTORY", str(tmp_path))
    monkeypatch.setattr(S.R, "_conexion", lambda _dsn: Conexion())
    monkeypatch.setattr(S, "repone", repone)
    assert S.main(["--desde", "2026-12-20", "--hasta", "2026-12-21", *mas]) == 0
    assert visto == [("conn", "2026-12-20", "2026-12-21", pide, "--escribe" in mas)]
