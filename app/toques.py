"""M2 · OBJETIVO ANTES QUE STOP: que paso en las ventanas pasadas con esas mismas distancias.

De las ventanas pasadas de una moneda, un lado y un plazo, con el objetivo y el stop a la misma distancia medida en
movimientos normales (sigma del plazo), en cuantas llego antes el objetivo, en cuantas el stop y en cuantas ninguno. Es
una frecuencia del pasado, no un pronostico, y va SIN CALIBRAR mientras no se compruebe con datos nuevos.

  carga     la tabla congelada config/volatilidad/toques-1.json (la hace scripts/toques_tabla.py, byte a byte)
  mide      moneda, lado, entrada, objetivo, stop, plazo y sigma -> las celdas usadas y sus frecuencias, en los dos
            periodos por separado. Lo que no se puede medir es «sin dato» con su motivo: nunca se extrapola

Puro y solo con la biblioteca estandar: no lee el reloj, la red ni la base. La sigma la calcula otro y entra como dato.

LA DISTANCIA es |ln(precio / entrada)| / sigma del plazo. La tabla tiene unos pasos fijos; una distancia que cae entre dos
se reparte entre los dos vecinos segun su logaritmo (hasta cuatro celdas: dos del objetivo por dos del stop). Todas las
celdas de un bloque cuentan las MISMAS ventanas, asi que el reparto no mezcla muestras. Lo que se equivoca esa regla se
midio recalculando 500 casos al azar y va en cada respuesta (regla.error).

EL COSTE compara la frecuencia de objetivo medida con la que habria dejado la media en cero tras la comision. Las ventanas
que vencen sin tocar nada cuentan, a su cierre: dejarlas fuera castiga al objetivo mas lejano que el stop, porque las que
vencen son las que aun iban de camino. Si ninguna venciera seria (stop + comision) / (objetivo + stop), la de
app/anatomia.py empate(), que se da al lado.
"""

from __future__ import annotations

import copy
import json
import math
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

RUTA = Path(__file__).resolve().parents[1] / "config" / "volatilidad" / "toques-1.json"
ESTADO = "SIN CALIBRAR"
LADOS = {"largo": 1, "corto": -1}
SALIDAS = ("objetivo", "stop", "ninguno")
# Las columnas de una celda: cuentas y, en diezmilesimas, los intervalos y el saldo: la media del resultado de todas sus
# ventanas (el objetivo, el stop o el cierre del plazo) entre la suma de las dos distancias, sin comision.
COLUMNAS = ("objetivo", "stop", "mismo_minuto", "objetivo_li", "objetivo_ls", "stop_li", "stop_ls",
            "ninguno_li", "ninguno_ls", "saldo", "saldo_li", "saldo_ls")
SIGMA_EDAD_MAX = timedelta(hours=24)   # la tabla uso siempre la prevision diaria de menos de un dia antes
MISMO_PASO = 1e-9                      # a esta distancia relativa de un paso, es ese paso (ruido de flotante)
UN_DIA_H = 24



# ---------------------------------------------------------------- la tabla
def prepara(cruda: dict) -> dict:
    """La tabla leida, con sus bloques por (moneda, lado, plazo, periodo). Lanza ValueError si no es la que se espera."""
    pasos = cruda["rejilla_sigma"]
    if tuple(cruda["columnas"]) != COLUMNAS:
        raise ValueError("columnas de celda distintas de las que lee app/toques.py")
    if cruda["estado"] != ESTADO:
        raise ValueError(f"la tabla dice «{cruda['estado']}» y no {ESTADO}")
    if len(pasos) < 2 or any(b <= a for a, b in zip([0, *pasos], pasos, strict=False)):
        raise ValueError("los pasos de la rejilla no crecen")
    bloques = {}
    for b in cruda["bloques"]:
        clave = (b["moneda"], b["lado"], b["horizonte_h"], b["periodo"])
        if clave in bloques:
            raise ValueError(f"bloque repetido: {clave}")
        if len(b["celdas"]) != len(pasos) or any(len(fila) != len(pasos) for fila in b["celdas"]):
            raise ValueError(f"bloque sin todas sus celdas: {clave}")
        if any(len(c) != len(COLUMNAS) or c[0] + c[1] > b["n"] for fila in b["celdas"] for c in fila):
            raise ValueError(f"celda con cuentas imposibles: {clave}")
        bloques[clave] = b
    esperados = {(m, lado, h, p["id"]) for m in cruda["monedas"] for lado in LADOS for h in cruda["horizontes_h"]
                 for p in cruda["periodos"]}
    if set(bloques) != esperados or len(cruda["periodos"]) != 2:
        raise ValueError("faltan o sobran bloques")
    return {**cruda, "bloques": bloques}


@lru_cache(maxsize=2)
def carga(ruta: Path = RUTA) -> dict:
    """La tabla del release. Si no esta o no es la esperada, {"disponible": False, "motivo": ...}: no hay otra de repuesto."""
    try:
        return {**prepara(json.loads(Path(ruta).read_text(encoding="utf-8"))), "disponible": True, "motivo": None}
    except (OSError, ValueError, KeyError, TypeError) as e:
        return {"disponible": False, "motivo": f"la tabla {Path(ruta).name} no se puede usar: {e}"}


# ---------------------------------------------------------------- una distancia
def _numero(x) -> float | None:
    if isinstance(x, bool) or x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def vecinos(d: float, pasos: list[float]) -> list[tuple[int, float]]:
    """[(indice, peso)] de los pasos que rodean a `d`, con pesos por su logaritmo. Vacio si `d` cae fuera de la rejilla."""
    for i, paso in enumerate(pasos):
        if abs(d - paso) <= MISMO_PASO * paso:
            return [(i, 1.0)]
        if d < paso:
            if i == 0:
                return []
            peso = math.log(d / pasos[i - 1]) / math.log(paso / pasos[i - 1])
            return [(i - 1, 1.0 - peso), (i, peso)]
    return []


def _mezcla(celdas: list[tuple[float, list]], n: int) -> dict:
    """Frecuencias e intervalos de unas celdas con su peso. Una celda con 0 casos, o con todos, no tiene margen: el
    remuestreo de meses le daria anchura cero, que no es certeza."""
    sale = {}
    cuenta = {"objetivo": lambda c: c[0], "stop": lambda c: c[1], "ninguno": lambda c: n - c[0] - c[1]}
    for k, nombre in enumerate(SALIDAS):
        casos = [cuenta[nombre](c) for _, c in celdas]
        dato = {"valor": round(sum(p * x for (p, _), x in zip(celdas, casos, strict=True)) / n, 4), "ic95": None, "motivo": None}
        if any(x in (0, n) for x in casos):
            dato["motivo"] = "margen sin dato: en una de las celdas usadas no pasó ninguna vez, o pasó siempre"
        else:
            dato["ic95"] = [round(sum(p * c[3 + 2 * k + j] for p, c in celdas) / 1e4, 4) for j in (0, 1)]
        sale[nombre] = dato
    return sale


def _coste(comision_pb, objetivo_pb: float, stop_pb: float, celdas: list[tuple[float, list]], b: dict, objetivo: dict) -> dict:
    """La frecuencia de objetivo que habria dejado en cero la media de esas ventanas, y lo que la medida se aparta de ella.
    Con x, y, z las tres frecuencias, T y S las distancias, m la media del cierre de las que vencen y c la comision, la
    media neta es x T - y S + z m - c. Con z como fue, se anula en x* = ((1 - z) S - z m + c) / (T + S), y x - x* es
    esa media neta entre T + S: por eso la tabla guarda el `saldo` ya dividido. Si ninguna venciera, x* = (S + c) / (T + S)."""
    c = _numero(comision_pb)
    base = {"comision_pb": c, "objetivo_pb": round(objetivo_pb, 2), "stop_pb": round(stop_pb, 2), "frecuencia_empate": None,
            "medida": None, "diferencia": None, "si_ninguna_venciera": None, "motivo": None, "n": b["n"], "n_efectivo": b["n_efectivo"],
            "regla": "frecuencia de objetivo con la que la media de esas ventanas queda en cero tras la comisión; las que no "
                     "tocan nada se valoran al último precio del plazo. Solo comisión, sin diferencial, deslizamiento ni funding"}
    if c is None or c < 0:
        return base | {"comision_pb": None, "motivo": "sin dato: falta la comisión de ida y vuelta en puntos básicos"}
    pesa = c / (objetivo_pb + stop_pb)
    saldo, li, ls = (sum(p * cel[k] for p, cel in celdas) / 1e4 - pesa for k in (9, 10, 11))
    empate = sum(p * cel[0] for p, cel in celdas) / b["n"] - saldo
    return base | {
        "frecuencia_empate": round(empate, 4), "medida": objetivo, "diferencia": {"valor": round(saldo, 4), "ic95": [round(li, 4), round(ls, 4)]},
        "si_ninguna_venciera": round((stop_pb + c) / (objetivo_pb + stop_pb), 4),
        "motivo": None if 0 <= empate <= 1 else "la frecuencia de empate cae fuera de 0 a 1: ninguna deja la media en cero"}


def _pct(x: float) -> str:
    return f"{100 * x:.1f}".replace(".", ",")


def _sigmas(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


# ---------------------------------------------------------------- la respuesta
def mide(moneda: str, lado: str, entrada, objetivo, stop, horizonte_h: int, sigma: dict | None, momento: datetime,
         comision_pb=None, tabla: dict | None = None) -> dict:
    """Las frecuencias pasadas de esas distancias. `sigma` = {"valor", "horizonte_h", "hora", "version"}: valor en tanto por
    uno (0.023 = 2,3 %), del mismo plazo o de 1 dia si el plazo es de 4 u 8 h (se lleva con la raiz del tiempo, como en la
    tabla); hora = el cierre del ultimo dato que usa. `momento` = cuando se pregunta: una sigma posterior no vale.
    `comision_pb` = ida y vuelta, en puntos basicos sobre la entrada (la del dueno son 11: app/bot/calc.py TAKER, por lado)."""
    tabla = carga() if tabla is None else tabla
    base = {"disponible": False, "estado": ESTADO, "motivo": None, "moneda": moneda, "lado": lado, "horizonte_h": horizonte_h,
            "entrada": entrada, "objetivo": objetivo, "stop": stop, "sigma": sigma, "tabla": tabla.get("version")}

    def nada(motivo: str) -> dict:
        return base | {"motivo": f"sin dato: {motivo}"}

    if not tabla.get("disponible", True):
        return nada(tabla["motivo"])
    if moneda not in tabla["monedas"]:
        return nada(f"la tabla solo mide {', '.join(tabla['monedas'])}")
    if not isinstance(lado, str) or lado not in LADOS:
        return nada("el lado tiene que ser largo o corto")
    if type(horizonte_h) is not int or horizonte_h not in tabla["horizontes_h"]:
        return nada(f"la tabla solo mide plazos de {', '.join(str(h) for h in tabla['horizontes_h'])} horas")
    e, o, s = _numero(entrada), _numero(objetivo), _numero(stop)
    for nombre, v in (("la entrada", e), ("el objetivo", o), ("el stop", s)):
        if v is None or v <= 0:
            return nada(f"falta {nombre} o no es un precio")
    signo = LADOS[lado]
    for nombre, recorrido in (("el objetivo", signo * (o - e)), ("el stop", signo * (e - s))):
        if recorrido == 0:
            return nada(f"{nombre} es igual a la entrada")
        if recorrido < 0:
            return nada(f"{nombre} está en el lado contrario de la entrada para un {lado}")
    # la sigma
    if not isinstance(sigma, dict) or _numero(sigma.get("valor")) is None or _numero(sigma.get("valor")) <= 0:
        return nada("no hay σ para medir las distancias")
    if not sigma.get("version"):
        return nada("la σ no dice su versión")
    hora, hs = sigma.get("hora"), sigma.get("horizonte_h")
    if not isinstance(hora, datetime) or hora.tzinfo is None or not isinstance(momento, datetime) or momento.tzinfo is None:
        return nada("la σ o la consulta no dicen su hora con zona horaria")
    if hora > momento:
        return nada("la σ es posterior a la consulta")
    if momento - hora > SIGMA_EDAD_MAX:
        return nada("la σ tiene más de 24 horas; la tabla se hizo con la del último día")
    if hs == horizonte_h:
        sg, llevada = float(sigma["valor"]), None
    elif hs == UN_DIA_H and horizonte_h < UN_DIA_H:
        sg, llevada = float(sigma["valor"]) * math.sqrt(horizonte_h / UN_DIA_H), "de 1 día al plazo con la raíz del tiempo"
    else:
        return nada(f"la σ es de {hs} horas y el plazo de {horizonte_h}" if hs else "la σ no dice de qué plazo es")
    bloques = [tabla["bloques"][moneda, lado, horizonte_h, p["id"]] for p in tabla["periodos"]]
    menor, mayor = min(b["sigma_min"] for b in bloques), max(b["sigma_max"] for b in bloques)
    if not menor / 2 <= sg <= mayor * 2:
        return nada(f"una σ de {_pct(sg)} % a {horizonte_h} horas no se parece a ninguna de la tabla ({_pct(menor)} a "
                    f"{_pct(mayor)} %): tiene que ir en tanto por uno")
    d_obj, d_stop = abs(math.log(o / e)) / sg, abs(math.log(s / e)) / sg
    pasos = tabla["rejilla_sigma"]
    ejes = []
    for nombre, d in (("el objetivo", d_obj), ("el stop", d_stop)):
        eje = vecinos(d, pasos)
        if not eje:
            return nada(f"{nombre} está a {_sigmas(d)} σ y la tabla va de {_sigmas(pasos[0])} a {_sigmas(pasos[-1])}")
        ejes.append(eje)
    # los dos periodos, siempre los dos
    periodos, frases = [], []
    for p, b in zip(tabla["periodos"], bloques, strict=True):
        usadas = [(pi * pj, i, j) for i, pi in ejes[0] for j, pj in ejes[1]]
        celdas = [(peso, b["celdas"][i][j]) for peso, i, j in usadas]
        frec = _mezcla(celdas, b["n"])
        periodos.append({
            "periodo": p["id"], "desde": p["desde"], "hasta": p["hasta"], "primera_ventana": b["primera"],
            "ultima_ventana": b["ultima"], "n": b["n"], "n_efectivo": b["n_efectivo"], "meses": b["meses"],
            "frecuencias": frec,
            "celdas": [{"objetivo_sigma": pasos[i], "stop_sigma": pasos[j], "peso": round(peso, 4), "objetivo": c[0],
                        "stop": c[1], "mismo_minuto": c[2], "ninguno": b["n"] - c[0] - c[1]}
                       for (peso, i, j), (_, c) in zip(usadas, celdas, strict=True)],
            "coste": _coste(comision_pb, abs(o / e - 1) * 1e4, abs(s / e - 1) * 1e4, celdas, b, frec["objetivo"])})
        frases.append(
            f"De {b['n']} ventanas pasadas entre el {b['primera'][:10]} y el {b['ultima'][:10]} ({b['n_efectivo']} sin "
            f"solaparse), con el objetivo a "
            f"{_sigmas(d_obj)} y el stop a {_sigmas(d_stop)} movimientos normales, el objetivo llegó antes en el "
            f"{_pct(frec['objetivo']['valor'])} %, el stop en el {_pct(frec['stop']['valor'])} % y ninguno en el "
            f"{_pct(frec['ninguno']['valor'])} %.")
    return base | {
        "disponible": True,
        "sigma": sigma | {"usada": sg, "llevada": llevada, "de_la_tabla": tabla["sigma"]["version"]},
        "distancias": {"objetivo_sigma": round(d_obj, 4), "stop_sigma": round(d_stop, 4)},
        "periodos": periodos,
        "regla": {"entre_pasos": "reparto entre los dos pasos vecinos por logaritmo de la distancia",
                  "error": copy.deepcopy(tabla["error_regla"][str(horizonte_h)])},
        "texto": f"{ESTADO}. {' '.join(frases)} Es lo que pasó, no un pronóstico.",
        "fuente": tabla["fuente"]["texto"], "datos_hasta": tabla["fuente"]["hasta"]}


# ---------------------------------------------------------------- cuantas ventanas hay de verdad
def sin_solape(inicios: list, dura) -> int:
    """Cuantas ventanas de esa duracion caben sin pisarse entre las que empiezan en `inicios`: el n efectivo."""
    n, libre = 0, None
    for t in sorted(inicios):
        if libre is None or t >= libre:
            n, libre = n + 1, t + dura
    return n
