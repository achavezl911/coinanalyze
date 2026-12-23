"""POOL-1 · el unico sitio que abre un pool de Postgres: la API, los colectores, el bot, los scripts y el banco de carga.

Con asyncpg 0.31.0, si Postgres cerraba las sesiones con trabajo en curso (un reinicio, un corte de luz, un administrador)
la conexion se abortaba sin devolver su plaza al pool: de 5 a 12 de cada 100, y con la red muda, todas. Perdidas las cuatro,
cada acquire() esperaba para siempre. Lo cura el driver desde 0.32.0 (PoolConnectionHolder.release), fijado en
requirements.lock; aqui, sobre su interfaz publica, va lo que el driver no pone:

  - pedir una conexion tiene limite, uno por clase de proceso, y pasado se dice con SinConexion;
  - la parada tiene plazo: lo que la base no haya contestado para entonces se corta y el proceso acaba.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Generator
from typing import Any

import asyncpg

LOGGER = logging.getLogger(__name__)

# CUANTO SE ESPERA UNA CONEXION, por clase de proceso (y lo mismo, como mucho, abrir una nueva).
# API: nginx corta a los 30 s (proxy_read_timeout) y la base corta cada consulta a los 20 (statement_timeout): con 10, quien
# espera plaza recibe su 503 con frase antes que un 504 de nginx, y el vigia, que espera 20 s a healthz, tambien.
ESPERA_API_S = 10.0
# Colectores y scripts: a los 20 s de statement_timeout la base ya ha cortado lo que ocupara la plaza. El bucle que escribe
# lo reintenta con lo retenido en memoria, y caben varios intentos antes de que el guardian reinicie (150 s o mas).
ESPERA_COLECTOR_S = 20.0
# Bot: su tic mas largo es de un minuto; esperar 20 s, anotarlo y volver a intentarlo cabe en el mismo minuto.
ESPERA_BOT_S = 20.0
# Lo que tarda como mucho una consulta del bot. No tenia limite: con la red muda ese bucle no volvia nunca. Un tic.
CONSULTA_BOT_S = 60.0
# LA PARADA de un colector, desde que deja de escuchar: el ultimo volcado y el cierre caben aqui o se cortan. Con los 3 s
# del cerrojo (app/db.py) son 28 (28,5 medidos con la base muda), y systemd mata a los 30 (TimeoutStopSec).
# CUBRE la parada en la que la base vuelve a contestar antes de los 25 s: el ultimo volcado entra (medido a los 12, 20 y 24 s).
# NO CUBRE a la que contesta despues (a los 28 s se pierden los minutos cerrados sin escribir de ws y scalp), ni una base
# helada 45-60 s sin que nadie pare nada: el colector pierde su cerrojo, sale por aqui y pierde esos mismos minutos.
PARADA_S = 25.0


class SinConexion(ConnectionError):
    """No hubo conexion a la base: ni una plaza libre a tiempo, ni una conexion nueva. No se llego a pedir nada."""


def _la_cancelan() -> bool:
    tarea = asyncio.current_task()
    return tarea is not None and tarea.cancelling() > 0


class _Prestamo:
    """Lo que devuelve Pool.acquire(): vale con `async with` y con `await`, como el del driver."""

    __slots__ = ("_espera", "_pool", "_suyo")

    def __init__(self, pool: Pool, suyo: Any, espera: float) -> None:
        self._pool, self._suyo, self._espera = pool, suyo, espera

    async def _pide(self) -> Any:
        try:
            return await self._suyo.__aenter__()
        except TimeoutError as exc:
            raise SinConexion(f"la base no dio una conexion en {self._espera:g} s") from exc
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
            if self._pool.is_closing():
                raise  # el proceso para: no es que la base falte
            raise SinConexion(f"la base no da conexion ({type(exc).__name__}: {exc})") from exc

    async def __aenter__(self) -> Any:
        return await self._pide()

    async def __aexit__(self, tipo: Any, exc: BaseException | None, traza: Any) -> None:
        """Una tarea cancelada sale cancelada. Con la base muda o caida, deshacer la transaccion o devolver la conexion
        falla con otro error que tapa la cancelacion; los bucles lo anotarian y seguirian, y la parada los esperaria."""
        try:
            await self._suyo.__aexit__(tipo, exc, traza)
        except Exception as otro:
            if _la_cancelan():
                raise asyncio.CancelledError from otro
            raise
        if exc is not None and not isinstance(exc, asyncio.CancelledError) and _la_cancelan():
            raise asyncio.CancelledError from exc

    def __await__(self) -> Generator[Any, None, Any]:
        return self._pide().__await__()


class Pool(asyncpg.Pool):
    """El pool del driver, con limite al pedir y plazo al parar."""

    __slots__ = ("_espera_s", "_hasta")

    def __init__(self, *args: Any, espera_s: float, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._espera_s = espera_s
        self._hasta: float | None = None

    def acquire(self, *, timeout: float | None = None) -> _Prestamo:
        espera = self._espera_s if timeout is None else timeout
        if self._hasta is not None:  # parando: nadie espera mas alla del plazo
            espera = min(espera, max(0.0, self._hasta - time.monotonic()))
        return _Prestamo(self, super().acquire(timeout=espera), espera)

    def plazas(self) -> tuple[int, int]:
        """(vivas, todas). Muerta: tomada y con su conexion cerrada, o sea que no volvera hasta que la devuelvan. Con el
        driver de antes no la devolvia nadie. `_holders` es lo unico de dentro del driver que se mira aqui, y solo se lee."""
        return sum(h.is_idle() or h.is_connected() for h in self._holders), self.get_max_size()

    def empieza_la_parada(self, segundos: float) -> None:
        """Repetirla no la alarga: el primer corte es el que manda."""
        self._hasta = time.monotonic() + segundos
        asyncio.get_running_loop().call_later(segundos, self._corta)

    def _corta(self) -> None:
        if self.get_size():
            LOGGER.warning("parada: la base no contesto a tiempo; se cortan sus conexiones (%d)", self.get_size())
        self.terminate()


async def abre(dsn: str | None = None, *, espera_s: float, min_size: int, max_size: int, **ajustes: Any) -> Pool:
    """Como asyncpg.create_pool, con el limite de su clase de proceso."""
    ajustes.setdefault("timeout", espera_s)  # abrir una conexion nueva: el driver espera 60 s con una plaza tomada
    pool = Pool(
        dsn, espera_s=espera_s, min_size=min_size, max_size=max_size, loop=None,
        **{"max_queries": 50_000, "max_inactive_connection_lifetime": 300.0, "connection_class": asyncpg.Connection,
           "record_class": asyncpg.Record, **ajustes},
    )
    return await pool


def plazas_dichas(pool: Any) -> str | None:
    """«4 de 4»: las plazas vivas del pool, para healthz y para la frase del 503. None con un pool de mentira."""
    return "{} de {}".format(*pool.plazas()) if isinstance(pool, Pool) else None


def empieza_la_parada(pool: Any, segundos: float | None = None) -> None:
    """Lo primero de la parada de un colector: a los `segundos` (PARADA_S) se corta lo que la base no haya contestado. Sin esto, con la
    red muda, deshacer una transaccion cancelada y volcar lo pendiente pasaban de los 30 s de systemd."""
    if isinstance(pool, Pool):  # las pruebas paran colectores con pools de mentira
        pool.empieza_la_parada(PARADA_S if segundos is None else segundos)
