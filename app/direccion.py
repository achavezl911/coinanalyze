"""Lo que decide que una pantalla diga LONG o SHORT y donde deja de valer (PAN-1): las barras de varias sesiones, la
invalidacion que el precio ya cruzo, el voto del funding y el umbral del sesgo de fondo.

Vive aparte de app/scalp_logic.py porque aquel no puede crecer (K132). No lee la base: recibe filas y devuelve lecturas.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.metrics import optional_finite


def barras_de_sesiones(filas: list[Any], n: int) -> list[dict[str, Any]]:
    """Barras de n sesiones SEGUIDAS, de la mas vieja a la mas nueva: el maximo mas alto, el minimo mas bajo y el ultimo
    cierre. `dia` es la sesion con la que cierra.

    EL ANCLA ES FIJA: la barra de una sesion es su dia del calendario entre n, asi que no depende de cuantas filas haya
    ni de que dia se mire, y tres barras de 3 sesiones caben justas en una de 9. La ultima barra no cuenta hasta que
    acaba su ultima sesion. Una sesion que falta, o sin maximo, minimo o cierre medidos, deja a su barra sin existir y
    la serie EMPIEZA despues de ella: un pivote compara barras vecinas, y al otro lado del hueco no lo son.
    """
    sesiones: dict[date, tuple[float | None, ...]] = {
        fila["session_date"]: tuple(optional_finite(fila[k]) for k in ("price_high", "price_low", "price_close"))
        for fila in filas
    }
    if not sesiones:
        return []
    ultima = max(sesiones).toordinal()
    grupo = ultima // n
    if ultima != grupo * n + n - 1:  # a la ultima barra aun le quedan sesiones
        grupo -= 1
    barras: list[dict[str, Any]] = []
    while True:
        dias = [date.fromordinal(grupo * n + i) for i in range(n)]
        medidas = [sesiones[d] for d in dias if None not in sesiones.get(d, (None,))]
        if len(medidas) < n:
            return barras[::-1]
        barras.append({
            "dia": dias[-1],
            "high": max(m[0] for m in medidas),  # type: ignore[type-var]
            "low": min(m[1] for m in medidas),  # type: ignore[type-var]
            "close": medidas[-1][2],
        })
        grupo -= 1


def cierre_de_la_ultima(filas_desc: list[Any]) -> float | None:
    """El cierre de la ultima sesion, este o no acabada su barra: es contra lo que se juzgan los niveles."""
    return optional_finite(filas_desc[0]["price_close"]) if filas_desc else None


def quita_la_cruzada(det: dict[str, Any]) -> dict[str, Any]:
    """Un nivel que el ultimo cierre ya paso no invalida nada: la estructura YA esta rota. Se deja de servir como
    invalidacion y se queda en `choch_level`, que es el mismo numero. Cerrar justo en el nivel no es pasarlo."""
    lado = {"HH_HL": 1, "LH_LL": -1}.get(det["state"] or "")
    nivel, cierre = det["invalidation_level"], det["close"]
    if lado and nivel and cierre and (cierre - nivel) * lado < 0:
        det["invalidation_level"] = det["distance_to_invalidation_pct"] = None
    return det


def con_motivo_del_nivel(campo: dict[str, Any], marco: str, horizontes: dict[str, Any]) -> dict[str, Any]:
    """El campo de la Mesa con el nivel estructural de su marco: si llega nulo, su motivo dice por que."""
    if campo["status"] == "nulo":
        campo["motivo"] = motivo_sin_invalidacion(marco, horizontes[marco])
    return campo


def motivo_sin_invalidacion(marco: str, det: dict[str, Any]) -> str:
    """Por que un horizonte no trae nivel de invalidacion, en una frase corta para la pantalla."""
    estado, nivel, cierre = det.get("state"), det.get("choch_level"), det.get("close")
    if estado in ("HH_HL", "LH_LL") and nivel and cierre:
        como, donde = ("alcista", "bajo") if estado == "HH_HL" else ("bajista", "sobre")
        return f"la estructura {como} de {marco} ya está rota: el último cierre, {cierre:,.2f}, está {donde} {nivel:,.2f}"
    if estado == "mixed":
        return f"la estructura de {marco} es mixta: no hay lado que invalidar"
    return f"sin barras de {marco} para medir la estructura"
