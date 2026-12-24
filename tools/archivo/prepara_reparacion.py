"""LREP-R · una orden que monta el fichero de cambios de repara_diario.py con las entradas ya bajadas.

    python tools/archivo/prepara_reparacion.py ENTRADAS SALIDA [--publico CARPETA] [--servidor DSN]

ENTRADAS (solo se lee; lo que nombran sus SHA256SUMS se comprueba antes):
  oi/ oi-bybit/ liquidaciones-5min/   las horas del nodo, de 2026-08-13T17Z a 2026-08-18T00Z, sin que falte ninguna
  liq-hist-diario-*.csv               el total diario del proveedor
  produccion-*/                       las filas de hoy (open_interest_daily, daily_session_agg), las liquidaciones vivas de
                                      5 min, nuestros minutos (spot-propio, vela-propia) y el espejo de agosto (esp-*).
                                      Si estan, tambien open_interest-viva.csv.gz y oi_bybit-viva.csv.gz.
--publico: los ficheros publicos diarios (publico_spot.py baja). Por omision, ENTRADAS/publico.
--servidor: un Postgres de TRABAJO donde crear y borrar una base propia. No se conecta a ninguna otra base.

SIETE PASOS, cada uno con una fuente y SUS filas (PASOS). En cada uno la fila la rehacen las funciones del job diario
(reconstruye de repara_diario.py). LO QUE SE QUEDA FUERA, siempre la sesion entera y con su motivo:
  · una serie de 5 min con un hueco de mas de 2 h, contando los dos bordes. En las liquidaciones, el hueco es de la CAPTURA: un
    tramo sin un cubo de NINGUNA moneda. Una moneda callada mientras otra trae cubos es que no tuvo liquidaciones (L1-M2);
  · en las 15 del nodo, un dia que se aparte mas del 6 % del total del proveedor;
  · una sesion en la que lo publico se aparte de nuestros minutos enteros mas del 0,5 % del volumen;
  · la que no llega a la cobertura que pide el job, y las dos que no tienen fuente de liquidaciones.
Dos fuentes que dicen cifras distintas del mismo cubo paran todo.

MISMAS ENTRADAS, MISMOS BYTES: no se usa el reloj. La hora en que se rehizo una cifra (liquidation_observed_at, built_at) es
la de la foto de las filas de hoy: el instante mas reciente que traen.

rc: 0 hecho (aunque queden sesiones fuera) · 2 entradas malas: no se escribe nada.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import gzip
import hashlib
import io
import math
import os
import secrets
import sys
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

AQUI = Path(__file__).resolve()
for _p in (str(AQUI.parent), str(AQUI.parents[2])):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import publico_spot as ps  # noqa: E402
import repara_diario as rd  # noqa: E402

from app.config import WS_SYMBOL_MAP  # noqa: E402
from app.daily_agg import session_bounds  # noqa: E402

HUECO_MAXIMO = timedelta(hours=2)
DESVIO_PROVEEDOR = 0.06
DESACUERDO_MAXIMO = 0.005
CINCO, MINUTO = 300, 60
NODO_DESDE, NODO_HASTA = datetime(2026, 8, 13, 17, tzinfo=UTC), datetime(2026, 8, 18, tzinfo=UTC)  # las dos horas incluidas
# Lo anterior es de la sesion del 08-10, que tiene sus liquidaciones medidas.
ESPEJO_LIQ_DESDE = datetime(2026, 8, 10, 13, 30, tzinfo=UTC)
# Sin un minuto propio dentro, la fuente publica se juzga con los que si tenemos de esos dias UTC: los de los mismos
# ficheros el 08-29, y los del espejo el dia anterior a los suyos el 08-15.
CONTROL = {date(2026, 8, 15): (date(2026, 8, 13),), date(2026, 8, 29): (date(2026, 8, 28), date(2026, 8, 29))}

Serie = dict[tuple[str, int], dict[str, str]]  # (simbolo, segundo UTC) -> fila
COL_OI = ("ts", "symbol", "interval", "oi_open", "oi_high", "oi_low", "oi_close")
COL_LIQ = ("ts", "symbol", "interval", "long_liq", "short_liq")
COL_VELA = ("ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx")


def _dias(desde: str, hasta: str) -> frozenset[date]:
    a, b = date.fromisoformat(desde), date.fromisoformat(hasta)
    return frozenset(a + timedelta(days=i) for i in range((b - a).days + 1))


@dataclass
class Informe:
    lineas: list[str] = field(default_factory=list)
    fuera: dict[tuple[str, str, str], str] = field(default_factory=dict)  # (tabla, clave, grupo) -> motivo
    notas: list[str] = field(default_factory=list)


# ----------------------------------------------------------------- las entradas


def comprueba(entradas: Path) -> Path:
    """Las huellas de los SHA256SUMS y las 104 horas de cada serie del nodo. Devuelve la carpeta de produccion."""
    carpetas = sorted(p for p in entradas.glob("produccion-*") if p.is_dir())
    if len(carpetas) != 1:
        raise rd.Para(2, f"{entradas}: hace falta una carpeta produccion-*, y hay {len(carpetas)}")
    for carpeta in (entradas, carpetas[0]):
        sumas = carpeta / "SHA256SUMS"
        if not sumas.is_file():
            raise rd.Para(2, f"falta {sumas}")
        for linea in sumas.read_text(encoding="utf-8").splitlines():
            huella, _, nombre = linea.partition("  ")
            fichero = carpeta / nombre
            if not fichero.is_file() or hashlib.sha256(fichero.read_bytes()).hexdigest() != huella:
                raise rd.Para(2, f"{fichero}: falta o no es el de SHA256SUMS")
    return carpetas[0]


def horas_del_nodo(carpeta: Path, tabla: str) -> list[Path]:
    """Las 104, con su nombre: una hora que falte dejaria un hueco que la guarda de 2 h no veria."""
    n = int((NODO_HASTA - NODO_DESDE).total_seconds()) // 3600 + 1
    todas = [NODO_DESDE + timedelta(hours=i) for i in range(n)]
    ficheros = [carpeta / f"{h:%Y-%m-%d}" / f"{tabla}-{h:%Y%m%dT%H}Z.tsv.gz" for h in todas]
    if faltan := [f.name for f in ficheros if not f.is_file()]:
        raise rd.Para(2, f"{carpeta}: faltan {len(faltan)} de las {n} horas del nodo; la primera, {faltan[0]}")
    return ficheros


def lee_serie(ficheros: Iterable[Path], columnas: tuple[str, ...], *, sep: str, cabecera: bool) -> Serie:
    """Filas de una tabla de 5 min o de 1 min; una repetida dentro de la misma fuente es fichero malo."""
    serie: Serie = {}
    for fichero in ficheros:
        try:
            texto = gzip.decompress(fichero.read_bytes()).decode("utf-8")
            filas = list(csv.reader(io.StringIO(texto), delimiter=sep, strict=True))
            nombres = filas.pop(0) if cabecera else list(columnas)
            for f in filas:
                x = dict(zip(nombres, f, strict=True))
                fila = {c: x[c] for c in columnas}
                clave = (fila["symbol"], ps.segundo(fila["ts"]))
                if not all(math.isfinite(float(fila[c])) for c in columnas[3:]):
                    raise ValueError(f"una cifra que no es finita: {f}")
                if clave in serie:
                    raise ValueError(f"fila repetida: {f}")
                serie[clave] = fila | {"ts": ps.instante(clave[1])}
        except (OSError, EOFError, zlib.error, csv.Error, KeyError, ValueError, IndexError) as exc:
            raise rd.Para(2, f"{fichero.name}: no se puede leer entero ({type(exc).__name__}: {exc})") from None
    return serie


def une(*series: Serie) -> Serie:
    """La union. El mismo cubo en dos fuentes tiene que decir lo mismo: si no, no se elige, se para."""
    junta: Serie = {}
    for serie in series:
        for clave, fila in serie.items():
            otra = junta.setdefault(clave, fila)
            if any(float(otra[c]) != float(fila[c]) for c in list(fila)[3:]):
                raise rd.Para(2, f"dos fuentes no dicen lo mismo de {clave[0]} {fila['ts']}: {list(otra.values())[3:]} y "
                                 f"{list(fila.values())[3:]}")
    return junta


def tabla(serie: Serie) -> tuple[list[str], list[dict[str, str]]]:
    """Como la quiere reconstruye, por simbolo y hora: el orden de las filas decide el ultimo digito de una suma."""
    filas = [serie[k] for k in sorted(serie)]
    return list(filas[0]) if filas else [], filas


def hueco_mayor(segundos: Iterable[int], inicio: datetime, fin: datetime) -> timedelta:
    """El tramo mas largo sin un cubo, con los dos bordes. Un cubo de 5 min cubre hasta el siguiente."""
    puntos = [int(inicio.timestamp()), *sorted(segundos), int(fin.timestamp())]
    return timedelta(seconds=max(b - a for a, b in zip(puntos, puntos[1:], strict=False)))


# ----------------------------------------------------------------- las guardas


def cuadra_con_el_proveedor(serie: Serie, fichero: Path, dias: Iterable[date]) -> dict[tuple[str, date], str]:
    """(simbolo, dia UTC) -> por que no: largos + cortos de la serie contra el total diario del proveedor."""
    totales = {}
    with fichero.open(encoding="utf-8", newline="") as f:
        for x in csv.DictReader(f):
            if x["symbol"] in rd.SIMBOLOS:
                totales[x["symbol"], datetime.fromtimestamp(int(x["t"]), UTC).date()] = float(x["long_usd"]) + float(x["short_usd"])
    suyas: dict[tuple[str, date], float] = defaultdict(float)
    for (symbol, ts), fila in sorted(serie.items()):
        suyas[symbol, datetime.fromtimestamp(ts, UTC).date()] += float(fila["long_liq"]) + float(fila["short_liq"])
    malos = {}
    for symbol in rd.SIMBOLOS:
        for dia in sorted(dias):
            total, suya = totales.get((symbol, dia)), suyas.get((symbol, dia), 0.0)
            if not total:
                malos[symbol, dia] = f"el proveedor no da total del {dia}"
            elif abs(suya - total) > DESVIO_PROVEEDOR * total:
                malos[symbol, dia] = f"el {dia} suma {suya:.0f} USD y el proveedor da {total:.0f} ({(suya / total - 1) * 100:+.1f} %)"
    return malos


def contrasta_velas(propias: Serie, publicas: Serie) -> tuple[int, int, float]:
    """(minutos comunes, cuantos con los cuatro precios iguales, desacuerdo del volumen en parte del volumen)."""
    comunes = sorted(set(propias) & set(publicas))
    iguales, dif, total = 0, 0.0, 0.0
    for k in comunes:
        a, b = ({c: float(x[k][c]) for c in COL_VELA[3:9]} for x in (propias, publicas))
        iguales += all(a[c] == b[c] for c in COL_VELA[3:7])
        dif += (abs(a["volume"] - b["volume"]) + 2 * abs(a["buy_volume"] - b["buy_volume"])) * a["close"]
        total += a["volume"] * a["close"]
    return len(comunes), iguales, dif / total if total else math.inf


# ----------------------------------------------------------------- los pasos


@dataclass(frozen=True)
class Paso:
    nombre: str
    tabla: str
    fechas: frozenset[date]
    grupos: tuple[str, ...]
    fuente: str


LIVIANAS = _dias("2026-08-19", "2026-11-18")
PASOS = (
    Paso("1 · OI del espejo", "open_interest_daily", _dias("2026-07-24", "2026-08-12"), ("oi",),
         "5 min propios, espejo del 2026-08-13"),
    Paso("2 · OI del nodo", "open_interest_daily", _dias("2026-08-13", "2026-08-18"), ("oi",),
         "5 min propios, archivo del nodo 08-13T17Z a 08-18T00Z (antes, el espejo; despues, la tabla viva)"),
    Paso("3 · liquidaciones y spot del espejo", "daily_session_agg", _dias("2026-08-11", "2026-08-13"), ("liquidaciones", "spot"),
         "5 min y minutos propios, espejo del 2026-08-13"),
    Paso("4 · spot del 08-10", "daily_session_agg", _dias("2026-08-10", "2026-08-10"), ("spot",),
         "minutos propios, espejo del 2026-08-13"),
    Paso("5 · liquidaciones del nodo", "daily_session_agg", _dias("2026-08-14", "2026-08-18"), ("liquidaciones",),
         "5 min propios, espejo + archivo del nodo + tabla viva"),
    Paso("6 · liquidaciones vivas", "daily_session_agg", LIVIANAS, ("liquidaciones",), "5 min propios, tabla viva"),
    Paso("7 · spot con lo publico", "daily_session_agg", _dias("2026-08-14", "2026-12-20"), ("spot",),
         "minutos propios enteros; el resto, ficheros publicos diarios de binance (aggTrades) y bybit, contado"),
    Paso("7 · precio con lo publico", "daily_session_agg", _dias("2026-08-14", "2026-12-20"), ("precio y futuros",),
         "velas propias de 1 min; el resto, velas publicas de 1 min de futuros de binance"),
)
MARCA = {"liquidaciones": "long_liq_usd", "spot": "cvd_spot_usd", "precio y futuros": "cvd_fut_usd"}


def dia_de(clave: str) -> date:
    return date.fromisoformat(clave[-10:])


def danadas(actuales: dict[str, dict[str, dict[str, Any]]]) -> set[tuple[str, str, str]]:
    """(tabla, clave, grupo) de todo lo que hoy falta, tenga fuente o no."""
    oi = {("open_interest_daily", k, "oi") for k in actuales["open_interest_daily"]}
    return oi | {("daily_session_agg", k, g) for k, a in actuales["daily_session_agg"].items()
                 for g, marca in MARCA.items() if a[marca] is None}


class Preparacion:
    def __init__(self, entradas: Path, publico: Path, conn: asyncpg.Connection) -> None:
        self.prod = comprueba(entradas)
        self.entradas, self.publico, self.conn = entradas, publico, conn
        self.actuales = {t: rd.lee_actuales(t, self.prod / f"{t}.csv.gz") for t in rd.COLUMNAS}
        self.sello = self._sello()
        self.informe = Informe()
        self.pendientes = danadas(self.actuales)
        for t, clave, grupo in sorted(self.pendientes):
            if grupo == "liquidaciones" and dia_de(clave) in rd.LIQ_SIN_FUENTE:
                self.informe.fuera[t, clave, grupo] = "no hay fuente: ese dia falta el 81-89 % en todas; se queda sin dato"

    def _sello(self) -> datetime:
        """La hora de la foto: el instante mas reciente que traen las filas de hoy."""
        instantes = []
        for t in rd.COLUMNAS:
            _, filas = rd.lee_csv(self.prod / f"{t}.csv.gz")
            instantes += [datetime.fromisoformat(f[c]) for f in filas for c in ("built_at", "updated_at") if f.get(c)]
        if not instantes:
            raise rd.Para(2, f"{self.prod.name}: las filas de hoy no traen ni un sello de hora")
        return max(instantes).astimezone(UTC)

    def _lee(self, nombre: str, columnas: tuple[str, ...]) -> Serie:
        espejo = nombre.startswith("esp-")
        return lee_serie([self.prod / nombre], columnas, sep="\t" if espejo else ",", cabecera=True)

    # ------------------------------------------------------------- un paso

    def _claves(self, paso: Paso) -> list[str]:
        """Solo SUS filas: las que hoy tienen ese grupo sin dato y son de sus fechas."""
        return sorted({k for t, k, g in self.pendientes
                       if t == paso.tabla and g in paso.grupos and dia_de(k) in paso.fechas and (t, k, g) not in self.informe.fuera})

    async def paso(self, paso: Paso, series: dict[str, Serie], fuera: dict[tuple[str, str], str]) -> None:
        """`fuera`: (clave, grupo) -> motivo, lo que las guardas de la fuente ya no dejan pasar."""
        for (clave, grupo), motivo in fuera.items():
            self.informe.fuera[paso.tabla, clave, grupo] = motivo
        claves = self._claves(paso)
        if not claves:
            return
        tr = self.conn.transaction()
        await tr.start()
        try:
            hechas, cubos = await rd.reconstruye(self.conn, {t: tabla(s) for t, s in series.items() if s}, {paso.tabla: set(claves)},
                                                 ahora=self.sello)
        finally:
            await tr.rollback()
        for clave, (_, hueco) in cubos.items():
            if "liquidaciones" in paso.grupos and hueco > HUECO_MAXIMO:
                inicio, fin = session_bounds(dia_de(clave))
                oidos = {s for _, s in series["liquidations"] if inicio.timestamp() <= s < fin.timestamp()}
                if (sordos := hueco_mayor(oidos, inicio, fin)) > HUECO_MAXIMO:
                    self.informe.fuera[paso.tabla, clave, "liquidaciones"] = f"hueco de {sordos} en la serie de 5 min"
                else:
                    self.informe.notas.append(f"{clave}: {hueco} sin liquidaciones suyas con la captura oyendo (lo mas que calla la serie "
                                              f"entera son {sordos})")
        for grupo in paso.grupos:
            suyas = {k: self.actuales[paso.tabla][k] for k in claves if (paso.tabla, k, grupo) not in self.informe.fuera
                     and (paso.tabla, k, grupo) in self.pendientes}
            lineas, sin = rd.diferencias({paso.tabla: suyas}, hechas, paso.fuente, ahora=self.sello,
                                         solo=None if grupo == "oi" else (grupo,))
            self.informe.lineas += lineas
            for clave, motivo in sin.items():
                self.informe.fuera[paso.tabla, clave.split(" ", 1)[1], grupo] = motivo

    # ------------------------------------------------------------- las fuentes de cada uno

    async def oi(self) -> None:
        nombres = {"open_interest": ("oi", "coinalyze"), "oi_bybit": ("oi-bybit", "bybit")}
        espejo = {t: self._lee(f"esp-{t}.tsv.gz", COL_OI) for t in nombres}
        nodo = {t: lee_serie(horas_del_nodo(self.entradas / d, t), COL_OI, sep="\t", cabecera=False) for t, (d, _) in nombres.items()}
        viva = {t: self._lee(f"{t}-viva.csv.gz", COL_OI) if (self.prod / f"{t}-viva.csv.gz").is_file() else {} for t in nombres}
        for paso, series in ((PASOS[0], espejo), (PASOS[1], {t: une(espejo[t], nodo[t], viva[t]) for t in nombres})):
            fuera = {}
            for t, (_, origen) in nombres.items():
                cubos = defaultdict(list)
                for symbol, ts in series[t]:
                    cubos[symbol, datetime.fromtimestamp(ts, UTC).date()].append(ts)
                for clave in self._claves(paso):
                    symbol, suyo, _ = clave.split("/")
                    if suyo != origen:
                        continue
                    inicio = datetime.combine(dia_de(clave), datetime.min.time(), UTC)
                    ts = cubos[symbol, dia_de(clave)]
                    if (hueco := hueco_mayor(ts, inicio, inicio + timedelta(days=1))) > HUECO_MAXIMO:
                        falta = f"; falta {t}-viva.csv.gz" if paso is PASOS[1] and not viva[t] else ""
                        fuera[clave, "oi"] = f"{len(ts)} de 288 cubos de 5 min, hueco de {hueco}{falta}"
            await self.paso(paso, series, fuera)

    async def espejo(self) -> None:
        self.liq_espejo = {k: f for k, f in self._lee("esp-liquidations.tsv.gz", COL_LIQ).items()
                           if k[1] >= ESPEJO_LIQ_DESDE.timestamp()}
        self.spot_espejo: dict[str, ps.Minutos] = {a: {} for a in WS_SYMBOL_MAP.values()}
        columnas = ("ts", "symbol", "exchange", *ps.IMPORTES, "trade_count")
        with gzip.open(self.prod / "esp-spot_trades_agg.tsv.gz", "rt", encoding="utf-8", newline="") as f:
            for x in csv.DictReader(f, delimiter="\t"):
                if x["exchange"] in ps.VENUES and x["symbol"] in self.spot_espejo:
                    # en agosto no se apuntaban los segundos escuchados: un minuto con los dos mercados se da por entero
                    m = ps.propio({c: x[c] for c in columnas})
                    self.spot_espejo[x["symbol"]][x["exchange"], ps.segundo(x["ts"])] = ps.Minuto(m.cubo, MINUTO, m.origen)
        combinadas = self._spot({a: m for a, m in self.spot_espejo.items()}, PASOS[2].fechas | PASOS[3].fechas)
        await self.paso(PASOS[2], {"liquidations": self.liq_espejo, "spot_trades_agg": combinadas}, {})
        await self.paso(PASOS[3], {"spot_trades_agg": combinadas}, {})

    def _spot(self, minutos: dict[str, ps.Minutos], sesiones: Iterable[date]) -> Serie:
        """La combinada de esos minutos dentro de las sesiones: la unica que lee compute_session."""
        ventanas = [tuple(int(x.timestamp()) for x in session_bounds(s)) for s in sorted(sesiones)]
        serie: Serie = {}
        for activo, suyos in minutos.items():
            dentro = {k: m for k, m in suyos.items() if any(a <= k[1] < b for a, b in ventanas)}
            for ts, m in ps.combina(dentro).items():
                serie[activo, ts] = ps.fila(activo, "combined", ts, m)
        return serie

    async def liquidaciones(self) -> None:
        nodo = lee_serie(horas_del_nodo(self.entradas / "liquidaciones-5min", "liquidations"), COL_LIQ, sep="\t", cabecera=False)
        viva = self._lee("liquidations-viva.csv.gz", COL_LIQ)
        junta = une(self.liq_espejo, nodo, viva)
        historico = sorted(self.entradas.glob("liq-hist-diario-*.csv"))
        if len(historico) != 1:
            raise rd.Para(2, f"{self.entradas}: hace falta un liq-hist-diario-*.csv, y hay {len(historico)}")
        paso = PASOS[4]
        dias = {d for s in paso.fechas for d in ps.dias_de(*session_bounds(s))}
        malos = cuadra_con_el_proveedor(junta, historico[0], dias)
        fuera = {}
        for clave in self._claves(paso):
            motivos = [malos[clave.split("/")[0], d] for d in ps.dias_de(*session_bounds(dia_de(clave))) if (clave.split("/")[0], d) in malos]
            if motivos:
                fuera[clave, "liquidaciones"] = "; ".join(motivos)
        self.informe.notas.append(f"proveedor: {len(dias) * len(rd.SIMBOLOS) - len(malos)} de {len(dias) * len(rd.SIMBOLOS)} "
                                  f"dias y monedas del nodo a menos del {DESVIO_PROVEEDOR:.0%} de su total diario")
        await self.paso(paso, {"liquidations": junta}, fuera)
        await self.paso(PASOS[5], {"liquidations": viva}, {})

    async def con_lo_publico(self) -> None:
        spot, precio = PASOS[6], PASOS[7]
        propios = ps.lee_minutos(self.prod / "spot-propio.csv.gz")
        velas = self._lee("vela-propia.csv.gz", COL_VELA)
        sesiones = {p.nombre: {(k.split("/")[0], dia_de(k)) for k in self._claves(p)} for p in (spot, precio)}
        minutos, fuera_spot, fuera_precio = {}, {}, {}
        for symbol in rd.SIMBOLOS:
            activo = WS_SYMBOL_MAP[symbol]
            suyas = sorted(d for s, d in sesiones[spot.nombre] if s == symbol)
            dias = {d for s in suyas for d in ps.dias_de(*session_bounds(s))} | {d for s in suyas for d in CONTROL.get(s, ())}
            publicos = ps.minutos_publicos(self.publico, activo, dias)
            nuestros = self.spot_espejo[activo] | propios.get(activo, {})
            for s in suyas:
                a, b = (int(x.timestamp()) for x in session_bounds(s))
                dentro = {k: m for k, m in propios.get(activo, {}).items() if a <= k[1] < b}
                por_venue = ps.contrasta(dentro, publicos)
                donde = "sus minutos"
                if not any(c.n for c in por_venue.values()):
                    control = CONTROL.get(s, ())
                    por_venue = ps.contrasta({k: m for k, m in nuestros.items()
                                              if datetime.fromtimestamp(k[1], UTC).date() in control}, publicos)
                    donde = "los minutos del " + " y del ".join(map(str, control)) if control else "nada"
                todo = por_venue["binance"].suma(por_venue["bybit"])
                nota = f"spot {symbol}/{s} contra {donde}: "
                if todo.parte is None:
                    fuera_spot[f"{symbol}/{s}", "spot"] = "ni un minuto propio con el que comparar lo publico"
                    continue
                self.informe.notas.append(
                    f"{nota}{todo.n} enteros, {todo.exactos} exactos, {todo.al_redondeo} al redondeo; desacuerdo {todo.parte * 100:.3f} % "
                    + " ".join(f"{v} {c.parte * 100:.3f} %" for v, c in por_venue.items() if c.parte is not None))
                if todo.parte > DESACUERDO_MAXIMO:
                    fuera_spot[f"{symbol}/{s}", "spot"] = (f"lo publico se aparta el {todo.parte * 100:.2f} % del volumen de "
                                                           f"nuestros {todo.n} minutos enteros")
            minutos[activo] = ps.elige({k: m for k, m in propios.get(activo, {}).items()}, publicos)

        todas: Serie = {}
        for symbol in rd.SIMBOLOS:
            suyas = sorted(d for s, d in sesiones[precio.nombre] if s == symbol)
            dias = {d for s in suyas for d in ps.dias_de(*session_bounds(s))}
            publicas = {(symbol, ts): f for ts, f in ps.velas_publicas(self.publico, WS_SYMBOL_MAP[symbol], dias).items()}
            for s in suyas:
                a, b = (int(x.timestamp()) for x in session_bounds(s))
                dentro = {k: f for k, f in velas.items() if k[0] == symbol and a <= k[1] < b}
                n, iguales, parte = contrasta_velas(dentro, publicas)
                self.informe.notas.append(f"precio {symbol}/{s}: {len(dentro)} velas propias, {n} comparadas, {iguales} con los cuatro "
                                          f"precios iguales; desacuerdo de volumen " + (f"{parte * 100:.3f} %" if n else "sin medir"))
                if n and parte > DESACUERDO_MAXIMO:
                    fuera_precio[f"{symbol}/{s}", "precio y futuros"] = f"las velas publicas se apartan el {parte * 100:.2f} % del volumen"
                todas |= {k: f for k, f in publicas.items() if a <= k[1] < b} | dentro
        await self.paso(spot, {"spot_trades_agg": self._spot(minutos, {d for _, d in sesiones[spot.nombre]})}, fuera_spot)
        await self.paso(precio, {"ohlcv": todas}, fuera_precio)

    async def todo(self) -> str:
        await self.oi()
        await self.espejo()
        await self.liquidaciones()
        await self.con_lo_publico()
        return "\n".join(["\t".join(rd.CABECERA), *self.informe.lineas]) + "\n"


# ----------------------------------------------------------------- lo que se cuenta


def resumen(p: Preparacion, contenido: str) -> list[str]:
    cambios = rd.cambios_de(contenido, "filas")  # lo que repara no leeria no sale de aqui
    dicho = [f"sello={p.sello.isoformat()} (la hora de la foto de las filas de hoy)", *p.informe.notas, ""]
    dicho.append("tabla\tcolumna\tfuente\tfilas")
    dicho += [f"{t}\t{c}\t{f}\t{n}" for (t, c, f), n in Counter((x.tabla, x.columna, x.fuente) for x in cambios).items()]
    dicho += ["", "FUERA\ttabla\tclave\tgrupo\tmotivo"]
    dicho += [f"FUERA\t{t}\t{k}\t{g}\t{motivo}" for (t, k, g), motivo in sorted(p.informe.fuera.items())]
    if perdidas := p.pendientes - set(p.informe.fuera) - cubiertas(cambios):
        raise rd.Para(1, f"{len(perdidas)} danadas ni salen ni dicen por que; la primera, {sorted(perdidas)[0]}")
    sin_fuente = {x for x in p.pendientes if x[2] == "liquidaciones" and dia_de(x[1]) in rd.LIQ_SIN_FUENTE}
    pedidas = {(t, k) for t, k, _ in p.pendientes - sin_fuente}
    a_medias = {(t, k) for t, k, _ in set(p.informe.fuera) - sin_fuente}
    dicho += ["", f"cubre {len(pedidas - a_medias)} de las {len(pedidas)} filas con fuente posible; {len(cambios)} cifras en "
                  f"{len({(c.tabla, c.clave) for c in cambios})} filas"]
    return dicho


def cubiertas(cambios: list[rd.Cambio]) -> set[tuple[str, str, str]]:
    por_marca = {m: g for g, m in MARCA.items()} | {"samples": "oi"}
    return {(c.tabla, c.clave, por_marca[c.columna]) for c in cambios if c.columna in por_marca}


# ----------------------------------------------------------------- la base de trabajo y la orden


@contextlib.asynccontextmanager
async def base_de_trabajo(servidor: str):
    """Una base nueva con sql/schema.sql que se borra al acabar: ni se mira ni se toca ninguna otra."""
    nombre = f"prepara_reparacion_{os.getpid()}_{secrets.token_hex(4)}"
    jefe = await asyncpg.connect(servidor)
    try:
        await jefe.execute(f'CREATE DATABASE "{nombre}"')
        try:
            conn = await asyncpg.connect(servidor, database=nombre, server_settings={"timezone": "UTC"})
            try:
                await conn.execute((AQUI.parents[2] / "sql/schema.sql").read_text(encoding="utf-8"))
                yield conn
            finally:
                await conn.close()
        finally:
            await jefe.execute(f'DROP DATABASE IF EXISTS "{nombre}"')
    finally:
        await jefe.close()


async def prepara(entradas: Path, publico: Path, servidor: str) -> tuple[str, list[str]]:
    async with base_de_trabajo(servidor) as conn:
        p = Preparacion(entradas, publico, conn)
        contenido = await p.todo()
        return contenido, resumen(p, contenido)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    p.add_argument("entradas", type=Path)
    p.add_argument("salida", type=Path)
    p.add_argument("--publico", type=Path, help="carpeta de los ficheros publicos; por omision, ENTRADAS/publico")
    p.add_argument("--servidor", default="postgresql:///postgres?host=/var/run/postgresql",
                   help="un Postgres de trabajo con permiso para crear bases (nunca el de produccion)")
    a = p.parse_args(argv)
    try:
        if a.salida.exists():
            raise rd.Para(2, f"{a.salida} ya existe")
        contenido, dicho = asyncio.run(prepara(a.entradas, a.publico or a.entradas / "publico", a.servidor))
    except (rd.Para, ps.Malo) as exc:
        print(f"PARA sin escribir nada: {exc}")
        return getattr(exc, "rc", 2)
    with a.salida.open("x", encoding="utf-8", newline="") as f:
        f.write(contenido)
    print("\n".join(dicho))
    print(f"{a.salida} sha256={hashlib.sha256(contenido.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
