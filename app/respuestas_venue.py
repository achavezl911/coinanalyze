"""De quien es la culpa de una respuesta que no dio muestra. UNA tabla, y la leen los dos que la necesitan: el colector
(app/derivados.py: cuando frenar) y la puerta (harness/bin/puerta72, que la carga por su ruta: biblioteca estandar y nada mas).

NUESTRO es todo lo que quiere decir «pides de mas» o «estas vetado», venga como codigo HTTP o como retCode, y todo lo que no
se sabe explicar. DEL VENUE es solo lo que su documentacion da por fallo suyo, y no contestar.
"""

from __future__ import annotations

import re
from typing import NamedTuple


class Casa(NamedTuple):
    freno_http: frozenset[int]  # pedimos de mas o nos veto
    freno_ret: frozenset[int]  # lo mismo, con HTTP 200 y su codigo dentro
    suyo_ret: frozenset[int]  # fallo suyo contado con HTTP 200
    fuente: str
    fecha: str


TABLA = {
    # 429: pasamos del limite. 418: vetados por seguir pidiendo tras el 429. 403: el limite de su cortafuegos (WAF).
    "binance": Casa(frozenset({403, 418, 429}), frozenset(), frozenset(),
                    "https://developers.binance.com/docs/derivatives/usds-margined-futures/general-info", "2026-12-23"),
    # 403: «your IP has exceeded the allowed request frequency», esperar al menos 10 minutos. 10006: demasiadas peticiones.
    # 10009: «Service Restricted», no da servicio en la region de la IP. 10018: el limite de la IP. 429 y 10429: proteccion
    # del sistema por frecuencia. Suyos: 10000, su servidor no contesto a tiempo; 10016, error de su servidor.
    "bybit": Casa(frozenset({403, 418, 429}), frozenset({10006, 10009, 10018, 10429}), frozenset({10000, 10016}),
                  "https://bybit-exchange.github.io/docs/v5/error y /docs/v5/rate-limit", "2026-12-23"),
}
SUYO_HTTP = frozenset({408, *range(500, 600)})  # los demas 4XX son «on the sender's side» (Binance, HTTP Return Codes)

FRENO, VENUE, DNS, NUESTRO = "freno", "venue", "dns", "nuestro"
PESO = {VENUE: 0, DNS: 1, NUESTRO: 2, FRENO: 3}  # cuando dos motivos tienen que caber en uno manda el de mas peso: lo nuestro
SIN_PEDIR = "nadie la pidio"  # el rato en que el colector no llego ni a preguntar

FRENADO = re.compile(r"\bfrena \d|\bvenue frenado\b")
SIN_DNS = re.compile(r"gaierror|name resolution|Name or service not known|nodename nor servname")
NO_CONTESTA = re.compile(r"\b(?:ConnectError|ConnectTimeout|ReadTimeout|WriteTimeout|TimeoutError|ReadError|WriteError|"
                         r"RemoteProtocolError|CloseError):")
HTTP = re.compile(r"\bHTTPStatusError: \w+ error '(\d{3})\b")
RETCODE = re.compile(r"\bretCode '?(-?\d+)\b")


MOTIVOS_TOPE = 40  # los que caben en una fila de data_gap; los demas se juntan en el ultimo


def suma_motivo(venue: str, motivos: list[list], segundos: float, motivo: str) -> None:
    """Anade un rato a la lista [[segundos, motivo], ...] de un hueco, en orden. El que se repite se alarga. Llena la lista, el
    ultimo se queda con todo el tiempo y con el motivo de mas PESO: si algo de lo que junta es nuestro, es nuestro entero."""
    if segundos <= 0:
        return
    if motivos and motivos[-1][1] == motivo:
        motivos[-1][0] += segundos
    elif len(motivos) < MOTIVOS_TOPE:
        motivos.append([segundos, motivo])
    else:
        motivos[-1][0] += segundos
        motivos[-1][1] = max(motivos[-1][1], motivo, key=lambda m: PESO[culpa(venue, m)])


def frena(venue: str, http: int | None = None, retcode: object = None) -> bool:
    """Esa respuesta quiere decir que pedimos de mas o que nos vetaron."""
    c = TABLA[venue.split("_")[0]]
    return http in c.freno_http or (isinstance(retcode, int) and retcode in c.freno_ret)


def culpa(venue: str, motivo: str) -> str:
    """De un motivo apuntado por app/derivados.py: FRENO, VENUE, DNS (no se resolvio el nombre) o NUESTRO."""
    c = TABLA[venue.split("_")[0]]
    http, ret = HTTP.search(motivo), RETCODE.search(motivo)
    de_ret = TABLA["bybit"]  # retCode es un campo de las respuestas de Bybit: nadie mas lo trae
    if FRENADO.search(motivo) or (http and int(http[1]) in c.freno_http) or (ret and int(ret[1]) in de_ret.freno_ret):
        return FRENO
    if http:
        return VENUE if int(http[1]) in SUYO_HTTP else NUESTRO
    if ret:
        return VENUE if int(ret[1]) in de_ret.suyo_ret else NUESTRO
    if SIN_DNS.search(motivo):
        return DNS
    return VENUE if NO_CONTESTA.search(motivo) else NUESTRO
