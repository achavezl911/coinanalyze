"""L41-R · la impresion de la cinta con la que casa una liquidacion suelta es anterior a `hasta`, como la propia
liquidacion: /api/orderflow/indicadores no usa nada posterior al corte."""

from __future__ import annotations

import json
import random
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from test_orderflow_l41 import (  # noqa: F401
    HORA,
    LUNES,
    MIN,
    MS,
    S5,
    _reloj,
    conn,
    esquema,
)

from app import orderflow_lectura as lec

HASTA = LUNES + 7 * MIN
SEG = timedelta(seconds=1)


async def _liquida(conn, ts, exchange="binance", side="long", usd=100_000.0, ap=None) -> None:  # noqa: F811
    await conn.execute(
        """INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id,avg_price)
           VALUES ($1,$2,$3,$4,$5,80000,1,$6,$7)""", ts, S5, exchange, side, usd, uuid.uuid4().hex, ap)


async def _imprime(conn, *filas) -> None:  # noqa: F811
    """filas: (ts, precio, usd[, venue[, compra]])."""
    await conn.executemany(
        "INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id) VALUES ($1,$2,'BTC',$3,1,$4,$5,$6)",
        [(f[0], f[3] if len(f) > 3 else "binance_usdm", Decimal(f[1]), Decimal(f[2]), f[4] if len(f) > 4 else False,
          uuid.uuid4().hex) for f in filas])


async def _sueltas(conn, hasta=HASTA) -> tuple[list, str]:  # noqa: F811
    d = await lec.indicadores(conn, symbol="BTC", desde=lec.iso(LUNES), hasta=lec.iso(hasta), marco="1m")
    json.dumps(d)
    s = d["sueltas"]
    return [(e["ejecucion"], e["ejecucion_fuente"]) for e in s["eventos"]], s["regla_ejecucion"]


@pytest.mark.parametrize("venue", ["binance", "bybit"])
@pytest.mark.parametrize(("tras", "sirve"), [(-MS, True), (timedelta(0), False), (MS, False), (500 * MS, False)])
async def test_la_impresion_del_corte_en_adelante_no_se_usa(conn, monkeypatch, venue, tras, sirve) -> None:  # noqa: F811
    _reloj(monkeypatch, LUNES + HORA)
    cinta = lec.VENUE_CINTA_LIQ[venue]
    await _liquida(conn, HASTA - 100 * MS, venue)
    assert await _sueltas(conn) == ([(None, "sin_dato")], lec.REGLA_EJECUCION + lec.REGLA_EJECUCION_CORTE)
    await _imprime(conn, (HASTA + tras, 80100, 90_000, cinta))
    assert (await _sueltas(conn))[0] == ([("80100", "cinta")] if sirve else [(None, "sin_dato")])
    # una anterior peor (pequena y mas lejos) gana a la que cae fuera; con la de dentro, no
    await _imprime(conn, (HASTA - 1000 * MS, 80200, 10, cinta))
    assert (await _sueltas(conn))[0] == [("80100" if sirve else "80200", "cinta")]
    # la misma liquidacion, vista un minuto despues: el corte ya no la toca
    assert await _sueltas(conn, HASTA + MIN) == ([("80100", "cinta")], lec.REGLA_EJECUCION)


async def test_la_regla_habla_del_corte_solo_si_toca_a_una_liquidacion(conn, monkeypatch) -> None:  # noqa: F811
    _reloj(monkeypatch, LUNES + HORA)
    assert await _sueltas(conn) == ([], lec.REGLA_EJECUCION)
    await _liquida(conn, HASTA - SEG - MS)
    assert (await _sueltas(conn))[1] == lec.REGLA_EJECUCION
    await _liquida(conn, HASTA - 10 * MS, ap=80_050.5)  # con ap no se busca en la cinta
    assert await _sueltas(conn) == ([(None, "sin_dato"), ("80050.5", "ap")], lec.REGLA_EJECUCION)
    await _liquida(conn, HASTA - SEG)  # su ventana de +-1 s llega justo a hasta
    assert (await _sueltas(conn))[1] == lec.REGLA_EJECUCION + lec.REGLA_EJECUCION_CORTE


async def test_borrar_la_cinta_posterior_al_corte_no_cambia_la_respuesta(conn, monkeypatch) -> None:  # noqa: F811
    """Con impresiones densas, repetidas, tardias y en desorden alrededor del corte: la respuesta en hasta es la misma que
    si lo de hasta en adelante aun no hubiera llegado."""
    _reloj(monkeypatch, LUNES + HORA)
    azar = random.Random(41)
    for _ in range(40):
        await _liquida(conn, HASTA - azar.randrange(1, 1500) * MS, azar.choice(["binance", "bybit"]),
                       azar.choice(["long", "short"]), float(azar.randrange(1_000, 90_000)))
    filas = [(HASTA + azar.randrange(-2500, 1500) * MS, 80_000 + k, azar.randrange(100, 90_000),
              azar.choice(["binance_usdm", "bybit_linear"]), azar.random() < 0.5) for k in range(400)]
    await _imprime(conn, *filas, *azar.sample(filas, 40))
    con = await _sueltas(conn)
    fuentes = [f for _, f in con[0]]
    assert len(fuentes) == 40 and fuentes.count("cinta") > 30
    borradas = await conn.execute("DELETE FROM orderflow_cinta WHERE ts >= $1", HASTA)
    assert int(borradas.split()[1]) > 100 and await _sueltas(conn) == con
