"""M2 · OBJETIVO ANTES QUE STOP: que paso en las ventanas pasadas con esas mismas distancias.

De las ventanas pasadas de una moneda, un lado y un plazo, con el objetivo y el stop a la misma distancia medida en
movimientos normales (sigma del plazo), en cuantas llego antes el objetivo, en cuantas el stop y en cuantas ninguno. Es
una frecuencia del pasado, no un pronostico, y va SIN CALIBRAR hasta que la nota preregistrada (scripts/toques_nota.py) la
compruebe con datos nuevos: por plazo y solo para los stops que mira (BANDAS). A 216 horas no se podra comprobar (NO_COMPROBABLES), y lo
que la nota no ve va dicho en cada respuesta (NO_VE).

  carga     la tabla congelada config/volatilidad/toques-3.json (la hace scripts/toques_tabla.py, byte a byte). Solo vale
            la que tiene la huella SHA256 de aqui, que la pone scripts/toques_cierra.py
  mide      moneda, lado, entrada, objetivo, stop, plazo y sigma -> las celdas usadas y sus frecuencias, en los dos
            periodos por separado. Lo que no se puede medir es «sin dato» con su motivo: nunca se extrapola

Solo con la biblioteca estandar: no lee la hora, la red ni la base (carga() mira un contador para no reintentar una lectura
fallida mas de una vez por minuto). La sigma la calcula otro y entra como dato.

LA DISTANCIA es |ln(precio / entrada)| / sigma del plazo. La tabla tiene unos pasos fijos; una distancia que cae entre dos
se reparte entre los dos vecinos segun su logaritmo (hasta cuatro celdas: dos del objetivo por dos del stop). Todas las
celdas de un bloque cuentan las MISMAS ventanas, asi que el reparto no mezcla muestras. Lo que se equivoca esa regla se
midio recalculando 1.000 casos al azar y va en cada respuesta (regla.error), aparte con el objetivo a mas de 4 sigmas.

EL MARGEN del 95 % remuestrea meses enteros y ensancha cada mitad segun cuantos hay y segun el plazo y la cifra, porque los
errores de la sigma duran mas de un mes (scripts/toques_tabla.py, ensanches). Lo que cubre se midio con dos paseos sin
deriva y va en cada respuesta la menor de las dos (periodos[].margen). No se da con pocos casos (CASOS_MINIMOS) ni en la
cifra y el plazo en que, en la propia cinta, el de un solo ano no contiene la media de todos (UN_ANO_MINIMO_PCT).

EL COSTE compara la frecuencia de objetivo medida con la que habria dejado la media en cero tras la comision. Las ventanas
que vencen sin tocar nada cuentan, a su cierre: dejarlas fuera castiga al objetivo mas lejano que el stop, porque las que
vencen son las que aun iban de camino. Si ninguna venciera seria (stop + comision) / (objetivo + stop), la de
app/anatomia.py empate(), que se da al lado.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

VERSION = "toques-3"
RUTA = Path(__file__).resolve().parents[1] / "config" / "volatilidad" / f"{VERSION}.json"
SHA256 = "37e25aa2cab3fe4478e3d6672a0ea79d4f3774b30c43f8d84af2f743c6487557"   # la tabla con la que se probo este codigo: cualquier otra es «sin dato»
REINTENTO_S = 60                       # una lectura fallida se repite, como mucho, una vez por minuto
ESTADO = "SIN CALIBRAR"
PASADA = "PASÓ LA NOTA"
# La etiqueta es de un plazo Y una banda de stops: del menor al mayor de los que puntuo la nota a ese plazo y pasaron, en
# logaritmo del precio (scripts/toques_nota.py los dice al leer). Que un plazo pase no levanta la de otro, y fuera de la banda
# sigue SIN CALIBRAR. Cambiar una es otra PR, con su lectura.
BANDAS: dict[int, tuple[float, float] | None] = {4: None, 8: None, 24: None, 72: None, 216: None}
# A estos plazos la nota no se lee: con los anos que hay hasta su limite no distingue una tabla que acierta de una que no
NO_COMPROBABLES = (216,)
NO_VE = "Una tabla equivocada en 5 puntos solo en SOL pasaría la nota entre 14 y 34 de cada 100 veces."
NO_LLEGA = {72: " A 72 horas, una tabla que acierta se queda SIN CALIBRAR hasta una de cada cuatro veces."}
# Las dos coberturas de periodos[].margen se leen como una tasa de aciertos si no se dice de que son
DEL_MARGEN = ("cobertura_medida_pct y un_ano_contiene_la_media_pct son del margen y no del objetivo: cuántos márgenes de cada 100 contienen la "
              "frecuencia que tienen que contener, no cuántas veces se llega al objetivo")
LADOS = {"largo": 1, "corto": -1}
SALIDAS = ("objetivo", "stop", "ninguno")
# Las columnas de una celda: cuentas y, en diezmilesimas, los intervalos y el saldo: la media del resultado de todas sus
# ventanas (el objetivo, el stop o el cierre del plazo) entre la suma de las dos distancias, sin comision.
COLUMNAS = ("objetivo", "stop", "mismo_minuto", "objetivo_li", "objetivo_ls", "stop_li", "stop_ls",
            "ninguno_li", "ninguno_ls", "saldo", "saldo_li", "saldo_ls")
SIGMA_EDAD_MAX = timedelta(hours=24)   # la tabla uso siempre la prevision diaria de menos de un dia antes
MISMO_PASO = 1e-9                      # a esta distancia relativa de un paso, es ese paso (ruido de flotante)
UN_DIA_H = 24
PARTES = (("hasta_4", 4.0), ("de_4_a_8", 8.0))   # el error del reparto se midio aparte segun lo lejos que este el objetivo
# Un margen se da solo si esa salida paso, y dejo de pasar, al menos estas veces entre las ventanas que no se solapan: su
# cuenta x n_efectivo / n, en cada celda usada. El de la diferencia con el empate lo pide a la vez del objetivo y del stop.
CASOS_MINIMOS = 5
UN_ANO_MINIMO_PCT = 90
CIFRAS = (*SALIDAS, "diferencia")
REGLA_MARGEN = (f"margen sin dato si esa salida pasó, o dejó de pasar, menos de {CASOS_MINIMOS} veces entre las ventanas sin "
                "solaparse (cuenta x n_efectivo / n) en alguna celda usada, o si a ese plazo el margen hecho con un solo año de la cinta "
                f"contiene la media de todos los años menos del {UN_ANO_MINIMO_PCT} % de las veces")


# ---------------------------------------------------------------- la tabla
def prepara(cruda: dict) -> dict:
    """La tabla leida, con sus bloques por (moneda, lado, plazo, periodo). Lanza ValueError si no es la que se espera: lo que
    pasa por aqui tiene todo lo que mide() va a leer."""
    if not isinstance(cruda, dict):
        raise ValueError("no es una tabla")
    try:
        return _prepara(cruda)
    except (KeyError, IndexError, TypeError, AttributeError) as e:
        raise ValueError(f"le falta algo o no es de su tipo: {type(e).__name__} {e}") from e


def _prepara(cruda: dict) -> dict:
    ejes = [cruda["rejilla_sigma"][x] for x in ("objetivo", "stop")]
    if tuple(cruda["columnas"]) != COLUMNAS:
        raise ValueError("columnas de celda distintas de las que lee app/toques.py")
    if cruda["estado"] != ESTADO:
        raise ValueError(f"la tabla dice «{cruda['estado']}» y no {ESTADO}")
    if any(len(pasos) < 2 or any(b <= a for a, b in zip([0, *pasos], pasos, strict=False)) for pasos in ejes):
        raise ValueError("los pasos de la rejilla no crecen")
    if not all(cruda[a][b] for a, b in (("fuente", "texto"), ("fuente", "hasta"), ("sigma", "version"), ("margen", "texto"))):
        raise ValueError("no dice su fuente, su σ o su margen")
    if any(parte not in cruda["error_regla"][str(h)] for h in cruda["horizontes_h"] for parte, _ in PARTES) or not cruda["version"]:
        raise ValueError("no dice cuánto se equivoca la regla en cada plazo")
    bloques = {}
    for b in cruda["bloques"]:
        clave = (b["moneda"], b["lado"], b["horizonte_h"], b["periodo"])
        if clave in bloques:
            raise ValueError(f"bloque repetido: {clave}")
        if len(b["celdas"]) != len(ejes[0]) or any(len(fila) != len(ejes[1]) for fila in b["celdas"]):
            raise ValueError(f"bloque sin todas sus celdas: {clave}")
        if any(len(c) != len(COLUMNAS) or min(c[:3]) < 0 or c[0] + c[1] > b["n"] for fila in b["celdas"] for c in fila):
            raise ValueError(f"celda con cuentas imposibles: {clave}")
        if not (0 < b["n_efectivo"] <= b["n"] and b["meses"] > 1 and min(b["ensanche"][k] for k in CIFRAS) >= 1 and 0 < b["sigma_min"] <= b["sigma_max"]
                and b["primera"] <= b["ultima"]):
            raise ValueError(f"bloque sin su n, sus meses o su σ: {clave}")
        if not set(CIFRAS) <= set(cobertura(cruda, b["meses"], b["horizonte_h"])):
            raise ValueError(f"no dice lo que cubre el margen de {clave}")
        un_ano(cruda, b["horizonte_h"])
        bloques[clave] = b
    esperados = {(m, lado, h, p["id"]) for m in cruda["monedas"] for lado in LADOS for h in cruda["horizontes_h"]
                 for p in cruda["periodos"]}
    if set(bloques) != esperados or len(cruda["periodos"]) != 2 or not all(p["desde"] < p["hasta"] for p in cruda["periodos"]):
        raise ValueError("faltan o sobran bloques")
    return {**cruda, "bloques": bloques}


def cobertura(tabla: dict, meses: int, h: int) -> dict:
    """Lo que cubre el margen a ese plazo, medido con el numero de meses simulado mas parecido al del bloque: en la tabla del release, ese
    mismo (scripts/toques_simula.py MESES_TABLA). A cada plazo se midio con los suyos."""
    medidas = {k: x for k, x in tabla["margen"]["cobertura"]["medidas"].items() if str(h) in x}
    if not medidas:
        raise ValueError(f"no dice lo que cubre el margen a {h} horas")
    k = min(medidas, key=lambda x: (abs(int(x) - meses), int(x)))
    return {"con_meses": int(k), **medidas[k][str(h)]}


def un_ano(tabla: dict, h: int) -> dict[str, dict]:
    """Por cifra, el % de margenes de un solo ano de la cinta que contienen la media de todos los anos, y si basta para darlo."""
    sale = {}
    for k in CIFRAS:
        dentro, n = tabla["margen"]["un_ano"]["medido"][str(h)][k]
        if not 0 <= dentro <= n:
            raise ValueError(f"un año contra todos, imposible a {h} horas: {k}")
        pct = round(100 * dentro / n, 1) if n else None
        dicho = f"lo cumplen {dentro} de {n}" if n else "en la cinta no se pudo mirar"
        sale[k] = {"pct": pct, "n": n, "motivo": None if n and 100 * dentro >= UN_ANO_MINIMO_PCT * n else (
            f"margen sin dato a {h} horas: el de un solo año tiene que contener la media de todos los años al menos el {UN_ANO_MINIMO_PCT} % de las veces, y {dicho}")}
    return sale


_LEIDAS: dict[tuple, tuple[float | None, dict]] = {}     # (ruta, huella) -> cuando fallo (None si es buena), la tabla
_CANDADO = threading.Lock()


def carga(ruta: Path = RUTA, huella: str = SHA256, reloj: Callable[[], float] = time.monotonic) -> dict:
    """La tabla del release, leida una vez. Si no esta o no es la que se probo, {"disponible": False, "motivo": ...}: no hay
    otra de repuesto. Un fallo no se guarda para siempre: pasado un minuto, la siguiente llamada vuelve a leer."""
    clave = (Path(ruta), huella)
    with _CANDADO:
        cuando, tabla = _LEIDAS.get(clave, (None, None))
        if tabla is None or (cuando is not None and reloj() - cuando >= REINTENTO_S):
            tabla = _lee(*clave)
            _LEIDAS[clave] = (None if tabla["disponible"] else reloj(), tabla)
    return tabla


def _lee(ruta: Path, huella: str) -> dict:
    def nada(motivo: str) -> dict:
        return {"disponible": False, "motivo": f"la tabla {ruta.name} no se puede usar: {motivo}"}
    try:
        crudo = ruta.read_bytes()
    except OSError as e:
        return nada(e.strerror or type(e).__name__)
    es = hashlib.sha256(crudo).hexdigest()
    try:
        tabla = prepara(json.loads(crudo))
    except (ValueError, RecursionError) as e:                              # el JSON roto y el que no es UTF-8 son ValueError
        return nada(str(e))
    if es != huella:
        otra = f"dice ser {tabla['version']} y se espera {VERSION}" if tabla["version"] != VERSION else "ha cambiado"
        return nada(f"no es la que se probó, {otra} (sha256 {es[:12]}, se espera {huella[:12]})")
    return {**tabla, "disponible": True, "motivo": None}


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


def con_margen(x: int, b: dict) -> bool:
    """Si una salida que paso `x` veces en ese bloque da para un margen (CASOS_MINIMOS). Solo mira las cuentas."""
    return min(x, b["n"] - x) * b["n_efectivo"] >= CASOS_MINIMOS * b["n"]


def _mezcla(celdas: list[tuple[float, list]], b: dict, anual: dict | None = None) -> dict:
    """Frecuencias e intervalos de unas celdas con su peso. Sin margen la salida que en alguna de ellas paso pocas veces, o
    casi siempre: el remuestreo de meses se queda corto, y con 0 casos da anchura cero, que no es certeza. Ni la que `anual`
    (un_ano) deja fuera a ese plazo."""
    sale, n = {}, b["n"]
    cuenta = {"objetivo": lambda c: c[0], "stop": lambda c: c[1], "ninguno": lambda c: n - c[0] - c[1]}
    for k, nombre in enumerate(SALIDAS):
        casos = [cuenta[nombre](c) for _, c in celdas]
        dato = {"valor": round(sum(p * x for (p, _), x in zip(celdas, casos, strict=True)) / n, 4), "ic95": None, "motivo": None}
        if anual and anual[nombre]["motivo"]:
            dato["motivo"] = anual[nombre]["motivo"]
        elif not all(con_margen(x, b) for x in casos):
            pocas = min(min(x, n - x) for x in casos)
            sueltas = f"{pocas * b['n_efectivo'] / n:.1f}".replace(".", ",")
            dato["motivo"] = (f"margen sin dato: en una de las celdas usadas pasó, o dejó de pasar, {pocas} veces de {n}, unas "
                              f"{sueltas} entre las {b['n_efectivo']} sin solaparse; hacen falta {CASOS_MINIMOS}")
        else:
            dato["ic95"] = [round(sum(p * c[3 + 2 * k + j] for p, c in celdas) / 1e4, 4) for j in (0, 1)]
        sale[nombre] = dato
    return sale


def _coste(comision_pb, objetivo_pb: float, stop_pb: float, celdas: list[tuple[float, list]], b: dict, objetivo: dict, anual: dict) -> dict:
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
    dif = {"valor": round(saldo, 4), "ic95": [round(li, 4), round(ls, 4)], "motivo": None}
    if anual["diferencia"]["motivo"]:
        dif |= {"ic95": None, "motivo": anual["diferencia"]["motivo"]}
    elif not all(con_margen(cel[k], b) for _, cel in celdas for k in (0, 1)):
        dif |= {"ic95": None, "motivo": "margen sin dato: pocas ventanas con objetivo, o con stop, en una de las celdas usadas"}
    return base | {
        "frecuencia_empate": round(empate, 4), "medida": objetivo, "diferencia": dif,
        "si_ninguna_venciera": round((stop_pb + c) / (objetivo_pb + stop_pb), 4),
        "motivo": None if 0 <= empate <= 1 else "la frecuencia de empate cae fuera de 0 a 1: ninguna deja la media en cero"}


def _coma(x: float, cifras: int = 1) -> str:
    return f"{x:.{cifras}f}".replace(".", ",")


def _pct(x: float) -> str:
    return _coma(100 * x)


def _sigmas(x: float) -> str:
    return _coma(x, 2)


# ---------------------------------------------------------------- la etiqueta
def etiqueta(horizonte_h: int, stop_log: float) -> tuple[str, dict]:
    """(estado, por que) de una distancia de stop, |ln(stop / entrada)|, a ese plazo. Los dos extremos de la banda entran."""
    if horizonte_h in NO_COMPROBABLES:
        return ESTADO, {"stops_comprobados_pct": None, "motivo": f"a {horizonte_h} horas no se podrá comprobar: harían falta unos 16 años de datos nuevos"}
    banda = BANDAS.get(horizonte_h)
    if banda is None:
        return ESTADO, {"stops_comprobados_pct": None, "motivo": f"ningún stop a {horizonte_h} horas ha pasado la nota preregistrada"}
    menor, mayor = banda
    pct = [round(100 * x, 2) for x in banda]
    if menor * (1 - MISMO_PASO) <= stop_log <= mayor * (1 + MISMO_PASO):
        return PASADA, {"stops_comprobados_pct": pct, "motivo": None}
    return ESTADO, {"stops_comprobados_pct": pct, "motivo": f"solo pasaron la nota los stops del {_coma(pct[0], 2)} al {_coma(pct[1], 2)} %; este sigue {ESTADO}"}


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
    if not isinstance(moneda, str) or moneda not in tabla["monedas"]:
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
    pasos_obj, pasos_stop = tabla["rejilla_sigma"]["objetivo"], tabla["rejilla_sigma"]["stop"]
    ejes = []
    for nombre, d, pasos in (("el objetivo", d_obj, pasos_obj), ("el stop", d_stop, pasos_stop)):
        eje = vecinos(d, pasos)
        if not eje:
            return nada(f"{nombre} está a {_sigmas(d)} σ y la tabla va de {_sigmas(pasos[0])} a {_sigmas(pasos[-1])}")
        ejes.append(eje)
    estado, calibracion = etiqueta(horizonte_h, abs(math.log(s / e)))
    anual = un_ano(tabla, horizonte_h)
    # los dos periodos, siempre los dos
    periodos, frases = [], []
    for p, b in zip(tabla["periodos"], bloques, strict=True):
        usadas = [(pi * pj, i, j) for i, pi in ejes[0] for j, pj in ejes[1]]
        celdas = [(peso, b["celdas"][i][j]) for peso, i, j in usadas]
        frec = _mezcla(celdas, b, anual)
        periodos.append({
            "periodo": p["id"], "desde": p["desde"], "hasta": p["hasta"], "primera_ventana": b["primera"],
            "ultima_ventana": b["ultima"], "n": b["n"], "n_efectivo": b["n_efectivo"], "meses": b["meses"],
            "frecuencias": frec,
            "margen": {"nivel_pct": 95, "ensanche": b["ensanche"], "cobertura_medida_pct": cobertura(tabla, b["meses"], horizonte_h),
                       "un_ano_contiene_la_media_pct": {k: x["pct"] for k, x in anual.items()}},
            "celdas": [{"objetivo_sigma": pasos_obj[i], "stop_sigma": pasos_stop[j], "peso": round(peso, 4), "objetivo": c[0],
                        "stop": c[1], "mismo_minuto": c[2], "ninguno": b["n"] - c[0] - c[1]}
                       for (peso, i, j), (_, c) in zip(usadas, celdas, strict=True)],
            "coste": _coste(comision_pb, abs(o / e - 1) * 1e4, abs(s / e - 1) * 1e4, celdas, b, frec["objetivo"], anual)})
        frases.append(
            f"De {b['n']} ventanas pasadas entre el {b['primera'][:10]} y el {b['ultima'][:10]} ({b['n_efectivo']} sin "
            f"solaparse), con el objetivo a "
            f"{_sigmas(d_obj)} y el stop a {_sigmas(d_stop)} movimientos normales, el objetivo llegó antes en el "
            f"{_pct(frec['objetivo']['valor'])} %, el stop en el {_pct(frec['stop']['valor'])} % y ninguno en el "
            f"{_pct(frec['ninguno']['valor'])} %.")
    return base | {
        "disponible": True, "estado": estado, "calibracion": calibracion,
        "sigma": sigma | {"usada": sg, "llevada": llevada, "de_la_tabla": tabla["sigma"]["version"]},
        "distancias": {"objetivo_sigma": round(d_obj, 4), "stop_sigma": round(d_stop, 4)},
        "periodos": periodos,
        "regla": {"entre_pasos": "reparto entre los dos pasos vecinos por logaritmo de la distancia",
                  "error": copy.deepcopy(tabla["error_regla"][str(horizonte_h)][PARTES[d_obj > PARTES[0][1] * (1 + MISMO_PASO)][0]]),
                  "margen": tabla["margen"]["texto"], "margen_no_se_da": REGLA_MARGEN,
                  "margen_medido_con": f"{tabla['margen']['cobertura']['paseo']}. {DEL_MARGEN}"},
        "texto": f"{estado}. {' '.join(frases)} Es lo que pasó, no un pronóstico. "
                 + (f"A {horizonte_h} horas no se podrá comprobar." if horizonte_h in NO_COMPROBABLES else NO_VE + NO_LLEGA.get(horizonte_h, "")),
        "fuente": tabla["fuente"]["texto"], "datos_hasta": tabla["fuente"]["hasta"]}


def sin_solape(inicios: list, dura) -> int:
    """Cuantas ventanas de esa duracion caben sin pisarse entre las que empiezan en `inicios`: el n efectivo."""
    n, libre = 0, None
    for t in sorted(inicios):
        if libre is None or t >= libre:
            n, libre = n + 1, t + dura
    return n
