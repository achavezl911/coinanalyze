"""Lo que decide que una pantalla diga LONG o SHORT y donde deja de valer (PAN-1): las barras de varias sesiones, la
invalidacion que el precio ya cruzo, el voto del funding y el umbral del sesgo de fondo.

Vive aparte de app/scalp_logic.py porque aquel no puede crecer (K132). No lee la base: recibe filas y devuelve lecturas.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from app.metrics import optional_finite

# El score de fondo (-100..+100) toma lado al PASAR de aqui. Lo dice la nota de swing_score y la pagina lo copia de alli.
UMBRAL_SESGO = 15

# La tasa que se paga cuando nadie esta amontonado: 0.01 % cada 8 horas. fr_close y fr_avg vienen en esa misma unidad, puntos
# porcentuales por periodo de 8 h (app/carry.py). Se compara con seis decimales, los del proveedor: la media de 288
# marcas de 0.01 puede salir 0.010000000000000002.
FUNDING_BASE_PCT_8H = 0.01


VOTO_DE_PIVOTES = {"HH_HL": 1, "LH_LL": -1}


def barras_de_sesiones(filas: list[Any], n: int, ancla: int = 0) -> list[dict[str, Any]]:
    """Barras de n sesiones SEGUIDAS, de la mas vieja a la mas nueva: el maximo mas alto, el minimo mas bajo y el ultimo
    cierre. `dia` es la sesion con la que cierra.

    EL ANCLA ES FIJA: la barra de una sesion es su dia del calendario entre n, asi que no depende de cuantas filas haya
    ni de que dia se mire, y tres barras de 3 sesiones caben justas en una de 9. La ultima barra no cuenta hasta que
    acaba su ultima sesion. Una sesion que falta, o sin maximo, minimo o cierre medidos, deja a su barra sin existir y
    la serie EMPIEZA despues de ella: un pivote compara barras vecinas, y al otro lado del hueco no lo son.
    `ancla` corre el reparto esas sesiones; todas las lecturas van con 0 y solo `reparto_por_ancla` mira las otras.
    """
    sesiones: dict[date, tuple[float | None, ...]] = {
        fila["session_date"]: tuple(optional_finite(fila[k]) for k in ("price_high", "price_low", "price_close"))
        for fila in filas
    }
    if not sesiones:
        return []
    ultima = max(sesiones).toordinal() - ancla
    grupo = ultima // n
    if ultima != grupo * n + n - 1:  # a la ultima barra aun le quedan sesiones
        grupo -= 1
    barras: list[dict[str, Any]] = []
    while True:
        dias = [date.fromordinal(grupo * n + i + ancla) for i in range(n)]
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


def reparto_por_ancla(filas: list[Any], n: int, mide: Callable[[list[dict[str, Any]]], dict[str, Any]]) -> str:
    """Que estado sale en cada uno de los n repartos posibles de las sesiones en barras de n, el que se sirve primero.

    El ancla fija es una eleccion: el 2026-12-24 las tres monedas estaban mixtas en 3d con dos de los tres repartos y
    bajistas con el otro, y eso cambiaba el lado de Largo plazo en ETH y no en BTC. La pagina lo dice con esta frase.
    """
    estados = [mide(barras_de_sesiones(filas, n, ancla))["state"] or "sin dato" for ancla in range(n)]
    cuenta = ", ".join(f"{estado} {estados.count(estado)} de {n}" for estado in dict.fromkeys(estados))
    return f"Reparto de {n}d segun la sesion en que empiecen sus barras: {cuenta}."


def cierre_de_la_ultima(filas_desc: list[Any]) -> float | None:
    """El cierre de la ultima sesion, este o no acabada su barra: es contra lo que se juzgan los niveles."""
    return optional_finite(filas_desc[0]["price_close"]) if filas_desc else None


def esta_rota(det: dict[str, Any]) -> bool:
    """El ultimo cierre ya paso el nivel que sostenia la estructura. Cerrar justo en el nivel no es pasarlo."""
    lado, nivel, cierre = VOTO_DE_PIVOTES.get(det.get("state") or ""), det.get("choch_level"), det.get("close")
    return bool(lado and nivel and cierre and (cierre - nivel) * lado < 0)


def quita_la_cruzada(det: dict[str, Any]) -> dict[str, Any]:
    """Un nivel que el ultimo cierre ya paso no invalida nada: la estructura YA esta rota. Se deja de servir como
    invalidacion y se queda en `choch_level`, que es el mismo numero."""
    if esta_rota(det):
        det["invalidation_level"] = det["distance_to_invalidation_pct"] = None
    return det


def voto_estructura(det: dict[str, Any] | None) -> int | None:
    """Lo que vota un marco en el balance de fondo: +1 alcista, -1 bajista, 0 mixta o ROTA, None sin medir (PAN1-N2).
    Rota cuenta como medida y sin lado: como ausencia, el otro marco se quedaria con el peso de los dos."""
    if not det or det.get("state") is None:
        return None
    if det["state"] not in VOTO_DE_PIVOTES or esta_rota(det):
        return 0
    return VOTO_DE_PIVOTES[det["state"]]


def por_que_estructura(horizontes: dict[str, Any]) -> str:
    """El porque del componente. Si un marco esta rota empieza por ahi («1d rota, no vota: ...»): la pagina lo lee."""
    regla = "Maximos/minimos ascendentes (HH/HL)=alcista; descendentes (LH/LL)=bajista"
    rotas = [marco for marco in ("1d", "3d") if esta_rota(horizontes.get(marco) or {})]
    if not rotas:
        return regla
    motivos = "; ".join(motivo_sin_invalidacion(marco, horizontes[marco]) for marco in rotas)
    return f"{' y '.join(rotas)} {'rota, no vota' if len(rotas) == 1 else 'rotas, no votan'}: {motivos}. {regla}"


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


def voto_funding(metrica: dict[str, Any] | None) -> tuple[int, str, str]:
    """(voto, estado, por que) del funding en el balance de fondo, con la media de la ultima sesion y su percentil.

    Estar en lo alto de su propia historia no es estar amontonado: con el maximo del mes en la tasa base, una media por
    DEBAJO de ella salia en el percentil 80 y votaba SHORT. Vota SHORT si ademas pasa de la tasa base; y «negativo» se
    dice solo de un numero negativo.
    """
    percentil = optional_finite((metrica or {}).get("percentile"))
    tasa = optional_finite((metrica or {}).get("value"))
    if percentil is None or tasa is None:
        return 0, "unavailable", "Sin funding medido en la última sesión"
    cifra = f"{tasa:.6f}".rstrip("0").rstrip(".")
    lectura = f"Funding medio de la última sesión {cifra} % cada 8 h, percentil {percentil:g} de sus sesiones"
    if percentil >= 80:
        if round(tasa, 6) > FUNDING_BASE_PCT_8H:
            return -1, "signal", f"{lectura}: alto y sobre la tasa base ({FUNDING_BASE_PCT_8H} %), longs amontonados"
        return 0, "neutral", f"{lectura}: alto para él, pero no pasa de la tasa base ({FUNDING_BASE_PCT_8H} %); no vota"
    if percentil <= 20:
        signo = "negativo, los shorts pagan" if tasa < 0 else "bajo, sin ser negativo"
        return 1, "signal", f"{lectura}: {signo}; espacio para subir"
    return 0, "neutral", f"{lectura}: en su zona normal; no vota"


def lectura_funding(tasa: float | None, media_8h: float | None) -> str | None:
    """Quien paga ahora. Pagar la tasa base o menos no es un sesgo. None sin tasa, o sin una sola en su periodo de 8 h."""
    if tasa is None or media_8h is None:
        return None
    if tasa > 0:
        return ("longs pagan (sesgo largo apalancado)" if round(tasa, 6) > FUNDING_BASE_PCT_8H
                else f"longs pagan la tasa base ({FUNDING_BASE_PCT_8H} %) o menos: sin sesgo")
    return "shorts pagan (sesgo corto)" if tasa < 0 else "neutro"
