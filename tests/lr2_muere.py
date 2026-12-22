"""La reposicion en OTRO proceso, que se mata a si mismo (SIGKILL) en un punto dado, para tests/test_lr2_copia.py.

    python lr2_muere.py <dsn> <carpeta de copias> <punto> <minuto n.o>

Puntos, siempre en el minuto n.o de la corrida (desde 0): «copia» (las copias ya estan en disco y no se ha borrado nada),
«borrado» (borradas las celdas y sin meter las nuevas), «apuntado» (apuntado en .escrito y sin confirmar), «a medias» (media
linea en .escrito), «sin huella» (la copia en disco y su .sha256 aun no). Y con todos los minutos hechos: «sin cierre» (antes
de la linea que cierra .escrito), «cierre a medias» y «cerrada» (con ella ya en disco)."""
from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from datetime import timedelta
from pathlib import Path

import asyncpg
from test_orderflow_repone_pg import MIN, Ficheros, M, R, V


def muere() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


async def corrida(dsn: str, carpeta: Path, punto: str, n: int, lineas: dict) -> None:
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    vistos = 0
    escribe, ejecuta, apunta, a_disco, cierra = R._escribe_minuto, c.execute, R.Copia.apunta, R._a_disco, R.Copia.cierra

    async def escribe_y_cuenta(*args):
        nonlocal vistos
        if punto == "copia" and vistos == n:
            muere()
        r = await escribe(*args)
        vistos += 1
        return r

    class Conexion:
        def __getattr__(self, nombre):
            return getattr(c, nombre)

        async def execute(self, sql, *args):
            if punto == "borrado" and vistos == n and sql is R.OF.REPONE_CELDAS_SQL:
                muere()
            return await ejecuta(sql, *args)

    def apunta_y_muere(self, activo, m, huella, grandes):
        if vistos == n and punto == "a medias":
            with R._escrito(self.ruta).open("a") as f:
                f.write('{"activo": "BTC", "ts": "2026-10-1')
            muere()
        apunta(self, activo, m, huella, grandes)
        if vistos == n and punto == "apuntado":
            muere()

    def a_disco_y_muere(ruta, datos):
        if punto == "sin huella" and ruta.name.endswith(".sha256"):
            muere()
        a_disco(ruta, datos)

    def cierra_y_muere(self):
        if punto == "cierre a medias":
            with R._escrito(self.ruta).open("a") as f:
                f.write('{"n": 6, "cierre": true} 01234567')
        elif punto == "cerrada":
            cierra(self)
        muere()

    R._escribe_minuto, R.Copia.apunta, R._a_disco = escribe_y_cuenta, apunta_y_muere, a_disco_y_muere
    R.Copia.cierra = cierra_y_muere
    await R.repone(Conexion(), Ficheros(lineas), [V], M, M + 5 * MIN, contraste_n=1, escribe=True,
                   ahora=M + timedelta(days=2), log=lambda x: None, copias=carpeta)


if __name__ == "__main__":
    asyncio.run(corrida(sys.argv[1], Path(sys.argv[2]), sys.argv[3], int(sys.argv[4]), json.load(sys.stdin)))
