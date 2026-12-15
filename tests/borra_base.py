"""Tirar una base de prueba sin que un proceso del servidor que la esta usando tumbe la prueba.

`DROP DATABASE ... WITH (FORCE)` solo echa a los procesos que el rol puede terminar con pg_terminate_backend
(Postgres 17, DROP_DATABASE(7), opcion FORCE: «If connections would remain, this command will fail»). Un
trabajador de autovacuum sobre las tablas recien cargadas no tiene rol, y un rol sin superusuario no puede
terminarlo: InsufficientPrivilegeError «permission denied to terminate process». El DROP sin FORCE si lo
cancela (espera hasta 5 s) y da ObjectInUseError si sigue habiendo alguien conectado. Por eso se alternan
los dos, con una espera corta y un tope; si al final no se puede, se avisa con el nombre de la base que
sobra y la prueba que ya paso no cae.
"""

from __future__ import annotations

import asyncio
import warnings

import asyncpg


class BaseSobrante(UserWarning):
    """Una base de prueba que no se pudo tirar: queda en el servidor y hay que borrarla a mano."""


async def borra_base(adm, nombre: str, *, intentos: int = 20, espera: float = 0.5) -> bool:
    """DROP de `nombre` por la conexion `adm`: True si ya no esta; False (y aviso BaseSobrante) si sigue."""
    ultimo: Exception | None = None
    for k in range(intentos):
        forzado = "" if k % 2 else " WITH (FORCE)"
        try:
            await adm.execute(f'DROP DATABASE IF EXISTS "{nombre}"{forzado}')
            return True
        except (asyncpg.InsufficientPrivilegeError, asyncpg.ObjectInUseError) as e:
            ultimo = e
        if k + 1 < intentos:
            await asyncio.sleep(espera)
    warnings.warn(BaseSobrante(
        f"base de prueba sobrante «{nombre}»: no se pudo tirar en {intentos} intentos"
        f" ({type(ultimo).__name__}: {ultimo})"), stacklevel=2)
    return False
