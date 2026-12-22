"""Los segundos en que una conexion estuvo entregando, por minuto. Lo usan app/orderflow.py y app/libro.py. Salio de
app/orderflow.py tal cual (LG1): aquel no puede pasar de 2000 lineas (K132)."""

from __future__ import annotations

from typing import Any


def _sin_pisarse(tramos: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Los mismos segundos en tramos que no se pisan, en orden (los que solo se tocan se dejan como estan)."""
    out: list[tuple[float, float]] = []
    for a, b in sorted(tramos):
        if out and a < out[-1][1]:
            out[-1] = (out[-1][0], max(b, out[-1][1]))
        else:
            out.append((a, b))
    return out


class Cobertura:
    """Los tramos en que la conexion de UN venue estuvo entregando. Un minuto esta completo (60) solo si un tramo
    lo cubre entero; si no, son los segundos enteros cubiertos (0-59). A diferencia de segundos_cubiertos() de
    ws_collector/scalp_collector, aqui una reconexion a mitad de minuto SI descuenta."""

    def __init__(self) -> None:
        self.tramos: list[list[float | None]] = []  # [desde, hasta|None]
        self.aperturas: list[float] = []
        self.primera = True

    def abre(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            return
        self.tramos.append([t, None])
        if not self.primera:
            self.aperturas.append(t)
        self.primera = False

    def cierra(self, t: float) -> None:
        if self.tramos and self.tramos[-1][1] is None:
            desde = self.tramos[-1][0]
            self.tramos[-1][1] = max(t, desde)  # type: ignore[type-var]

    def corta(self, t: float) -> None:
        """La conexion dejo de entregar en `t` y se sabe ahora: lo cubierto acaba ahi, tambien lo de los tramos que se
        cerraron o abrieron entre medias (LG1)."""
        for tramo in reversed(self.tramos):
            desde, hasta = tramo
            tramo[1] = max(desde, t if hasta is None else min(hasta, t))  # type: ignore[type-var]
            if desde <= t:  # type: ignore[operator]
                break

    def cubre(self, t: float, ahora: float) -> bool:
        """¿El segundo en punto `t` cae en un tramo? El que se abre dentro de ese mismo segundo vale."""
        return any(desde - 1 < t <= (ahora if hasta is None else hasta)  # type: ignore[operator]
                   for desde, hasta in self.tramos)

    def abierta(self) -> bool:
        return bool(self.tramos) and self.tramos[-1][1] is None

    def segundos(self, minuto: int, ahora: float, menos: Any = ()) -> int:
        """`menos`: tramos [desde, hasta) en que UN activo estuvo mudo con la conexion abierta (A3); se restan. Si el reloj
        de pared retrocede, dos de esos tramos se pisan: cada segundo mudo se resta UNA vez (L32-P; restado dos veces, el
        minuto salia negativo y el CHECK de la tabla tiraba ese volcado y todos los siguientes)."""
        fin = minuto + 60
        menos = _sin_pisarse([(a, b) for a, b in menos if b > minuto and a < fin])
        total = 0.0
        for desde, hasta in self.tramos:
            h = ahora if hasta is None else hasta
            if not menos and desde <= minuto and h >= fin:  # type: ignore[operator]
                return 60
            a, b = max(desde, minuto), min(h, fin)  # type: ignore[type-var]
            if b > a:  # type: ignore[operator]
                total += b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in menos)  # type: ignore[operator]
        return min(59, int(total))

    def reconexiones(self, minuto: int) -> int:
        return sum(1 for t in self.aperturas if minuto <= t < minuto + 60)

    def poda(self, antes_de: float) -> None:
        self.tramos = [t for t in self.tramos if t[1] is None or t[1] >= antes_de]  # type: ignore[operator]
        self.aperturas = [t for t in self.aperturas if t >= antes_de]
