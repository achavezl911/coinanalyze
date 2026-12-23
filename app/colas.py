"""T53-B y T53-C · el panel de colas: cuánto se mueve el precio con la volatilidad prevista y cuánto suele ir en contra una entrada.
Las cuentas, sin base ni reloj. La ruta, en app/rutas/colas.py; las lecturas, en app/datos/colas.py.

La tabla es config/volatilidad/colas-2.json, congelada por scripts/colas_congela.py: los movimientos de 2021-2023 divididos por la σ
que se habría servido ese día (HAR reajustado mes a mes). Aquí se deshace la división con la σ de hoy, y solo vale la σ de la
versión para la que se hizo la tabla: con otra, la cola saldría mal sin que se notara.

  probabilidad   parte de esos movimientos que llegan a X / σ del plazo. Es una frecuencia del pasado y no dice hacia dónde.
  σ del plazo    la del día por la raíz de las horas y, a menos de un día, por el perfil horario de los 90 días anteriores.
  etiqueta       MEDIDO o SIN CALIBRAR, por moneda, plazo, grupo de probabilidad dicha y X (en contra: por lado, tercil, edad y grupo de
                 la hora de entrada): lo que se dijo contra lo que pasó en 2024-01..2025-06, que la tabla no había visto. La regla,
                 en investigacion/2026-12-colas/PREREGISTRO.md y su apéndice.
  cociente       lo que se han movido las 3 últimas horas entre lo previsto. Por encima del doble no llevan MEDIDO los plazos de «avisa»; por
                 debajo de la mitad, los de EN_CALMA.

Nadie la ha comprobado en vivo todavía, y cada respuesta lo dice."""

from __future__ import annotations

import json
import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

VERSION = "colas-2"
CONFIG = Path(__file__).resolve().parents[1] / "config" / "volatilidad"
MEDIDO, SIN_CALIBRAR = "MEDIDO", "SIN CALIBRAR"
X_PCT = (0.5, 1.0, 2.0, 3.0, 5.0, 10.0)
PLAZOS = (60, 240, 1440)  # minutos de los tres plazos con probabilidad
MINUTOS = (5, 15, 60, 240, 1440)
GRUPOS = (0, 5, 10, 15, 20, 40, 60, 80, 100)  # bordes, en %: cada grupo incluye el de abajo
EDADES_H = (1, 4, 12, 24, 72)
EDADES_PERFIL = (1, 4)  # a estas, la σ es la de las horas que cubre; a las demás, la del día
PREGUNTAS = {"cumple": "una entrada ya abierta que hoy cumple esas horas", "entro": "una entrada que se abre ahora, a esas horas vista"}
GRUPOS_HORA = ((0, 7), (8, 12), (13, 15), (16, 23))  # horas UTC de entrada: cada grupo lleva su etiqueta
HORAS_RITMO = 3  # las horas cerradas que dicen si hoy se mueve más de lo previsto
COCIENTES = (0.5, 2.0, 4.0)  # bordes de lo que se han movido entre lo previsto; por encima del segundo, el aviso
RITMOS = ("menos de la mitad de lo previsto", "lo previsto, hasta el doble", "más del doble de lo previsto", "más de 4 veces lo previsto")
CDMX = timezone(timedelta(hours=-6))  # sin horario de verano desde 2022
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
# Cómo va cada etiqueta en la tabla: MEDIDO o, si no lo es, su motivo; lo dicho, solo en las celdas (en un cuantil es él mismo).
# «deprisa»: lo mismo solo en los casos con las 3 horas anteriores a más del doble, y a más de 4 veces, de lo previsto; «calma», a menos de la mitad
COLUMNAS = {"celdas": ["etiqueta", "dicho", "visto", "n", "deprisa", "calma"], "q": ["etiqueta", "visto", "n"],
            "deprisa": ["visto", "n"], "calma": ["visto", "n"]}
MOTIVOS = {
    "ic": "se aparta más de lo que explica el azar",
    "ancho": "hay pocos casos para asegurarlo",
    "pocos": "hay menos de 30 casos, o de 10 semanas con casos",
    "usado": "desde 2025-07 ya no cuadra",
    "celda": "con este X cuadra, pero su grupo entero no",
    "cola": "en 2021-2023 hubo menos de 5 casos sueltos tan lejos",
    "semilla": "cuadra por tan poco que depende del sorteo con que se mide",
    "pesos": "no cuadra con los pesos fijos de la volatilidad que se sirve",
    "ocho": "en alguna hora o con otro ritmo se pasa más de 8 de cada 100 veces, y no 5",
}
SIN_CASOS = "en 2024-25 no hubo ningún caso como este"
# Sin «pasa más (o menos) a menudo»: en contra, la cifra que va al lado lo desmentía en 243 de 1.800 cuantiles, y en calma en 97 de 810
DEPRISA = "hoy se mueve más de lo previsto"
CALMA = "hoy se mueve menos de lo previsto"
# Los plazos en los que, con las 3 horas anteriores a menos de la mitad de lo previsto, alguna etiqueta MEDIDO se aparta más de 5 puntos de lo
# que pasó: ahí tampoco hay MEDIDO. En los demás solo llevan MEDIDO un p95 o un p99, que no pueden fallar de más en más de lo que dicen
EN_CALMA = {"movimientos": (60, 240, 1440), "cumple": (1, 4, 12, 24), "entro": (1, 4, 12, 24, 72)}
SIN_RITMO = "faltan velas de las 3 últimas horas: no se sabe si hoy se mueve como estaba previsto"
MEDICION = "medido en historia, no en vivo"
FRECUENCIA = "Es una frecuencia, no un aviso de dirección."
SIMULADAS = "Son entradas simuladas cada hora, no tus operaciones, y no dice si el precio va a volver."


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
        if doc["cocientes"] != list(COCIENTES) or not {60, 240} <= set(doc["avisa"]["movimientos"]) or any(
                not set(EDADES_PERFIL) <= set(doc["avisa"][p]) for p in PREGUNTAS) or set(doc["medidas"]) != {"probabilidad", "movimiento", "contra"}:
            raise ValueError(f"{version}.json no dice a qué plazos llega el aviso de que hoy se mueve más de lo previsto")
        for m, a in doc["activos"].items():
            lo, hi = a["terciles"]["limites"]
            filas = [(a["movimientos"][str(k)], NIVELES, CUANTILES) for k in MINUTOS]
            filas += [(a["contra"][p][s][t][str(h)], NIVELES_EDAD, (20, *CUANTILES_EDAD))
                      for p in PREGUNTAS for s in LADOS for t in TERCILES for h in EDADES_H]
            if not 0 < lo < hi or any(len(f["v"]) != len(nodos(f["n"], niv)) or sorted(f["v"]) != f["v"] or f["v"][0] < 0
                                      or not 0 < f["n_efectivo"] <= f["n"] or not set(f["q"]) == set(f["deprisa"]) == set(f["calma"]) == set(map(str, qs))
                                      or any(len(x) != 2 for k in ("deprisa", "calma") for x in f[k].values()) for f, niv, qs in filas):
                raise ValueError(f"{version}.json: una distribución de {m} no está entera")
            por_hora = [c for f, _, _ in filas[len(MINUTOS):] for c in f["q"].values()]
            etiquetas = [c for f, _, _ in filas[:len(MINUTOS)] for c in f["q"].values()] + [c for k in PLAZOS for c in a["celdas"][str(k)].values()]
            etiquetas += [x for c in por_hora for x in c]
            if any(len(c) != len(GRUPOS_HORA) for c in por_hora) or any(c[0] != MEDIDO and c[0] not in MOTIVOS for c in etiquetas):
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


# ------------------------------------------------------------------------------------- lo que se ha movido hoy
def grupo_cociente(r: float) -> int:
    """0: menos de la mitad de lo previsto; 1: hasta el doble, los dos bordes incluidos; 2: hasta 4 veces; 3: más."""
    return (r >= COCIENTES[0]) + (r > COCIENTES[1]) + (r > COCIENTES[2])


def cociente(varianza: float, sigma_d: float, p: Perfil, hora: datetime) -> float:
    """La varianza de las 3 horas cerradas antes de `hora` contra la prevista para ellas con la σ y el perfil de hoy."""
    minutos = 60 * HORAS_RITMO
    return varianza / sigma_plazo(sigma_d, minutos, factor(p, hora - timedelta(minutes=minutos), minutos)) ** 2


def varianza(cierres: Sequence[float]) -> float:
    """De cierres de minuto seguidos, el primero el de justo antes de empezar: la suma de los cuadrados de los retornos de 5 min, la
    misma medida que la σ."""
    x = cierres[::5]
    return math.fsum(math.log(b / a) ** 2 for a, b in zip(x, x[1:], strict=False))


def grupo_hora(hora: int) -> int:
    """El grupo de una hora UTC de entrada."""
    return sum(hora > hasta for _, hasta in GRUPOS_HORA[:-1])


# ------------------------------------------------------------------------------------------------------- los textos
def _es(x: float, cifras: int = 1) -> str:
    return f"{x:.{cifras}f}".replace(".", ",")


def _x(x: float) -> str:
    return f"{x:g}".replace(".", ",")


def _n(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def _mayuscula(t: str) -> str:
    return t[:1].upper() + t[1:]


def _veces(p: float) -> str:
    """De cada 100; cerca de nunca o de siempre, de cada 1.000. «0 de cada 100» se lee como nunca, y no lo es."""
    if 0.01 <= p <= 0.99:
        return f"{round(100 * p)} de cada 100"
    if p < 0.001 or p > 0.999:
        return "menos de 1 de cada 1.000" if p < 0.001 else "más de 999 de cada 1.000"
    return f"{round(1000 * p)} de cada 1.000"


def _cien(p: float) -> str:
    """De cada 100, con un decimal y sin decir nunca 0,0."""
    return _es(100 * p) if p >= 0.0005 else "menos de 0,1"


def _dijo_y_paso(s: Mapping[str, Any]) -> str:
    paso = f"pasó {_cien(s['visto'])} (n {_n(s['n'])})" if s["visto"] else f"no pasó ninguna de {_n(s['n'])} veces"
    return f"dijo {_cien(s['dicho'])} y {paso}"


def _plazo(minutos: int) -> str:
    return {60: "en una hora", 240: "en 4 horas", 1440: "en el día (de 18:00 a 18:00, CDMX)"}.get(minutos, f"en {minutos} minutos")


def prevista(escrita: datetime, ahora: datetime) -> str:
    """Cuándo se hizo el pronóstico, en la hora del lector: el de las 00:01Z es, casi todo el día, el de ayer a las 18:01."""
    suya = escrita.astimezone(CDMX)
    dias = (ahora.astimezone(CDMX).date() - suya.date()).days
    dia = ("hoy", "ayer")[dias] if dias in (0, 1) else f"el {suya:%Y-%m-%d}"
    return f"Con la volatilidad prevista {dia} a las {suya:%H:%M} (CDMX)"


def texto_probabilidad(activo: str, minutos: int, x: float, p: float, c: Mapping[str, Any], cuando: str) -> str:
    if c["etiqueta"] == MEDIDO:
        return f"{cuando}, {_veces(p)} veces {activo} se mueve un {_x(x)} % o más {_plazo(minutos)}."
    da = f"{activo}, un {_x(x)} % o más {_plazo(minutos)}. Sin calibrar: da {_veces(p)}."
    if ritmo := c["deprisa"] or c.get("calma"):
        asi = f"En 2024-25, con las 3 horas anteriores así, {_dijo_y_paso(ritmo)}" if ritmo["n"] else "En 2024-25 no hubo ninguno así"
        return f"{da} {_mayuscula(c['motivo'])}. {asi}."
    if not c["seleccion"]["n"]:
        return f"{da} {_mayuscula(c['motivo'])}."
    return f"{da} En 2024-25 {_dijo_y_paso(c['seleccion'])}: {c['motivo']}."


def _y(x: Sequence[str]) -> str:
    return " y ".join([", ".join(x[:-1]), x[-1]] if len(x) > 1 else x)


def texto_cuantiles(sujeto: str, filas: Sequence[Mapping[str, Any]], van: str | None = None) -> str:
    """Lo medido delante; lo que no, detrás de un solo «Sin calibrar», con cada motivo y su n una vez. `van`: el verbo de un recorrido en
    contra («habían ido», «van»), que se cuenta en entradas de cada 100; sin él, en veces."""
    def frase(f: Mapping[str, Any], primera: bool) -> str:
        pct = f"{_es(f['pct'], 2)} %"
        if van:
            return f"{100 - f['p']} {van} más de un {pct} en contra" if primera else f"{100 - f['p']}, más de un {pct}"
        return f"la mitad de las veces, menos de {pct}" if f["p"] == 50 else f"{100 - f['p']} de cada 100, más de {pct}"

    def frases(suyas: Sequence[Mapping[str, Any]], primera: bool = True) -> str:
        return "; ".join(frase(f, primera and k == 0) for k, f in enumerate(suyas))
    medidos, no = [f for f in filas if f["etiqueta"] == MEDIDO], [f for f in filas if f["etiqueta"] != MEDIDO]
    texto = f"{sujeto}{', ' if van else ': '}{frases(medidos)}." if medidos else f"{sujeto}."
    if not no:
        return texto
    texto = f"{sujeto}, sin calibrar: " if van and not medidos else f"{texto} Sin calibrar: "
    if ritmo := [f["deprisa"] or f.get("calma") for f in no if f["deprisa"] or f.get("calma")]:  # el mismo motivo para todos, y lo que se vio así
        asi, n = [_cien(f["visto"]) for f in ritmo if f["n"]], ritmo[0]["n"]
        visto = f" En 2024-25, con las 3 horas anteriores así, se pasaron {_y(asi)} de cada 100 (n {_n(n)})." if asi else " En 2024-25 no hubo ninguno así."
        return f"{texto}{frases(no)}. {_mayuscula(no[0]['motivo'])}.{visto}"
    partes = [f"{frases([f for f in no if f['motivo'] == m], k == 0)} ({m})" for k, m in enumerate(dict.fromkeys(f["motivo"] for f in no))]
    return f"{texto}{'; '.join(partes)}; n {_n(no[0]['seleccion']['n'])}."


def que_es_medido(medidas: Mapping[str, Sequence[int]], cuales: Mapping[str, str]) -> str:
    """Qué quiere decir la palabra, y cuántas de esas etiquetas pueden estar mal aunque hayan pasado la regla."""
    partes = [f"{MEDIDO}: de media, el error medido es menor de 5 puntos"]
    for k, nombre in cuales.items():
        n, mal = medidas[k]
        if n:
            partes.append(f"de estas {n} etiquetas {nombre}, {mal} {'puede' if mal == 1 else 'pueden'} tener más")
    return "; ".join(partes) + "."


# ---------------------------------------------------------------------------------------------------- las respuestas
class Hoy(NamedTuple):
    """Lo que se sabe al preguntar. `cociente`: lo que se han movido las 3 últimas horas entre lo previsto, None si no se puede saber.
    `cuando`: cuándo se hizo el pronóstico. `avisa`: a qué plazos llega el aviso de que hoy se mueve más de lo previsto."""
    activo: str
    sigma_d: float | None
    perfil: Perfil | None
    hora: datetime
    cociente: float | None
    cuando: str
    avisa: Mapping[str, Sequence[int]]
    motivo: str | None = None
    motivo_perfil: str | None = None

    def sigma(self, minutos: int, desde: datetime) -> float:
        """La σ de un plazo; a menos de un día, la de las horas que cubre."""
        assert self.sigma_d is not None
        if minutos >= 1440:
            return sigma_plazo(self.sigma_d, minutos)
        assert self.perfil is not None
        return sigma_plazo(self.sigma_d, minutos, factor(self.perfil, desde, minutos))

    def mira_ritmo(self, que: str, plazo: int) -> bool:
        """Si a ese plazo cuenta para la etiqueta lo que se han movido las 3 últimas horas: en calma, los de EN_CALMA; si no, los de «avisa»."""
        en_calma = self.cociente is not None and grupo_cociente(self.cociente) == 0
        return plazo in (EN_CALMA if en_calma else self.avisa)[que]

    def por_que_no(self, minutos: int) -> str | None:
        return self.motivo or (None if minutos >= 1440 or self.perfil is not None else self.motivo_perfil)


def _etiqueta(x: str) -> dict[str, Any]:
    return {"etiqueta": MEDIDO, "motivo": None} if x == MEDIDO else {"etiqueta": SIN_CALIBRAR, "motivo": MOTIVOS[x]}


def _con_ritmo(e: dict[str, Any], avisa: bool, r: float | None, deprisa: Sequence[Sequence[Any]], calma: Sequence[Any]) -> dict[str, Any]:
    """La etiqueta después de mirar las 3 últimas horas. Por encima del doble, o por debajo de la mitad, no hay MEDIDO y va lo que se vio en
    ese grupo; si no se pueden mirar, tampoco lo hay. De la mitad al doble no cambia nada."""
    nada = {"deprisa": None, "calma": None}
    if not avisa or (r is not None and grupo_cociente(r) == 1):
        return {**e, **nada}
    if r is None:
        return {**(e if e["etiqueta"] != MEDIDO else {"etiqueta": SIN_CALIBRAR, "motivo": SIN_RITMO}), **nada}
    g = grupo_cociente(r)
    que, motivo, visto = ("calma", CALMA, calma) if g == 0 else ("deprisa", DEPRISA, deprisa[g - 2])
    return {"etiqueta": SIN_CALIBRAR, "motivo": motivo, **nada, que: dict(zip(("dicho", "visto", "n")[-len(visto):], visto, strict=True))}


def _celda(a: Mapping[str, Any], minutos: int, p: float, x: float, avisa: bool, r: float | None) -> dict[str, Any]:
    """La etiqueta de lo que se va a decir, con lo que se dijo y lo que pasó en selección."""
    c = a["celdas"][str(minutos)].get(f"{grupo(p)}:{x:g}")
    if c is None:
        c, e = [None, None, None, 0, [[None, None, 0]] * 2, [None, None, 0]], {"etiqueta": SIN_CALIBRAR, "motivo": SIN_CASOS}
    else:
        e = _etiqueta(c[0])
    return {**_con_ritmo(e, avisa, r, c[4], c[5]), "seleccion": dict(zip(("dicho", "visto", "n"), c[1:4], strict=True))}


def _cuantiles(d: Mapping[str, Any], niveles: tuple[float, ...], cuales: Sequence[int], sigma: float, avisa: bool, r: float | None,
               g: int | None = None) -> list[dict[str, Any]]:
    """`g`: el grupo de la hora de entrada, si la etiqueta va por grupos."""
    filas = []
    for q in cuales:
        e, visto, n = d["q"][str(q)] if g is None else d["q"][str(q)][g]
        filas.append({"p": q, "pct": 100 * sigma * valor(d, niveles, q), **_con_ritmo(_etiqueta(e), avisa, r, d["deprisa"][str(q)], d["calma"][str(q)]),
                      "seleccion": {"dicho": (100 - q) / 100, "visto": visto, "n": n}})
    return filas


def horizontes(a: Mapping[str, Any], hoy: Hoy) -> list[dict[str, Any]]:
    """Los tres plazos por los seis X. Lo que no se puede decir va con probabilidad None y su motivo."""
    filas = []
    for m in PLAZOS:
        d = a["movimientos"][str(m)]
        desde = hoy.hora.replace(hour=0) if m == 1440 else hoy.hora
        por_que = hoy.por_que_no(m)
        s = None if por_que or hoy.sigma_d is None else hoy.sigma(m, hoy.hora)
        for x in X_PCT:
            fila: dict[str, Any] = {"h": m // 60, "desde": desde, "hasta": desde + timedelta(minutes=m), "x_pct": x, "probabilidad": None,
                                    "n": d["n"], "n_efectivo": d["n_efectivo"], "etiqueta": None, "motivo": por_que, "seleccion": None,
                                    "deprisa": None, "calma": None, "texto": None}
            if s is not None:
                pr = parte(d["v"], d["n"], NIVELES, x / 100 / s)
                c = _celda(a, m, pr, x, hoy.mira_ritmo("movimientos", m), hoy.cociente)
                fila |= {"probabilidad": pr, **c, "texto": texto_probabilidad(hoy.activo, m, x, pr, c, hoy.cuando)}
            filas.append(fila)
    return filas


def maximo(a: Mapping[str, Any], hoy: Hoy) -> list[dict[str, Any]]:
    """Lo más que se aleja el precio de la apertura del plazo, hacia cualquier lado: p50, p95 y p99."""
    filas = []
    for m in MINUTOS:
        d, por_que = a["movimientos"][str(m)], hoy.por_que_no(m)
        fila: dict[str, Any] = {"minutos": m, "p50_pct": None, "p95_pct": None, "p99_pct": None, "n": d["n"], "n_efectivo": d["n_efectivo"],
                                "motivo": por_que, "cuantiles": None, "texto": None}
        if not por_que and hoy.sigma_d is not None:
            q = _cuantiles(d, NIVELES, CUANTILES, hoy.sigma(m, hoy.hora), hoy.mira_ritmo("movimientos", m), hoy.cociente)
            fila |= {f"p{f['p']}_pct": f["pct"] for f in q} | {"cuantiles": q}
            fila["texto"] = texto_cuantiles(f"{hoy.cuando}, lo más que se aleja {hoy.activo} del precio de partida {_plazo(m)}", q)
        filas.append(fila)
    return filas


def edades(horas: float) -> tuple[tuple[int, ...], str | None]:
    """(las edades medidas que se enseñan, por qué no hay ninguna). Una de en medio da sus dos vecinas; no se interpola."""
    if horas > EDADES_H[-1]:
        return (), f"sin dato: solo se ha medido hasta {EDADES_H[-1]} horas"
    if horas < EDADES_H[0]:
        return (), f"sin dato: la edad más corta medida es {EDADES_H[0]} hora"
    if horas in EDADES_H:
        return (int(horas),), None
    return (max(h for h in EDADES_H if h < horas), min(h for h in EDADES_H if h > horas)), None


def entrada(pregunta: str, ahora: datetime, horas: float) -> datetime:
    """La hora en que se abrió la entrada; si se pregunta por una de ahora, la hora en curso."""
    return (ahora if pregunta == "entro" else ahora - timedelta(hours=horas)).replace(minute=0, second=0, microsecond=0)


def _etiqueta_parte(filas: Sequence[Mapping[str, Any]], p: float) -> tuple[str, str | None]:
    """Una parte es MEDIDO si lo son los cuantiles medidos entre los que cae. `filas`: del p20 al p99."""
    arriba, abajo = [f for f in filas if 100 - f["p"] >= 100 * p], [f for f in filas if 100 - f["p"] <= 100 * p]
    malos = [f["motivo"] for f in (*arriba[-1:], *abajo[:1]) if f["etiqueta"] != MEDIDO]
    return (SIN_CALIBRAR, malos[0]) if malos else (MEDIDO, None)


def a_su_edad(a: Mapping[str, Any], hoy: Hoy, pregunta: str, lado: str, h: int, desde: datetime, contra_pct: float | None) -> dict[str, Any]:
    """Lo que van en contra las entradas simuladas en h horas, en el tercil de hoy. `cumple`: las que hoy tienen esa edad; `entro`: las
    que se abrieron en un día como hoy. `desde`: la hora de la entrada, que decide el perfil (a 1 y 4 h) y el grupo de su etiqueta."""
    assert hoy.sigma_d is not None
    t, g = tercil(hoy.sigma_d, a["terciles"]["limites"]), grupo_hora(desde.hour)
    d = a["contra"][pregunta][lado][t][str(h)]
    fila: dict[str, Any] = {
        "horas": h, "entrada": desde, "grupo_de_entrada": "{:02d}-{:02d}Z".format(*GRUPOS_HORA[g]), "n": d["n"], "n_efectivo": d["n_efectivo"],
        **dict.fromkeys(f"p{q}_pct" for q in CUANTILES_EDAD), "motivo": None, "cuantiles": None, "parte": None, "texto": None}
    if h in EDADES_PERFIL and hoy.perfil is None:
        return fila | {"motivo": hoy.motivo_perfil}
    s = hoy.sigma(60 * h, desde) if h in EDADES_PERFIL else hoy.sigma_d
    todos = _cuantiles(d, NIVELES_EDAD, (20, *CUANTILES_EDAD), s, hoy.mira_ritmo(pregunta, h), hoy.cociente, g)
    q = todos[1:]  # el p20 no se sirve: solo hace falta para la etiqueta de una parte
    cumple, entradas = pregunta == "cumple", "largas" if lado == "largo" else "cortas"
    quien = f"entradas {entradas} en {hoy.activo} " + (f"que HOY cumplen {h} h" if cumple else f"que se abren ahora, a {h} h vista")
    van, cola = ("habían ido", "No vale para una que se abre hoy.") if cumple else ("van", "No vale para una que ya está abierta.")
    fila |= {f"p{f['p']}_pct": f["pct"] for f in q} | {
        "cuantiles": q, "texto": f"{texto_cuantiles(f'{hoy.cuando}, día {t}. De cada 100 {quien}', q, van)} {cola}"}
    if contra_pct is not None:
        p = parte(d["v"], d["n"], NIVELES_EDAD, contra_pct / 100 / s)
        etiqueta, motivo = _etiqueta_parte(todos, p)
        que, n = f"{_veces(p)} {quien}{',' * (not cumple)} {van} un {_x(contra_pct)} % o más en contra", q[0]["seleccion"]["n"]
        fila["parte"] = {"contra_pct": contra_pct, "parte": p, "etiqueta": etiqueta, "motivo": motivo, "n": n,
                         "texto": f"{_mayuscula(que)}. {cola}" if etiqueta == MEDIDO else f"Sin calibrar: {que}. {_mayuscula(motivo or '')} (n {_n(n)}). {cola}"}
    return fila
