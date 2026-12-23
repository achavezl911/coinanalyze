"""Los segundos que un colector NO escucho a un venue por una reconexion (DATOS A, A2).

`segundos_cubiertos` conocia el arranque y la parada del proceso, pero no los cortes de en
medio: si el websocket de un venue caia en el segundo 20 de un minuto y volvia en el 56, la
fila de ese minuto decia covered_seconds=60 con 36 s sin oir nada (hallazgo F3-F1). Aqui
cada consumidor apunta cuando dejo de oir y cuando volvio, y el escritor del minuto resta
esos intervalos.

El corte empieza en el ULTIMO mensaje oido y no en el instante en que se detecta: un
`wait_for(..., 60)` que vence o un ping sin pong se ven tarde, y lo que hubo entre medias no
se oyo. La vuelta es el instante en que la conexion (y su suscripcion) queda abierta.

`sondea` (L73-R) dice si una conexion callada sigue viva. La usan app/orderflow.py, app/libro.py y, con `mensajes`,
app/scalp_collector.py: una sola para todos (L73-S).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable
from typing import Any

from websockets.exceptions import ConnectionClosedOK

# Los minutos se escriben al cerrar mas una gracia de ~2 min; una hora sobra.
PODA_SEGUNDOS = 3600.0
# L73-R · callada 5 s (el plazo de recv en escucha) se le pregunta, y si en esto no contesta esta muerta: 20 s desde lo ultimo que
# llego. Con el ping_timeout=20 de antes, entre 20 y 40.
MUERTA_S = 14.5
PARON_S = 10.0  # L73-S: dos miradas de sondea


class Escucha:
    """Intervalos [corte, vuelta) en hora de pared en que un venue no se escuchaba.

    Un corte abierto (vuelta None) dura hasta ahora: el minuto que se escribe con el venue aun
    caido cuenta como no oido todo lo que va desde el corte.
    """

    def __init__(self) -> None:
        self._cortes: list[list[float | None]] = []
        self._ultimo: float | None = None

    def oido(self, t: float | None = None) -> None:
        self._ultimo = time.time() if t is None else t

    def vuelta(self, t: float | None = None) -> None:
        ahora = time.time() if t is None else t
        self._ultimo = ahora
        if self._cortes and self._cortes[-1][1] is None:
            self._cortes[-1][1] = ahora

    def corte(self, t: float | None = None) -> None:
        if self._cortes and self._cortes[-1][1] is None:
            return  # ya estaba cortado: un reintento fallido no abre otro corte
        ahora = time.time() if t is None else t
        desde = ahora if self._ultimo is None else min(ahora, self._ultimo)
        self._cortes = [c for c in self._cortes if c[1] is not None and c[1] > ahora - PODA_SEGUNDOS]
        self._cortes.append([desde, None])

    def cortes(self) -> tuple[tuple[float, float | None], ...]:
        return tuple((float(c[0]), c[1]) for c in self._cortes)  # type: ignore[arg-type]


def segundos_sin_oir(desde: float, hasta: float, cortes) -> float:
    """Cuanto de [desde, hasta) cae dentro de algun corte."""
    total = 0.0
    for inicio, vuelta in cortes:
        a = max(desde, inicio)
        b = hasta if vuelta is None else min(hasta, vuelta)
        if b > a:
            total += b - a
    return total


async def sondea(ws: Any, sonda: tuple[Awaitable[float], float, float] | None) -> tuple[Awaitable[float], float, float]:
    """L73-R · ¿sigue viva una conexion de la que no queda nada por leer? `sonda`: el ping sin contestar, desde cuando se espera su
    pong y cuando se miro por ultima vez (None si desde entonces llego algo). websockets no puede juzgarlo: su pong espera en el
    socket detras de lo que aun no se ha leido, y con mas de 20 s de retraso en plena rafaga colgaba el mismo (1011) y tiraba lo
    que quedaba dentro. Aqui la cola esta vacia: si el pong no llega es que nadie contesta. La conexion se corta sin despedida y
    el siguiente recv() lo dice.
    L73-S · se mira cada 5 s como mucho. Si han pasado mas de PARON_S, el parado era este proceso: lo que llego entretanto sigue
    en el socket, tal vez con el pong detras, y la espera empieza de nuevo."""
    ahora = asyncio.get_running_loop().time()
    if sonda is None or sonda[0].done():  # type: ignore[attr-defined]
        return await ws.ping(), ahora, ahora
    pong, desde, visto = sonda
    if ahora - visto > PARON_S:
        desde = ahora
    if ahora - desde >= MUERTA_S:
        ws.transport.abort()
    return pong, desde, ahora


async def mensajes(ws: Any) -> AsyncIterator[str | bytes]:
    """L73-S · `async for raw in ws` con la conexion vigilada por `sondea` en vez de por el plazo del pong. Acaba o lanza lo mismo:
    si la bolsa cierra bien se acaba; si no, sale su ConnectionClosedError."""
    sonda = None
    while True:
        try:
            try:
                raw, sonda = await asyncio.wait_for(ws.recv(), timeout=5), None
            except TimeoutError:
                sonda = await sondea(ws, sonda)
                continue
        except ConnectionClosedOK:
            return
        yield raw
