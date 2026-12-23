"""T24-A · el pronóstico diario de volatilidad: las cuentas, sin base ni reloj. Escribir y leer, en app/datos/volatilidad.py.

El método es el de investigacion/2026-12-revision (M1 y M2), medido fuera de muestra contra «ayer» y EWMA; aquí no se
ajusta nada: los pesos salen de config/volatilidad/<version>.json, que congela scripts/volatilidad_congela.py.

  varianza del día   suma de los retornos logarítmicos al cuadrado, cierre a cierre de 5 min, de un día UTC: 288, el
                     primero contra el último cierre del día anterior.
  f_1..f_9           la varianza pronosticada de hoy y de los ocho días siguientes: cada paso entra en los rezagos del
                     siguiente, y detrás de las 00:00Z de hoy no se usa ningún dato.
  σ de h días        raíz de f_1 + ... + f_h, no f_1 por la raíz del tiempo.

Se enseña la DISTANCIA a un nivel en σ y no se mueve ninguna barrera: escalarlas empeoró la cola (T46)."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

VERSION = "har-1"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "volatilidad"
PASO = timedelta(minutes=5)
RETORNOS_DIA = 288
HISTORIA = 30  # días de entrada
PASOS = 9  # días del camino
HORIZONTES = (1, 3, 9)
EWMA_LAMBDA = 0.9  # sobre el log de la varianza
PLAZO = timedelta(minutes=30)  # escrito después de las 00:30Z de su día: se guarda como tarde y no se puntúa
PUNTUADOS_MIN = 30  # con menos días puntuados, SIN CALIBRAR


@dataclass(frozen=True, slots=True)
class Regla:
    """Qué día cuenta y cuántos de los 30 hacen falta. Ayer hace falta siempre: es un regresor por sí solo."""

    retornos_min: int
    dias_min: int


ESTUDIO = Regla(RETORNOS_DIA, HISTORIA)
CORTOS = Regla(276, 27)
REGLA = CORTOS  # la que rige: medida el 2026-12-22, < 0,001 de QLIKE en los tres activos (entrega T24-A)
VERSIONES = {"har": VERSION, "ayer": "ayer-1", "ewma": "ewma-1"}  # cambiar pesos o REGLA es otra versión


# --------------------------------------------------------------------------------------------------- la varianza del día
def medianoche(dia: date) -> datetime:
    return datetime.combine(dia, time(), UTC)


def varianza_dia(cierres: Mapping[datetime, float], dia: date) -> tuple[float | None, int]:
    """(suma de los retornos al cuadrado, cuántos) del día UTC. `cierres`: apertura de la vela de 5 min -> cierre.

    Un retorno necesita sus dos cierres seguidos: una vela que falta se lleva los dos que la tocan, y no se une el hueco
    con un salto. La suma es de los que hay, sin escalar. Sin ninguno, (None, 0): no es un día de varianza cero."""

    def cierre(t: datetime) -> float | None:
        c = cierres.get(t)
        return c if c is not None and math.isfinite(c) and c > 0 else None

    t = medianoche(dia)
    antes = cierre(t - PASO)
    cuadrados = []
    for _ in range(RETORNOS_DIA):
        c = cierre(t)
        if c is not None and antes is not None:
            cuadrados.append(math.log(c / antes) ** 2)
        antes, t = c, t + PASO
    return (math.fsum(cuadrados), len(cuadrados)) if cuadrados else (None, 0)


def log_usable(varianza: float | None, retornos: int, regla: Regla) -> float | None:
    """El log de la varianza de un día si la regla lo admite; el día corto, escalado por 288 / n. Si no, None: ese día
    no existe, y no se pone nada en su sitio."""
    if varianza is None or not math.isfinite(varianza) or varianza <= 0 or not regla.retornos_min <= retornos <= RETORNOS_DIA:
        return None
    return math.log(varianza if retornos == RETORNOS_DIA else varianza * RETORNOS_DIA / retornos)


# ------------------------------------------------------------------------------------------------------- los pronósticos
def _media(x: Sequence[float | None], k: int) -> float:
    hay = [v for v in x[-k:] if v is not None]
    return sum(hay) / len(hay)


def camino(logs: Sequence[float | None], pesos: Sequence[float], regla: Regla, pasos: int = PASOS) -> list[float] | None:
    """f_1..f_pasos: varianzas pronosticadas desde los logs de los 30 días anteriores, del más viejo a ayer (`camino` de
    m1.py; con los 30 presentes, la misma cuenta). Las medias, sobre los días que existen. None si falta ayer o si no
    llegan a regla.dias_min."""
    if len(logs) != HISTORIA:
        raise ValueError(f"hacen falta {HISTORIA} días de entrada, no {len(logs)}")
    if logs[-1] is None or sum(v is not None for v in logs) < regla.dias_min:
        return None
    w0, ayer, semana, mes = pesos
    x = list(logs)
    for _ in range(pasos):
        x.append(w0 + ayer * x[-1] + semana * _media(x, 7) + mes * _media(x, 30))  # type: ignore[operator] - ayer existe
    return [math.exp(v) for v in x[-pasos:]]  # type: ignore[arg-type]


def ewma_log(logs: Iterable[float | None], estado: float | None = None) -> float | None:
    """El estado de la EWMA del log tras esos días, desde `estado`; un día que no existe no lo mueve."""
    for v in logs:
        if v is not None:
            estado = v if estado is None else EWMA_LAMBDA * estado + (1 - EWMA_LAMBDA) * v
    return estado


def sigma(f: Sequence[float], dias: int) -> float:
    if not 1 <= dias <= len(f):
        raise ValueError(f"el camino tiene {len(f)} días, no {dias}")
    return math.sqrt(sum(f[:dias]))


def qlike(realizada: float, pronostico: float) -> float:
    r = realizada / pronostico
    return r - math.log(r) - 1


# ------------------------------------------------------------------------------------------------------ los coeficientes
@lru_cache(maxsize=8)
def coeficientes(version: str = VERSION, carpeta: Path = CONFIG) -> dict[str, Any]:
    """El fichero congelado, por activo, con sus pesos en orden. Uno a medias no vale: se dice, no se completa."""
    doc = json.loads((carpeta / f"{version}.json").read_text(encoding="utf-8"))
    if doc["version"] != version:
        raise ValueError(f"{version}.json dice ser {doc['version']}")
    for activo, a in doc["activos"].items():
        a["w"] = tuple(float(a["pesos"][k]) for k in ("constante", "ayer", "media_7", "media_30"))
        if not all(map(math.isfinite, a["w"])):
            raise ValueError(f"{version}.json: pesos de {activo} no finitos")
    return doc


def calibracion(puntuados: int) -> dict[str, Any]:
    if puntuados < PUNTUADOS_MIN:
        return {"estado": "SIN CALIBRAR", "n": puntuados, "motivo": f"{puntuados} días puntuados en vivo; hacen falta {PUNTUADOS_MIN}"}
    return {"estado": "MEDIDO", "n": puntuados, "motivo": None}


# ---------------------------------------------------------------------------------------------- la distancia a un nivel
@dataclass(frozen=True, slots=True)
class Pronostico:
    """Lo que hace falta de un pronóstico guardado para medir una distancia."""

    dia: date  # el día UTC pronosticado
    f: tuple[float, ...]
    version: str
    escrito: datetime
    puntuados: int  # días puntuados en vivo, para decir SIN CALIBRAR


def distancia(nivel: float, precio: float, horas: float, p: Pronostico | None, ahora: datetime) -> dict[str, Any]:
    """|ln(nivel / precio)| en σ del plazo, sin signo: cuánto queda, nunca hacia dónde ni si se tocará.

    Plazos: menos de 24 h, σ de 1 día por raíz(horas / 24), que reparte la varianza por igual entre las horas y lo dice
    («sin perfil horario»); de 1 a 9 días enteros, la suma del camino. Cualquier otro no tiene σ y no se interpola.
    Sin σ, o con una que no es la de hoy, no hay distancia: `distancia_sigma` es None y `motivo` dice por qué."""
    ahora = ahora.astimezone(UTC)
    fuera: dict[str, Any] = {
        "distancia_sigma": None, "motivo": None, "horas": horas, "sigma_pct": None, "marca": None,
        "dia": p and p.dia.isoformat(), "version": p and p.version,
        "sigma_escrita": p and p.escrito.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "calibracion": p and calibracion(p.puntuados),
    }

    def sin(motivo: str) -> dict[str, Any]:
        return {**fuera, "motivo": motivo}

    if p is None:
        return sin("sin dato: no hay pronóstico de hoy")
    if p.dia != ahora.date():
        return sin(f"sin dato: la σ es del {p.dia} y hoy es {ahora.date()} (UTC)")
    if p.escrito > ahora:
        return sin("sin dato: la σ se escribió después del instante pedido")
    if not all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in (nivel, precio)):
        return sin("sin dato: el nivel y el precio tienen que ser positivos")
    if not math.isfinite(horas) or horas <= 0:
        return sin("sin dato: el plazo tiene que ser positivo")
    if horas < 24:
        s, marca = sigma(p.f, 1) * math.sqrt(horas / 24), "sin perfil horario"
    elif horas % 24 == 0 and horas <= 24 * len(p.f):
        s, marca = sigma(p.f, int(horas // 24)), None
    else:
        return sin(f"sin dato: no hay σ de {horas:g} h; valen menos de 24 h o de 1 a {len(p.f)} días enteros")
    return {**fuera, "distancia_sigma": abs(math.log(nivel / precio)) / s, "sigma_pct": 100 * s, "marca": marca}
