"""El servicio en vivo en OTRO proceso, para tests/test_l53r_carrera.py: cierra un minuto con el codigo de verdad
(app.orderflow.escribe_minutos, final) y, si nadie lo oyo, alarga su hueco. No reescribe celdas, asi que no toma el
cerrojo de la suma horaria: es la escritura que corre contra la herramienta de reposicion."""
from __future__ import annotations

import asyncio
import time
from decimal import Decimal as D

import asyncpg

from app import orderflow as OF


async def cierra(c: asyncpg.Connection, minuto: int) -> None:
    """El cierre de `minuto` sin una sola conexion abierta: 0 s en los 27 (venue, activo) y su hueco en cada uno."""
    alm = OF.Almacen({a: D(1) for a in OF.ACTIVOS}, dict.fromkeys(OF.ACTIVOS, D(10**6)), minuto - 600)
    async with c.transaction():
        await OF.escribe_minutos(c, alm, [minuto], minuto + 130, final=True, inicio=minuto - 600)


async def _bucle(dsn: str, tubo) -> None:
    # lock_timeout es la vara: la base corta, y lo dice, si el vivo espera por un bloqueo mas de 1 s.
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC", "lock_timeout": "1s", "synchronous_commit": "off"})
    try:
        tubo.send("listo")
        while (orden := tubo.recv()) is not None:
            minuto, espera = orden
            time.sleep(espera)
            t = time.perf_counter()
            try:
                await cierra(c, minuto)
                tubo.send((time.perf_counter() - t, None))
            except asyncpg.PostgresError as e:
                tubo.send((time.perf_counter() - t, f"{type(e).__name__}: {e}"))
    finally:
        await c.close()


def proceso(dsn: str, tubo) -> None:
    asyncio.run(_bucle(dsn, tubo))
