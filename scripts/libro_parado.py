"""CAB-2 (CIN1-N5) · declara el hueco de un libro que se guardo como bueno estando parado.

USO (en 140, por la puerta: coin-op hueco-libro ...; el programa corre como el servicio y toma su base):
  coin-op hueco-libro --desde AAAA-MM-DD[THH] --hasta AAAA-MM-DD[THH] --venue VENUE --activo BTC|ETH|SOL [--escribe]
                                                                    UTC; el final no entra; un dia como mucho
  coin-op hueco-libro --deshace LOTE [--escribe]
Sin --escribe dice lo mismo y no cambia nada. No pide nada a ninguna bolsa.

LA PRUEBA ESTA EN LA BASE, en la columna ts_libro de libro_minuto (la ultima foto de cada minuto, 400 dias) y, mientras dure, de libro_foto
(una cada 5 s): es la hora del ultimo cambio que se aplico a ese libro. En uno vivo va pegada a `ts`, la de la foto. En uno parado no se
mueve: se repite foto tras foto y `ts - ts_libro` crece. Coinbase BTC, 2026-12-15: la misma ts_libro de las 00:26 a las 02:35Z, hasta 7.829 s.
Se tiene por parado el que pasa de RANCIA_S (75 s, app/libro_honda.py), la regla del vivo desde CIN1-R (app/libro.py, fotografia).

QUE ESCRIBE. El tramo va de LIBRO_TARDE_S (10 s) despues de ese ultimo cambio, como el vivo, a la ultima foto que lo repite, en minutos
enteros: una fila de data_gap, unrecoverable y con el metodo libro_sin_cobertura, que K04 comprueba contra libro_cobertura; la prueba va en
la fila. Los minutos que ya tienen su hueco no se declaran otra vez. Si libro_cobertura aun dice mas segundos de los que valen (los
minutos de 60 se podan a los LIBRO_RETENTION_DAYS dias), se bajan en la misma transaccion; nunca se suben. Las fotos no se tocan.

Antes de confirmar se guarda en disco LOTE.json.gz (y su .sha256) con cada fila como estaba y como queda. --deshace lo devuelve todo, o
nada si algo ya no es lo que el lote dejo.

Salida: 0 hecho o nada que hacer; 1 no se puede (sin copia, el lote no vale, la tabla esta ocupada).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import libro  # noqa: E402
from app.datos import data_gap  # noqa: E402
from app.libro_honda import RANCIA_S  # noqa: E402
from scripts import orderflow_repone as R  # noqa: E402
from scripts import spot_repone as S  # noqa: E402

FUENTE = "scripts.libro_parado"
CARPETA_COPIAS = Path("/var/lib/coinalyze/hueco-libro")
LOTE = re.compile(r"hueco-libro-\d{8}T\d{12}Z", re.ASCII)
MINUTO = timedelta(minutes=1)
TOPE = timedelta(days=1)

# Las fotos que repiten la hora del libro: por cada ts_libro, la ultima foto que la lleva y cuantas. El borde de fuera (un dia) es para ver
# entero el tramo que empieza antes de --desde o acaba despues de --hasta.
PARADO_SQL = """
SELECT ts_libro, max(ts) AS ultima, count(*) AS fotos FROM (
    SELECT ts, ts_libro FROM libro_minuto WHERE venue=$1 AND symbol=$2 AND minuto >= $3::timestamptz - interval '1 day' AND minuto < $4::timestamptz + interval '1 day'
    UNION SELECT ts, ts_libro FROM libro_foto WHERE venue=$1 AND symbol=$2 AND ts >= $3::timestamptz - interval '1 day' AND ts < $4::timestamptz + interval '1 day') f
 GROUP BY ts_libro HAVING max(ts) - ts_libro > make_interval(secs => $5) AND max(ts) >= $3 AND ts_libro < $4 ORDER BY ts_libro"""
# De los otros libros del venue en ese rato, lo mas que se separo una foto de su libro: si iban al dia, la conexion entregaba.
OTROS_SQL = """
SELECT symbol, round(extract(epoch FROM max(ts - ts_libro))::numeric, 1)::text AS atraso FROM libro_minuto
 WHERE venue=$1 AND symbol<>$2 AND minuto >= $3 AND minuto < $4 GROUP BY symbol ORDER BY symbol"""
COBERTURA_SQL = ("SELECT ts, segundos, row_to_json(c)::text AS fila FROM libro_cobertura c WHERE venue=$1 AND symbol=$2 AND ts >= $3 AND ts < $4"
                 " ORDER BY ts")
HUECOS_SQL = "SELECT start_ts, end_ts FROM data_gap WHERE feed='libro' AND exchange=$1 AND symbol=$2 AND start_ts < $4 AND end_ts > $3"


def _z(t: datetime) -> str:
    return f"{t.astimezone(UTC):%Y-%m-%dT%H:%M:%S.%f}"[:-3] + "Z"


def tramo(ts_libro: datetime, ultima: datetime) -> tuple[datetime, datetime, dict[datetime, int]]:
    """(desde, hasta, minuto -> segundos que si valen) de un libro parado: de LIBRO_TARDE_S tras su ultimo cambio a la ultima foto que lo repite."""
    a, b = ts_libro + timedelta(seconds=libro.LIBRO_TARDE_S), ultima + timedelta(seconds=libro.FOTO_S)
    m = ini = a.replace(second=0, microsecond=0)
    valen = {}
    while m < b:
        fuera = min(b, m + MINUTO) - max(a, m)
        valen[m] = min(59, int((MINUTO - fuera).total_seconds()))
        m += MINUTO
    return ini, m, valen


def _seguidos(minutos: list[datetime]) -> list[tuple[datetime, datetime]]:
    hechos: list[tuple[datetime, datetime]] = []
    for m in minutos:
        if hechos and hechos[-1][1] == m:
            hechos[-1] = (hechos[-1][0], m + MINUTO)
        else:
            hechos.append((m, m + MINUTO))
    return hechos


async def _huecos(conn: Any, ids: list[int]) -> dict[int, str]:
    return {f["id"]: f["fila"] for f in await conn.fetch("SELECT id, row_to_json(g)::text AS fila FROM data_gap g WHERE id = ANY($1::bigint[])", ids)}


async def declara(conn: Any, venue: str, activo: str, desde: datetime, hasta: datetime, *, escribe: bool, copias: Path | None = None,
                  log: Callable[[str], None] = print) -> int:
    """Cuantas filas de data_gap se abren (o se abririan)."""
    lote, nuevos, bajados = f"hueco-libro-{datetime.now(UTC):%Y%m%dT%H%M%S%f}Z", [], {}
    n = 0
    if escribe:
        R._cabe(copias)
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{S.CERROJO_S}s'")
        for p in await conn.fetch(PARADO_SQL, venue, activo, desde, hasta, float(RANCIA_S)):
            ini, fin, valen = tramo(p["ts_libro"], p["ultima"])
            peor = (p["ultima"] - p["ts_libro"]).total_seconds()
            que = f"{venue} {activo} parado {_z(p['ts_libro'])} a {_z(p['ultima'])}: {p['fotos']} fotos con la misma ts_libro, hasta {peor:.0f} s"
            if ini < desde or fin > hasta:
                log(f"{que}; NO: se sale del tramo pedido, hace falta de {_z(ini)} a {_z(fin)}")
                continue
            ya = [(h["start_ts"], h["end_ts"]) for h in await conn.fetch(HUECOS_SQL, venue, activo, ini, fin)]
            faltan = _seguidos([m for m in valen if not any(a <= m and m + MINUTO <= b for a, b in ya)])
            filas = await conn.fetch(COBERTURA_SQL + (" FOR UPDATE NOWAIT" if escribe else ""), venue, activo, ini, fin)
            bajan = {f["ts"]: valen[f["ts"]] for f in filas if f["segundos"] > valen[f["ts"]]}
            otros = {f["symbol"]: f["atraso"] for f in await conn.fetch(OTROS_SQL, venue, activo, ini, fin)}
            log(f"{que}; declara " + (", ".join(f"{_z(a)} a {_z(b)}" for a, b in faltan) or "nada, ya lo esta")
                + f"; {len(bajan)} minutos bajan sus segundos; los otros del venue, hasta {otros or 'sin fotos'} s")
            n += len(faltan)
            if not escribe:
                continue
            prueba = {"pregunta": "la ts_libro de las fotos guardadas (libro_minuto, libro_foto) entre esas horas", "visto": _z(datetime.now(UTC)),
                      "ts_libro": _z(p["ts_libro"]), "ultima_foto": _z(p["ultima"]), "fotos_iguales": p["fotos"], "parado_s": round(peor, 1),
                      "otros_atraso_s": otros, "lote": lote}
            for a, b in faltan:
                nuevos.append(await data_gap.declara_libro_parado(
                    conn, venue, libro.VENUES[venue].mercado, activo, a, b, FUENTE,
                    f"libro: parado desde {_z(p['ts_libro'])} sin que se aplicara ningun cambio, {peor:.0f} s; se guardo como valido",
                    json.dumps(prueba)))
            await libro.rebaja_parados(conn, venue, activo, bajan)
            quedan = {f["ts"]: f["fila"] for f in await conn.fetch(COBERTURA_SQL, venue, activo, ini, fin)}
            for f in filas:                                              # un minuto con dos ratos parados baja dos veces: en la copia, como estaba y como queda
                if f["ts"] in bajan:
                    bajados.setdefault(f["ts"], [f["fila"], ""])[1] = quedan[f["ts"]]
        if nuevos or bajados:
            hay = await _huecos(conn, nuevos)
            S._guarda(copias / f"{lote}.json.gz", {"v": 1, "lote": lote, "venue": venue, "activo": activo,  # type: ignore[operator]
                                                   "huecos": [[i, hay[i]] for i in nuevos], "cobertura": list(bajados.values())})
    log(f"{venue} {activo} huecos={n}" + ((f" segundos_bajados={len(bajados)}" + (f" lote={lote}" if nuevos or bajados else "")) if escribe else " ensayo"))
    return n


def _misma(una: str, otra: str) -> bool:
    """La misma fila de cobertura sin mirar `escrito`, que deshacer mueve (CRUZ1-N1)."""
    a, b = json.loads(una), json.loads(otra)
    return {**a, "escrito": None} == {**b, "escrito": None}


async def deshace(conn: Any, ruta: Path, *, escribe: bool) -> int:
    """Cuantas filas vuelven a estar como antes: fuera los huecos que abrio el lote, y los segundos de antes. Todo o nada. Los minutos que la
    poda ya se llevo no cuentan."""
    copia = S._lee_lote(ruta)
    venue, activo = copia["venue"], copia["activo"]
    async with conn.transaction():
        await conn.execute(f"SET LOCAL lock_timeout = '{S.CERROJO_S}s'")
        hay = await _huecos(conn, [i for i, _ in copia["huecos"]])
        horas = [datetime.fromisoformat(json.loads(a)["ts"]) for a, _ in copia["cobertura"]]
        cob = {}
        if horas:
            cob = {f["ts"]: f["fila"] for f in await conn.fetch(COBERTURA_SQL + (" FOR UPDATE NOWAIT" if escribe else ""), venue, activo, min(horas),
                                                                max(horas) + MINUTO)}
        filas = [(t, a, d) for t, (a, d) in zip(horas, copia["cobertura"], strict=True) if t in cob]
        if not hay and all(_misma(cob[t], a) for t, a, _ in filas):
            return 0                                                     # no llego a confirmarse, o ya se deshizo
        if any(hay.get(i) != d for i, d in copia["huecos"]) or any(cob[t] != d for t, _, d in filas):
            raise R.NoDeshace("hay filas que ya no son las que dejo este lote; no se deshace ninguna")
        if escribe:
            await data_gap.quita_marcas_velas(conn, [i for i, _ in copia["huecos"]], FUENTE)
            await libro.devuelve_cobertura(conn, [a for _, a, _ in filas])
    return len(copia["huecos"]) + len(filas)


def _momento(texto: str) -> datetime:
    if not re.fullmatch(r"\d{4}-\d\d-\d\d(T\d\d)?", texto, re.ASCII):
        raise argparse.ArgumentTypeError("AAAA-MM-DD o AAAA-MM-DDTHH")
    return datetime.fromisoformat(texto).replace(tzinfo=UTC)


async def _corre(args: argparse.Namespace) -> int:
    carpeta = Path(os.environ.get("STATE_DIRECTORY") or CARPETA_COPIAS)
    async with R._conexion(args.dsn) as conn:
        try:
            if args.deshace:
                n = await deshace(conn, carpeta / f"{args.deshace}.json.gz", escribe=args.escribe)
                print(f"filas={n} {'deshecho' if args.escribe else 'ensayo'}")
            else:
                await declara(conn, args.venue, args.activo, args.desde, args.hasta, escribe=args.escribe, copias=carpeta)
            return 0
        except (R.SinCopia, R.NoDeshace) as e:
            print(f"NO: {e}")
        except asyncpg.LockNotAvailableError:
            print("NO: la tabla esta ocupada; no se ha tocado nada")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    ap.add_argument("--dsn", help="por defecto, el del servicio")
    ap.add_argument("--desde", type=_momento, help="AAAA-MM-DD o AAAA-MM-DDTHH, UTC; entra")
    ap.add_argument("--hasta", type=_momento, help="igual; no entra")
    ap.add_argument("--venue", choices=tuple(libro.VENUES))
    ap.add_argument("--activo", choices=tuple(libro.ACTIVOS))
    ap.add_argument("--deshace", metavar="LOTE")
    ap.add_argument("--escribe", action="store_true")
    args = ap.parse_args(argv)
    tramo_ = (args.desde, args.hasta, args.venue, args.activo)
    if bool(args.deshace) == any(tramo_) or not args.deshace and not all(tramo_):
        ap.error("o --desde, --hasta, --venue y --activo, o --deshace")
    if args.deshace and not LOTE.fullmatch(args.deshace):
        ap.error("--deshace lleva el nombre de un lote")
    if not args.deshace and not timedelta(0) < args.hasta - args.desde <= TOPE:
        ap.error("--hasta va despues de --desde, un dia como mucho")
    return asyncio.run(_corre(args))


if __name__ == "__main__":
    sys.exit(main())
