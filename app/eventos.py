"""T54-B · LOS EVENTOS DEL CALENDARIO: cuándo es el próximo IPC, empleo o decisión de la Fed, cuánto se mueve el precio alrededor de
uno, y qué ha hecho este hasta ahora. Lo sirve app/rutas/eventos.py y lo cuenta app/bot/eventos.py. Solo lee.

  calendario   macro_event, que llena app/external_macro.py. Aquí no se arregla: la fila que no se sostiene (`duda`) se enseña con
               su motivo y sin ninguna cifra, y la que falta no se inventa.
  referencia   config/eventos/eventos-1.json, congelada por scripts/eventos_congela.py. Es lo que pasó en otros eventos: nunca se da
               como si fuera de este.
  este evento  `lectura_evento`, una función pura sobre velas y un corte. Cada cifra dice a qué hora se conoce y, hasta entonces, es
               null con su motivo. Una respuesta con corte T sale solo de velas cerradas en T y es la misma con cualquier futuro:
               `Velas` no da ninguna que cierre después.

LO QUE DICE DE UN EVENTO a las T:
  reaccion     desde T + 15: el movimiento de esos 15 min y cuántas veces la agitación y el volumen de la misma hora en las 8 semanas
               de ANTES (app/eventos_controles.py). Son tres velas de 5 min en los dos lados: producción guarda la de 1 min 14 días y
               los controles son más viejos.
  ruptura      en la primera hora, el primer cierre fuera del rango de las 24 h anteriores y por qué lado; 240 min después, si había
               vuelto. De velas de 1 min mientras las haya; si no, de 5 min, y lo dice.
Un minuto que falta deja su cifra sin dato, nunca 0 ni rellena. Si hay otro evento por medio, ninguno se lleva el movimiento del otro.

Nada de aquí dice hacia dónde va el precio: el estudio T54 no encontró ninguna entrada que aguantara."""

from __future__ import annotations

import json
import logging
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

import asyncpg

from app import eventos_controles as C
from app.config import WS_SYMBOL_MAP

LOGGER = logging.getLogger(__name__)
REFERENCIA = Path(__file__).resolve().parents[1] / "config" / "eventos" / "eventos-1.json"
CLAVES = {"bls-cpi-": "CPI", "bls-nfp-": "NFP", "bls-ppi-": "PPI", "bls-jolts-": "JOLTS", "fomc-": "FOMC"}
NOMBRES = {"CPI": "IPC de EE. UU.", "NFP": "informe de empleo de EE. UU.", "FOMC": "decisión de la Fed",
           "PPI": "precios al productor de EE. UU.", "JOLTS": "ofertas de empleo de EE. UU. (JOLTS)"}
FUENTES = {"BLS": "bls-", "FOMC": "fomc-"}
HORA_NY = {"CPI": (8, 30), "NFP": (8, 30), "PPI": (8, 30), "JOLTS": (10, 0), "FOMC": (14, 0)}
MISMA_PUBLICACION = timedelta(days=15)  # la de app/external_macro.py: entre dos de verdad del mismo tipo hay 16 días o más
LEIDO_TARDE = timedelta(hours=24)  # el calendario se relee cada hora; una fila que su fuente ya no trae deja de releerse
REACCION_MIN, RUPTURA_MIN, VUELTA_MIN, RANGO_MIN = 15, 60, 240, 1440
ATRAS, ADELANTE, MAXIMO = timedelta(days=7), timedelta(days=45), timedelta(days=400)
SIN_DIRECCION = "Nada de esto dice hacia dónde va el precio: el estudio no encontró ninguna entrada que aguantara."

# Entera: son unas 45 filas al año, y los controles y las dudas miran semanas antes y después del rango pedido.
CALENDARIO_SQL = "SELECT event_key, event_at, source, fetched_at FROM macro_event ORDER BY event_at, event_key"
# OFFSET 0: cada ventana, por su índice. Sin él, el planificador las junta todas y recorre la tabla entera (medido: 8,7 s y no 0,1).
VELAS_SQL = """
SELECT v.interval, v.ts, v.high, v.low, v.close, v.volume
FROM unnest($2::text[], $3::timestamptz[], $4::timestamptz[]) AS w(intervalo, desde, hasta)
CROSS JOIN LATERAL (
  SELECT o.interval, o.ts, o.high, o.low, o.close, o.volume FROM ohlcv o
  WHERE o.symbol = $1 AND o.interval = w.intervalo AND o.ts >= w.desde AND o.ts < w.hasta AND o.ts < $5 OFFSET 0
) v
"""


def iso(t: datetime | None) -> str | None:
    return None if t is None else t.astimezone(UTC).isoformat().replace("+00:00", "Z")


def hm(t: datetime) -> str:
    return f"{t.astimezone(UTC):%H:%M} UTC"


# ------------------------------------------------------------------------------------------------------- el calendario
@dataclass(frozen=True)
class Evento:
    clave: str
    hora: datetime
    tipo: str | None  # None: una clave que no se conoce
    fuente: str
    leido: datetime

    @property
    def nombre(self) -> str:
        return NOMBRES.get(self.tipo, "evento de un tipo que no se conoce")


def tipo_de(clave: str) -> str | None:
    return next((t for pre, t in CLAVES.items() if clave.startswith(pre)), None)


def del_calendario(filas: Iterable[Mapping[str, Any]]) -> list[Evento]:
    """Las filas de macro_event, en orden; la misma publicación a la misma hora, una sola vez: la leída más tarde."""
    por: dict[tuple, Evento] = {}
    for f in filas:
        e = Evento(f["event_key"], f["event_at"], tipo_de(f["event_key"]), f["source"], f["fetched_at"])
        k = (e.hora, e.tipo or e.clave)
        if k not in por or por[k].leido < e.leido:
            por[k] = e
    return sorted(por.values(), key=lambda e: (e.hora, e.clave))


def dudas(e: Evento, eventos: Sequence[Evento]) -> list[str]:
    """Por qué no se puede dar por bueno: con una sola, ese evento se queda sin cifras y sin avisos."""
    if e.tipo is None:
        return ["no se sabe qué publicación es"]
    local, sale = e.hora.astimezone(C.NY), []
    if (local.hour, local.minute) != HORA_NY[e.tipo]:
        h, m = HORA_NY[e.tipo]
        sale.append(f"se publica a las {h:02d}:{m:02d} de Nueva York y esta fila dice {local:%H:%M}")
    if e.tipo == "FOMC" and local.weekday() not in (2, 3):
        sale.append("la Fed decide en miércoles o jueves y esta fila cae en otro día")
    if any(o is not e and o.tipo == e.tipo and abs(o.hora - e.hora) <= MISMA_PUBLICACION for o in eventos):
        sale.append("hay dos fechas del mismo a 15 días o menos y no se sabe cuál vale")
    ultima = max(o.leido for o in eventos if o.fuente == e.fuente)
    if e.leido < min(ultima, e.hora) - LEIDO_TARDE:
        sale.append(f"su fuente dejó de traerlo: la última vez, el {e.leido.astimezone(UTC):%Y-%m-%d}")
    return sale


# ------------------------------------------------------------------------------------------------------- las velas
def minuto(t: datetime) -> int:
    return int(t.timestamp() // 60)


def hora(m: int) -> datetime:
    return datetime.fromtimestamp(m * 60, UTC)


@dataclass
class Velas:
    """Velas por el minuto en que abren: (máximo, mínimo, cierre, volumen). Es la ÚNICA puerta a los precios, y no da ninguna que cierre
    después del corte: una fila en curso o posterior es como si no estuviera."""

    corte: datetime
    uno: dict[int, tuple[float, float, float, float]] = field(default_factory=dict)
    cinco: dict[int, tuple[float, float, float, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.fin = minuto(self.corte)  # el último minuto entero que ya acabó

    def de_1(self, m: int) -> tuple[float, float, float, float] | None:
        return self.uno.get(m) if m + 1 <= self.fin else None

    def de_5(self, m: int) -> tuple[tuple[float, float, float, float], str] | None:
        """La de 5 min que abre en `m` y de qué sale: la guardada o, si aún no la hay, sus cinco de 1 min."""
        if m % 5 or m + 5 > self.fin:
            return None
        if m in self.cinco:
            return self.cinco[m], "5min"
        partes = [self.de_1(k) for k in range(m, m + 5)]
        if None in partes:
            return None
        return (max(p[0] for p in partes), min(p[1] for p in partes), partes[-1][2], sum(p[3] for p in partes)), "1min"

    def cierre_en(self, m: int) -> tuple[float, str] | None:
        """El precio al llegar a `m`: el cierre de la vela que acaba justo ahí. El de antes no sirve."""
        if (v := self.de_1(m - 1)) is not None:
            return v[2], "1min"
        cinco = self.de_5(m - 5)
        return (cinco[0][2], cinco[1]) if cinco else None


def _cuarto(velas: Velas, t: datetime) -> dict[str, Any] | None:
    """El movimiento, la agitación y el volumen de los 15 min desde t, en velas de 5; None si falta alguna."""
    m = minuto(t)
    tramos = [velas.de_5(k) for k in range(m - 5, m + REACCION_MIN, 5)]
    if None in tramos:
        return None
    precios = [v[2] for v, _ in tramos]
    r = [math.log(b / a) for a, b in zip(precios, precios[1:], strict=False)]
    return {"mov": sum(r) * 1e4, "agitacion": math.sqrt(sum(x * x for x in r)), "volumen": sum(v[3] for v, _ in tramos[1:]),
            "velas": "+".join(sorted({f for _, f in tramos}))}


def _veces(suyo: float, normales: list[float]) -> float | None:
    """Cuántas veces la media geométrica de las normales; None si algún valor es 0: sin logaritmo no hay media."""
    if not suyo > 0 or not all(x > 0 for x in normales):
        return None
    return round(suyo / math.exp(sum(math.log(x) for x in normales) / len(normales)), 2)


def normales_de(e: Evento, eventos: Sequence[Evento]) -> list[datetime]:
    """Las horas de control ya pasadas a las que llega el calendario: donde una fuente aún no traía nada, no se sabe si son normales."""
    desde = [min((o.hora for o in eventos if o.clave.startswith(pre)), default=None) for pre in FUENTES.values()]
    if None in desde:
        return []
    return [x for x in C.controles(e.hora, [o.hora for o in eventos], solo_antes=True) if x >= max(desde)]


# ------------------------------------------------------------------------------------------------------- lo que hizo este evento
def _todavia(t: datetime) -> str:
    return f"todavía no: se conoce a las {hm(t)}"


def _por_medio(otro: tuple[datetime, str]) -> str:
    return f"a las {hm(otro[0])} hay otro evento ({otro[1]}): el movimiento no se puede repartir entre los dos"


def _reaccion(velas: Velas, e: Evento, normales: list[datetime], otros: list) -> dict[str, Any]:
    en = e.hora + timedelta(minutes=REACCION_MIN)
    vacia = {"conocida_en": iso(en), "mov15_pb": None, "agitacion_x": None, "volumen_x": None, "semanas_comparadas": None, "velas": None}
    if velas.corte < en:
        return vacia | {"motivo": _todavia(en)}
    if otro := C.estorba(e.hora, en, otros):
        return vacia | {"motivo": _por_medio(otro)}
    suyo = _cuarto(velas, e.hora)
    if suyo is None:
        return vacia | {"motivo": "sin dato: falta en la base alguna vela de esos 15 minutos"}
    comparadas = [q for x in normales if (q := _cuarto(velas, x))]
    sale = vacia | {"mov15_pb": round(suyo["mov"], 1), "semanas_comparadas": len(comparadas),
                    "velas": {"evento": suyo["velas"], "normales": "+".join(sorted({q["velas"] for q in comparadas})) or None}}
    if len(comparadas) < C.MIN_CONTROLES:
        return sale | {"motivo": f"sin dato para comparar: de las semanas anteriores solo hay {len(comparadas)} con velas y sin otro evento, y hacen falta {C.MIN_CONTROLES}"}
    veces = {k: _veces(suyo[k], [q[k] for q in comparadas]) for k in ("agitacion", "volumen")}
    parado = [k for k, v in veces.items() if v is None]
    return sale | {"agitacion_x": veces["agitacion"], "volumen_x": veces["volumen"],
                   "motivo": f"sin dato de {' ni de '.join(parado)}: hay un cuarto de hora a cero" if parado else None}


def _rango(velas: Velas, m: int) -> tuple[float, float] | str:
    """(máximo, mínimo) de las 24 h que acaban en `m`, o por qué no se sabe: el extremo podría estar en la vela que falta."""
    tramos = [velas.de_5(k) for k in range(m - RANGO_MIN, m, 5)]
    if faltan := tramos.count(None):
        return f"sin dato: faltan {faltan} de las {len(tramos)} velas de las 24 horas anteriores"
    return max(v[0] for v, _ in tramos), min(v[1] for v, _ in tramos)


def _primer_cierre_fuera(velas: Velas, m: int, fin: int, alto: float, bajo: float) -> tuple[int, int | None, str | None]:
    """(hasta qué minuto se ha visto, el lado del primer cierre fuera o None, de qué velas). Se para en la primera que falta."""
    usadas = set()
    while m < fin:
        una = velas.de_1(m)
        cinco = None if una else velas.de_5(m - m % 5)
        if una:
            cierre, m, fuente = una[2], m + 1, "1min"
        elif cinco:
            cierre, m, fuente = cinco[0][2], m - m % 5 + 5, cinco[1]
        else:
            break
        if not bajo <= cierre <= alto:
            return m, 1 if cierre > alto else -1, fuente
        usadas.add(fuente)
    return m, None, "+".join(sorted(usadas)) or None


def _vuelta(velas: Velas, e: Evento, m: int, lado: int, nivel: float, otros: list) -> dict[str, Any]:
    en = hora(m + VUELTA_MIN)
    vacia = {"conocida_en": iso(en), "volvio": None, "velas": None}
    if velas.corte < en:
        return vacia | {"motivo": _todavia(en)}
    if otro := C.estorba(e.hora, en, otros):
        return vacia | {"motivo": _por_medio(otro)}
    p = velas.cierre_en(m + VUELTA_MIN)
    if p is None:
        return vacia | {"motivo": f"sin dato: falta la vela de las {hm(en)}"}
    return vacia | {"volvio": p[0] <= nivel if lado > 0 else p[0] >= nivel, "velas": p[1], "motivo": None}


def _ruptura(velas: Velas, e: Evento, otros: list) -> dict[str, Any]:
    vacia = {"conocida_en": None, "hubo": None, "lado": None, "nivel": None, "velas": None, "vuelta": None}
    if velas.corte < e.hora:
        return vacia | {"motivo": f"todavía no: el evento es a las {hm(e.hora)}"}
    if otro := C.estorba(e.hora, e.hora, otros):
        return vacia | {"motivo": _por_medio(otro)}
    m = minuto(e.hora)
    rango = _rango(velas, m)
    if isinstance(rango, str):
        return vacia | {"motivo": rango}
    alto, bajo = rango
    fin = m + RUPTURA_MIN
    otro = C.estorba(e.hora, hora(fin), otros)
    visto, lado, fuente = _primer_cierre_fuera(velas, m, minuto(otro[0]) if otro else fin, alto, bajo)
    if lado:
        nivel = alto if lado > 0 else bajo
        return vacia | {"conocida_en": iso(hora(visto)), "hubo": True, "lado": "por encima" if lado > 0 else "por debajo", "nivel": nivel, "velas": fuente,
                        "vuelta": _vuelta(velas, e, visto, lado, nivel, otros), "motivo": None}
    if visto >= fin:
        return vacia | {"conocida_en": iso(hora(fin)), "hubo": False, "velas": fuente, "motivo": None}
    if otro and visto >= minuto(otro[0]):
        return vacia | {"motivo": "sin cierre fuera del rango hasta que " + _por_medio(otro)}
    if visto >= velas.fin:
        return vacia | {"motivo": f"sin cierre fuera del rango hasta ahora; se mira hasta las {hm(hora(fin))}"}
    return vacia | {"motivo": f"sin cierre fuera del rango hasta las {hm(hora(visto))}; falta la vela siguiente y desde ahí no se sabe"}


def lectura_evento(velas: Velas, e: Evento, eventos: Sequence[Evento]) -> dict[str, Any]:
    """Lo que se puede decir de un evento en `velas.corte`, cada cosa con la hora en que ya se sabe. Pura."""
    if duda := dudas(e, eventos):
        motivo = "calendario dudoso: " + "; ".join(duda)
        return {"reaccion": {"conocida_en": None, "motivo": motivo}, "ruptura": {"conocida_en": None, "motivo": motivo}}
    otros = [(o.hora, NOMBRES.get(o.tipo, o.clave)) for o in eventos if o is not e]
    return {"reaccion": _reaccion(velas, e, normales_de(e, eventos), otros), "ruptura": _ruptura(velas, e, otros)}


# ------------------------------------------------------------------------------------------------------- la referencia
@lru_cache(maxsize=1)
def referencia() -> dict[str, Any] | None:
    """eventos-1.json, o None (y se dice en el log) si no se puede leer: la ruta sigue, sin referencia."""
    try:
        doc = json.loads(REFERENCIA.read_text(encoding="utf-8"))
        if doc["version"] != REFERENCIA.stem or set(doc["monedas"]) != set(WS_SYMBOL_MAP.values()):
            raise ValueError("versión o monedas que no son las suyas")
        return doc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOGGER.error("eventos: sin referencia (%s: %s)", type(exc).__name__, exc)
        return None


def _referencia_servida(activo: str, corte: datetime) -> dict[str, Any]:
    doc = referencia()
    if doc is None:
        return {"version": None, "conocida_en": None, "tipos": None, "motivo": "no se pudo leer el fichero de la referencia"}
    desde, hasta = doc["servido"]["desde"], doc["servido"]["hasta"]
    en = datetime.fromisoformat(hasta).replace(tzinfo=UTC) + timedelta(days=1)
    base = {"version": doc["version"], "conocida_en": iso(en), "desde": desde, "hasta": hasta, "fuente": doc["cinta"]["que_es"]}
    if corte < en:
        return base | {"tipos": None, "motivo": f"se hizo con datos hasta el {hasta}, posteriores a este corte"}
    tipos = {t: {"tramos": x["tramos"], "como_en_vivo_15": x["como_en_vivo"]} for t, x in doc["monedas"][activo].items()}
    return base | {"unidades": "pb = puntos básicos (100 = 1 %); razon = veces la agitación de la misma hora en una semana normal, con su margen del 95 % (lo, hi)",
                   "medido_si": doc["regla"]["medido"], "multiplicidad": doc["multiplicidad"], "tipos": tipos, "motivo": None}


def _referencia_de(e: Evento, servida: Mapping[str, Any], duda: list[str]) -> dict[str, Any]:
    motivo = ("calendario dudoso" if duda else f"{e.nombre}: sin efecto medido en el estudio" if e.tipo not in C.MEDIDOS else servida["motivo"])
    return {"conocida_en": servida["conocida_en"] if motivo is None else None, "tipo": e.tipo if motivo is None else None, "motivo": motivo}


# ------------------------------------------------------------------------------------------------------- la respuesta
def ventanas(pasados: Sequence[Evento], eventos: Sequence[Evento]) -> list[tuple[str, datetime, datetime]]:
    """(intervalo, desde, hasta) de las velas que hacen falta: las 24 h de antes y las 5 h de después de cada evento, y el cuarto de hora
    de cada hora normal."""
    sale = []
    fin = timedelta(minutes=RUPTURA_MIN + VUELTA_MIN)
    for e in pasados:
        sale += [("5min", e.hora - timedelta(minutes=RANGO_MIN), e.hora + fin), ("1min", e.hora - timedelta(minutes=5), e.hora + fin)]
        sale += [("5min", x - timedelta(minutes=5), x + timedelta(minutes=REACCION_MIN)) for x in normales_de(e, eventos)]
    return sale


def arma_velas(filas: Iterable[Mapping[str, Any]], corte: datetime) -> Velas:
    v = Velas(corte)
    for f in filas:
        destino = v.uno if f["interval"] == "1min" else v.cinco
        if f["ts"].second == 0 and f["ts"].microsecond == 0:  # una marca a media vela no es de ese minuto
            destino[minuto(f["ts"])] = (f["high"], f["low"], f["close"], f["volume"])
    return v


def respuesta(activo: str, eventos: Sequence[Evento], velas: Velas, desde: datetime, hasta: datetime) -> dict[str, Any]:
    """El cuerpo de GET /api/eventos. `hasta` en el pasado es también el corte; entonces no se sabe hasta dónde llegaba el calendario."""
    corte = velas.corte
    servida = _referencia_servida(activo, corte)
    lista = []
    for e in (x for x in eventos if desde <= x.hora < hasta):
        duda = dudas(e, eventos)
        mismo_dia = [{"tipo": o.tipo, "nombre": o.nombre, "hora": iso(o.hora)} for o in eventos if o is not e and C.dia_ny(o.hora) == C.dia_ny(e.hora)]
        lista.append({"clave": e.clave, "tipo": e.tipo, "nombre": e.nombre, "hora": iso(e.hora), "fuente": e.fuente, "leido": iso(e.leido),
                      "duda": "; ".join(duda) or None, "mismo_dia": mismo_dia, "referencia": _referencia_de(e, servida, duda),
                      **lectura_evento(velas, e, eventos)})
    calendario = {f: {"ultimo": iso(max((e.hora for e in eventos if e.clave.startswith(pre)), default=None)),
                      "leido": iso(max((e.leido for e in eventos if e.clave.startswith(pre)), default=None))} for f, pre in FUENTES.items()}
    notas = [SIN_DIRECCION]
    if any(x["mismo_dia"] for x in lista):
        notas.append("Hay eventos el mismo día: ninguno se lleva el movimiento del otro.")
    if hasta <= corte:
        calendario = {"motivo": "con un corte pasado no se sabe hasta dónde llegaba el calendario"}
    elif cortos := [f for f, x in calendario.items() if x["ultimo"] is None or datetime.fromisoformat(x["ultimo"]) < hasta]:
        notas.append(f"El calendario de {' y de '.join(cortos)} acaba antes que el rango pedido: después no se sabe si hay eventos.")
    return {"symbol": activo, "as_of": iso(corte), "desde": iso(desde), "hasta": iso(hasta), "fuente_velas": f"ohlcv, perpetuo {activo} de Binance", "calendario": calendario, "referencia": servida,
            "eventos": lista, "notas": notas}


async def lee(conn: asyncpg.Connection, symbol: str, desde: datetime, hasta: datetime, ahora: datetime) -> dict[str, Any]:
    """Con `hasta` ya pasado, la respuesta es la de entonces: ni una vela ni un evento posterior."""
    corte = min(ahora, hasta)
    eventos = [e for e in del_calendario(await conn.fetch(CALENDARIO_SQL)) if hasta > ahora or e.hora < hasta]
    pasados = [e for e in eventos if desde <= e.hora <= corte and e.hora < hasta and not dudas(e, eventos)]
    v = ventanas(pasados, eventos)
    filas = await conn.fetch(VELAS_SQL, symbol, [x[0] for x in v], [x[1] for x in v], [x[2] for x in v], corte) if v else []
    return respuesta(WS_SYMBOL_MAP[symbol], eventos, arma_velas(filas, corte), desde, hasta)
