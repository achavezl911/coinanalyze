"""CAB-2 (CAP6-N5) · el hueco de futuros cuyos minutos ya estan enteros pasa a repuesto con coin-op repone-sesiones --flujo, y /api/daily deja de
tapar la cifra. Contra un Postgres de verdad y con K04 entero."""
from __future__ import annotations

import asyncio
import os
import subprocess
from datetime import timedelta

import pytest
from ses1_mercado import BTC, MIN, UN_DIA
from test_cap6_sesiones import (
    AHORA,
    COMPLETA,
    S_INI,
    SIN_TABLA,
    Banco,
    Mundo,
    S,
    T,
    mercado,
    real,
    verdad,
)

from app import data_gaps

HUECO = """INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,detection_source,
             status,resolved_at,resolution_reason)
           VALUES('futures_trades','event_stream',$1,'perpetual',$2,'tick',$3,$4,'collector_outage','relevo de reparto','scalp_collector.relevo',
             'unrecoverable',now(),'sin fuente historica') RETURNING id"""
A, B = S_INI + 200 * MIN + timedelta(seconds=30), S_INI + 206 * MIN + timedelta(seconds=30)      # 7 minutos, los dos bordes a medias


async def abre(c, a=A, b=B, exchange="binance") -> int:
    return await c.fetchval(HUECO, exchange, BTC, a, b)


async def tapados(c) -> int:
    ini, fin = T.session_bounds(S)
    return len(await data_gaps._huecos_diarios(c, BTC, "BTC", ini, fin))


async def huecos(c) -> list[str]:
    return [f[0] for f in await c.fetch("SELECT row_to_json(g)::text FROM data_gap g ORDER BY id")]


def test_con_los_minutos_enteros_pasa_a_repuesto_y_deshacer_lo_abre(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=COMPLETA) as c:
            b, id_ = Banco(c, tmp_path), await abre(c)
            antes = await b.todo(), await huecos(c)
            assert await tapados(c) == 1
            assert await b.corre(escribe=False) == 0 and (await b.todo(), await huecos(c)) == antes and not b.lotes
            assert f"hueco {id_} BTC binance " in "\n".join(b.dicho) and "sus 7 minutos estan enteros, a repuesto" in "\n".join(b.dicho)
            assert await b.corre(escribe=True) == 0 and " huecos=1 " in b.dicho[-2]
            assert await tapados(c) == 0
            f = await c.fetchrow("SELECT status, recovered_by, recovery_metadata->'flujo'->>'lote' AS lote FROM data_gap")
            assert tuple(f) == ("recovered", "scripts.sesiones_repone --flujo", b.lotes[0].name.removesuffix(".json.gz"))
            assert await c.fetchval("SELECT cvd_fut_2v_usd FROM daily_session_agg") == pytest.approx(verdad(), abs=0.005)
            quedo = await b.todo(), await huecos(c)
            assert await b.corre(escribe=True) == 0 and (await b.todo(), await huecos(c)) == quedo and len(b.lotes) == 1
            assert await T.deshace(c, b.lotes[0], escribe=False) == 1 and await huecos(c) == quedo[1]
            assert await T.deshace(c, b.lotes[0], escribe=True) == 1 and (await b.todo(), await huecos(c)) == antes
            assert await T.deshace(c, b.lotes[0], escribe=True) == 0
    asyncio.run(caso())


def test_con_la_cifra_ya_entera_se_cierra_solo_el_hueco(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=COMPLETA) as c:
            b = Banco(c, tmp_path)
            assert await b.corre(escribe=True) == 0 and len(b.lotes) == 1
            await abre(c)
            fila = await b.todo()
            assert await b.corre(escribe=True) == 0 and len(b.lotes) == 2 and await b.todo() == fila and await tapados(c) == 0
            await c.execute("UPDATE data_gap SET recovery_attempts = recovery_attempts + 1")
            with pytest.raises(T.R.NoDeshace, match="1 huecos ya no son"):
                await T.deshace(c, b.lotes[1], escribe=True)
            assert await tapados(c) == 0
    asyncio.run(caso())


@pytest.mark.parametrize("que", ["un_minuto_corto", "el_del_borde", "sale_del_tramo", "cifra_que_se_queda"])
def test_el_que_aun_lo_es_se_queda_abierto_y_dice_por_que(tmp_path, que):
    falta = {"un_minuto_corto": 203, "el_del_borde": 206}.get(que)
    suyo = {} if falta is None else {("binance", falta): (*real("bybit", 1), 59)}

    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA, suyo=suyo), fila=COMPLETA) as c:
            b = Banco(c, tmp_path)
            if que == "sale_del_tramo":
                await abre(c, a=S_INI - 5 * MIN)
            elif que == "cifra_que_se_queda":
                await abre(c)
                await c.execute("UPDATE ohlcv SET buy_volume = volume")       # las velas ya no dicen que la nueva acierte mas
            else:
                await abre(c)
            antes = await huecos(c)
            await b.corre(escribe=True)
            dicho = "\n".join(b.dicho)
            assert await huecos(c) == antes and await tapados(c) == 1
            assert {"un_minuto_corto": "2 de sus minutos no los prueba enteros", "el_del_borde": "2 de sus minutos no los prueba enteros",
                    "sale_del_tramo": "que no esta en este mes del tramo", "cifra_que_se_queda": "no es la suma que los incluye"}[que] in dicho, dicho
    asyncio.run(caso())


@pytest.mark.parametrize(("antes_de", "cierra"), [(timedelta(0), True), (timedelta(seconds=1), False)])
def test_el_borde_de_las_24_horas(tmp_path, antes_de, cierra):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=COMPLETA) as c:
            b = Banco(c, tmp_path)
            assert await b.corre(escribe=True) == 0
            await abre(c)
            fila = await c.fetchval("SELECT row_to_json(d)::text FROM daily_session_agg d")
            suyos, dice = await T._huecos_enteros(c, S, S + UN_DIA, {(BTC, S): fila}, {}, AHORA - 30 * UN_DIA, B + UN_DIA - antes_de)
            assert bool(suyos) is cierra and ("ultimas 24 h" in dice[0]) is not cierra
    asyncio.run(caso())


def test_k04_no_dice_nada_del_cerrado(tmp_path):
    async def caso():
        async with mercado(Mundo(nuestro=SIN_TABLA), fila=COMPLETA) as c:
            b = Banco(c, tmp_path)
            await abre(c)

            def k04() -> str:
                p = subprocess.run(["bash", str(T.RAIZ / "harness/checks/K04-huecos.sh")], capture_output=True, text=True, env={
                    **os.environ, "K04_HARNESS": str(tmp_path), "PGOPTIONS": f"-c search_path={esquema_},public -c timezone=UTC"})
                return "\n".join(x for x in (p.stdout + p.stderr).splitlines() if "futures_trades" in x or "ERROR" in x)
            esquema_ = await c.fetchval("SELECT current_schema()")
            assert await b.corre(escribe=True) == 0
            assert k04() == ""
    asyncio.run(caso())

