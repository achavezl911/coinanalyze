"""T53-B · el panel de colas: cuánto se mueve el precio con la volatilidad de hoy y cuánto suele ir en contra una entrada a su edad.
Las cuentas, sin base ni reloj. La ruta, en app/rutas/colas.py; las lecturas, en app/datos/colas.py.

La tabla es config/volatilidad/colas-1.json, congelada por scripts/colas_congela.py: los movimientos de 2021-2023 divididos por la σ
que se habría servido ese día (HAR reajustado mes a mes). Aquí se deshace la división con la σ de hoy, y solo vale la σ de la
versión para la que se hizo la tabla: con otra, la cola saldría mal sin que se notara.

  probabilidad   parte de esos movimientos que llegan a X / σ del plazo. Es una frecuencia del pasado y no dice hacia dónde.
  σ del plazo    la del día por la raíz de las horas y, a menos de un día, por el perfil horario de los 90 días anteriores.
  etiqueta       MEDIDO o SIN CALIBRAR, por moneda, plazo, grupo de probabilidad dicha y X: lo que se dijo contra lo que pasó en
                 2024-01..2025-06, que la tabla no había visto. La regla, en investigacion/2026-12-colas/PREREGISTRO.md.

Nadie la ha comprobado en vivo todavía, y cada respuesta lo dice."""

from __future__ import annotations

import json
import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

VERSION = "colas-1"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "volatilidad"
MEDIDO, SIN_CALIBRAR = "MEDIDO", "SIN CALIBRAR"
X_PCT = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
PLAZOS = (60, 240, 1440)  # minutos de los tres plazos con probabilidad
MINUTOS = (5, 15, 60, 240, 1440)
GRUPOS = (0, 5, 10, 15, 20, 40, 60, 80, 100)  # bordes, en %: cada grupo incluye el de abajo
EDADES_H = (1, 4, 12, 24, 72)
TERCILES = ("tranquilo", "medio", "movido")
LADOS = ("largo", "corto")
CUANTILES = (50, 95, 99)  # los del movimiento máximo
CUANTILES_EDAD = (50, 80, 95, 99)  # el 20 se mide solo para la etiqueta de una parte
PERFIL_DIAS = 90
PERFIL_MIN = (45, 18)  # horas enteras que hacen falta por celda: laborable, fin de semana
UNIDAD = 10_000  # la tabla guarda las σ en diezmilésimas
ROCE = 1e-9  # llegar justo cuenta, aunque el último bit de la división diga otra cosa
# Dónde se guarda un valor de la distribución: cada 0,5 % hasta el 90, cada 0,2 % hasta el 99 y cada 0,05 % en la cola
NIVELES = (*(k / 200 for k in range(180)), *(k / 1000 for k in range(900, 990, 2)), *(k / 10_000 for k in range(9900, 10_001, 5)))
ENTERA = 1000  # y con tantos casos o menos (los de 1 día), todos: con uno de cada cinco, la parte se iba 4 décimas de punto
NIVELES_EDAD = (*(k / 50 for k in range(45)), *(k / 100 for k in range(90, 100)), 0.995, 1.0)
# Cómo va cada etiqueta en la tabla: MEDIDO o, si no lo es, su motivo; lo dicho, solo en las celdas (en un cuantil es él mismo)
COLUMNAS = {"celdas": ["etiqueta", "dicho", "visto", "n"], "q": ["etiqueta", "visto", "n"]}
MOTIVOS = {
    "ic": "lo que pasó se aparta de lo que se dijo más de lo que explica el azar",
    "ancho": "hay pocos casos para saberlo: el margen de lo visto menos lo dicho es demasiado ancho",
    "pocos": "menos de 30 casos, o de 10 semanas con casos, en 2024-01..2025-06",
    "usado": "en 2024-2025 cuadraba y desde 2025-07 no",
    "celda": "con este X cuadra, pero su grupo entero no",
    "cola": "hay menos de 5 casos sueltos más allá de este cuantil en 2021-2023",
}
SIN_CASOS = "en 2024-01..2025-06 no hubo ningún caso como este"
MEDICION = "medido en historia, no en vivo"
FRECUENCIA = "Es una frecuencia, no un aviso de dirección."
SIMULADAS = "Son entradas simuladas cada 4 horas, no tus operaciones, y no dice si el precio va a volver."


# ------------------------------------------------------------------------------------------------------------ la tabla
@lru_cache(maxsize=4)
def tabla(version: str = VERSION, carpeta: Path = CONFIG) -> dict[str, Any]:
    """La tabla congelada. Una a medias no vale: ValueError, y la ruta contesta «sin dato». No se modifica nunca."""
    try:
        doc = json.loads((carpeta / f"{version}.json").read_text(encoding="utf-8"))
        if doc["version"] != version or not doc["sigma_version"]:
            raise ValueError(f"{version}.json dice ser {doc['version']}, para la σ {doc['sigma_version']}")
        if (doc["x_pct"], doc["grupos"], doc["motivos"], doc["columnas"]) != (list(X_PCT), list(GRUPOS), sorted(MOTIVOS), COLUMNAS):
            raise ValueError(f"{version}.json: los X, los grupos, los motivos o las columnas no son los de este programa")
        for m, a in doc["activos"].items():
            lo, hi = a["terciles"]["limites"]
            filas = [(a["movimientos"][str(k)], NIVELES, CUANTILES) for k in MINUTOS]
            filas += [(a["contra"][s][t][str(h)], NIVELES_EDAD, (20, *CUANTILES_EDAD)) for s in LADOS for t in TERCILES for h in EDADES_H]
            if not 0 < lo < hi or any(len(f["v"]) != len(nodos(f["n"], niv)) or sorted(f["v"]) != f["v"] or f["v"][0] < 0
                                      or not 0 < f["n_efectivo"] <= f["n"] or set(f["q"]) != set(map(str, qs)) for f, niv, qs in filas):
                raise ValueError(f"{version}.json: una distribución de {m} no está entera")
            etiquetas = [c for f, _, _ in filas for c in f["q"].values()] + [c for k in PLAZOS for c in a["celdas"][str(k)].values()]
            if any(c[0] != MEDIDO and c[0] not in MOTIVOS for c in etiquetas):
                raise ValueError(f"{version}.json: una celda de {m} sin etiqueta")
        return doc
    except (KeyError, IndexError, TypeError, AttributeError, OSError, UnicodeDecodeError) as e:
        raise ValueError(f"{version}.json: {type(e).__name__} {e}") from e


@lru_cache(maxsize=512)
def nodos(n: int, niveles: tuple[float, ...]) -> tuple[int, ...]:
    """Qué puestos de una lista ordenada de n valores se guardan: siempre el primero y el último."""
    if niveles is NIVELES and n <= ENTERA:
        return tuple(range(n))
    return tuple(sorted({round(x * (n - 1)) for x in niveles}))


def puesto(n: int, cuantil: int) -> int:
    """El puesto que hace de cuantil (en %): está siempre entre los guardados."""
    return round(cuantil / 100 * (n - 1))


def parte(v: Sequence[int], n: int, niveles: tuple[float, ...], q: float) -> float:
    """De n valores de los que se guardaron `v`, la parte que llega a q (en σ). En un valor guardado, la cuenta exacta; entre dos, el
    reparto en línea recta de los que hay en medio."""
    q, ix = q * UNIDAD - ROCE * UNIDAD, nodos(n, niveles)
    k = bisect_left(v, q)
    if k == len(v):
        return 0.0
    if k == 0:
        return 1.0
    arriba, abajo = n - ix[k], n - ix[k - 1] - 1  # el de abajo ya no llega; si son seguidos, no hay nada que repartir
    if v[k] - q <= 2 * ROCE * UNIDAD:
        return arriba / n
    return (arriba + (abajo - arriba) * (v[k] - q) / (v[k] - v[k - 1])) / n


def valor(d: Mapping[str, Any], niveles: tuple[float, ...], cuantil: int) -> float:
    """El cuantil de una distribución guardada, en σ."""
    return d["v"][nodos(d["n"], niveles).index(puesto(d["n"], cuantil))] / UNIDAD


def grupo(p: float) -> int:
    """El grupo de una probabilidad dicha (0..7). Un borde es del grupo de arriba; el 100 %, del último."""
    return min(sum(100 * p >= b - ROCE for b in GRUPOS[1:]), len(GRUPOS) - 2)


def tercil(sigma: float, limites: Sequence[float]) -> str:
    """En el límite exacto, el de abajo."""
    return TERCILES[(sigma > limites[0]) + (sigma > limites[1])]


# --------------------------------------------------------------------------------------------------- la σ de un plazo
Perfil = tuple[tuple[float, ...], tuple[float, ...]]


def perfil(horas: Mapping[tuple[bool, int], tuple[int, float]]) -> Perfil | None:
    """De (fin de semana, hora UTC) -> (horas enteras, suma de sus varianzas) a lo que vale cada hora contra la media de todas.
    None si a alguna celda le faltan horas: no se completa con las demás."""
    if any(horas.get((bool(f), h), (0, 0.0))[0] < PERFIL_MIN[f] for f in (0, 1) for h in range(24)):
        return None
    media = math.fsum(s for _, s in horas.values()) / sum(n for n, _ in horas.values())
    if not media > 0:
        return None
    laborable, finde = (tuple(horas[bool(f), h][1] / horas[bool(f), h][0] / media for h in range(24)) for f in (0, 1))
    return laborable, finde


def factor(p: Perfil, desde: datetime, minutos: int) -> float:
    """Lo que multiplica a la varianza de un plazo que empieza en la hora `desde`: la media de las horas que cubre, cada una con su
    clase de día."""
    horas = [desde + timedelta(hours=k) for k in range(max(1, minutos // 60))]
    return sum(p[t.weekday() >= 5][t.hour] for t in horas) / len(horas)


def sigma_plazo(sigma_d: float, minutos: int, f: float = 1.0) -> float:
    return sigma_d * math.sqrt(minutos / 1440 * f)
