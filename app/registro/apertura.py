"""T51-R · CUANDO SE ABRIO UNA OPERACION, y como se sabe. La hora que da la bolsa de una posicion (updatedTime; la de su primera
lectura va en el identificador de la vida, salvo que reabriera entre dos lecturas: entonces lleva la del cierre anterior) cambia con cada ejecucion, al mover el stop y con el funding: con el bot parado al abrir puede
ser de horas despues. createdTime tampoco vale: es la primera vez que hubo una posicion en ese simbolo (bybit.posiciones).

  lecturas     el bot la VIO: hay una lectura buena sin esa vida en los VISTA_MS anteriores a la primera con ella. Vale la hora
               que daba la bolsa en esa primera, que se aleja de la verdadera como mucho ese rato
  ejecuciones  no la vio, y la hora sale de /v5/execution/list (la ruta de solo lectura que ya usa historial.py): hacia atras desde
               una lectura suya hasta que el tamano era 0. Solo vale si rehace esa lectura EXACTA, cantidad y entrada media; el
               funding no mueve el tamano y no cuenta, y mover el stop no es una ejecucion
  bolsa        ni una cosa ni la otra: `abierta` es lo que dice la bolsa y no el instante de la apertura (contexto.NO_VISTA)
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Iterable
from datetime import datetime
from typing import Any, NamedTuple

import httpx

from app.bot import bybit as bb
from app.bot.vidas import DESFASE_MS, HORIZONTE_MS, SEGUIDA_MS, TOL_Q
from app.registro.contexto import finito, partes, utc

DE = ("lecturas", "ejecuciones", "bolsa")
VISTA_MS = SEGUIDA_MS  # 90 s: el bot lee cada minuto
RUTA = "/v5/execution/list"
PAGINAS, PAGINA_S = 10, 5  # 1.000 ejecuciones de ese simbolo en 7 dias; mas lejos, no se sabe
TOL_ENTRADA = 1e-6  # relativa: el redondeo con que la bolsa escribe la entrada media
MARGENES_MS = (0, 1000)  # la ultima ejecucion que la lectura ensena puede llevar una hora algo posterior a su updatedTime


class SinRespuesta(RuntimeError):
    """La bolsa no contesto: se vuelve a preguntar en otra pasada antes de darla por no vista."""


class Apertura(NamedTuple):
    abierta: datetime
    de: str

    @property
    def vista(self) -> bool:
        return self.de == "lecturas"

    @property
    def conocida(self) -> bool:
        return self.de != "bolsa"


def vista(libro: Any, posicion: str) -> int | None:
    """La hora (ms) que daba la bolsa en la primera lectura de esta vida, si el libro de vidas (app/bot/vidas.py) guarda otra buena SIN
    ella en los VISTA_MS anteriores; None si no."""
    if partes(posicion) is None:
        return None
    clave = posicion.rpartition(":")[0]
    k = libro.claves.get(clave) or {}
    runs = k.get("runs") or []
    j = next((j for j, r in enumerate(runs) if r[6] == posicion), None)
    if j is None:
        return None
    primera, bolsa, vacias = runs[j][0], runs[j][4], (runs[j] + [None] * 8)[7]
    antes = [x for x in libro.previas if x < primera]  # las cuatro ultimas lecturas, si el bot no se ha reiniciado
    if vacias and vacias[-1] is not None:
        antes.append(vacias[-1])  # la ultima lectura que no la traia
    if j:
        antes.append(runs[j - 1][1])  # la ultima de la vida anterior de su clave
    elif k.get("limpia2") is not None:
        antes.append(k["limpia2"] + DESFASE_MS)
    ultima = max((x for x in antes if x < primera), default=None)
    # si la bolsa la fecha ANTES de una lectura que no la traia, aquella lectura estaba mal: no prueba nada
    return int(bolsa) if ultima is not None and primera - ultima <= VISTA_MS and bolsa >= ultima - 2 * DESFASE_MS else None


def desde_cero(filas: Iterable[dict], lado: int, cantidad: float, entrada: float, hasta: int) -> int | None:
    """La hora (ms) de la ejecucion que abrio la posicion que una lectura ensenaba a las `hasta`, o None si estas filas no llegan
    a verla en 0 o no rehacen esa lectura."""
    grupos: dict[int, list[tuple[float, float, float | None]]] = {}
    for f in filas:
        t, q, p = int(f["execTime"]), float(f["execQty"]), float(f["execPrice"])
        if t <= hasta and f.get("execType") != "Funding" and q:
            signo = lado if f["side"] == "Buy" else -lado
            grupos.setdefault(t, []).append((signo * q, p, finito(f.get("closedSize"))))
    queda, abre, tramo = cantidad, None, []
    for t in sorted(grupos, reverse=True):
        antes = queda - math.fsum(q for q, _, _ in grupos[t])
        tramo.append((t, antes))
        if antes <= TOL_Q * cantidad:
            abre = t
            break
        queda = antes
    if abre is None:
        return None
    tam = coste = 0.0
    for t, antes in reversed(tramo):  # y hacia delante: la entrada media que daria la bolsa
        for q, p, cierra in sorted(grupos[t], key=lambda x: x[:2], reverse=True):  # en el mismo ms, primero lo que suma
            if q > 0:
                if t == abre and antes < 0:  # una vuelta: lo que cerro la otra no abre esta
                    if cierra is None:
                        return None  # sin saber cuanto cerro, no se sabe cuanto abrio
                    q -= cierra
                tam, coste = tam + q, coste + q * p
            elif tam > 0:
                tam, coste = tam + q, coste * (tam + q) / tam
    if tam <= 0 or abs(tam - cantidad) > TOL_Q * cantidad or abs(coste / tam / entrada - 1) > TOL_ENTRADA:
        return None
    return abre


async def ejecutada(bybit: Any, posicion: str, lectura: dict | None) -> int | None:
    """La hora de la apertura segun sus ejecuciones, o None si no se puede saber. SinRespuesta si la bolsa no contesta."""
    par, lado, _ = partes(posicion)
    x = lectura or {}
    cantidad, entrada, hasta = finito(x.get("cantidad")), finito(x.get("entrada")), finito(x.get("actualizada"))
    if bybit is None or not cantidad or not entrada or not hasta or min(cantidad, entrada, hasta) <= 0:
        return None
    filas: dict[str, dict] = {}
    cursor = None
    for _ in range(PAGINAS):
        try:
            async with asyncio.timeout(PAGINA_S):
                d = bb.objeto(await bybit.get(RUTA, category="linear", symbol=par, startTime=int(hasta) - HORIZONTE_MS + 1000,
                                              endTime=int(hasta) + 1000, limit=100, **({"cursor": cursor} if cursor else {})))
        except (httpx.HTTPError, OSError, TimeoutError) as e:
            raise SinRespuesta from e
        if bb.transitorio(d):
            raise SinRespuesta
        res = d.get("result")
        if bb.error(d) or not isinstance(res, dict) or not isinstance(res.get("list"), list):
            return None  # p. ej. la clave no tiene permiso para las ejecuciones
        filas |= {str(f["execId"]): f for f in res["list"]}
        for margen in MARGENES_MS:
            if (t := desde_cero(filas.values(), lado, cantidad, entrada, int(hasta) + margen)) is not None:
                return t
        cursor = res.get("nextPageCursor")
        if not cursor or not res["list"]:
            return None
    return None


def de_la_bolsa(posicion: str, lectura: dict | None) -> Apertura:
    """Sin saber cuando se abrio: la hora que daba la bolsa al verla."""
    suya = finito((lectura or {}).get("actualizada")) if (lectura or {}).get("reapertura") else None
    return Apertura(utc(suya or partes(posicion)[2]), "bolsa")


async def de(posicion: str, vio: int | None, bybit: Any, lectura: dict | None) -> Apertura:
    """La apertura de una vida y de donde sale. Solo lanza SinRespuesta; una respuesta que no se entiende no es una hora."""
    if vio is not None:
        return Apertura(utc(vio), "lecturas")
    try:
        t = await ejecutada(bybit, posicion, lectura)
    except SinRespuesta:
        raise
    except Exception:  # noqa: BLE001 - sin valores ni texto: lo que no se entiende deja la apertura sin saber
        t = None
    return de_la_bolsa(posicion, lectura) if t is None else Apertura(utc(t), "ejecuciones")
