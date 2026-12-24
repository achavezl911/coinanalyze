"""CER-1 · EL TECHO DE LAS BAJADAS: a cuantos megas por segundo, como mucho, baja un fichero publico una orden de reposicion.

POR QUE. Las ordenes y la captura en vivo salen a internet por la misma linea, y una bajada sin techo la llena a rafagas; con el, le deja
sitio. Es prudencia, no el arreglo de los cortes del socket de futuros: esos vienen tambien sin ninguna bajada en marcha (el 2026-12-24, a las
17:53, 18:04, 18:17 y 18:23Z).

COMO. En un solo sitio: `instala()` cambia el urlopen del proceso, y con el van todas sus bajadas (ficheros, sellos y API), con cualquiera de
las clases Red. Se lee del socket a trozos de TROZO, con una espera delante de cada uno para no pasar de la cuenta. Eso solo frena al programa: la
bolsa seguiria mandando hasta llenar lo que el sistema le guarde, que crece solo hasta varios megas. Por eso el socket se abre con un
sitio de recepcion pequeno (SITIO), y lo que no se ha leido se queda en la bolsa. Ese sitio se llena de golpe al empezar cada respuesta: se
paga entonces, o el primer segundo se pasaria del techo.

El techo es una media: tras una pausa no se recupera lo que no se bajo. Cada orden tiene el suyo; dos a la vez suman (las de la cinta no
pueden: orderflow_repone.una_orden)."""
from __future__ import annotations

import argparse
import functools
import http.client
import io
import socket
import time
import urllib.request
from collections.abc import Callable
from typing import Any

MEGAS = 1.0                       # por segundo, si no se dice otra cosa con --techo
# SO_RCVBUF; el sistema reserva el doble. La ventana se abre a saltos de este tamano, y con 128 KB un segundo cualquiera llevaba hasta 1,15 MB.
# Es otro tope, por lo que tarda la bolsa en contestar: 40 ms de ida y vuelta dejan pasar 1 MB/s; 100 ms, 0,8.
SITIO = 64 * 1024
TROZO = 16 * 1024


class Techo:
    """La cuenta: despues de leer n bytes no se lee mas hasta que pasen n/techo segundos desde que se pudo empezar."""

    def __init__(self, megas: float = MEGAS, *, duerme: Callable[[float], Any] = time.sleep, reloj: Callable[[], float] = time.monotonic) -> None:
        if not megas > 0:
            raise ValueError("el techo tiene que ser mayor que cero")
        self.por_segundo, self.duerme, self.reloj = megas * 1e6, duerme, reloj
        self.libre = float("-inf")

    def espera(self) -> None:
        if (falta := self.libre - self.reloj()) > 0:
            self.duerme(falta)

    def gasta(self, n: int) -> None:
        self.libre = max(self.libre, self.reloj()) + n / self.por_segundo


class _Lento(io.RawIOBase):
    """El socket de una respuesta, leido a trozos y con el techo delante de cada uno."""

    def __init__(self, dentro: Any, techo: Techo) -> None:
        self.dentro, self.techo = dentro, techo

    def readable(self) -> bool:
        return True

    def readinto(self, b: Any) -> int | None:
        self.techo.espera()
        n = self.dentro.readinto(memoryview(b)[:TROZO])
        self.techo.gasta(n or 0)
        return n

    def close(self) -> None:
        if not self.closed:
            self.dentro.close()
        super().close()


class _Respuesta(http.client.HTTPResponse):
    def __init__(self, sock: Any, *args: Any, techo: Techo, **kw: Any) -> None:
        super().__init__(sock, *args, **kw)
        techo.gasta(2 * SITIO)  # lo que el sistema guarda sin que nadie lo lea
        self.fp = io.BufferedReader(_Lento(self.fp.detach(), techo), TROZO)


def _conecta(direccion: tuple[str, int], timeout: Any = None, origen: Any = None) -> socket.socket:
    """socket.create_connection con el sitio de recepcion puesto ANTES de conectar: despues, la ventana ya se ha ofrecido."""
    fallo: OSError | None = None
    for familia, tipo, proto, _, sitio in socket.getaddrinfo(*direccion, 0, socket.SOCK_STREAM):
        s = socket.socket(familia, tipo, proto)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, SITIO)
            if isinstance(timeout, (int, float)):
                s.settimeout(timeout)
            if origen:
                s.bind(origen)
            s.connect(sitio)
            return s
        except OSError as e:
            fallo = e
            s.close()
    raise fallo or OSError(f"{direccion[0]} no tiene direccion")


def _con(clase: type[http.client.HTTPConnection], techo: Techo, host: str, **kw: Any) -> http.client.HTTPConnection:
    c = clase(host, **kw)
    c._create_connection = _conecta  # type: ignore[attr-defined] -- el enganche de http.client: lo usan http y https
    c.response_class = functools.partial(_Respuesta, techo=techo)  # type: ignore[assignment]
    return c


class _Http(urllib.request.HTTPHandler):
    def __init__(self, techo: Techo) -> None:
        super().__init__()
        self.techo = techo

    def http_open(self, req: Any) -> Any:
        return self.do_open(functools.partial(_con, http.client.HTTPConnection, self.techo), req)  # type: ignore[arg-type]


class _Https(urllib.request.HTTPSHandler):
    def __init__(self, techo: Techo) -> None:
        super().__init__()
        self.techo = techo

    def https_open(self, req: Any) -> Any:
        return self.do_open(functools.partial(_con, http.client.HTTPSConnection, self.techo), req,  # type: ignore[arg-type]
                            context=self._context)  # type: ignore[attr-defined]


def instala(megas: float = MEGAS, *otros: Any) -> Techo:
    """Desde aqui, toda bajada de este proceso con urllib va con el techo. `otros`: mas manejadores de urllib (los desvios de la diaria)."""
    techo = Techo(megas)
    urllib.request.install_opener(urllib.request.build_opener(_Http(techo), _Https(techo), *otros))
    return techo


def _megas(texto: str) -> float:
    try:
        x = float(texto)
    except ValueError:
        x = 0.0
    if not 0.1 <= x <= 10:
        raise argparse.ArgumentTypeError("megas por segundo, de 0.1 a 10")
    return x


def argumento(ap: argparse.ArgumentParser) -> None:
    ap.add_argument("--techo", type=_megas, default=MEGAS, metavar="MEGAS", help=f"megas por segundo que baja como mucho; {MEGAS:g} si no se dice")
