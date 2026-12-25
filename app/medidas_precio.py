"""Medidas de precio y volumen sacadas de velas cerradas (MOT-1): rango verdadero, ATR, compresion, volatilidad realizada, perfil de
volumen y cuadrante de precio e interes abierto. Aqui no se lee la base: entran listas y salen cifras.

LA REGLA ES UNA: una cifra sale de barras SEGUIDAS y SUFICIENTES, o no sale (None). Un cero medido es un cero y se publica; lo que
falta no es un cero, ni una vara fija, ni un «no». Cada definicion, y por que es esa:

- Rango verdadero: necesita el cierre de la barra ANTERIOR. Si entre las dos falta una, el rango mediria dos periodos con la etiqueta
  de uno: no hay rango. Tampoco si a la barra le faltan minutos por dentro (`src_rows`, con la cobertura de la casa).
- ATR(n): la media de los n ultimos rangos, que piden n + 1 barras seguidas. Con menos no es un ATR(n).
- Compresion ATR(5)/ATR(20) y expansion (ultimo rango > 1,5 veces la base de 20): piden los 20. Sin base no hay compresion, y
  «no se expande» es una afirmacion que tampoco se puede hacer.
- Volatilidad realizada: desviacion tipica de los retornos logaritmicos de 1 min por la raiz de los minutos de un ano. Esa raiz solo
  vale si cada retorno dura un minuto: entran los pares de cierres separados 60 s justos, y hacen falta los de la ventana con la
  cobertura de la casa (COBERTURA_MINIMA, 98 %).
- Perfil: 50 cubos entre el cierre menor y el mayor. POC, HVN y LVN son cubos con volumen. El area de valor crece desde el POC hacia
  el vecino con mas volumen hasta el 70 %, como la de app/delta_profile.py (es esa misma funcion) y la de app/orderflow_lectura.py. Hasta
  MOT-1 se cogian los cubos por tamano sin mirar donde estaban y se daba el mayor y el menor: en 45 dias de BTC, ETH y SOL ese tramo
  encerraba el 91 % del volumen (mediana), con el rotulo del 70 %.
- Cuadrante: el signo de cada pata es el de la cifra que se publica, con sus tres decimales.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from app.metrics import COBERTURA_MINIMA, cobertura_suficiente

# Fracción del volumen total que define el área de valor. 70% es la convención del perfil.
VALUE_AREA_SHARE = 0.70
N_ATR = 14
N_COMPRESION, N_BASE = 5, 20
EXPANSION = 1.5
MINUTOS_ANO = 525_600.0
DECIMALES_PCT = 3  # los de oi_change_pct y price_change_pct


def _numero(valor: object) -> float | None:
    if valor is None:
        return None
    numero = float(valor)  # type: ignore[arg-type]
    return numero if math.isfinite(numero) else None


def _inicio(barra: Mapping[str, Any]) -> float:
    """El inicio de la barra en segundos: `bucket` (fecha) en las remuestreadas, `ts` (segundos) en las de la confirmacion."""
    cuando = barra["bucket"] if "bucket" in barra else barra["ts"]
    return cuando.timestamp() if isinstance(cuando, datetime) else float(cuando)


def _entera(barra: Mapping[str, Any], secs: int) -> bool:
    """Con sus velas de 1 min dentro. Las barras que no traen la cuenta (las de la confirmacion) no se juzgan aqui."""
    return "src_rows" not in barra or cobertura_suficiente(barra["src_rows"], secs / 60)


def rangos_verdaderos(barras: list, secs: int) -> list[float | None]:
    """Uno por barra desde la segunda. None si le falta una cifra o si la anterior no es la de `secs` segundos antes."""
    rangos: list[float | None] = []
    for antes, barra in zip(barras, barras[1:], strict=False):
        alto, bajo, cierre = _numero(barra["high"]), _numero(barra["low"]), _numero(antes["close"])
        seguidas = _inicio(barra) - _inicio(antes) == secs and _entera(barra, secs)
        if alto is None or bajo is None or cierre is None or not seguidas:
            rangos.append(None)
        else:
            rangos.append(max(alto - bajo, abs(alto - cierre), abs(bajo - cierre)))
    return rangos


def _media(rangos: list[float | None], n: int) -> float | None:
    """La media de los n ultimos, si estan los n."""
    cola = [r for r in rangos[-n:] if r is not None]
    return sum(cola) / n if len(cola) == n else None


def atr(barras: list, secs: int, n: int = N_ATR) -> float | None:
    return _media(rangos_verdaderos(barras, secs), n)


def compresion(barras: list, secs: int) -> tuple[float | None, bool | None]:
    """(ATR(5) / ATR(20), ¿el ultimo rango pasa de 1,5 veces el ATR(20)?). Sin los 20 rangos, o si ninguno se movio, ninguna de las dos."""
    rangos = rangos_verdaderos(barras, secs)
    reciente, base = _media(rangos, N_COMPRESION), _media(rangos, N_BASE)
    if reciente is None or not base:
        return None, None
    return round(reciente / base, 3), rangos[-1] > EXPANSION * base  # type: ignore[operator]


def vol_realizada(cierres: Mapping[int, float], fin: int, minutos: int) -> tuple[float | None, int]:
    """La volatilidad anualizada (%) de los `minutos` que acaban en `fin`, y cuantos retornos tuvo. `cierres` va por el minuto (segundos
    epoch / 60) en que EMPIEZA cada vela y `fin` es el que sigue a la ultima que cuenta: el ultimo retorno acaba en la vela fin - 1."""
    retornos = []
    for m in range(fin - minutos, fin):
        antes, ahora = cierres.get(m - 1), cierres.get(m)
        if antes and ahora:
            retornos.append(math.log(ahora / antes))
    n = len(retornos)
    if n < 2 or not cobertura_suficiente(n, minutos):
        return None, n
    media = sum(retornos) / n
    return math.sqrt(sum((r - media) ** 2 for r in retornos) / (n - 1)) * math.sqrt(MINUTOS_ANO) * 100.0, n


def falta_vol(n: int, minutos: int) -> str:
    return f"{n} de {minutos} retornos de 1 min seguidos; hacen falta {math.ceil(COBERTURA_MINIMA * minutos)}"


_CUADRANTES = {
    (1, 1): "OI y precio suben: creacion de posiciones, iniciativa compradora probable",
    (1, -1): "precio sube, OI baja: cierre de shorts (short covering), rally de menor calidad",
    (-1, 1): "precio baja, OI sube: creacion de posiciones, iniciativa vendedora probable",
    (-1, -1): "precio y OI bajan: cierre / liquidacion de longs (desapalancamiento)",
    (1, 0): "precio sube, OI sin cambio: los contratos cambian de manos, sin lectura de posiciones",
    (-1, 0): "precio baja, OI sin cambio: los contratos cambian de manos, sin lectura de posiciones",
    (0, 1): "precio sin cambio, OI sube: entran contratos y el precio no dice de que lado",
    (0, -1): "precio sin cambio, OI baja: salen contratos y el precio no dice de que lado",
    (0, 0): "precio sin cambio, OI sin cambio: sin lectura de posiciones",
}


def signo_publicado(cambio: float) -> int:
    """El signo de la cifra como se publica: lo que sale 0,000 no sube ni baja."""
    visto = round(cambio, DECIMALES_PCT)
    return (visto > 0) - (visto < 0)


def cuadrante_oi(px_chg: float | None, oi_chg: float | None) -> str | None:
    """Interpretacion probable (no certeza: cada contrato nuevo tiene un long y un short). Sin una pata, None."""
    if px_chg is None or oi_chg is None:
        return None
    return _CUADRANTES[signo_publicado(px_chg), signo_publicado(oi_chg)]


def value_area(rows: list[dict[str, Any]], poc_index: int) -> tuple[float, float]:
    """Crece desde el POC hacia el vecino con más volumen hasta cubrir el 70%.

    Es el procedimiento clásico: el área de valor no es simétrica porque el mercado tampoco lo
    es, y partirla por la mitad inventaría un equilibrio que no existe.
    """
    total = sum(row["volume_usd"] for row in rows)
    if total <= 0:
        return rows[poc_index]["price"], rows[poc_index]["price"]
    low_index = high_index = poc_index
    covered = rows[poc_index]["volume_usd"]
    while covered < total * VALUE_AREA_SHARE and (low_index > 0 or high_index < len(rows) - 1):
        below = rows[low_index - 1]["volume_usd"] if low_index > 0 else -1.0
        above = rows[high_index + 1]["volume_usd"] if high_index < len(rows) - 1 else -1.0
        if above >= below:
            high_index += 1
            covered += rows[high_index]["volume_usd"]
        else:
            low_index -= 1
            covered += rows[low_index]["volume_usd"]
    return rows[low_index]["price"], rows[high_index]["price"]


def perfil(precios: list, volumenes: list, nb: int = 50) -> dict[str, Any] | None:
    """POC, area de valor y nodos. HVN: hasta tres cubos, los de mas volumen. LVN: hasta tres de los demas, los de menos. Un cubo sin
    volumen no es un nodo de ninguna clase, y ninguno es de las dos. A igual volumen, el de precio mas bajo."""
    limpio = [(p, v) for p, v in zip(precios, volumenes, strict=True) if p is not None and v]
    if len(limpio) < 5:
        return None
    bajo, alto = min(p for p, _ in limpio), max(p for p, _ in limpio)
    ancho = (alto - bajo) / nb
    if ancho <= 0:  # todo al mismo precio: un nivel, que es el POC y toda el area
        nivel = round(bajo, 2)
        return {"poc": nivel, "vah": nivel, "val": nivel, "hvn": [nivel], "lvn": []}
    cubos = [0.0] * nb
    for p, v in limpio:
        cubos[min(nb - 1, int((p - bajo) / ancho))] += v
    filas = [{"price": round(bajo + (i + 0.5) * ancho, 2), "volume_usd": v} for i, v in enumerate(cubos) if v > 0]
    orden = sorted(range(len(filas)), key=lambda i: (-filas[i]["volume_usd"], i))
    val, vah = value_area(filas, orden[0])
    return {
        "poc": filas[orden[0]]["price"],
        "vah": vah,
        "val": val,
        "hvn": [filas[i]["price"] for i in orden[:3]],
        "lvn": [filas[i]["price"] for i in sorted(orden[3:], key=lambda i: (filas[i]["volume_usd"], i))[:3]],
    }
