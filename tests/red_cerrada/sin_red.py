"""El cierre de la red en las pruebas: lo que intente salir de esta maquina falla en el acto, diciendo a donde y que prueba.

PROV-1 bajo ficheros de Binance casi una hora desde dos pruebas que corrian un programa entero, por la direccion que usa la captura en
vivo, y ninguna fallo: el codigo trata un corte de la red como algo normal. Por eso aqui el intento no llega a hacerse, el error no es
un OSError ni una Exception, y ademas se apunta en un fichero: tests/conftest.py da por fallida la prueba que lo deja escrito, aunque
el codigo se lo trague o lo haga un hijo que nadie mira.

Pasa lo de casa: 127.0.0.0/8, ::1, localhost y los sockets unix (el Postgres de las pruebas). Es un gancho de auditoria del interprete
(PEP 578): lo ven todas las bibliotecas y no se quita. En los hijos de python lo pone sitecustomize.py, el vecino de este fichero, por
PYTHONPATH. NO lo llevan: python con -I, -E o -S, un hijo con un entorno hecho a mano sin PYTHONPATH, y lo que no es python (curl)."""

from __future__ import annotations

import os
import sys

APUNTE = "SIN_RED_APUNTE"  # variable de entorno: el fichero donde cada proceso de esta corrida apunta su intento
CASA = ("127.", "::ffff:127.")
CASA_ENTERAS = {"", "::1", "localhost", "0.0.0.0", "::"}  # las dos ultimas, al conectar, son esta maquina
AF_INET = (2, 10)
_puesto = False


class SalidaDeRed(BaseException):
    """No es Exception: un `except Exception` que reintenta o sigue sin red no la tapa."""


def de_casa(host: object) -> bool:
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    return host is None or not isinstance(host, str) or host in CASA_ENTERAS or host.startswith(CASA)


def _gancho(suceso: str, datos: tuple) -> None:
    if suceso[:7] != "socket.":
        return
    if suceso in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        sitio = datos[1]
        if not isinstance(sitio, tuple) or datos[0].family not in AF_INET or de_casa(sitio[0]):
            return
    elif suceso in ("socket.getaddrinfo", "socket.gethostbyname"):
        if de_casa(datos[0]):
            return
        sitio = datos[:2]
    else:
        return
    a_donde = ":".join(x.decode("ascii", "replace") if isinstance(x, bytes) else str(x) for x in sitio[:2])
    prueba = os.environ.get("PYTEST_CURRENT_TEST") or "ninguna prueba en marcha: al importar o recoger"
    dicho = f"intento de salir a la red hacia {a_donde} desde {prueba}. Las pruebas no salen: un servidor de mentira en 127.0.0.1"
    if apunte := os.environ.get(APUNTE):
        try:
            with open(apunte, "a", encoding="utf-8") as f:
                f.write(dicho + "\n")
        except OSError:  # la corrida que lo leia ya acabo
            pass
    raise SalidaDeRed(dicho)


def cierra() -> None:
    """En este proceso y para siempre. Dos veces es una."""
    global _puesto
    if not _puesto:
        _puesto = True
        sys.addaudithook(_gancho)


def lo_apuntado() -> str:
    """Los intentos desde la ultima vez, y los olvida. "" si no hubo."""
    try:
        with open(os.environ[APUNTE], "r+", encoding="utf-8") as f:
            dicho = f.read()
            f.truncate(0)
        return dicho.strip()
    except (KeyError, FileNotFoundError):
        return ""
