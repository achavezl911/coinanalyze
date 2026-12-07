"""T4 B · el guardian comun de los seis colectores (ingest, ws, scalp, daily, orderflow, libro).

Generaliza el que orderflow llevaba desde el 2026-12-04 (app/orderflow.py:893 en f8b19d2, P6): un HILO decide,
porque un vigilante dentro del bucle de asyncio se cuelga con el. Dos senales:
  pulso      una tarea del bucle lo marca cada PULSO_CADA_S. Viejo de PULSO_MAX_S: el bucle no gira -> sale 71.
  progreso   lo marca el ESCRITOR cuando confirma su ciclo con la base, con filas o sin ellas (P15: un exchange
             callado no reinicia nada; una base que no contesta, si). Viejo de vivo_s -> sale 70.
Con las dos frescas manda WATCHDOG=1 a systemd (WatchdogSec=90 en la unidad): si el proceso entero se para
(SIGSTOP, hilo muerto, GIL atascado) no llega el aviso y systemd lo mata con WatchdogSignal=SIGKILL.
Sin NOTIFY_SOCKET (tests, CI, a mano) decide igual y no manda nada.

vivo_s = umbral de latido del servicio (app/db.py:HEARTBEAT_MAX_AGES) + VIVO_MARGEN_S (P5). Hasta el primer
progreso el plazo es max(ARRANQUE_S, vivo_s) desde el arranque: un arranque lento (cerrojo, pool, DDL) no es un
cuelgue mientras el bucle siga latiendo.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from typing import NamedTuple

import asyncpg

from app.db import HEARTBEAT_MAX_AGES, heartbeat_max_age

LOGGER = logging.getLogger(__name__)

PULSO_CADA_S = 5.0
PULSO_MAX_S = 60.0
VIGILA_CADA_S = 5.0
ARRANQUE_S = 300.0
VIVO_MARGEN_S = 60.0
SALIDA_SIN_PROGRESO = 70
SALIDA_SIN_PULSO = 71
SALIDA_APAGADO = 1
# Un ciclo que falla por ESTO no cuenta como progreso: es la base la que no confirma (cerrojo, timeout,
# conexion rota) y reiniciar puede curarlo. Cualquier otro fallo es de la fuente -datos ajenos- y el
# colector que lo deja anotado en su latido SI progresa (P15). ingest y daily lo usan en su rama de error.
ERRORES_DE_BASE: tuple[type[BaseException], ...] = (asyncpg.PostgresError, asyncpg.InterfaceError)


def vivo_s(servicio: str) -> float:
    return heartbeat_max_age(servicio, HEARTBEAT_MAX_AGES) + VIVO_MARGEN_S


class Decision(NamedTuple):
    salida: int | None  # codigo con el que sale el proceso; None, sigue
    avisa: bool  # manda WATCHDOG=1
    motivo: str


def decide(
    ahora: float,
    pulso: float,
    progresos: Mapping[str, float | None],
    inicio: float,
    vivos: Mapping[str, float],
    parando: float | None = None,
    presupuesto: float | None = None,
) -> Decision:
    """El nucleo, sin E/S (P7). Todos los instantes en el mismo reloj (monotonic en el borde)."""
    if parando is not None:
        # Apagando: el escritor ya no escribe y systemd no vigila el watchdog en «deactivating». Solo cuenta el
        # presupuesto de apagado, si el servicio lo declara (orderflow); si no, lo acota TimeoutStopSec.
        if presupuesto is not None and ahora - parando > presupuesto:
            return Decision(SALIDA_APAGADO, False, f"el apagado pasa de {presupuesto:.0f} s")
        return Decision(None, False, "apagando")
    if ahora - pulso > PULSO_MAX_S:
        return Decision(SALIDA_SIN_PULSO, False, f"el bucle no late desde hace {ahora - pulso:.0f} s")
    for canal, vivo in vivos.items():
        ultimo = progresos.get(canal)
        if ultimo is None:
            if ahora - inicio > max(ARRANQUE_S, vivo):
                return Decision(SALIDA_SIN_PROGRESO, False, f"{canal} sin un ciclo confirmado desde el arranque, "
                                                            f"hace {ahora - inicio:.0f} s")
        elif ahora - ultimo > vivo:
            return Decision(SALIDA_SIN_PROGRESO, False, f"{canal} sin un ciclo confirmado con la base desde hace "
                                                        f"{ahora - ultimo:.0f} s (vivo_s {vivo:.0f})")
    return Decision(None, True, "ok")


def avisa_systemd(direccion: str | None, mensaje: bytes = b"WATCHDOG=1") -> bool:
    """sd_notify con la biblioteca estandar (P8): un datagrama AF_UNIX; «@» es el espacio abstracto."""
    if not direccion:
        return False
    if direccion.startswith("@"):
        direccion = "\0" + direccion[1:]
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM | socket.SOCK_CLOEXEC) as s:
        s.connect(direccion)
        s.sendall(mensaje)
    return True


class Guardian:
    """El borde: el reloj, el hilo, la tarea de pulso y el socket. Se arranca dentro del bucle y ANTES del pool."""

    def __init__(
        self,
        servicio: str,
        canales: Iterable[str] | None = None,
        *,
        vivos: Mapping[str, float] | None = None,
        cada: float = VIGILA_CADA_S,
        salir: Callable[[int], object] = os._exit,
        reloj: Callable[[], float] = time.monotonic,
        notify: str | None = None,
    ) -> None:
        canales = [servicio] if canales is None else list(canales)
        self.servicio = servicio
        self.vivos = dict(vivos) if vivos is not None else {c: vivo_s(c) for c in canales}
        self.cada = cada
        self.salir = salir
        self.reloj = reloj
        self.notify = os.environ.get("NOTIFY_SOCKET") if notify is None else notify
        self.inicio = self.pulso = reloj()
        self.progresos: dict[str, float | None] = dict.fromkeys(self.vivos)
        self.parando: float | None = None
        self.presupuesto: float | None = None
        self.avisos = 0
        self._fallo_aviso = 0.0
        self._fin = threading.Event()
        self._hilo: threading.Thread | None = None
        self._pulsa: asyncio.Task[None] | None = None

    def progreso(self, canal: str | None = None) -> None:
        self.progresos[self.servicio if canal is None else canal] = self.reloj()

    def para(self, presupuesto: float | None = None) -> None:
        self.parando, self.presupuesto = self.reloj(), presupuesto

    def revisa(self) -> Decision:
        d = decide(self.reloj(), self.pulso, self.progresos, self.inicio, self.vivos, self.parando, self.presupuesto)
        if d.salida is not None:
            LOGGER.critical("%s_guardian %s: sale con %d", self.servicio, d.motivo, d.salida)
            for h in logging.getLogger().handlers:
                h.flush()
            self.salir(d.salida)
        elif d.avisa:
            try:
                if avisa_systemd(self.notify):
                    self.avisos += 1
            except OSError:
                # Sin aviso, systemd lo mata a los WatchdogSec: se registra, como mucho una vez por minuto.
                if self.reloj() - self._fallo_aviso > 60:
                    self._fallo_aviso = self.reloj()
                    LOGGER.exception("%s_guardian no puede avisar a systemd", self.servicio)
        return d

    def _vigila(self) -> None:
        while not self._fin.wait(self.cada):
            if self.revisa().salida is not None:
                return

    async def _late(self) -> None:
        while True:
            self.pulso = self.reloj()
            await asyncio.sleep(PULSO_CADA_S)

    def arranca(self) -> Guardian:
        self._pulsa = asyncio.get_running_loop().create_task(self._late(), name=f"{self.servicio}-pulso")
        self._hilo = threading.Thread(target=self._vigila, name=f"{self.servicio}-guardian", daemon=True)
        self._hilo.start()
        return self

    def cierra(self) -> None:
        self._fin.set()
        if self._pulsa is not None:
            self._pulsa.cancel()
