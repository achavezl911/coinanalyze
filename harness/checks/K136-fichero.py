"""El juicio de K136 (lo que mira y lo que cuesta, en K136-el-minuto-contra-su-fichero.sh). La ultima linea empieza por «K136 »."""
from __future__ import annotations

import base64
import contextlib
import hashlib
import os
import resource
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

REPO = os.environ.get("K136_REPO") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path[:0] = [REPO, os.path.join(REPO, "scripts")]
import orderflow_repone as R  # noqa: E402

from app import orderflow as OF  # noqa: E402

E8 = 100_000_000                       # el volumen, en enteros de 1e-8: sumas exactas
PAUSA_S = float(os.environ.get("K136_PAUSA_S") or 5)
TOPE_S = float(os.environ.get("K136_TOPE_S") or 540)
FUENTES = os.environ.get("K136_FUENTES")
TROZO = 1 << 18
# ts y tamano, por su columna: la de los milisegundos (Binance contado, microsegundos; Bybit lineal, segundos con decimales)
COLUMNAS = {"binance_spot": (5, 2), "binance_usdm": (5, 2), "bybit_spot": (1, 3), "bybit_linear": (0, 3), "okx_spot": (5, 4), "okx_swap": (5, 4)}
A_SEGUNDOS = {"binance_spot": 1e-6, "bybit_linear": 1.0}                                # las demas, 1e-3
CABECERA = {"binance_usdm": R.CAB_USDM, "bybit_spot": "id,timestamp,price,volume,side", "bybit_linear": ",".join(R.CAB_LINEAL),
            "okx_spot": ",".join(R.CAB_OKX), "okx_swap": ",".join(R.CAB_OKX)}
MINUTOS_SQL = """
SELECT c.venue, extract(epoch FROM c.ts)::bigint, m.compra_base + m.venta_base, m.compras + m.ventas
  FROM orderflow_cobertura c
  JOIN orderflow_minuto_hecha h ON h.symbol = c.symbol AND h.ts = date_trunc('hour', c.ts, 'UTC')
  LEFT JOIN orderflow_minuto m ON m.symbol = c.symbol AND m.ts = c.ts AND m.venue = c.venue
 WHERE c.symbol = '{activo}' AND c.ts >= '{desde}' AND c.ts < '{hasta}' AND c.segundos = 60 AND c.definitivo AND c.venue = '{venue}'"""


class SinJuzgar(Exception):
    """Esta bolsa no se puede juzgar esta noche, y por que."""


class Basta(Exception):
    """No se pide nada mas esta noche: la bolsa nos ha frenado, o se acaba el tiempo."""


class Web:
    """Una peticion cada vez, PAUSA_S desde que acabo la de antes."""

    def __init__(self) -> None:
        self.ultima, self.fin, self.mb = 0.0, time.monotonic() + TOPE_S, 0.0

    def abre(self, url: str):
        """La respuesta, o None si no esta publicado (404)."""
        if FUENTES:
            url = FUENTES + "/" + url.split("://", 1)[1]
        if self.ultima:
            time.sleep(max(0.0, self.ultima + PAUSA_S - time.monotonic()))
        self.a_tiempo()
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "lector-de-ficheros/1"}), timeout=30)
        except urllib.error.HTTPError as e:
            if e.code in (403, 418, 429):
                raise Basta(f"HTTP {e.code} de {url.split('/')[2]}: no se pide nada mas esta noche") from e
            if e.code == 404:
                return None
            raise SinJuzgar(f"HTTP {e.code}") from e
        except OSError as e:
            raise SinJuzgar(f"sin respuesta ({type(e).__name__})") from e
        finally:
            self.ultima = time.monotonic()

    def a_tiempo(self) -> None:
        if time.monotonic() > self.fin:
            raise Basta(f"pasaron {TOPE_S:.0f} s")

    def trozos(self, r, suma) -> Iterator[bytes]:
        try:
            while x := r.read(TROZO):
                self.a_tiempo()
                suma.update(x)
                self.mb += len(x) / 1e6
                yield x
        except OSError as e:
            raise SinJuzgar(f"la bajada se corto ({type(e).__name__})") from e
        finally:
            self.ultima = time.monotonic()


def url_de(venue: str, activo: str, dia: date) -> str:
    i = OF.MERCADOS[venue].instrumentos[activo]
    if venue in R.URL_BYBIT:
        return R.URL_BYBIT[venue].format(i=i, d=dia.isoformat())
    if venue in R.SIN_CUENTA:
        return R.URL_OKX_DIA.format(c=f"{dia:%Y%m%d}", i=i, d=dia.isoformat())
    return (R.URL_BINANCE_SPOT if venue == "binance_spot" else R.URL_USDM).format(i=i, d=dia.isoformat())


def tramo(venue: str, dia: date) -> tuple[int, int]:
    """[primer segundo, ultimo) de lo que trae el fichero de ese dia."""
    ini = datetime(dia.year, dia.month, dia.day, tzinfo=UTC) - (R.DIA_OKX if venue in R.SIN_CUENTA else timedelta(0))
    return int(ini.timestamp()), int(ini.timestamp()) + 86_400


def _crudo(trozos: Iterator[bytes], zip_: bool) -> Iterator[bytes]:
    """Lo descomprimido. Del zip, el unico fichero que trae: se lee desde el principio, sin su indice."""
    d, antes = zlib.decompressobj(-15 if zip_ else 31), b""
    for x in trozos:
        if zip_:
            antes += x
            if len(antes) < 30 or len(antes) < (cabe := 30 + int.from_bytes(antes[26:28], "little") + int.from_bytes(antes[28:30], "little")):
                continue
            if antes[:4] != b"PK\3\4" or antes[8:10] != b"\x08\x00":
                raise SinJuzgar("no es el zip de siempre")
            x, zip_ = antes[cabe:], False
        if not d.eof:
            yield d.decompress(x)
    if not d.eof:
        raise SinJuzgar("el fichero llego cortado")


def suma_minutos(venue: str, activo: str, ini: int, crudo: Iterator[bytes]) -> tuple[list[int], list[int]]:
    """(volumen en 1e-8 de la base, operaciones) de cada uno de los 1440 minutos. SinJuzgar si una linea no se entiende."""
    vol, n = [0] * 1440, [0] * 1440
    k_ts, k_q = COLUMNAS[venue]
    escala, por = A_SEGUNDOS.get(venue, 1e-3), float(OF.MERCADOS[venue].multiplicador.get(activo, 1)) * E8
    cola, cabecera, linea = b"", CABECERA.get(venue), b""
    try:
        for x in crudo:
            *lineas, cola = (cola + x).split(b"\n")
            if cabecera is not None and lineas:
                if not lineas[0].decode().startswith(cabecera):
                    raise SinJuzgar("su cabecera no es la de siempre")
                cabecera, lineas = None, lineas[1:]
            for linea in lineas:
                c = linea.split(b",")
                m = int(float(c[k_ts]) * escala - ini) // 60
                if m < 0:
                    raise ValueError
                vol[m] += int(float(c[k_q]) * por + 0.5)
                n[m] += 1
        if cola.strip():
            raise ValueError
    except (ValueError, IndexError, UnicodeError, zlib.error) as e:
        raise SinJuzgar(f"una linea no se entiende: {linea[:80]!r}" if not isinstance(e, zlib.error) else "el fichero no se descomprime") from e
    if not sum(n):
        raise SinJuzgar("el fichero no trae ninguna operacion")
    return vol, n


def lee_fichero(web: Web, venue: str, activo: str, dia: date) -> tuple[list[int], list[int]] | None:
    """Lo que suma cada minuto del fichero de ese dia, con su huella comprobada, o None si aun no ha salido."""
    url, de_binance = url_de(venue, activo, dia), venue.startswith("binance")
    esperada = ""
    if de_binance:
        if (r := web.abre(url + ".CHECKSUM")) is None:
            return None
        with r:
            esperada = r.read(200).decode("ascii", "replace").split(" ")[0]
    if (r := web.abre(url)) is None:
        return None
    suma = hashlib.sha256() if de_binance else hashlib.md5(usedforsecurity=False)
    with r:
        if venue in R.SIN_CUENTA:
            with contextlib.suppress(ValueError):
                esperada = base64.b64decode(r.headers.get("Content-MD5") or "", validate=True).hex()
        trozos = web.trozos(r, suma)
        sale = suma_minutos(venue, activo, tramo(venue, dia)[0], _crudo(trozos, venue not in R.URL_BYBIT))
        for _ in trozos:                                # lo que va detras del CSV tambien cuenta para la suma
            pass
    if venue not in R.URL_BYBIT and suma.hexdigest() != esperada:        # el gzip de Bybit lleva su CRC, y ya se comprobo
        raise SinJuzgar("la huella no es la que publica la bolsa")
    return sale


def juzga(venue: str, ini: int, guardado: dict[int, tuple[int, int]], vol: list[int], n: list[int]) -> tuple[list[str], int]:
    """(los minutos a los que les falta algo, dichos; en cuantos trae menos el fichero). Lo que le falta a uno y le sobra, exacto, al de al
    lado no se perdio: esta en el otro lado del borde."""
    difiere = {}
    for s, (v, k) in guardado.items():
        m = (s - ini) // 60
        d = (vol[m] - v, 0 if venue in R.SIN_CUENTA else n[m] - k)
        if d != (0, 0):
            difiere[s] = d
    for s in sorted(difiere):
        if s in difiere and difiere.get(s + 60) == (-difiere[s][0], -difiere[s][1]):
            del difiere[s], difiere[s + 60]
    faltan, sobran = [], 0
    for s, (dv, dn) in sorted(difiere.items()):
        if dv < 0 or dn < 0:
            sobran += 1
            continue
        m = (s - ini) // 60
        faltan.append(f"{datetime.fromtimestamp(s, UTC):%Y-%m-%dT%H:%MZ} le falta el {100 * dv / vol[m]:.2f} % del volumen"
                      + ("" if venue in R.SIN_CUENTA else f" y {dn} de {n[m]} operaciones"))
    return faltan, sobran


def de_la_base(sql: str) -> list[list[str]]:
    if os.environ.get("K136_SUJETO", "produccion") == "local":
        orden, entorno = ["psql", "-X", "-At", "-F|", "-v", "ON_ERROR_STOP=1", os.environ["K136_BASE"], "-c", sql], os.environ
    else:
        orden, entorno = [os.path.join(os.environ["K136_HARNESS"], "bin/prodsql"), sql], {**os.environ, "TODO": "1"}
    r = subprocess.run(orden, capture_output=True, text=True, timeout=120, env=entorno)
    if r.returncode:
        raise SinJuzgar(f"la base no contesta: {(r.stderr or r.stdout).strip()[:120]}")
    return [x.split("|") for x in r.stdout.splitlines() if x]


def una_bolsa(web: Web, venue: str, ayer: date, lee: Callable = de_la_base) -> tuple[list[str], str, bool]:
    """(sus minutos rojos, su linea, si quedo juzgada)."""
    for dia in (ayer, ayer - timedelta(days=1)):
        activo = sorted(OF.ACTIVOS)[dia.toordinal() % 3]
        if (fichero := lee_fichero(web, venue, activo, dia)) is not None:
            break
    else:
        raise SinJuzgar(f"no ha salido el fichero de {ayer} ni el de la vispera")
    ini, fin = tramo(venue, dia)
    filas = lee(MINUTOS_SQL.format(venue=venue, activo=activo, desde=datetime.fromtimestamp(ini, UTC).isoformat(),
                                   hasta=datetime.fromtimestamp(fin, UTC).isoformat()))
    # sin fila en orderflow_minuto y con su hora sumada: no se guardo ninguna operacion, y ese 0 es verdad
    guardado = {int(s): (int(Decimal(v or 0) * E8), int(k or 0)) for _, s, v, k in filas}
    if not guardado:
        raise SinJuzgar(f"{activo} {dia}: ningun minuto de 60 s con su hora sumada")
    faltan, sobran = juzga(venue, ini, guardado, *fichero)
    linea = f"{venue} {activo} {dia}: {len(guardado)} minutos de 60 s, {len(faltan)} cortos"
    if sobran:
        linea += f"; SIN JUZGAR {sobran} en los que el fichero trae menos que lo guardado"
    return [f"{venue} {activo} {x}" for x in faltan], linea, not sobran


def main() -> int:
    ahora = datetime.fromisoformat(a) if (a := os.environ.get("K136_AHORA")) else datetime.now(UTC)
    ayer, web, t0 = ahora.astimezone(UTC).date() - timedelta(days=1), Web(), time.monotonic()
    rojos, sin, juzgadas, corte = [], 0, 0, None
    # cada noche empieza por otra bolsa: si se acaba el tiempo no se queda fuera siempre la misma
    k = ayer.toordinal() % len(R.CON_FICHERO)
    for venue in R.CON_FICHERO[k:] + R.CON_FICHERO[:k]:
        try:
            if corte:
                raise SinJuzgar(corte)
            suyos, linea, entera = una_bolsa(web, venue, ayer)
            rojos += suyos
            juzgadas += entera
            sin += not entera
            print(linea)
        except (SinJuzgar, Basta, subprocess.TimeoutExpired) as e:
            if isinstance(e, Basta):
                corte = str(e)
            sin += 1
            print(f"{venue}: SIN JUZGAR, {e}")
    for x in rojos:
        print(f"ROJO  {x}")
    print(f"K136 {'ROJO' if rojos else 'NO MEDIDO' if sin else 'VERDE'}: {len(rojos)} minutos dicen 60 s y son cortos; {juzgadas} bolsas "
          f"juzgadas, {sin} sin juzgar o a medias; {web.mb:.0f} MB en {time.monotonic() - t0:.0f} s, memoria "
          f"{resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB")
    return 1 if rojos else 2 if sin else 0


if __name__ == "__main__":
    sys.exit(main())
