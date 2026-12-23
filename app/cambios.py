"""T52-A · «que cambio»: las cuentas de los cambios de estado de cada moneda, sin base ni reloj. Quien lee y escribe la base es
app/cambios_pasada.py; lo que se sirve, app/rutas/cambios.py.

UNA FUNCION POR CLASE. Recibe la Serie (lo guardado de una moneda) y dice, marca a marca, lo que se media en ese instante: solo
mira lo cerrado hasta esa marca. Su `lee` lo convierte en un estado; la linea para salir de un estado no es la de entrar.

UNA SOLA HISTERESIS (`avanza`) para todas: un estado nuevo tiene que repetirse `veces` marcas seguidas y, donde hay rearme, no se
sale antes de `calla`. Una marca sin dato no cambia nada: el estado bueno se queda, la cuenta de repeticiones empieza de nuevo y,
dure lo que dure el silencio, lo primero que se lee se compara con lo ultimo bueno: si es otro, un cambio, con el tramo en el que pudo
pasar en su `caso`. Pasar a un estado callado (rearmar) no es un cambio que se cuente.

Las definiciones son las del estudio T52 (investigacion/2026-12-trading12/tdisc, scripts/cambios.py), sobre velas de 5 min en vez
de 1 min. Lo que se midio de cada clase, y los pesos de la sigma del dia, estan en cambios_medido.json. Ninguna dijo hacia donde
va el precio: los textos cuentan lo que ya paso.

LO LEIDO. Cada marca juzgada deja su firma (`Estado.huella`, una suma por dia). Corregir una fila ya escrita pide que lo leido haya
cambiado, no solo que la conclusion sea otra (`compara`).

El tiempo va en segundos UTC (epoch). Una marca `e` es el cierre de lo ultimo que usa: el cambio se puede saber desde `e`."""

from __future__ import annotations

import json
import math
import zlib
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

MEDIDO = json.loads(Path(__file__).with_name("cambios_medido.json").read_text(encoding="utf-8"))
LOGICA = "cambios-v2"  # sube con cualquier cambio de las definiciones de este fichero

NAN = math.nan
VELA, HORA, DIA = 300, 3600, 86400
MINIMO = 0.9  # parte de sus piezas que hace falta para dar por buena una suma o una vela
VENUES = ("binance_spot", "binance_usdm", "bybit_spot", "bybit_linear", "okx_spot", "okx_swap", "coinbase_spot", "bitget_usdt",
          "deribit_perp")
BOLSA = {"binance_spot": "Binance (spot)", "binance_usdm": "Binance (futuros)", "bybit_spot": "Bybit (spot)",
         "bybit_linear": "Bybit (futuros)", "okx_spot": "OKX (spot)", "okx_swap": "OKX (futuros)", "coinbase_spot": "Coinbase",
         "bitget_usdt": "Bitget", "deribit_perp": "Deribit"}
MARCOS = {"1h": (HORA, "1 hora"), "4h": (4 * HORA, "4 horas"), "8h": (8 * HORA, "8 horas"), "1d": (DIA, "1 día")}
MOTIVOS = {  # por que no se pudo mirar una marca
    "l": "no ha llegado la última lectura de su fuente",
    "h": "falta historia para saber qué es lo normal",
    "g": "hay un hueco en los datos que usa",
    "r": "el registro de tendencias no está en esta base",
    "s": "no hay previsión de volatilidad del día",
}
COLUMNAS = ("h", "l", "c", "v", "d", "ds", "oi")  # maximo, minimo, cierre, volumen y delta del perpetuo; delta de contado; OI


def cubos(a: int, z: int, paso: int) -> range:
    """Los multiplos de `paso` en (a, z]."""
    return range((a // paso + 1) * paso, z + 1, paso)


# ------------------------------------------------------------------------------------------------- lo guardado de una moneda
class Serie:
    """Lo guardado de una moneda. Los precios y flujos, en la rejilla de 5 minutos desde `inicio`; lo que falta es NaN, nunca 0."""

    def __init__(self, inicio: int, hasta: int) -> None:
        self.i0 = inicio // VELA
        self.hasta = hasta  # solo cuenta lo cerrado hasta aqui
        self.col: dict[str, list[float]] = {k: [] for k in COLUMNAS}
        self.tamanos: dict[int, dict[int, float]] = {}  # dia -> escalon -> cuantas ordenes de Binance futuros
        self.grandes: dict[int, dict[int, float]] = {}  # hora -> escalon -> compras menos ventas, en USD
        self.tramos: dict[str, list[tuple[int, int]]] = {}  # venue -> minutos buenos seguidos, [ini, fin)
        self.oidas: dict[str, int] = {}  # venue -> su primer minuto bueno: antes no se sabe si callaba o aun no se escuchaba
        self.tasas: dict[int, float] = {}  # hora -> la tasa que daba la serie a su media hora, como fraccion de su propio plazo
        self.proximos: set[int] = set()  # las horas de pago que la bolsa anuncio (derivados_vivo.funding_proximo)
        self.funding: dict[int, float] = {}  # hora del pago -> fraccion por 8 h, sea cual sea su plazo
        self.cada: dict[int, int] = {}  # hora del pago -> segundos desde el anterior; sin decir, 8 h
        self.pagos: list[int] | None = None  # las horas en que tocaba pagar, con tasa o sin ella; None = 00, 08 y 16 UTC
        self.velas4h: dict[int, tuple[float, float, float, float]] = {}
        self.giros: dict[str, list[tuple[int, str, str]]] | None = None  # marco -> (conocido, de, a); None = no hay registro
        self.memoria: dict[Any, Any] = {}

    def pon(self, columna: str, t: int, valor: float | None) -> None:
        """La vela que abre en t. Fuera de la rejilla, o sin cerrar en `hasta`, no entra."""
        i = t // VELA - self.i0
        if i < 0 or t + VELA > self.hasta or valor is None:
            return
        x = self.col[columna]
        if i >= len(x):
            x.extend([NAN] * (i + 1 - len(x)))
        x[i] = valor

    def de(self, clave: Any, hace: Callable[[], Any]) -> Any:
        """Lo calculado una vez por estado de la serie; quien cambia la serie vacia `memoria`."""
        if clave not in self.memoria:
            self.memoria[clave] = hace()
        return self.memoria[clave]

    def en(self, columna: str, e: int) -> float:
        """El valor de la vela que cierra en e, o NaN."""
        x, i = self.col[columna], e // VELA - 1 - self.i0
        return x[i] if 0 <= i < len(x) else NAN

    def tramo(self, columna: str, e: int, segundos: int) -> list[float]:
        """Lo que hay (sin los que faltan) de las velas de los ultimos `segundos` hasta e."""
        i = e // VELA - self.i0
        return [y for y in self.col[columna][max(i - segundos // VELA, 0):max(i, 0)] if y == y]

    def suma(self, columna: str, e: int, segundos: int) -> float:
        """La suma de los ultimos `segundos` hasta e; NaN si falta mas del 10 %."""
        ac, an = self.de(("ac", columna), lambda: _acumula(self.col[columna]))
        n = segundos // VELA
        z = e // VELA - self.i0
        a = z - n
        if a < 0 or z >= len(ac):
            z = min(z, len(ac) - 1)
            a = min(max(a, 0), z)
        return ac[z] - ac[a] if an[z] - an[a] >= MINIMO * n else NAN


def _acumula(x: Sequence[float]) -> tuple[list[float], list[int]]:
    ac, an, s, n = [0.0], [0], 0.0, 0
    for y in x:
        if y == y:
            s += y
            n += 1
        ac.append(s)
        an.append(n)
    return ac, an


def normales(d: Sequence[float], ventana: int, minimo: int) -> list[tuple[float, int]]:
    """Por cada valor, (la desviacion tipica de los `ventana` ANTERIORES, cuantos habia). NaN con menos de `minimo` o si no se mueven."""
    ac, an = _acumula(d)
    a2, _ = _acumula([y * y for y in d])
    out = []
    for i in range(len(d)):
        a = max(i - ventana, 0)
        n = an[i] - an[a]
        var = ((a2[i] - a2[a]) - (ac[i] - ac[a]) ** 2 / n) / (n - 1) if n >= minimo else NAN
        out.append((math.sqrt(var) if var > 0 else NAN, n))
    return out


def desviaciones(d: Sequence[float], ventana: int, minimo: int) -> list[tuple[float, int]]:
    """Por cada valor, (cuantas desviaciones tipicas de los `ventana` ANTERIORES mide, cuantos habia). NaN con menos de `minimo`."""
    return [(y / s, n) for y, (s, n) in zip(d, normales(d, ventana, minimo), strict=True)]


def cuantil(x: Sequence[float], q: float) -> float:
    """Percentil con interpolacion lineal."""
    o = sorted(x)
    p = q * (len(o) - 1)
    i = int(p)
    return o[i] + (o[min(i + 1, len(o) - 1)] - o[i]) * (p - i)


# --------------------------------------------------------------------------------------------------------- la histeresis, una
SIN_DATO = "sin dato"


@dataclass(slots=True)
class Estado:
    """Donde esta una clase: su ultimo estado bueno, lo que lleva repetido el candidato y lo que no se ha podido mirar."""

    a: str | None  # None: todavia no se sabe
    desde: int = 0
    caso: dict[str, Any] = field(default_factory=dict)  # lo medido al entrar (la caja del rango, la mediana del extremo)
    vista: int = 0  # ultima marca juzgada
    buena: int | None = None  # ultima marca que se pudo leer
    candidato: str | None = None
    visto: int = 0  # la primera marca seguida en que se leyo el candidato
    veces: int = 0
    mudo: tuple[int | None, int, int] | None = None  # desde que se vio el estado bueno: ultima leida, primera y ultima sin dato
    sin: tuple[int, str] | None = None  # sin dato AHORA: desde que marca y por que
    callados: list[tuple[int, int, str]] = field(default_factory=list)  # silencios ya acabados: primera marca sin dato, la que volvio, motivo
    mudas: set[int] = field(default_factory=set)  # marcas juzgadas sin dato
    huella: dict[int, int] = field(default_factory=dict)  # dia -> suma de lo leido en sus marcas

    def firma(self, e: int, valor: Any) -> None:
        self.huella[e // DIA] = zlib.crc32(f"{e} {_plano(valor)};".encode(), self.huella.get(e // DIA, 0))

    def guarda(self) -> dict[str, Any]:
        """Para llevarlo a la base y rehacer desde aqui; sin las marcas mudas, que solo dicen el motivo de una fila de ahora mismo."""
        x = asdict(self)
        del x["mudas"]
        return x

    @classmethod
    def rehaz(cls, x: Mapping[str, Any]) -> Estado:
        y = dict(x)
        y["mudo"], y["sin"] = (tuple(v) if v else None for v in (y["mudo"], y["sin"]))
        y["callados"] = [tuple(v) for v in y["callados"]]
        y["huella"] = {int(d): v for d, v in y["huella"].items()}
        return cls(**y)


def _plano(x: Any) -> str:
    """Lo leido, en siete cifras: lo que dos sumas en otro orden mueven en la decimosexta no es otro dato."""
    if isinstance(x, float):
        return f"{x:.7g}"
    return f"({' '.join(map(_plano, x))})" if isinstance(x, tuple) else str(x)


@dataclass(slots=True)
class Cambio:
    e: int
    clase: str
    de: str
    a: str
    lado: int
    n: int
    caso: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Clase:
    nombre: str
    marcas: Callable[[Serie, int, int], Iterator[tuple[int, Any, str]]]  # (e, lo medido o None, motivo si None)
    lee: Callable[[Any, Estado], str | None]  # el estado que dice; None = nada nuevo (se queda como estaba)
    caso: Callable[[Any, Estado], dict[str, Any]]  # lo medido, para el registro; `n` es cuantos datos lo deciden
    fuente: str
    inicial: str | None = None  # el estado callado del que se parte; None = hay que verlo antes de poder decir que cambia
    veces: Mapping[str, int] = field(default_factory=dict)  # marcas seguidas para entrar en cada estado; sin decir, 1
    calla: int = 0  # segundos antes de poder rearmarse
    lados: Mapping[str, int] = field(default_factory=dict)
    gracia: int = 600  # lo que se espera a un dato que falta antes de dar la marca por no vista
    historia: int = 7 * DIA  # lo que mira hacia atras
    hondo: bool = True  # mira velas, contado, contratos u ordenes de atras: lo que se lee por dias si no cabe de una vez
    corta: bool = False  # su estado se deshace solo en horas: el de un cambio de hace mas de una semana ya no dura


def avanza(c: Clase, est: Estado, marcas: Iterator[tuple[int, Any, str]], ahora: int | None = None) -> list[Cambio]:
    """Lleva `est` por las marcas posteriores a la ultima vista y devuelve los cambios. Con `ahora`, se para en la primera marca
    sin dato que todavia esta en su gracia: el dato puede llegar en la vuelta siguiente."""
    out: list[Cambio] = []
    for e, valor, nota in marcas:
        if e <= est.vista:
            continue
        if est.mudo and valor is not None and c.calla and est.a != c.inicial and e - est.desde >= c.calla:
            est.a = c.inicial  # a lo que se rearma solo le dio tiempo mientras nadie miraba: lo que se lee ahora es otra cosa
        leido = SIN_DATO if valor is None else c.lee(valor, est)
        if leido == SIN_DATO:
            if ahora is not None and ahora - e < c.gracia:
                break
            est.vista = e
            est.sin = (est.sin[0] if est.sin else e, nota)
            est.mudo = (*est.mudo[:2], e) if est.mudo else (est.buena, e, e)
            est.mudas.add(e)
            est.candidato, est.veces = None, 0
            est.firma(e, None)
            continue
        est.firma(e, valor)
        if est.sin:
            est.callados.append((est.sin[0], e, est.sin[1]))
        est.vista, est.buena, est.sin = e, e, None
        if leido is None or leido == est.a:
            est.candidato, est.veces = None, 0
            if leido is not None:
                est.mudo = None
            continue
        if leido == c.inicial and e - est.desde < c.calla:
            est.candidato, est.veces = None, 0
            continue
        if leido != est.candidato:
            est.candidato, est.visto, est.veces = leido, e, 0
        est.veces += 1
        if est.veces < c.veces.get(leido, 1):
            continue
        antes, mudo = est.a, est.mudo
        caso = c.caso(valor, est)
        est.a, est.desde, est.caso = leido, e, caso
        est.candidato, est.veces, est.mudo = None, 0, None
        if antes is None or leido == c.inicial:
            continue
        datos = {k: v for k, v in caso.items() if k != "n"}
        if mudo:
            desde = mudo[1] if mudo[0] is None else mudo[0]
            datos["silencio"] = {"desde": iso(desde), "hasta": iso(est.visto), "minutos": max((mudo[2] - desde) // 60, 1)}
        out.append(Cambio(e, c.nombre, antes, leido, c.lados.get(leido, 0), caso["n"], datos))
    return out


def iso(e: int) -> str:
    return datetime.fromtimestamp(e, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch(texto: str) -> int:
    return int(datetime.fromisoformat(texto).timestamp())


# ----------------------------------------------------------------------------------------------- saltos: OI y ordenes grandes
SUBE, BAJA, REARMA, SALTO_CALLA = 4.0, 2.0, "normal", 4 * HORA
OI_VELAS = 12  # los 60 minutos en que se mide el cambio de los contratos
OI_LAPSO_MAX = 2 * DIA + HORA  # hasta aqui se ha medido que la linea crece con la raiz del tiempo (t52a/tablas/LAPSO_OI.tsv)
SIN_CLASE = "sin clasificar"


def lee_salto(valor: tuple[float, ...], est: Estado, arriba: str, abajo: str) -> str:
    """Avisa con 4 desviaciones o mas; se rearma con menos de 2, y no antes de `calla`."""
    z = valor[0]
    if est.a in (arriba, abajo):
        return REARMA if abs(z) < BAJA else est.a
    return arriba if z >= SUBE else abajo if z <= -SUBE else REARMA


def salto_oi(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """El cambio de los contratos abiertos en 60 minutos, EN MONEDAS, en desviaciones de los 30 dias anteriores.

    Si la lectura de hace 60 minutos falta, se compara con la ultima buena de antes de ella y la linea se lleva a ese plazo como el
    estudio lleva su sigma: por la raiz del tiempo. Asi lo que paso mientras nadie miraba sale en la primera lectura que vuelve. Tras
    mas de una hora callada, si el plazo pasa de lo medido o falta historia, el cambio sale igual, sin clasificar."""
    x, es = s.col["oi"], cubos(a, z, VELA)
    if not es:
        return

    def hace() -> tuple[list[float], list[tuple[float, int]], list[int]]:
        lx = [math.log(y) if y > 0 else NAN for y in x]  # un OI de 0 es un fallo de la fuente; NaN > 0 es falso
        d = [NAN] * min(OI_VELAS, len(lx)) + [lx[i] - lx[i - OI_VELAS] for i in range(OI_VELAS, len(lx))]
        ultima, buenas = -1, []
        for i, y in enumerate(lx):
            ultima = i if y == y else ultima
            buenas.append(ultima)
        return lx, normales(d, 8640, 4320), buenas

    lx, normal, buenas = s.de("salto_oi", hace)
    for e in es:
        i = e // VELA - 1 - s.i0
        if not (0 <= i < len(lx)) or lx[i] != lx[i]:
            yield e, None, "l"
            continue
        j = buenas[i - OI_VELAS] if i >= OI_VELAS else -1
        sd, n = normal[i]
        if j < 0:
            yield e, None, "h" if sd != sd else "g"
            continue
        velas_, d = i - j, lx[i] - lx[j]
        if sd == sd and velas_ * VELA <= OI_LAPSO_MAX:
            yield e, (d / (sd * math.sqrt(velas_ / OI_VELAS)), math.expm1(d), n, velas_ * VELA), ""
        elif velas_ >= 2 * OI_VELAS or (velas_ > OI_VELAS and buenas[i - 1] == j):  # callo una hora o mas
            yield e, (None, math.expm1(d), n, velas_ * VELA), ""
        else:
            yield e, None, "h"


def lee_salto_oi(v: tuple[Any, ...], est: Estado) -> str:
    if v[0] is None:
        return SIN_CLASE if abs(v[1]) >= 5e-5 else REARMA  # menos de 0,01 % se dice 0,00 %: son los mismos contratos
    return lee_salto(v, est, "sube", "baja")


def caso_salto_oi(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    z, cambio, n, lapso = v
    return {**({} if z is None else {"z": round(z, 2)}), "cambio_pct": round(100 * cambio, 2),
            **({} if lapso == HORA else {"en_minutos": lapso // 60}), "n": n}


def umbral_ballena(tamanos: Mapping[int, Mapping[int, float]], dia: int, dias: int = 7, minimo: int = 5, parte: float = 0.001) -> int | None:
    """El escalon desde el que las ordenes son, como mucho, una de cada mil: con los 7 dias que acaban ANTES DE AYER (el de ayer se
    da por contado hasta las 23 h de hoy: usarlo haria que la misma hora tuviera dos umbrales). None con menos de 5 dias."""
    hay = [tamanos[d] for d in range(dia - (dias + 1) * DIA, dia - DIA, DIA) if d in tamanos]
    if len(hay) < minimo:
        return None
    n: Counter[int] = Counter()
    for x in hay:
        n.update(x)
    total, encima, corte = sum(n.values()), 0.0, max(n) + 1
    for k in sorted(n, reverse=True):
        encima += n[k]
        if encima > parte * total:
            break
        corte = k
    return corte


def ballena(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """Compras menos ventas de la hora en ordenes por encima de una de cada mil, en desviaciones de los 30 dias anteriores."""
    es = cubos(a, z, HORA)
    if not es:
        return

    def hace() -> tuple[int, list[float], list[tuple[float, int]], dict[int, int | None]]:
        if not s.grandes:
            return 0, [], [], {}
        h0, h1 = min(s.grandes), max(s.grandes)
        corte = {d: umbral_ballena(s.tamanos, d) for d in range(h0 // DIA * DIA, h1 + 1, DIA)}
        neto = []
        for h in range(h0, h1 + 1, HORA):
            k = corte[h // DIA * DIA]
            x = s.grandes.get(h)
            neto.append(NAN if x is None or k is None else sum(y for j, y in x.items() if j >= k))
        return h0, neto, desviaciones(neto, 720, 360), corte

    h0, neto, zz, corte = s.de("ballena", hace)
    for e in es:
        i = (e - HORA - h0) // HORA
        if not (0 <= i < len(neto)) or neto[i] != neto[i]:
            yield e, None, "l" if not neto or corte.get((e - HORA) // DIA * DIA) is not None else "h"
        elif not cubierta(s, "binance_usdm", e - HORA, e):
            yield e, None, "g"
        elif zz[i][0] != zz[i][0]:
            yield e, None, "h"
        else:
            yield e, (zz[i][0], neto[i], 2 ** (corte[(e - HORA) // DIA * DIA] / 2), zz[i][1]), ""


def caso_ballena(v: tuple[float, float, float, int], est: Estado) -> dict[str, Any]:
    return {"z": round(v[0], 2), "neto_usd": round(v[1]), "umbral_usd": round(v[2]), "n": v[3]}


# ---------------------------------------------------------------------------------------------------- quien empuja y el pasivo
def empuja(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """El flujo neto de 4 h del contado y el de futuros, cada uno en sus desviaciones de los 30 dias anteriores, mirado cada hora."""
    es = cubos(a, z, HORA)
    if not es:
        return

    def hace() -> tuple[int, dict[str, list[tuple[float, int]]]]:
        h0 = (s.i0 * VELA // HORA + 1) * HORA
        horas = range(h0, s.hasta + 1, HORA)
        return h0, {k: desviaciones([s.suma(k, e, 4 * HORA) for e in horas], 720, 360) for k in ("ds", "d")}

    h0, zz = s.de("empuja", hace)
    for e in es:
        i = (e - h0) // HORA
        con, fut = (zz[k][i] if 0 <= i < len(zz[k]) else (NAN, 0) for k in ("ds", "d"))
        if con[0] == con[0] and fut[0] == fut[0]:
            yield e, (con[0], fut[0], min(con[1], fut[1])), ""
        elif s.suma("ds", e, 4 * HORA) != s.suma("ds", e, 4 * HORA) or s.suma("d", e, 4 * HORA) != s.suma("d", e, 4 * HORA):
            yield e, None, "l" if s.en("d", e) != s.en("d", e) or s.en("ds", e) != s.en("ds", e) else "g"
        else:
            yield e, None, "h"


def lee_empuja(v: tuple[float, float, int], est: Estado) -> str | None:
    m = abs(v[0]) - abs(v[1])
    return "spot" if m > 0.5 else "futuros" if m < -0.5 else None


def caso_empuja(v: tuple[float, float, int], est: Estado) -> dict[str, Any]:
    return {"z_spot": round(v[0], 2), "z_futuros": round(v[1], 2), "n": v[2]}


def area_de_valor(s: Serie, e: int, cubos_: int = 50) -> tuple[float, float] | None:
    """(VAL, VAH) del 70 % del volumen de 24 h, por precio tipico en 50 cubos entre su minimo y su maximo."""
    z = e // VELA - s.i0
    filas = [((h + b + c) / 3, v) for h, b, c, v in
             zip(*(s.col[k][max(z - 288, 0):max(z, 0)] for k in ("h", "l", "c", "v")), strict=False) if h + b + c + v == h + b + c + v]
    if len(filas) < MINIMO * 288:
        return None
    lo, hi = min(f[0] for f in filas), max(f[0] for f in filas)
    ancho = max(hi - lo, 1e-12)
    pf = [0.0] * cubos_
    for t, v in filas:
        pf[min(int((t - lo) / ancho * cubos_), cubos_ - 1)] += v
    izq = der = pf.index(max(pf))
    ac, meta = pf[izq], 0.7 * sum(pf)
    while ac < meta and (izq > 0 or der < cubos_ - 1):
        baja = pf[izq - 1] if izq > 0 else -1.0
        sube = pf[der + 1] if der < cubos_ - 1 else -1.0
        if sube >= baja:
            der += 1
            ac += sube
        else:
            izq -= 1
            ac += baja
    paso = (hi - lo) / cubos_
    return lo + izq * paso, lo + (der + 1) * paso


def velas(s: Serie, paso: int) -> tuple[int, list[tuple[float, float, float, float] | None]]:
    """(cierre de la primera, velas cerradas de `paso` segundos): (maximo, minimo, cierre, delta); None si le falta mas del 10 %."""

    def hace() -> tuple[int, list[tuple[float, float, float, float] | None]]:
        primero = (-(-s.i0 * VELA // paso) + 1) * paso
        out: list[tuple[float, float, float, float] | None] = []
        for e in range(primero, s.hasta + 1, paso):
            h, b, c, d = (s.tramo(k, e, paso) for k in ("h", "l", "c", "d"))
            out.append((max(h), min(b), c[-1], sum(d)) if min(map(len, (h, b, c, d))) >= MINIMO * paso / VELA else None)
        return primero, out

    return s.de(("velas", paso), hace)


def atr_pct(s: Serie, e: int, paso: int, n: int = 14) -> float | None:
    """La media de los rangos verdaderos de las ultimas 14 velas cerradas de `paso`, en % del ultimo cierre."""
    primero, v = velas(s, paso)
    j = (e // paso * paso - primero) // paso
    tr = v[j - n:j + 1] if j >= n else []
    if len(tr) < n + 1 or any(x is None for x in tr):
        return None
    rangos = [max(x[0] - x[1], abs(x[0] - y[2]), abs(x[1] - y[2])) for y, x in zip(tr, tr[1:], strict=False)]
    return 100 * sum(rangos) / n / tr[-1][2]


def pasivo(s: Serie, a: int, z: int, paso: int) -> Iterator[tuple[int, Any, str]]:
    """Lo que hace falta para `_classify_passive` (app/scalp_logic.py), mirado cada hora con la ventana de `paso`."""
    for e in cubos(a, z, HORA):
        fut, vol, con = s.suma("d", e, paso), s.suma("v", e, paso), s.suma("ds", e, paso)
        precio, antes = s.en("c", e), s.en("c", e - paso)
        if precio != precio or s.en("ds", e) != s.en("ds", e):
            yield e, None, "l"
            continue
        area = s.de(("area", e), partial(area_de_valor, s, e))
        if fut + vol + con + antes != fut + vol + con + antes or area is None:
            yield e, None, "g"
            continue
        yield e, (fut, vol, 100 * (precio / antes - 1), con, precio, *area, atr_pct(s, e, paso), paso // VELA), ""


def lee_pasivo(v: tuple[Any, ...], est: Estado) -> str:
    """La misma regla que `_classify_passive` (tests/test_cambios.py las compara), sin su confianza."""
    fut, vol, mueve, con, precio, val, vah, atr, _ = v
    if vol > 0 and abs(fut) / vol >= 0.10:
        margen = 0.5 * (atr or 0.4)
        if fut < 0 and mueve >= -margen and con > 0 and precio < vah:
            return "acumulacion"
        if fut > 0 and mueve <= margen and con < 0 and precio > val:
            return "distribucion"
    return "neutral"


def caso_pasivo(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    return {"parte_agresiva": round(abs(v[0]) / v[1], 3), "precio_pct": round(v[2], 2), "spot": round(v[3], 2), "n": v[8]}


# ------------------------------------------------------------------------------------------------------------- divergencias
K_PIVOTE, SEPARACION = 3, 60


def divergencia(s: Serie, a: int, z: int, paso: int) -> Iterator[tuple[int, Any, str]]:
    """Con los dos ultimos maximos (o minimos) confirmados de las velas de `paso`: el precio pasa el anterior y el flujo agresivo
    acumulado de futuros no. Se sabe al cerrar la tercera vela tras el pivote."""
    k, es = K_PIVOTE, cubos(a, z, paso)
    if not es:
        return
    primero, v = velas(s, paso)

    def hace() -> tuple[dict[int, list[int]], list[int], list[float]]:
        """Los pivotes de cada lado, cuantas velas malas hay hasta cada una y el flujo acumulado."""
        pivotes: dict[int, list[int]] = {-1: [], 1: []}
        for p in range(k, len(v) - k):
            w = v[p - k:p + k + 1]
            if any(x is None for x in w):
                continue
            for lado, i, signo in ((-1, 0, 1), (1, 1, -1)):
                x = [signo * y[i] for y in w]
                if x[k] > max(x[:k]) and x[k] >= max(x[k + 1:]):
                    pivotes[lado].append(p)
        malas, cvd = [0], [0.0]
        for x in v:
            malas.append(malas[-1] + (x is None))
            cvd.append(cvd[-1] + (x[3] if x is not None else 0.0))
        return pivotes, malas, cvd[1:]

    pivotes, malas, cvd = s.de(("pivotes", paso), hace)
    for e in es:
        j = (e - primero) // paso
        if not (0 <= j < len(v)) or v[j] is None:
            yield e, None, "l" if s.en("d", e) != s.en("d", e) else "g"
            continue
        p2, vistos, corta = j - k, [], False
        for lado, i, signo in ((-1, 0, 1), (1, 1, -1)):
            pos = s.de(("pos", paso, lado), lambda x=pivotes[lado]: {p: n for n, p in enumerate(x)}).get(p2)
            if not pos:
                continue
            p1 = pivotes[lado][pos - 1]
            if p2 - p1 > SEPARACION:
                continue
            if malas[j + 1] != malas[p1]:
                corta = True  # hay velas sin dato por medio: el flujo acumulado no se puede comparar
            elif signo * (v[p2][i] - v[p1][i]) > 0 and lado * (cvd[p2] - cvd[p1]) > 0:
                vistos.append((lado, v[p1][i], v[p2][i], cvd[p2] - cvd[p1], p2 - p1))
        yield (e, None, "g") if corta and not vistos else (e, tuple(vistos), "")


def lee_divergencia(v: tuple[Any, ...], est: Estado) -> str:
    return "ninguna" if not v else "ambas" if len(v) == 2 else "alcista" if v[0][0] > 0 else "bajista"


def caso_divergencia(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    if not v:
        return {"n": 0}
    _, antes, ahora, flujo, separadas = v[0]
    return {"extremo_anterior": antes, "extremo": ahora, "flujo_entre_los_dos": round(flujo, 2), "n": separadas}


# --------------------------------------------------------------------------------------------- la sigma del dia, regimen y rango
def varianzas(s: Serie) -> dict[int, float]:
    """ln de la varianza de cada dia UTC, de sus velas de 4 h (Garman-Klass). Con 5 de 6 se lleva al dia entero; con menos, no hay."""
    por: dict[int, list[float]] = {}
    for t, (o, h, b, c) in s.velas4h.items():
        por.setdefault(t // DIA * DIA, []).append(0.5 * math.log(h / b) ** 2 - (2 * math.log(2) - 1) * math.log(c / o) ** 2)
    return {d: math.log(sum(x) * 6 / len(x)) for d, x in por.items() if len(x) >= 5 and sum(x) > 0}


def sigmas(s: Serie, pesos: Sequence[float]) -> dict[int, float]:
    """La sigma prevista de cada dia con los dias ANTERIORES (HAR: ayer, 7 y 30 dias); existe desde sus 00:00Z."""

    def hace() -> dict[int, float]:
        y, out = varianzas(s), {}
        for d in range(min(y, default=0), max(y, default=-DIA) + 2 * DIA, DIA):
            x = [y[d - k * DIA] for k in range(1, 31) if d - k * DIA in y]
            x7 = [y[d - k * DIA] for k in range(1, 8) if d - k * DIA in y]
            if d - DIA in y and len(x) >= 27 and len(x7) >= 6:
                out[d] = math.exp(0.5 * (pesos[0] + pesos[1] * y[d - DIA] + pesos[2] * sum(x7) / len(x7) + pesos[3] * sum(x) / len(x)))
        return out

    return s.de("sigmas", hace)


def regimen(s: Serie, a: int, z: int, pesos: Sequence[float]) -> Iterator[tuple[int, Any, str]]:
    """La sigma del dia contra los tercios de las de los 365 dias anteriores."""
    es = cubos(a, z, DIA)
    if not es:
        return
    sig = sigmas(s, pesos)
    for d in es:
        previas = [sig[x] for x in range(d - 365 * DIA, d, DIA) if x in sig]
        if d not in sig:
            yield d, None, "l" if sig else "h"
        elif len(previas) < 180:
            yield d, None, "h"
        else:
            yield d, (sig[d], cuantil(previas, 1 / 3), cuantil(previas, 2 / 3), len(previas)), ""


NIVELES = ("tranquilo", "medio", "movido")


def lee_regimen(v: tuple[float, float, float, int], est: Estado, margen: float = 1.05) -> str:
    """Se cambia de tercio al pasar su linea por mas del 5 %."""
    x, *q = v[:3]
    if est.a is None:
        return NIVELES[(x > q[0]) + (x > q[1])]
    k = NIVELES.index(est.a)
    while k < 2 and x > q[k] * margen:
        k += 1
    while k > 0 and x < q[k - 1] / margen:
        k -= 1
    return NIVELES[k]


def caso_regimen(v: tuple[float, float, float, int], est: Estado) -> dict[str, Any]:
    return {"sigma_dia_pct": round(100 * v[0], 2), "lineas_pct": [round(100 * v[1], 2), round(100 * v[2], 2)], "n": v[3]}


RANGO_ANCHO, RANGO_TOPE = 1.25, 7 * DIA


def rango(s: Serie, a: int, z: int, pesos: Sequence[float]) -> Iterator[tuple[int, Any, str]]:
    """Cada hora: el cierre, el maximo y el minimo de 24 h y la sigma del dia (None lo que falte)."""
    es = cubos(a, z, HORA)
    if not es:
        return
    sig = sigmas(s, pesos)
    for e in es:
        c = s.en("c", e)
        if c != c:
            yield e, None, "l"
            continue
        h, b = s.tramo("h", e, DIA), s.tramo("l", e, DIA)
        hay = min(len(h), len(b)) >= MINIMO * 288
        x = sig.get(e // DIA * DIA)
        yield e, (c, max(h) if hay else None, min(b) if hay else None, x, e), "g" if not hay else "s"


def lee_rango(v: tuple[Any, ...], est: Estado) -> str | None:
    """Entra si el recorrido de 24 h no pasa de 1,25 sigmas del dia. La caja queda fija: se sale con un cierre horario fuera de
    ella, y a los 7 dias caduca callada."""
    c, h, b, x, e = v
    if est.a == "en rango":
        if c > est.caso["hasta"]:
            return "sale por arriba"
        if c < est.caso["desde"]:
            return "sale por abajo"
        return "fuera" if e - est.desde >= RANGO_TOPE else est.a
    if h is None or x is None:
        return SIN_DATO
    return "en rango" if math.log(h / b) <= RANGO_ANCHO * x else est.a


def caso_rango(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    if est.a == "en rango":  # sale: se queda con la caja de la que sale
        return {"desde": est.caso["desde"], "hasta": est.caso["hasta"], "cierre": v[0], "n": 288}
    return {"desde": v[2], "hasta": v[1], "sigma_dia_pct": round(100 * v[3], 2) if v[3] else None, "n": 288}


# ------------------------------------------------------------------------------------------------------------------- funding
PAGO, SABIDO = 8 * HORA, HORA + VELA  # la tasa ya pagada se da por firme en la serie a la hora del pago
NEUTRO, NORMAL_F = 1e-5, 1e-4
EXTREMO_DIAS, EXTREMO_MIN = 90, 45  # los del estudio: 270 pagos cada 8 h, y al menos la mitad


def pon_pagos(s: Serie) -> None:
    """Cuando se pago, cada cuanto y a cuanto por 8 h, leido de los propios pagos: las horas que la bolsa anuncio y, donde no se
    guardaron, aquellas en que cambia la tasa de la serie. Sin una cosa ni otra, el plazo sigue como estaba (8 h al empezar): un plazo
    mas largo solo lo dice la bolsa, porque dos pagos seguidos a la misma tasa no se ven en la serie."""
    s.pagos, s.cada, s.funding = [], {}, {}
    if not s.tasas:
        return
    cambia = {h for h, y in s.tasas.items() if s.tasas.get(h - HORA, y) != y}
    anunciadas = sorted(s.proximos)
    p, paso = -(-min(s.tasas) // PAGO) * PAGO, PAGO
    while p + SABIDO <= s.hasta:
        i = bisect_right(anunciadas, p)
        if i < len(anunciadas) and anunciadas[i] <= p + PAGO:
            sigue = anunciadas[i]
        else:
            sigue = next((h for h in range(p + HORA, p + paso, HORA) if h in cambia), p + paso)
        if s.pagos:
            s.cada[p] = p - s.pagos[-1]
        s.pagos.append(p)
        tasa = next((s.tasas[h] for h in range(p, min(p + 4 * HORA, sigue), HORA) if h in s.tasas), None)
        if tasa is not None:
            s.funding[p] = tasa * (PAGO / s.cada.get(p, PAGO))
        p, paso = sigue, sigue - p


def funding(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """Cada pago de Binance: la tasa por 8 h; el 95 %, el 5 % y la mitad de los 90 dias anteriores, y cada cuanto se paga."""
    def sabidos() -> tuple[list[int], list[float]]:
        ts = sorted(s.funding)
        return ts, [s.funding[t] for t in ts]

    ts, fs = s.de("sabidos", sabidos)
    es = cubos(a - SABIDO, z - SABIDO, PAGO) if s.pagos is None else s.pagos[bisect_right(s.pagos, a - SABIDO):bisect_right(s.pagos, z - SABIDO)]
    for e in es:
        f = s.funding.get(e)
        if f is None:
            yield e + SABIDO, None, "l"
            continue

        def hace(e: int = e) -> tuple[float, float, float, int]:
            i, j = bisect_left(ts, e - EXTREMO_DIAS * DIA), bisect_left(ts, e)
            x = fs[i:j]
            if sum(s.cada.get(t, PAGO) for t in ts[i:j]) < EXTREMO_MIN * DIA:
                return NAN, NAN, NAN, len(x)
            return cuantil(x, 0.95), cuantil(x, 0.05), cuantil(x, 0.5), len(x)

        yield e + SABIDO, (f, *s.de(("pagos", e), hace), e, s.cada.get(e, PAGO) // HORA), ""


def funding_extremo(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    for e, v, nota in funding(s, a, z):
        yield (e, None, "h") if v is not None and v[1] != v[1] else (e, v, nota)


def lee_signo(v: tuple[Any, ...], est: Estado) -> str | None:
    return "positivo" if v[0] >= NEUTRO else "negativo" if v[0] <= -NEUTRO else None


def lee_extremo(v: tuple[Any, ...], est: Estado) -> str:
    f, alto, bajo = v[:3]
    dice = "alto" if f > alto and f > NORMAL_F else "bajo" if f < bajo and f < 0 else None
    if dice:
        return dice
    if est.a in ("alto", "bajo"):
        cruza = f <= est.caso["mitad"] if est.a == "alto" else f >= est.caso["mitad"]
        return "normal" if cruza else est.a
    return "normal"


def lee_intervalo(v: tuple[Any, ...], est: Estado) -> str:
    return f"cada {v[6]} h"


def caso_intervalo(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    return {"cada_h": v[6], "pago": iso(v[5]), "n": 2}


def caso_signo(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    return {"tasa_8h_pct": round(100 * v[0], 5), "cada_h": v[6], "pago": iso(v[5]), "n": 1}


def caso_extremo(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    return {"tasa_8h_pct": round(100 * v[0], 5), "linea_pct": round(100 * (v[1] if v[0] > 0 else v[2]), 5), "mitad": v[3],
            "cada_h": v[6], "pago": iso(v[5]), "n": v[4]}


# ----------------------------------------------------------------------------------------- huecos por bolsa y registro de T32
SEGUIDOS = 5
CON_DATOS = "con datos"


def cubierta(s: Serie, venue: str, a: int, z: int) -> bool:
    """Si el 90 % de los minutos de [a, z) se escucharon."""
    buenos = sum(max(min(y, z) - max(x, a), 0) for x, y in s.tramos.get(venue, ()))
    return buenos >= MINIMO * (z - a)


def hueco(s: Serie, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """Cada minuto cerrado: (e, las bolsas que callan con sus minutos seguidos -15 como mucho-, las que llevan cinco buenos). Un minuto
    sin fila, o con menos de 30 s, tras el primero bueno de esa bolsa, no se escucho."""
    oidas, punta = {v: s.oidas[v] for v in VENUES if v in s.oidas}, dict.fromkeys(VENUES, 0)
    for e in cubos(a, z, 60):
        callan, hablan = [], []
        for v, oida in oidas.items():
            if e <= oida:
                continue
            tramos, i = s.tramos.get(v, []), punta[v]
            while i < len(tramos) and tramos[i][1] < e:
                i += 1
            punta[v] = i
            if i < len(tramos) and tramos[i][0] < e:
                if e - tramos[i][0] >= SEGUIDOS * 60:
                    hablan.append(v)
            else:
                callan.append((v, min((e - (tramos[i - 1][1] if i else oida)) // 60, 3 * SEGUIDOS)))
        yield (e, (e, tuple(callan), tuple(hablan)), "") if any(e > x for x in oidas.values()) else (e, None, "l")


def _corte(v: tuple[Any, ...], est: Estado) -> tuple[set[str], dict[str, int], bool]:
    """(las que ya se dijeron y siguen calladas, las demas que callan ahora -> desde cuando, si con ellas empieza otro corte)."""
    e, callan, hablan = v
    dichas = set(est.caso["bolsas"]) - set(hablan) if est.a != CON_DATOS else set()
    otras = {b: e - 60 * m for b, m in callan if b not in dichas and m >= SEGUIDOS - 2}
    largas = [t for t in otras.values() if e - t >= SEGUIDOS * 60]
    return dichas, otras, bool(largas) and (not dichas or max(largas) - epoch(est.caso["inicio"]) > SEGUIDOS * 60)


def lee_hueco(v: tuple[Any, ...], est: Estado) -> str:
    """Una linea por corte: la escribe la primera bolsa que lleva cinco minutos callada, con todas las que callan entonces. La que cae
    en los cinco minutos siguientes es del mismo corte y no dice nada mas; una que cae mas tarde es otro. Volver no se escribe."""
    dichas, otras, nuevo = _corte(v, est)
    if nuevo:
        n = len(dichas) + len(otras)
        dice = f"sin datos de {n} de {len(VENUES)}"
        return dice if dice != est.a else f"sin datos de otras: {n} de {len(VENUES)}"
    if not dichas:
        return CON_DATOS
    est.caso = {**est.caso, "bolsas": [b for b in VENUES if b in dichas or v[0] - otras.get(b, v[0]) >= SEGUIDOS * 60]}
    return str(est.a)


def caso_hueco(v: tuple[Any, ...], est: Estado) -> dict[str, Any]:
    """`inicio`: el primer minuto sin escuchar de este corte; `ya_callaban`, las de un corte anterior que no han vuelto."""
    dichas, otras, nuevo = _corte(v, est)
    if not nuevo:
        return {"n": SEGUIDOS}
    ya = {"ya_callaban": [b for b in VENUES if b in dichas]} if dichas else {}
    return {"inicio": iso(min(otras.values())), "bolsas": [b for b in VENUES if b in dichas or b in otras], **ya, "n": SEGUIDOS}


def tendencia(s: Serie, a: int, z: int, marco: str) -> Iterator[tuple[int, Any, str]]:
    """Los cambios que apunto el registro de T32 (tendencia_giro). Cada uno son dos marcas: el estado que habia y el nuevo."""
    if s.giros is None:
        yield z, None, "r"
        return
    for e, de, al in s.giros.get(marco, ()):
        if a < e <= z:
            yield e - 1, (de, False), ""
            yield e, (al, True), ""


def lee_tendencia(v: tuple[str, bool], est: Estado) -> str | None:
    """La marca de antes solo dice el estado que habia si aun no se sabia: nunca cambia nada."""
    return v[0] if v[1] or est.a is None else None


SENTIDO = {"sube": "más altos", "baja": "más bajos"}
_PERP = "velas de 5 min del perpetuo de Binance"

CLASES: dict[str, Clase] = {c.nombre: c for c in (
    *(Clase(f"tendencia_{m}", partial(tendencia, marco=m), lee_tendencia, lambda v, est: {"n": 4}, "registro de tendencias (T32), definición E",
            lados={"sube": 1, "baja": -1}, gracia=0, hondo=False) for m in ("1h", "4h", "1d")),
    Clase("ballena", ballena, partial(lee_salto, arriba="compran", abajo="venden"), caso_ballena,
          "órdenes de futuros de Binance (orderflow_orden)", REARMA, calla=SALTO_CALLA, lados={"compran": 1, "venden": -1},
          gracia=2 * HORA, historia=31 * DIA, corta=True),
    *(Clase(f"pasivo_{m}", partial(pasivo, paso=MARCOS[m][0]), lee_pasivo, caso_pasivo, f"{_PERP} y spot de Binance", "neutral",
            {"neutral": 2}, lados={"acumulacion": 1, "distribucion": -1}, corta=True) for m in ("1h", "4h", "8h")),
    *(Clase(f"divergencia_{m}", partial(divergencia, paso=MARCOS[m][0]), lee_divergencia, caso_divergencia, _PERP, "ninguna",
            lados={"alcista": 1, "bajista": -1}, historia=66 * MARCOS[m][0], corta=True) for m in ("1h", "4h")),
    Clase("rango", partial(rango, pesos=()), lee_rango, caso_rango, f"{_PERP} y de 4 h", "fuera",
          lados={"sale por arriba": 1, "sale por abajo": -1}, historia=DIA),
    Clase("regimen_vol", partial(regimen, pesos=()), lee_regimen, caso_regimen, "velas de 4 h del perpetuo de Binance",
          gracia=6 * HORA, historia=30 * DIA, hondo=False),
    Clase("salto_oi", salto_oi, lee_salto_oi, caso_salto_oi,
          "contratos abiertos de Binance, en monedas (derivados_vivo)", REARMA, calla=SALTO_CALLA, historia=31 * DIA, corta=True),
    Clase("funding_signo", funding, lee_signo, caso_signo, "funding de Binance (funding_rate)", gracia=3 * HORA, historia=DIA, hondo=False),
    Clase("funding_extremo", funding_extremo, lee_extremo, caso_extremo, "funding de Binance (funding_rate)", "normal",
          gracia=3 * HORA, historia=EXTREMO_DIAS * DIA, hondo=False),
    Clase("funding_intervalo", funding, lee_intervalo, caso_intervalo, "horas de pago de Binance (derivados_vivo y funding_rate)",
          gracia=3 * HORA, historia=DIA, hondo=False),
    Clase("empuja", empuja, lee_empuja, caso_empuja, f"{_PERP} y spot de Binance", veces={"spot": 2, "futuros": 2},
          historia=31 * DIA),
    Clase("hueco", hueco, lee_hueco, caso_hueco, "cobertura de la captura (orderflow_cobertura)", CON_DATOS, historia=HORA, hondo=False),
)}


def marcas(c: Clase, s: Serie, activo: str, a: int, z: int) -> Iterator[tuple[int, Any, str]]:
    """Las marcas de una clase en (a, z]; las dos que usan la sigma del dia llevan los pesos de su moneda."""
    if c.nombre in ("rango", "regimen_vol"):
        return c.marcas(s, a, z, pesos=MEDIDO["sigma"]["pesos"][activo])
    return c.marcas(s, a, z)


# ------------------------------------------------------------------------------------------- lo que le falta a la tabla
@dataclass(frozen=True, slots=True)
class Fila:
    """La version mas alta de un cambio ya escrito."""

    e: int
    version: int
    de: str
    a: str
    lado: int
    caso: Mapping[str, Any]


def arranque(c: Clase, previa: Fila | None, inicio: int) -> Estado:
    """El estado desde el que se recorre si no hay memoria guardada: el del ultimo cambio escrito. Dura lo que dure en su clase, aunque
    el cambio sea mas viejo que lo que se relee: solo lo que se deshace en horas, y una caja caducada, vuelven a su estado callado."""
    if previa is None:
        return Estado(c.inicial, vista=inicio)
    vista = max(previa.e, inicio)
    if previa.e < inicio and (c.corta or (previa.a == "en rango" and inicio - previa.e >= RANGO_TOPE)):
        return Estado(c.inicial, vista=vista)
    return Estado(previa.a, previa.e, dict(previa.caso), vista=vista, buena=vista)


def releido(antes: Estado | None, ahora: Estado, desde: int) -> float:
    """Desde que dia lo leido ya no es lo que se leyo al juzgarlo; infinito si es lo mismo, o si no se sabe que se leyo."""
    if antes is None:
        return math.inf
    return min((d * DIA for d in ahora.huella.keys() | antes.huella.keys() if d >= desde // DIA and ahora.huella.get(d) != antes.huella.get(d)),
               default=math.inf)


def compara(clase: str, hechos: Sequence[Cambio], filas: Mapping[int, Fila], desde: int, hasta: int,
            firme: float) -> list[tuple[Cambio, int]]:
    """(cambio, version) que le faltan a la tabla en (desde, hasta] para decir lo que dicen ahora los datos. Nunca se reescribe: lo
    que ya no sale añade una version que se queda donde estaba (a = de). Antes de `firme` falta historia de la que hubo al escribirlo,
    o se ha leido lo mismo que entonces: ahi se añade lo que falte, pero no se corrige nada. Lo que escribio otra logica, tampoco."""
    out, vistos = [], set()
    filas = {e: f for e, f in filas.items() if desde < e <= hasta}
    for h in hechos:
        if not desde < h.e <= hasta:
            continue
        vistos.add(h.e)
        f = filas.get(h.e)
        if f is None:
            out.append((h, 1))
        elif (f.de, f.a, f.lado) != (h.de, h.a, h.lado) and _corregible(f, firme):
            out.append((h, f.version + 1))
    for e, f in filas.items():
        if e not in vistos and f.de != f.a and _corregible(f, firme):
            out.append((Cambio(e, clase, f.de, f.de, 0, 0, {"anula": f.version}), f.version + 1))
    return sorted(out, key=lambda x: x[0].e)


def _corregible(f: Fila, firme: float) -> bool:
    return f.e >= firme and f.caso.get("logica", LOGICA) == LOGICA


# -------------------------------------------------------------------------------------------------------------- lo que se dice
def hhmm(texto: str) -> str:
    return texto[11:16] + " UTC"


def numero(x: float, decimales: int = 2) -> str:
    """12345.6 -> «12.345,60»."""
    return f"{x:,.{decimales}f}".translate(str.maketrans(",.", ".,"))


def precio(x: float) -> str:
    return numero(x, 0 if x >= 10_000 else 2)


def cuanto(minutos: int) -> str:
    """95 -> «1 h 35 min»."""
    dias, resto = divmod(minutos, 1440)
    trozos = [f"{n} {u}" for n, u in ((dias, "día" if dias == 1 else "días"), (resto // 60, "h"), (resto % 60, "min")) if n]
    return " ".join(trozos) or "menos de 1 min"


def el_dia(texto: str) -> str:
    return f"el {texto[:10]} a las {hhmm(texto)}"


def lista(nombres: Sequence[str]) -> str:
    return " y ".join([", ".join(nombres[:-1]), nombres[-1]] if len(nombres) > 1 else nombres)


def bolsas(cuales: Sequence[str]) -> str:
    return "ninguna bolsa" if len(cuales) == len(VENUES) else lista([BOLSA[b] for b in cuales])


MES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre")


def periodo(texto: str) -> str:
    """2024-01-01..2025-06-30 -> «enero de 2024 a junio de 2025»."""
    return " a ".join(f"{MES[int(x[5:7]) - 1]} de {x[:4]}" for x in texto.split(".."))


def texto(activo: str, clase: str, de: str, a: str, caso: Mapping[str, Any]) -> str:
    """Los textos del diseño (T52, seccion 4). Las cifras medidas salen de cambios_medido.json; ninguno aconseja."""
    familia, _, resto = clase.partition("_")
    cifras = MEDIDO["cifras"]
    if familia == "tendencia":
        dice = (f"{activo} pasa a máximos y mínimos {SENTIDO[a]} en velas de {MARCOS[resto][1]}. "
                "Describe lo que ya pasó: medido, no adelanta hacia dónde va.")
    elif familia == "ballena":
        dice = (f"Órdenes grandes {a} más de lo habitual en la última hora en {activo}. No se sabe quién es ni si sigue. "
                "Dirección: no demostrada.")
    elif familia == "salto":
        cambio = caso["cambio_pct"]
        quien = "Se abren contratos nuevos" if cambio > 0 else "Se cierran contratos"
        dice = (f"Los contratos abiertos {'suben' if cambio > 0 else 'bajan'} de golpe un {numero(abs(cambio))} % en {activo} "
                f"(contados en monedas). {quien}, no se sabe de qué lado.")
        if "en_minutos" in caso:
            dice = (f"Hay un {numero(abs(cambio))} % {'más' if cambio > 0 else 'menos'} de contratos abiertos en {activo} (contados en monedas) que "
                    f"{cuanto(caso['en_minutos'])} antes, en la última lectura con que comparar. ")
            dice += (f"No hay con qué decir si es mucho o poco para ese tiempo: {SIN_CLASE}." if a == SIN_CLASE else
                     f"Es más de lo habitual para ese tiempo. {quien}, no se sabe de qué lado.")
    elif familia == "pasivo":
        que = "Ventas agresivas absorbidas y spot comprando" if a == "acumulacion" else "Compras agresivas absorbidas y spot vendiendo"
        dice = f"{que}, en {MARCOS[resto][1]}."
        if a == "acumulacion":
            q = cifras["pasivo_largo_en_rango"]
            dice += (f" Medido dentro de un rango: la operación al alza simulada tras este aviso dio de media {'−' if q['neto_pb'] < 0 else ''}"
                     f"{numero(abs(q['neto_pb']) / 100)} %, con costes y hasta 24 horas ({q['n']} casos, {periodo(q['periodo'])}, los tres marcos juntos).")
        else:
            dice += " Medido, no adelanta hacia dónde va."
    elif familia == "divergencia":
        que = {"bajista": "bajista de {}: máximo más alto con menos compra agresiva", "alcista": "alcista de {}: mínimo más bajo con menos venta agresiva",
               "ambas": "de {} por los dos lados: máximo más alto con menos compra agresiva y mínimo más bajo con menos venta agresiva"}[a]
        dice = f"Divergencia {que.format(MARCOS[resto][1])}. Sale a menudo contra la tendencia de 1 hora. Medido, no adelanta hacia dónde va."
    elif familia == "empuja":
        dice = f"Ahora {'empuja spot' if a == 'spot' else 'empujan los futuros'} (antes, {'futuros' if a == 'spot' else 'spot'}). " \
               f"Este cambio dura unas {cifras['empuja_horas_mediana']['valor']} horas de mediana."
    elif familia == "regimen":
        dice = f"El mercado pasa de {de} a {a}. Cambia cuánto se mueve, no hacia dónde."
    elif familia == "rango":
        dice = (f"{activo} entra en rango entre {precio(caso['desde'])} y {precio(caso['hasta'])}." if a == "en rango" else
                f"{activo} sale del rango {a.removeprefix('sale ')}. Medido, salir no adelanta que siga.")
    elif clase == "funding_signo":
        dice = (f"El funding de Binance pasa a {a}: pagan los {'largos' if a == 'positivo' else 'cortos'}. "
                "Medido, no dice qué hará el precio.")
    elif clase == "funding_extremo":
        cada = "" if caso["cada_h"] == 8 else f", cobrado cada {horas(caso['cada_h'])}"
        dice = (f"El funding de Binance ({numero(caso['tasa_8h_pct'], 4)} % por 8 horas{cada}) está entre el 5 % más {a} de los últimos {EXTREMO_DIAS} días. "
                "Medido, no dice qué hará el precio.")
    elif clase == "funding_intervalo":
        dice = (f"Binance pasa a cobrar el funding de {activo} cada {horas(caso['cada_h'])} (antes, {de.replace(' h', ' horas')}). "
                "Aquí la tasa se sigue dando por 8 horas.")
    else:
        ya = caso.get("ya_callaban", [])
        nuevas = [b for b in caso["bolsas"] if b not in ya]
        dice = f"Sin datos de {bolsas(nuevas)} desde las {hhmm(caso['inicio'])}. "
        if ya:
            dice += f"{lista([BOLSA[b] for b in ya])} ya no {'daba' if len(ya) == 1 else 'daban'} datos. "
        dice += f"Lo que dependa de {'esa bolsa' if len(nuevas) == 1 else 'esas bolsas'} sale como sin dato, no como cero."
    if "silencio" in caso:
        x = caso["silencio"]
        dice += (f" No se pudo mirar durante {cuanto(x['minutos'])}: ocurrió en algún momento entre {el_dia(x['desde'])} y {el_dia(x['hasta'])}.")
    return dice


def horas(n: int) -> str:
    return "hora" if n == 1 else f"{n} horas"


def que_paso_despues(nuevas: Sequence[str], inicio: int, huecos: Mapping[str, tuple[int, int] | None], ahora: int) -> tuple[str, dict[str, Any]]:
    """Lo que dice AHORA la cobertura de un corte ya escrito. `huecos`: por bolsa, el primer tramo de cinco minutos o mas sin datos desde
    su inicio hasta el corte siguiente; None si no queda ninguno, o sea, se repuso. Uno que empieza ahora mismo es de un corte que aun no
    tiene su linea."""
    huecos = {b: None if h is not None and h[0] >= max(ahora - 600, inicio + 60) else h for b, h in huecos.items()}
    repuestas = [b for b in nuevas if huecos[b] is None]
    parte = {b: h for b in nuevas if (h := huecos[b]) is not None and h[0] > inicio + SEGUIDOS * 60}
    faltan = {b: h[1] for b in nuevas if (h := huecos[b]) is not None and b not in parte}
    sigue = min(ahora - 60 * (SEGUIDOS - 1), inicio + DIA)  # se mira un dia detras de cada corte
    callan = [b for b in faltan if faltan[b] >= sigue]
    trozos = []
    if repuestas:
        trozos.append("Se repuso después." if len(repuestas) == len(nuevas) else f"Se repuso después lo de {bolsas(repuestas)}.")
    if len(parte) == len(nuevas):  # todas: se dice que les falta, porque «lo de ninguna bolsa» seria lo contrario
        a, z = min(h[0] for h in parte.values()), max(h[1] for h in parte.values())
        uno = "" if len(set(parte.values())) == 1 else " un tramo"
        hasta = f"desde las {hhmm(iso(a))}" if z >= sigue else f"{'entre' if uno else 'de'} las {hhmm(iso(a))} {'y' if uno else 'a'} las {hhmm(iso(z))}"
        trozos.append(f"Se repuso después solo en parte: falta al menos{uno} {hasta}.")
    elif parte:
        trozos.append(f"Se repuso después solo en parte lo de {bolsas(list(parte))}.")
    vuelven = [b for b in faltan if b not in callan]
    if vuelven and not callan:
        ultima = max(faltan[b] for b in vuelven)
        quien = "Volvieron los datos" if len(vuelven) == len(nuevas) else f"Lo de {bolsas(vuelven)} sigue faltando; volvieron los datos"
        trozos.append(f"{quien} a las {hhmm(iso(ultima))}, tras {cuanto((ultima - inicio) // 60)}.")
    elif callan:
        cuando = "Todavía no hay" if ahora - inicio < DIA else "Un día después seguía sin haber"
        trozos.append(f"{cuando} datos de {bolsas(callan)}.")
    return " ".join(trozos), {"mirada": iso(ahora), "repuestas": repuestas, "repuestas_en_parte": list(parte),
                              "faltan_hasta": {b: None if b in callan else iso(z) for b, z in faltan.items()}}


def medido(clase: str, a: str) -> dict[str, Any]:
    """Lo que se midio de la clase, con su n; sin calibrar si el estudio no tuvo casos bastantes. En el rango, entrar y salir son
    dos medidas."""
    if clase == "rango":
        clase = "rango_entra" if a == "en rango" else "rango_sale"
    return MEDIDO["clases"][clase]


def en_contra(horas: Sequence[int]) -> str | None:
    if not horas:
        return None
    cuando = " y ".join(hhmm(iso(e)) for e in sorted(set(horas)))
    if len(horas) == 1:
        return f"Hay otro aviso en contra a las {cuando}. Se enseñan los dos."
    return f"Hay otros {len(horas)} avisos en contra a las {cuando}. Se enseñan todos."


# ------------------------------------------------------------------------------------------- contradicciones y tope de lo servido
CONTRA_S, TOPE_HORA = 3600, 3


def contradicciones(filas: Sequence[Mapping[str, Any]]) -> dict[int, list[int]]:
    """id -> ids de los cambios de otra clase y lado contrario a 60 minutos o menos, en los dos sentidos."""
    con_lado = [f for f in filas if f["lado"]]
    out: dict[int, list[int]] = {}
    for f in con_lado:
        contra = [g["id"] for g in con_lado if g["lado"] == -f["lado"] and g["clase"] != f["clase"] and abs(g["e"] - f["e"]) <= CONTRA_S]
        if contra:
            out[f["id"]] = sorted(contra)
    return out


def reparte(filas: Sequence[Mapping[str, Any]], tope: int = TOPE_HORA) -> tuple[list[Mapping[str, Any]], list[dict[str, Any]]]:
    """(lo que se enseña, una linea por hora con lo que no cabe). Hora de reloj UTC; dentro de ella, por orden de escritura: lo que ya
    se enseño no lo quita uno que llega despues. El tope es de lo que le pasa al mercado: un corte nuestro sale siempre y no gasta sitio."""
    nuestros = [f for f in filas if f["clase"] == "hueco"]
    por: dict[int, list[Mapping[str, Any]]] = {}
    for f in sorted((f for f in filas if f["clase"] != "hueco"), key=lambda f: f["id"]):
        por.setdefault(f["e"] // HORA * HORA, []).append(f)
    caben = nuestros + [f for g in por.values() for f in g[:tope]]
    mas = [{"hora": iso(h), "n": len(g) - tope, "ids": [f["id"] for f in g[tope:]], "clases": sorted({f["clase"] for f in g[tope:]}),
            "texto": f"y {len(g) - tope} cambio{'s' if len(g) - tope > 1 else ''} más"} for h, g in sorted(por.items()) if len(g) > tope]
    return sorted(caben, key=lambda f: (f["e"], f["id"])), mas


# ------------------------------------------------------------------------------------------- lo que no se pudo mirar
MEMORIA_S = DIA  # lo que un silencio ya acabado sigue en la lista


def junta_silencios(*listas: Sequence[Mapping[str, Any]], ahora: int) -> list[dict[str, Any]]:
    """Los silencios de varias listas ({clase, desde, hasta, motivo}, en segundos; hasta None = sigue), sin repetir: los que se pisan son
    uno. Los que acabaron hace mas de un dia se van. Primero los que siguen; luego, el que acabo mas tarde."""
    por: dict[str, list[dict[str, Any]]] = {}
    for x in sorted((dict(x) for y in listas for x in y), key=lambda x: (x["desde"] is not None, x["desde"] or 0)):
        suyos = por.setdefault(x["clase"], [])
        u = suyos[-1] if suyos else None
        if u is None or u["desde"] is None or (u["hasta"] is not None and u["hasta"] < x["desde"]):
            suyos.append(x)
        elif x["hasta"] is None or (u["hasta"] is not None and x["hasta"] > u["hasta"]):
            u["hasta"], u["motivo"] = x["hasta"], x["motivo"]
    orden = {c: i for i, c in enumerate(CLASES)}
    quedan = [x for g in por.values() for x in g if x["hasta"] is None or x["hasta"] > ahora - MEMORIA_S]
    return sorted(quedan, key=lambda x: (x["hasta"] is not None, -(x["hasta"] or 0), orden[x["clase"]]))
