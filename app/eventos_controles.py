"""T54-B · LA MISMA HORA DE UNA SEMANA NORMAL: con qué se compara un evento del calendario (IPC, empleo, Fed).

Una sola regla para las dos cuentas: la referencia congelada (scripts/eventos_congela.py) y lo que hizo este evento
(app/eventos.py). Su huella va dentro de config/eventos/eventos-1.json: si cambia, la referencia deja de corresponderle.

  hora de control   el mismo día de la semana y la misma hora de NUEVA YORK, de 1 a 8 semanas a cada lado. En UTC se corre una
                    hora si por medio cambió el reloj.
  no vale           si hay otro evento del calendario a LIMPIO o menos, antes o después, o ese mismo día de Nueva York.
  un evento         se mide si no hay otro a la vez, ni antes a menos de LIMPIO, ni dentro del tramo: su movimiento no se puede
                    repartir entre dos.

El calendario son los cinco que guarda macro_event: también PPI y JOLTS, que no mueven el precio de forma medible, pero una hora con
uno dentro no es una hora normal. Funciones puras, sin base ni reloj."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TIPOS = ("CPI", "NFP", "FOMC", "PPI", "JOLTS")  # los que guarda app/external_macro.py
MEDIDOS = ("CPI", "NFP", "FOMC")  # los únicos con un efecto medido (T54); PPI y JOLTS se enseñan sin referencia
TRAMOS = (5, 15, 60, 120, 240)  # minutos desde la hora del evento, acumulados: «60» es la primera hora entera
SEMANAS = 8
LIMPIO = timedelta(hours=4)
MIN_CONTROLES = 4  # con menos horas normales no hay con qué comparar


def dia_ny(t: datetime) -> date:
    return t.astimezone(NY).date()


def candidatas(t: datetime, *, solo_antes: bool = False) -> list[datetime]:
    """Las horas de control posibles, en orden. `solo_antes`: las que ya habían pasado (la lectura en vivo)."""
    local = t.astimezone(NY)
    pared = local.replace(tzinfo=None)
    semanas = [k for k in range(-SEMANAS, (0 if solo_antes else SEMANAS + 1)) if k]
    return [(pared + timedelta(days=7 * k)).replace(tzinfo=NY).astimezone(t.tzinfo) for k in semanas]


def vale(x: datetime, calendario: Iterable[datetime]) -> bool:
    """Ningún evento a LIMPIO o menos de esa hora ni en su día de Nueva York. LIMPIO cubre el tramo más largo."""
    dia = dia_ny(x)
    return not any(abs(e - x) <= LIMPIO or dia_ny(e) == dia for e in calendario)


def controles(t: datetime, calendario: Sequence[datetime], *, solo_antes: bool = False) -> list[datetime]:
    cerca = [e for e in calendario if abs(e - t) < timedelta(days=7 * SEMANAS + 3)]
    return [x for x in candidatas(t, solo_antes=solo_antes) if vale(x, cerca)]


def estorba(t: datetime, hasta: datetime, otros: Iterable[tuple[datetime, str]]) -> tuple[datetime, str] | None:
    """El otro evento (hora, tipo) que impide decir que lo de [t, hasta) es de este, o None. `otros`, sin él mismo."""
    cerca = sorted(o for o in otros if t - LIMPIO < o[0] < max(hasta, t + timedelta(minutes=1)))
    return cerca[0] if cerca else None
