"""Fase 2 PR 1 (C4) · devuelve a liquidations_realtime los dias que la retencion de 30 d ya habia podado.

Lee la copia diaria liq-evento-AAAA-MM-DD.psv.gz (+ .sha256): COPY sin cabecera, separador «|», las columnas en el
orden de la tabla (ts|symbol|exchange|side|notional_usd|price|qty|event_id|avg_price), NULL como \\N; el avg_price
NULL llega VACIO (asi lo escribe la copia real: bybit no lo trae). Cualquier otro campo vacio es fichero malo.

    restaura_liq.py <dir> [--escribe] [--hasta AAAA-MM-DD] [--dsn DSN] [--retencion-dias N]

Primero comprueba TODOS los ficheros (sha256, gzip, cada linea); si uno falla, para sin escribir nada. Despues, por
dia y en una transaccion: crea la particion si falta (ensure_temporal_partitions de sql/schema.sql), filtra lo que ya
esta (la identidad es (exchange, event_id) en TODAS las particiones: la de enforce_liquidation_event_unique) e inserta
el resto. Imprime por dia: filas del fichero / insertadas / ya estaban. Sin --escribe no escribe nada (ni la
particion). Rehusa el dia que la retencion vigente volveria a podar. rc: 0 bien, 2 ficheros malos, 3 algun dia
rehusado.
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import hashlib
import re
import sys
import zlib
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg

NOMBRE = re.compile(r"^liq-evento-(\d{4}-\d{2}-\d{2})\.psv\.gz$")
COLUMNAS = ("ts", "symbol", "exchange", "side", "notional_usd", "price", "qty", "event_id", "avg_price")
TIPOS = ("timestamptz", "text", "text", "text", "float8", "float8", "float8", "text", "float8")

PRESENTES_SQL = """
SELECT count(DISTINCT (l.exchange, l.event_id)) FROM liquidations_realtime l
  JOIN unnest($1::text[], $2::text[]) AS f(exchange, event_id) USING (exchange, event_id)"""

# Lo que ya esta se filtra ANTES con el NOT EXISTS: el disparador lo descartaria igual (RETURN NULL), pero la cuenta
# de insertadas tiene que salir de lo que se pidio insertar, no de lo que el disparador dejo pasar.
INSERTA_SQL = (
    "WITH ins AS (INSERT INTO liquidations_realtime(" + ",".join(COLUMNAS) + ") SELECT f.* FROM unnest("
    + ",".join(f"${i + 1}::{t}[]" for i, t in enumerate(TIPOS))
    + ") AS f(" + ",".join(COLUMNAS) + ") WHERE NOT EXISTS (SELECT 1 FROM liquidations_realtime l"
    " WHERE l.exchange = f.exchange AND l.event_id = f.event_id) RETURNING 1) SELECT count(*) FROM ins"
)


class FicheroMalo(Exception):
    pass


@dataclass
class Dia:
    dia: date
    fichero: Path
    filas: list[tuple]


def _sha256_esperado(fichero: Path) -> str:
    sello = fichero.with_name(fichero.name + ".sha256")
    if not sello.is_file():
        raise FicheroMalo(f"{fichero.name}: falta {sello.name}")
    partes = sello.read_text(encoding="ascii").split()
    if not partes or not re.fullmatch(r"[0-9a-f]{64}", partes[0]):
        raise FicheroMalo(f"{sello.name}: no es un sha256")
    return partes[0]


def _campo(texto: str) -> str | None:
    if texto == "\\N":
        return None
    if "\\" in texto:
        raise FicheroMalo(f"escape de COPY no esperado: {texto!r}")
    return texto


def _fila(linea: str, dia: date) -> tuple:
    campos = [_campo(c) for c in linea.split("|")]
    # la copia real escribe el NULL de avg_price como campo VACIO (bybit no lo trae); solo ahi vacio = NULL
    if len(campos) == len(COLUMNAS) and campos[-1] == "":
        campos[-1] = None
    if len(campos) != len(COLUMNAS):
        raise FicheroMalo(f"{len(campos)} columnas en vez de {len(COLUMNAS)}: {linea[:120]!r}")
    if "" in campos:
        raise FicheroMalo(f"campo vacio ({COLUMNAS[campos.index('')]}): {linea[:120]!r}")
    ts_txt, symbol, exchange, side, notional, price, qty, event_id, avg = campos
    if None in (ts_txt, symbol, exchange, side, notional, price, qty, event_id):
        raise FicheroMalo(f"NULL en una columna NOT NULL: {linea[:120]!r}")
    ts = datetime.fromisoformat(ts_txt)
    if ts.tzinfo is None:
        raise FicheroMalo(f"ts sin zona: {ts_txt!r}")
    ts = ts.astimezone(UTC)
    if ts.date() != dia:
        raise FicheroMalo(f"ts {ts_txt} fuera del dia {dia}")
    return (ts, symbol, exchange, side, float(notional), float(price), float(qty), event_id,
            None if avg is None else float(avg))


def lee_dia(fichero: Path, dia: date) -> Dia:
    """sha256 contra su .sha256, gzip entero (CRC) y cada linea; cualquier fallo es FicheroMalo."""
    crudo = fichero.read_bytes()
    if hashlib.sha256(crudo).hexdigest() != _sha256_esperado(fichero):
        raise FicheroMalo(f"{fichero.name}: el sha256 no coincide con {fichero.name}.sha256")
    try:
        texto = gzip.decompress(crudo).decode("utf-8")
    except (OSError, EOFError, zlib.error, UnicodeDecodeError) as exc:
        raise FicheroMalo(f"{fichero.name}: gzip roto ({type(exc).__name__}: {exc})") from None
    filas: list[tuple] = []
    vistos: set[tuple[str, str]] = set()
    for n, linea in enumerate(texto.splitlines(), 1):
        if not linea:
            continue
        try:
            fila = _fila(linea, dia)
        except (ValueError, FicheroMalo) as exc:
            raise FicheroMalo(f"{fichero.name}:{n}: {exc}") from None
        # la misma identidad dos veces en el fichero: el disparador se quedaria con la primera; aqui tambien
        if (fila[2], fila[7]) not in vistos:
            vistos.add((fila[2], fila[7]))
            filas.append(fila)
    return Dia(dia, fichero, filas)


def ficheros(directorio: Path, hasta: date | None) -> list[tuple[date, Path]]:
    out = []
    for f in sorted(directorio.iterdir()):
        m = NOMBRE.match(f.name)
        if m and (hasta is None or date.fromisoformat(m.group(1)) <= hasta):
            out.append((date.fromisoformat(m.group(1)), f))
    return out


def _columnas(filas: list[tuple]) -> list[list]:
    return [list(c) for c in zip(*filas, strict=True)] if filas else [[] for _ in COLUMNAS]


async def restaura_dia(conn: asyncpg.Connection, d: Dia, *, escribe: bool) -> tuple[int, int, bool]:
    """(insertadas o insertaria, ya estaban, particion creada o que faltaba). Una transaccion por dia."""
    inicio = datetime(d.dia.year, d.dia.month, d.dia.day, tzinfo=UTC)
    particion = f"liquidations_realtime_p{d.dia:%Y%m%d}"
    cols = _columnas(d.filas)
    async with conn.transaction():
        falta = await conn.fetchval("SELECT to_regclass(format('%I.%I', current_schema(), $1::text)) IS NULL",
                                    particion)
        presentes = await conn.fetchval(PRESENTES_SQL, cols[2], cols[7])
        if not escribe:
            return len(d.filas) - presentes, presentes, falta
        if falta:
            await conn.execute("SELECT ensure_temporal_partitions($1, 0, 0)", inicio)
        insertadas = await conn.fetchval(INSERTA_SQL, *cols)
        if insertadas != len(d.filas) - presentes:
            raise RuntimeError(f"{d.dia}: {insertadas} insertadas y se esperaban {len(d.filas) - presentes}")
    return insertadas, presentes, falta


async def corre(conn: asyncpg.Connection, directorio: Path, *, escribe: bool, hasta: date | None,
                retencion_dias: int) -> int:
    try:
        dias = [lee_dia(f, d) for d, f in ficheros(directorio, hasta)]
    except FicheroMalo as exc:
        print(f"PARA sin escribir nada: {exc}")
        return 2
    ahora = await conn.fetchval("SELECT now()")
    corte = ahora - timedelta(days=retencion_dias)
    print(f"retencion_dias={retencion_dias} corte={corte.isoformat()} dias={len(dias)} "
          f"{'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    rehusados = 0
    for d in dias:
        if datetime(d.dia.year, d.dia.month, d.dia.day, tzinfo=UTC) < corte:
            print(f"{d.dia}\tREHUSADO: la retencion vigente ({retencion_dias} d) lo volveria a podar")
            rehusados += 1
            continue
        nuevas, estaban, falta = await restaura_dia(conn, d, escribe=escribe)
        verbo = "insertadas" if escribe else "insertaria"
        print(f"{d.dia}\tfichero={len(d.filas)}\t{verbo}={nuevas}\tya_estaban={estaban}\t"
              f"particion={'creada' if falta and escribe else 'falta' if falta else 'esta'}")
    return 3 if rehusados else 0


async def _main(args: argparse.Namespace) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from app.config import get_settings

    settings = get_settings()
    retencion = args.retencion_dias or settings.LIQ_REALTIME_RETENTION_DAYS
    conn = await asyncpg.connect(args.dsn or settings.pg_dsn, server_settings={
        "timezone": "UTC", "statement_timeout": "300s", "lock_timeout": "3s",
        "application_name": "restaura_liq"})
    try:
        return await corre(conn, Path(args.dir), escribe=args.escribe, hasta=args.hasta, retencion_dias=retencion)
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("dir")
    p.add_argument("--escribe", action="store_true", help="escribir; sin el, solo muestra")
    p.add_argument("--hasta", type=date.fromisoformat, default=None, help="ultimo dia (AAAA-MM-DD), incluido")
    p.add_argument("--dsn", default=None, help="por omision, la base de la configuracion (PG_*)")
    p.add_argument("--retencion-dias", type=int, default=None,
                   help="por omision LIQ_REALTIME_RETENTION_DAYS de la configuracion; la del colector la dice su log")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
