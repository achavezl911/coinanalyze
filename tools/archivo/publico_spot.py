"""LREP-R (L74) · de los ficheros publicos diarios a minutos con la forma de spot_trades_agg y a velas de ohlcv.

    publico_spot.py baja <carpeta> AAAA-MM-DD [AAAA-MM-DD ...]
    publico_spot.py contrasta <carpeta> <minutos propios.csv[.gz]> [--csv FICHERO]

LAS FUENTES, un fichero por dia UTC y por par:
  binance · aggTrades de contado (data.binance.vision, con su .CHECKSUM). Son las aggTrades y no las trades porque el
            colector escucha @aggTrade: con las trades sueltas el reparto por tamanos y trade_count serian otros.
  bybit   · operaciones de contado (public.bybit.com; no publica huella).
  velas   · velas de 1 min de futuros USDT de Binance (data.binance.vision, con su .CHECKSUM).

EL MINUTO LO HACE EL COLECTOR: Bucket.add de app/ws_collector.py con su WHALE_TRADE_THRESHOLD; aqui no hay ni un umbral.
La combinada suma los dos mercados y solo existe si los dos tienen el minuto, como COMBINADA_SQL de
app/datos/spot_trades_agg.py (una prueba compara las dos). Un minuto con operaciones en un solo mercado se queda sin
combinada, igual que en un dia bueno.

LO NUESTRO VA PRIMERO (`elige`): el minuto propio escuchado entero (covered_seconds 60) no se toca; el publico pone solo
los que faltan o estan a medias.

UN FICHERO VALE ENTERO O NO VALE (Malo): huella, gzip o zip cortados, vacio, un numero de operacion repetido o que falta,
una operacion de otro dia. Los numeros son correlativos, asi que un trozo que falte se ve. Las filas desordenadas se
ordenan por su numero antes de sumar: el mismo contenido da siempre los mismos bytes.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import io
import math
import sys
import urllib.error
import urllib.request
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, fields
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from app.config import FUTURES_PAIR_MAP, SPOT_PAIR_MAP, WS_SYMBOL_MAP  # noqa: E402
from app.ws_collector import WHALE_TRADE_THRESHOLD, Bucket  # noqa: E402

VENUES = ("binance", "bybit")
VISION = "https://data.binance.vision/data"
URL = {"binance": VISION + "/spot/daily/aggTrades/{par}/{fichero}", "bybit": "https://public.bybit.com/spot/{par}/{fichero}",
       "velas": VISION + "/futures/um/daily/klines/{par}/1m/{fichero}"}
FICHERO = {"binance": "{par}-aggTrades-{dia}.zip", "bybit": "{par}_{dia}.csv.gz", "velas": "{par}-1m-{dia}.zip"}
SIMBOLO = {activo: symbol for symbol, activo in WS_SYMBOL_MAP.items()}
DIA_MS = 86_400_000
# Bybit no publica huella: un fichero recortado y vuelto a comprimir solo se ve en que no llega a los bordes del dia. El
# mismo margen que FIN_FICHERO_MS de scripts/orderflow_repone.py (medido alli: 24,6 s como mucho).
BORDE_MS = 120_000
IMPORTES = tuple(f.name for f in fields(Bucket) if f.name.endswith("_usd"))
COLUMNAS = ("ts", "symbol", "exchange", "interval", *IMPORTES, "trade_count", "venue_count", "covered_seconds")
# Con el mismo contenido sumado en otro orden cambia el ultimo digito: hasta aqui es la misma cifra. Medido en 31 dias de las tres
# monedas: el redondeo no pasa de 3,7e-15, y la operacion mas pequena es al menos 1,9e-9 del mayor importe de un minuto de su mercado.
REDONDEO = 1e-12


class Malo(Exception):
    """El fichero no vale entero: no sale ni un minuto suyo."""


def par_de(fuente: str, activo: str) -> str:
    return FUTURES_PAIR_MAP[SIMBOLO[activo]] if fuente == "velas" else SPOT_PAIR_MAP[activo]


def ruta(carpeta: Path, fuente: str, activo: str, dia: date) -> Path:
    return carpeta / FICHERO[fuente].format(par=par_de(fuente, activo), dia=dia)


# ----------------------------------------------------------------- leer


def _texto(fichero: Path, *, con_huella: bool) -> list[str]:
    """Las lineas del unico fichero de dentro, con todo comprobado."""
    try:
        crudo = fichero.read_bytes()
        if con_huella:
            sello = fichero.with_name(fichero.name + ".CHECKSUM").read_text(encoding="ascii").split()
            if sello != [hashlib.sha256(crudo).hexdigest(), fichero.name]:
                raise Malo(f"{fichero.name}: su sha256 no es el del CHECKSUM")
        if fichero.suffix == ".zip":
            with zipfile.ZipFile(io.BytesIO(crudo)) as z:
                dentro, = z.namelist()
                crudo = z.read(dentro)
        else:
            crudo = gzip.decompress(crudo)
        lineas = crudo.decode("ascii").splitlines()
    except (OSError, EOFError, ValueError, zlib.error, zipfile.BadZipFile) as exc:
        raise Malo(f"{fichero.name}: no se puede leer entero ({type(exc).__name__}: {exc})") from None
    if not lineas:
        raise Malo(f"{fichero.name}: vacio")
    return lineas


def _ms(texto: str) -> int:
    """Milisegundos; los ficheros de contado de Binance vienen en microsegundos desde 2025."""
    t = int(texto)
    return t // 1000 if t > 10**14 else t


def _op_binance(c: list[str]) -> tuple[int, int, float, float, bool]:
    if len(c) != 8 or c[6] not in ("True", "False", "true", "false"):
        raise ValueError
    return int(c[0]), _ms(c[5]), float(c[1]), float(c[2]), c[6].lower() == "false"  # comprador pasivo = venta agresora


def _op_bybit(c: list[str]) -> tuple[int, int, float, float, bool]:
    if c[4] not in ("buy", "sell"):
        raise ValueError
    return int(c[0]), int(c[1]), float(c[2]), float(c[3]), c[4] == "buy"


def operaciones(carpeta: Path, venue: str, activo: str, dia: date) -> list[tuple[int, int, float, float, bool]]:
    """(numero, ms, precio, cantidad, compra) de un dia entero, por orden de su numero."""
    fichero = ruta(carpeta, venue, activo, dia)
    lineas = _texto(fichero, con_huella=venue == "binance")
    if venue == "bybit":
        if lineas[0].split(",")[:5] != ["id", "timestamp", "price", "volume", "side"]:
            raise Malo(f"{fichero.name}: cabecera inesperada {lineas[0][:80]!r}")
        lineas = lineas[1:]
    elif not lineas[0][:1].isdigit():
        lineas = lineas[1:]
    convierte, desde = _op_binance if venue == "binance" else _op_bybit, _inicio_ms(dia)
    ops = []
    for n, linea in enumerate(lineas, 1):
        try:
            op = convierte(linea.split(","))
        except (ValueError, IndexError):
            raise Malo(f"{fichero.name}: no se entiende la fila {n}: {linea[:80]!r}") from None
        if not (0 < op[2] < math.inf and 0 < op[3] < math.inf):
            raise Malo(f"{fichero.name}: precio o cantidad imposible en la fila {n}: {linea[:80]!r}")
        if not desde <= op[1] < desde + DIA_MS:
            raise Malo(f"{fichero.name}: operacion de otro dia en la fila {n}: {linea[:80]!r}")
        ops.append(op)
    if not ops:
        raise Malo(f"{fichero.name}: ninguna operacion")
    if any(b[0] <= a[0] for a, b in zip(ops, ops[1:], strict=False)):
        ops.sort()
    for a, b in zip(ops, ops[1:], strict=False):
        if b[0] != a[0] + 1:
            raise Malo(f"{fichero.name}: la operacion {b[0]} " + ("esta repetida" if b[0] == a[0] else f"no sigue a la {a[0]}"))
    if venue == "bybit":
        primera, ultima = min(o[1] for o in ops) - desde, desde + DIA_MS - max(o[1] for o in ops)
        if ops[0][0] != 1 or primera > BORDE_MS or ultima > BORDE_MS:
            raise Malo(f"{fichero.name}: no llega a los bordes del dia (empieza en la operacion {ops[0][0]}, a {primera / 1000:.1f} s "
                       f"de medianoche, y acaba a {ultima / 1000:.1f} s)")
    return ops


def _inicio_ms(dia: date) -> int:
    return int(datetime(dia.year, dia.month, dia.day, tzinfo=UTC).timestamp()) * 1000


@dataclass
class Minuto:
    cubo: Bucket
    cubiertos: int | None
    origen: str


Minutos = dict[tuple[str, int], Minuto]  # (mercado, segundo UTC en que empieza)


def minutos_publicos(carpeta: Path, activo: str, dias: Iterable[date]) -> Minutos:
    """Los minutos de esos dias, mercado por mercado, sumados con el Bucket del colector. El minuto sale del reloj de la
    operacion, como en BucketStore.add."""
    hechos: Minutos = {}
    umbral = WHALE_TRADE_THRESHOLD[activo]
    for venue in VENUES:
        for dia in sorted(set(dias)):
            for _, ms, precio, cantidad, compra in operaciones(carpeta, venue, activo, dia):
                clave = (venue, (ms // 60_000) * 60)
                m = hechos.get(clave)
                if m is None:
                    m = hechos[clave] = Minuto(Bucket(), 60, "publico")
                m.cubo.add(precio * cantidad, compra, umbral)
    return hechos


def velas_publicas(carpeta: Path, activo: str, dias: Iterable[date]) -> dict[int, dict[str, str]]:
    """segundo -> fila de ohlcv. tx son las operaciones que cuenta Binance (nuestro proveedor cuenta otras) y btx no viene:
    va a 0 porque la columna no admite NULL. Ninguna cifra que se repara sale de esas dos."""
    symbol, hechas = SIMBOLO[activo], {}
    for dia in sorted(set(dias)):
        fichero = ruta(carpeta, "velas", activo, dia)
        filas = [x.split(",") for x in _texto(fichero, con_huella=True)]
        filas = filas[1:] if filas[0][0] == "open_time" else filas
        desde = _inicio_ms(dia) // 1000
        try:
            propias = {_ms(f[0]) // 1000: f for f in filas}
            if len(filas) != 1440 or list(propias) != list(range(desde, desde + 86_400, 60)):
                raise ValueError("no son los 1440 minutos del dia, uno detras de otro")
            for ts, (_, a, h, b, c, v, _, _, n, compra, *_) in propias.items():
                if not all(math.isfinite(float(x)) for x in (a, h, b, c, v, compra)):
                    raise ValueError("una cifra que no es finita")
                hechas[ts] = {"ts": instante(ts), "symbol": symbol, "interval": "1min", "open": a, "high": h, "low": b,
                              "close": c, "volume": v, "buy_volume": compra, "tx": n, "btx": "0"}
        except ValueError as exc:
            raise Malo(f"{fichero.name}: {exc}") from None
    return hechas


# ----------------------------------------------------------------- lo propio, lo publico y la combinada


def instante(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat()


def segundo(texto: str) -> int:
    return int(datetime.fromisoformat(texto).timestamp())


def propio(fila: dict[str, str]) -> Minuto:
    """Una fila de spot_trades_agg de un mercado. Sin covered_seconds no se sabe si se escucho entero: None."""
    cubo = Bucket(**{c: float(fila[c]) for c in IMPORTES}, trade_count=int(fila["trade_count"]))
    return Minuto(cubo, int(fila["covered_seconds"]) if fila.get("covered_seconds") else None, "propio")


def elige(propios: Minutos, publicos: Minutos) -> Minutos:
    """El propio entero, si no el publico, y si tampoco esta, el propio a medias con lo que cubrio."""
    return publicos | {k: m for k, m in propios.items() if k not in publicos or m.cubiertos == 60}


def combina(minutos: Minutos) -> dict[int, Minuto]:
    """La fila combinada de cada minuto que tienen los dos mercados; su cobertura, la menor de las dos."""
    hechas = {}
    for ts in sorted({t for _, t in minutos}):
        patas = [minutos.get((v, ts)) for v in VENUES]
        if None not in patas:
            a, b = patas
            cubiertos = None if None in (a.cubiertos, b.cubiertos) else min(a.cubiertos, b.cubiertos)
            suma = Bucket(**{c: getattr(a.cubo, c) + getattr(b.cubo, c) for c in (*IMPORTES, "trade_count")})
            hechas[ts] = Minuto(suma, cubiertos, a.origen if a.origen == b.origen else "propio y publico")
    return hechas


def fila(activo: str, venue: str, ts: int, m: Minuto) -> dict[str, str]:
    """Con la forma de spot_trades_agg; el importe, el texto mas corto que vuelve al mismo bit."""
    return {"ts": instante(ts), "symbol": activo, "exchange": venue, "interval": "1min",
            **{c: repr(getattr(m.cubo, c)) for c in IMPORTES}, "trade_count": str(m.cubo.trade_count),
            "venue_count": "2" if venue == "combined" else "1",
            "covered_seconds": "" if m.cubiertos is None else str(m.cubiertos)}


def filas(activo: str, minutos: Minutos) -> list[dict[str, str]]:
    """Las de los dos mercados y la combinada, por mercado y minuto."""
    return [*(fila(activo, v, ts, m) for (v, ts), m in sorted(minutos.items())),
            *(fila(activo, "combined", ts, m) for ts, m in combina(minutos).items())]


# ----------------------------------------------------------------- la prueba: contra nuestros minutos enteros


@dataclass
class Contraste:
    """Lo publico contra lo propio en los minutos que escuchamos enteros."""
    n: int = 0
    exactos: int = 0        # los ocho importes y la cuenta, bit a bit
    al_redondeo: int = 0    # lo mismo sumado en otro orden
    volumen: float = 0.0
    dif: float = 0.0        # |compra| + |venta|, minuto a minuto
    clases: Counter = field(default_factory=Counter)
    difs: list[tuple[float, float]] = field(default_factory=list)  # (USD, parte del volumen del minuto) de los distintos

    @property
    def parte(self) -> float | None:
        """El desacuerdo sobre el volumen; None si no hay con que comparar."""
        return self.dif / self.volumen if self.volumen else None

    def suma(self, otro: Contraste) -> Contraste:
        return Contraste(*(getattr(self, f.name) + getattr(otro, f.name) for f in fields(self)))


def compara(m: Bucket, p: Bucket | None) -> tuple[str, float]:
    """(clase, |compra| + |venta| en USD) de un minuto nuestro contra el publico."""
    if p is None:
        return "falta en el publico", m.buy_vol_usd + m.sell_vol_usd
    dif = abs(m.buy_vol_usd - p.buy_vol_usd) + abs(m.sell_vol_usd - p.sell_vol_usd)
    pares = [(getattr(m, c), getattr(p, c)) for c in IMPORTES]
    if m.trade_count == p.trade_count and all(a == b for a, b in pares):
        return "exacto", 0.0
    if m.trade_count == p.trade_count and all(math.isclose(a, b, rel_tol=REDONDEO) for a, b in pares):
        return "al redondeo", dif
    if p.trade_count > m.trade_count:
        return "el publico trae mas operaciones", dif
    return "el publico trae menos operaciones" if p.trade_count < m.trade_count else "las mismas operaciones, otro importe", dif


def contrasta(propios: Minutos, publicos: Minutos) -> dict[str, Contraste]:
    """mercado -> contraste, sobre los minutos propios con covered_seconds 60."""
    hecho = {v: Contraste() for v in VENUES}
    for (venue, ts), m in sorted(propios.items()):
        if m.cubiertos != 60:
            continue
        c, publico, volumen = hecho[venue], publicos.get((venue, ts)), m.cubo.buy_vol_usd + m.cubo.sell_vol_usd
        clase, dif = compara(m.cubo, publico.cubo if publico else None)
        c.n += 1
        c.volumen += volumen
        c.dif += dif
        c.clases[clase] += 1
        c.exactos += clase == "exacto"
        c.al_redondeo += clase == "al redondeo"
        if clase not in ("exacto", "al redondeo"):
            c.difs.append((dif, dif / volumen if volumen else math.inf))
    return hecho


# ----------------------------------------------------------------- bajar


def _pide(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=120) as r:  # noqa: S310 - las direcciones fijas de arriba
        return r.read()


def baja(carpeta: Path, dias: Iterable[date], activos: Iterable[str] = ("BTC", "ETH", "SOL"), pide=_pide) -> int:
    """Lo que falte de esos dias, cada fichero con su nombre definitivo solo cuando esta entero. Devuelve cuantos bajo."""
    n = 0
    for dia in sorted(set(dias)):
        for activo in activos:
            for fuente in URL:
                destino, par = ruta(carpeta, fuente, activo, dia), par_de(fuente, activo)
                for f in [destino] if fuente == "bybit" else [destino.with_name(destino.name + ".CHECKSUM"), destino]:
                    if f.exists():
                        continue
                    try:
                        crudo = pide(URL[fuente].format(par=par, fichero=f.name))
                    except (OSError, urllib.error.URLError) as exc:
                        raise Malo(f"{f.name}: no se pudo bajar ({exc})") from None
                    a_medias = f.with_name(f.name + ".parte")
                    a_medias.write_bytes(crudo)
                    a_medias.replace(f)
                    n += 1
                _texto(destino, con_huella=fuente != "bybit")
    return n


def dias_de(inicio: datetime, fin: datetime) -> list[date]:
    """Los dias UTC que toca [inicio, fin)."""
    ultimo = (fin - timedelta(microseconds=1)).astimezone(UTC).date()
    primero = inicio.astimezone(UTC).date()
    return [primero + timedelta(days=i) for i in range((ultimo - primero).days + 1)]


def lee_minutos(fichero: Path) -> dict[str, Minutos]:
    """activo -> minutos de los dos mercados, de un COPY de spot_trades_agg."""
    por_activo: dict[str, Minutos] = defaultdict(dict)
    with (gzip.open if fichero.suffix == ".gz" else open)(fichero, "rt", encoding="utf-8", newline="") as f:
        for x in csv.DictReader(f):
            if x["exchange"] in VENUES:
                por_activo[x["symbol"]][x["exchange"], segundo(x["ts"])] = propio(x)
    return por_activo


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    o = p.add_subparsers(dest="orden", required=True)
    b = o.add_parser("baja", allow_abbrev=False, help="baja los ficheros de esos dias")
    b.add_argument("carpeta", type=Path)
    b.add_argument("dias", nargs="+", type=date.fromisoformat, metavar="AAAA-MM-DD")
    c = o.add_parser("contrasta", allow_abbrev=False, help="compara lo publico con nuestros minutos enteros")
    c.add_argument("carpeta", type=Path)
    c.add_argument("propios", type=Path)
    c.add_argument("--csv", type=Path, help="deja aqui los minutos distintos, uno por linea")
    a = p.parse_args(argv)
    try:
        if a.orden == "baja":
            print(f"{baja(a.carpeta, a.dias)} ficheros bajados a {a.carpeta}")
            return 0
        distintos = []
        for activo, propios in sorted(lee_minutos(a.propios).items()):
            dias = {datetime.fromtimestamp(ts, UTC).date() for _, ts in propios}
            publicos = minutos_publicos(a.carpeta, activo, dias)
            for venue, x in contrasta(propios, publicos).items():
                parte = "-" if x.parte is None else f"{x.parte * 100:.4f} %"
                print(f"{activo}\t{venue}\tminutos={x.n}\texactos={x.exactos}\tal_redondeo={x.al_redondeo}\tdesacuerdo={parte}\t"
                      + "; ".join(f"{k}: {n}" for k, n in x.clases.most_common()))
            for (venue, ts), m in sorted(propios.items()):
                if m.cubiertos == 60:
                    publico = publicos.get((venue, ts))
                    clase, dif = compara(m.cubo, publico.cubo if publico else None)
                    if clase not in ("exacto", "al redondeo"):
                        distintos.append((instante(ts), activo, venue, clase, m.cubo.trade_count, publico.cubo.trade_count
                                          if publico else 0, repr(dif), repr(m.cubo.buy_vol_usd + m.cubo.sell_vol_usd)))
        if a.csv:
            with a.csv.open("w", encoding="utf-8", newline="") as f:
                csv.writer(f).writerows([("ts", "symbol", "exchange", "clase", "ops_propias", "ops_publicas", "dif_usd", "vol_usd"),
                                         *distintos])
        return 0
    except Malo as exc:
        print(f"PARA: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
