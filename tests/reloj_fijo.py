"""Un solo reloj para las dos respuestas que una prueba compara (LR4 punto 1).

Dos llamadas iguales con el reloj vivo dan cuerpos distintos si entre las dos cae un escalon: el minuto, los 5 min del OI,
los 864 s de `dias_que_le_quedan` (centesimas de dia), la hora, el dia o la sesion de Nueva York. No es un defecto de la
app, y salia en rojo de vez en cuando. Aqui el instante es el de verdad al empezar, pero se queda PARADO:

    reloj = RelojFijo(monkeypatch)      # datetime.now() y time.time() de app/ y de las pruebas
    await reloj.en(conn)                # now(), clock_timestamp()... de lo que esa conexion ejecute
    reloj.date_de(carpeta)              # un `date` para el PATH de un guion de shell
    reloj.avanza(1)                     # el de Python, 1 s mas tarde (o antes): si la prueba compara un orden

Si ya hay una cifra calculada (una constante del modulo, el now() de la transaccion), el instante es ESE: RelojFijo(mp, t).
Para una prueba sin base basta el fixture `reloj` de conftest.

Lo que no para: CURRENT_DATE (palabra de SQL, no una funcion que se pueda tapar) y los now() ya resueltos dentro de una
vista o de un DEFAULT. En una sola transaccion si estan quietos: son su inicio.
"""

from __future__ import annotations

import os
import sys
import time as _time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import httpx
import pytest

_TESTS = str(Path(__file__).resolve().parent)
_DATE = r"""#!/bin/bash
fija='-d INSTANTE'; a=("$@")
for i in "${!a[@]}"; do
  case ${a[i]} in
    -d) [[ ${a[i+1]} =~ ^[-+][0-9] ]] && a[i+1]+=' INSTANTE'; fija= ;;
    -d*|--date*|-r*) fija= ;;
  esac
done
exec /usr/bin/date ${fija:+"$fija"} "${a[@]}"
"""


class _Tipo(type):
    """isinstance(<datetime de asyncpg>, datetime) tiene que seguir siendo True dentro de app/."""

    def __instancecheck__(cls, valor: object) -> bool:
        return isinstance(valor, datetime)

    def __subclasscheck__(cls, otra: type) -> bool:
        return issubclass(otra, datetime)


class RelojFijo:
    def __init__(self, monkeypatch: pytest.MonkeyPatch, instante: datetime | None = None) -> None:
        self.instante = (instante or datetime.now(UTC)).astimezone(UTC)
        reloj = self

        class Parado(datetime, metaclass=_Tipo):
            def __new__(cls, *a, **k):  # lo que se construye con el es un datetime corriente
                return datetime(*a, **k)

            @classmethod
            def now(cls, tz=None):
                t = reloj.instante
                return t.astimezone(tz) if tz else t.astimezone().replace(tzinfo=None)

        for nombre, modulo in list(sys.modules.items()):
            nuestro = nombre.split(".")[0] == "app" or (getattr(modulo, "__file__", None) or "").startswith(_TESTS)
            if nuestro and modulo is not sys.modules[__name__] and getattr(modulo, "datetime", None) is datetime:
                monkeypatch.setattr(modulo, "datetime", Parado)
        monkeypatch.setattr(_time, "time", lambda: self.instante.timestamp())

    def avanza(self, segundos: float) -> None:
        """Para la prueba que mira que instante es el primero o el ultimo: con todos iguales, cualquiera vale. Lo que ya se
        haya puesto con `en` o `date_de` se queda donde estaba."""
        self.instante += timedelta(seconds=segundos)

    async def en(self, conn: asyncpg.Connection) -> None:
        """Las funciones de hora de Postgres, tapadas en esta sesion por otras que van delante de pg_catalog: en el esquema
        propio de la prueba si lo tiene (sigue siendo current_schema y se van con el), si no en uno nuevo."""
        esquema, camino = await conn.fetchrow("SELECT current_schema(), current_setting('search_path')")
        if esquema == "public":
            esquema = f"reloj_{uuid.uuid4().hex[:10]}"
            await conn.execute(f"CREATE SCHEMA {esquema}")
        for funcion in ("now", "clock_timestamp", "statement_timestamp", "transaction_timestamp"):
            await conn.execute(f'CREATE FUNCTION "{esquema}".{funcion}() RETURNS timestamptz LANGUAGE sql STABLE AS '
                               f"$$ SELECT timestamptz '{self.instante.isoformat()}' $$")
        await conn.execute("SELECT set_config('search_path', $1, false)", f'"{esquema}", pg_catalog, {camino}')

    def date_de(self, carpeta: Path) -> str:
        """Un `date` que contesta con el instante fijo, tambien a `-d "-48 hours"`; las demas -d ya dicen su fecha y pasan al
        de verdad. Devuelve el PATH con el delante."""
        carpeta.mkdir(exist_ok=True)
        (carpeta / "date").write_text(_DATE.replace("INSTANTE", f"{self.instante:%Y-%m-%d %H:%M:%S}Z"))
        (carpeta / "date").chmod(0o755)
        return f"{carpeta}:{os.environ['PATH']}"


async def calienta(c: httpx.AsyncClient) -> None:
    """FastAPI resuelve las firmas de un include_router en la primera peticion: con el reloj ya puesto, un parametro
    `datetime` no se entiende y toda la ruta da 500. Una peticion a un camino que no existe, ANTES de RelojFijo."""
    await c.get("/__calienta__")
