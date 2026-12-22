"""Los escalones de 2^(k/2) USD de los tamanos del order-flow y la forma de lo que le falta a un dia (L3b). Salio de
app/orderflow.py tal cual (K132: aquel no puede pasar de 2000 lineas); no escribe ninguna tabla. juzga_dia se queda alli
(K134 lista su sitio). Se importa tambien desde app.orderflow."""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

ZERO = Decimal(0)


def escalon(usd: Decimal) -> int:
    """El escalon k de una orden de `usd` dolares, exacto: 2^(k/2) <= usd < 2^((k+1)/2), o sea 2^k <= usd^2 < 2^(k+1).
    Es la referencia en Python de TAMANO_HORA_SQL."""
    cuadrado = Fraction(usd) ** 2
    k = math.floor(2 * math.log2(usd))
    while Fraction(2) ** k > cuadrado:
        k -= 1
    while Fraction(2) ** (k + 1) <= cuadrado:
        k += 1
    return k


def borde_usd(k: int) -> Decimal:
    """El borde inferior del escalon k redondeado al dolar (el CHECK de orderflow_umbral)."""
    return Decimal(round(2 ** (k / 2)))


def umbral_de(escalones: dict[int, Decimal], fraccion: Decimal) -> int | None:
    """El escalon mas ALTO tal que el volumen de ese escalon y los de encima llega a `fraccion` del total."""
    total = sum(escalones.values(), ZERO)
    if total <= 0:
        return None
    acumulado = ZERO
    for k in sorted(escalones, reverse=True):
        acumulado += escalones[k]
        if acumulado >= fraccion * total:
            return k
    return None  # inalcanzable: con todos los escalones el acumulado es el total


@dataclass(frozen=True)
class Falta:
    """Lo que le falta a un tipo o a un venue en un dia, en partes de 1 de su volumen estimado y por causa."""

    segundos: Fraction  # lo que paso sin que nadie escuchara
    cinta: Fraction  # lo que se oyo (esta en las celdas) y no llego a la cinta
    sin: tuple[str, ...] = ()  # venues mudos el dia entero, fuera de la cuenta de su tipo

    @property
    def total(self) -> Fraction:
        return self.segundos + self.cinta

    def __str__(self) -> str:
        return (f"{float(self.total) * 100:.3f}%(segundos={float(self.segundos) * 100:.3f},"
                f"cinta={float(self.cinta) * 100:.3f},pesa={'segundos' if self.segundos >= self.cinta else 'cinta'}"
                + (f",sin={'+'.join(self.sin)}" if self.sin else "") + ")")


def _texto_falta(por: dict[str, Falta | None], fallan: list[str]) -> str:
    """Los dos tipos siempre; de los venues, los que pasan de su limite o, si no pasa ninguno, el peor."""
    peores = [k for k in por if k not in ("perp", "spot")]
    venues = [k for k in peores if k in fallan] or peores[:1]
    return " ".join(f"{k}={por[k] or 'sin_volumen'}" for k in ("perp", "spot", *venues))
