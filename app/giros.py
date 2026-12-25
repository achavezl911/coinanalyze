"""Los giros del precio (maximos y minimos de verdad) y el patron que forman. Una funcion para todos los que los buscan (TAB-1, F3).

QUE ES UN GIRO. Una vela cuyo maximo es el mayor de las k de antes y las k de despues (y lo mismo, al reves, con el minimo). Se sabe cuando
CIERRA la vela k de despues: antes no se dice, porque aun puede dejar de serlo.

DOS VELAS AL MISMO PRECIO. Si el maximo se toca en dos velas a k o menos, las dos cumplen la regla y es UN giro: contarlo dos veces hacia
que el «giro anterior» fuera el mismo giro, y una subida limpia salia «mixed» y sin nivel de invalidacion. Se queda la PRIMERA:
  - es la que se conoce antes, en su vela k de despues, la misma en que se conocia hasta ahora: nada se adelanta;
  - y ya no se mueve. Con la ultima, el mismo giro cambiaria de hora al cerrarse cada vela que repite el precio.
La vela en que se confirmaba la segunda no trae ya ningun giro nuevo. Una meseta larga es uno solo mientras cada vela que la toca este a k o
menos de la anterior que la toco. A k + 1 son dos giros: el precio se fue y volvio, y eso si es un empate."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.metrics import optional_finite

Giro = tuple[Any, float]  # (hora de la vela, precio)


def _de_un_lado(valores: Sequence[float | None], times: Sequence[Any], k: int, extremo: Any) -> list[Giro]:
    out: list[Giro] = []
    toque = 0  # la ultima vela que toco el precio de out[-1]
    for i in range(k, len(valores) - k):
        valor = valores[i]
        if valor is None or valor != extremo(x for x in valores[i - k : i + k + 1] if x is not None):
            continue
        if not (out and out[-1][1] == valor and i - toque <= k):
            out.append((times[i], valor))
        toque = i
    return out


def giros(highs: Sequence[float | None], lows: Sequence[float | None], times: Sequence[Any], k: int) -> tuple[list[Giro], list[Giro]]:
    """(maximos, minimos) como listas (hora, precio), fractal de ancho k, de antes a despues."""
    return _de_un_lado(highs, times, k, max), _de_un_lado(lows, times, k, min)


def patron(highs: Sequence[Any], lows: Sequence[Any], k: int = 3) -> str | None:
    """HH/HL o LH/LL comparando los dos ultimos maximos y los dos ultimos minimos. None con una vela sin dato o sin dos de cada."""
    h, lo = [optional_finite(v) for v in highs], [optional_finite(v) for v in lows]
    if None in h or None in lo:
        return None
    altos, bajos = giros(h, lo, range(len(h)), k)
    if len(altos) < 2 or len(bajos) < 2:
        return None
    if altos[-1][1] > altos[-2][1] and bajos[-1][1] > bajos[-2][1]:
        return "HH/HL"
    if altos[-1][1] < altos[-2][1] and bajos[-1][1] < bajos[-2][1]:  # un empate no es un descenso
        return "LH/LL"
    return "mixta"
