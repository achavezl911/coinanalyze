"""LREP (L1-M1, L1-M2, L74) · repara filas viejas de los dos resumenes diarios desde UN fichero de cambios.

    repara_diario.py repara <fichero> --sha256 H [--sin-precio] [--escribe] [--dsn DSN]
    repara_diario.py repara --deshace LOTE [--escribe] [--dsn DSN]
    repara_diario.py extrae --dsn BASE_DE_TRABAJO --serie TABLA=CSV ... --actual TABLA=CSV ... --fuente TEXTO
                            --salida FICHERO [--anade]

REPARA. El fichero es TSV con cabecera (tabla, clave, columna, viejo, nuevo, fuente); el NULL es \\N. La clave es
symbol/AAAA-MM-DD en daily_session_agg y symbol/source/AAAA-MM-DD en open_interest_daily. Se lee ENTERO antes de tocar
la base: cualquier linea que no cuadre con las listas de aqui abajo lo rechaza todo, con su numero. Sin --escribe solo
mira, en una transaccion de solo lectura. Con --escribe, una transaccion para todo: guarda los valores que habia en
reparacion_diaria y despues cambia las filas; si una sola cifra no vale lo que el fichero espera, no escribe nada. La
cifra que ya vale lo nuevo no se toca: la segunda corrida del mismo fichero cambia 0.

UNA CIFRA MEDIDA NO SE CAMBIA, y lo dice el codigo y no solo el fichero: en daily_session_agg solo entra la celda que hoy
es NULL; en open_interest_daily, la de una fila con menos muestras de las esperadas. Lo demas se rechaza con su linea antes
de escribir nada.

--deshace LOTE devuelve cada valor guardado si la fila sigue valiendo lo que puso el lote, y dice cuales no. Tambien
pide --escribe. Lo que el job diario haya derivado entretanto (daily_verdict_outcome es inmutable) no vuelve.

EXTRAE monta ese fichero con las MISMAS funciones que escriben la fila cada dia (rollup_open_interest_daily y
compute_session de app/daily_agg.py) sobre tablas temporales, en una transaccion que siempre se deshace.

rc: 0 bien · 1 base ocupada o error, sin escribir nada · 2 fichero o argumentos malos · 3 alguna cifra no es la esperada ·
4 la conexion se perdio AL CONFIRMAR: no se sabe si escribio (el mensaje dice que orden lo contesta).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import csv
import gzip
import hashlib
import io
import json
import math
import os
import re
import stat
import sys
import zlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import asyncpg

SIMBOLOS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
DESDE, HASTA = date(2026, 7, 24), date(2026, 12, 20)
FECHAS = {str(DESDE + timedelta(days=i)) for i in range((HASTA - DESDE).days + 1)}
OI = ("oi_open", "oi_high", "oi_low", "oi_close", "samples", "built_at")
LIQUIDACIONES = ("long_liq_usd", "short_liq_usd", "liquidation_coverage_version", "liquidation_observed_at",
                 "liquidation_source_start_at", "liquidation_source_cutoff_at")
SPOT = ("cvd_spot_usd", "inst_delta_usd", "spot_2v_minutes")
PRECIO = ("cvd_fut_usd", "price_open", "price_high", "price_low", "price_close", "volume_usd", "futures_ohlcv_minutes")
# En el orden en que las escribe el ciclo diario (backfill y despues el resumen de OI).
COLUMNAS = {"daily_session_agg": (*LIQUIDACIONES, *SPOT, *PRECIO), "open_interest_daily": OI}
ENTERAS = {"samples", "oi_5m_samples", "liquidation_coverage_version", "spot_2v_minutes", "futures_ohlcv_minutes"}
INSTANTES = {"built_at", "liquidation_observed_at", "liquidation_source_start_at", "liquidation_source_cutoff_at"}
CLAVE_SQL = {
    "daily_session_agg": "symbol || '/' || to_char(session_date, 'YYYY-MM-DD')",
    "open_interest_daily": "symbol || '/' || source || '/' || to_char(day, 'YYYY-MM-DD')",
}
CABECERA = ("tabla", "clave", "columna", "viejo", "nuevo", "fuente")
# La reconstruida de la serie propia: la 1 es el certificado de la observacion publicada y no se pone a mano.
VERSION_RECONSTRUIDA = 2
# La cuenta de minutos no es una cifra medida mas: dice sobre cuantos se hizo la suya, y va con ella o no va.
CUENTA_DE = {"spot_2v_minutes": "cvd_spot_usd", "futures_ohlcv_minutes": "cvd_fut_usd"}
# MED-4: del 28 de agosto falta el 81-89 % de las liquidaciones; esas dos sesiones siguen «sin dato».
LIQ_SIN_FUENTE = {date(2026, 8, 28), date(2026, 8, 29)}
# Con cierre en estas dos, la pasada horaria de daily registra resultados de veredicto que ya nadie puede quitar.
SESIONES_CON_VEREDICTO = {date(2026, 8, 29), date(2026, 11, 17)}
NUMERO = re.compile(r"-?\d+(\.\d+)?([eE][+-]?\d+)?")
SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_CASOS = 20
PLAZO_CONFIRMAR_S = 60.0
# Lo que se ve cuando la conexion se va: el servidor la cierra, se cae la red o asyncpg ya no la tiene.
SIN_CONEXION = (OSError, asyncpg.InterfaceError, asyncpg.PostgresConnectionError, asyncpg.OperatorInterventionError)


class Para(Exception):
    """No se escribe nada: rc y motivo."""

    def __init__(self, rc: int, motivo: str) -> None:
        super().__init__(motivo)
        self.rc = rc


@dataclass(frozen=True)
class Cambio:
    linea: int
    tabla: str
    clave: str
    columna: str
    viejo: Any
    nuevo: Any
    fuente: str

    @property
    def dia(self) -> date:
        return date.fromisoformat(self.clave[-10:])


# ----------------------------------------------------------------- el fichero


def valor(columna: str, texto: str) -> Any:
    """El texto con el tipo de su columna; ValueError si no es un valor exacto y finito."""
    if columna in INSTANTES:
        try:
            ts = datetime.fromisoformat(texto)
        except ValueError:
            raise ValueError(f"no es un instante: {texto!r}") from None
        if ts.tzinfo is None:
            raise ValueError(f"instante sin zona: {texto!r}")
        return ts.astimezone(UTC)
    if columna in ENTERAS:
        if not re.fullmatch(r"\d{1,9}", texto):
            raise ValueError(f"no es un entero de 0 en adelante: {texto!r}")
        return int(texto)
    if not NUMERO.fullmatch(texto) or not math.isfinite(float(texto)):
        raise ValueError(f"no es un numero finito: {texto!r}")
    return float(texto)


def texto(v: Any) -> str | None:
    """Lo contrario de valor(): repr de un float es el mas corto que vuelve al mismo bit."""
    if v is None:
        return None
    return v.isoformat() if isinstance(v, datetime) else repr(v)


def _cambio(n: int, linea: str) -> Cambio:
    campos = linea.split("\t")
    if len(campos) != len(CABECERA):
        raise ValueError(f"{len(campos)} campos en vez de {len(CABECERA)}")
    tabla, clave, columna, viejo_txt, nuevo_txt, fuente = campos
    if tabla not in COLUMNAS:
        raise ValueError(f"tabla fuera de la lista: {tabla!r}")
    if columna not in COLUMNAS[tabla]:
        raise ValueError(f"columna fuera de la lista: {tabla}.{columna}")
    symbol, *origen, dia_txt = ["", *clave.split("/")] if "/" not in clave else clave.split("/")
    if symbol not in SIMBOLOS:
        raise ValueError(f"simbolo fuera de la lista: {symbol!r}")
    if origen not in ([[]] if tabla == "daily_session_agg" else [["coinalyze"], ["bybit"]]):
        raise ValueError(f"clave que no es de {tabla}: {clave!r}")
    if dia_txt not in FECHAS:
        raise ValueError(f"fecha fuera de {DESDE}..{HASTA}: {dia_txt!r}")
    if nuevo_txt == "\\N":
        raise ValueError("el valor nuevo es NULL: esta herramienta no borra cifras")
    if not fuente.strip() or not fuente.isprintable():
        raise ValueError("fuente vacia o con caracteres de control")
    c = Cambio(n, tabla, clave, columna, None if viejo_txt == "\\N" else valor(columna, viejo_txt),
               valor(columna, nuevo_txt), fuente)
    if columna == "liquidation_coverage_version" and (c.nuevo != VERSION_RECONSTRUIDA or c.viejo == 1):
        raise ValueError(f"certificado {viejo_txt} -> {nuevo_txt}: lo reconstruido lleva la version "
                         f"{VERSION_RECONSTRUIDA} y no sustituye a una observacion publicada")
    if columna in LIQUIDACIONES and c.dia in LIQ_SIN_FUENTE:
        raise ValueError(f"las liquidaciones de la sesion {c.dia} no tienen fuente: se quedan sin dato")
    if tabla == "daily_session_agg" and c.viejo is not None and (columna not in CUENTA_DE or c.nuevo <= c.viejo):
        raise ValueError(f"{columna} vale hoy {viejo_txt}: una cifra medida no se cambia por una reconstruida")
    return c


def cambios_de(contenido: str, nombre: str) -> list[Cambio]:
    """Todas las lineas o ninguna."""
    lineas = contenido.split("\n")
    if lineas[-1] == "":
        lineas.pop()
    if not lineas or tuple(lineas[0].split("\t")) != CABECERA:
        raise Para(2, f"{nombre}:1: la cabecera no es {' '.join(CABECERA)}")
    cambios: list[Cambio] = []
    vistas: dict[tuple[str, str, str], int] = {}
    for n, linea in enumerate(lineas[1:], 2):
        try:
            c = _cambio(n, linea)
        except ValueError as exc:
            raise Para(2, f"{nombre}:{n}: {exc}") from None
        antes = vistas.setdefault((c.tabla, c.clave, c.columna), n)
        if antes != n:
            raise Para(2, f"{nombre}:{n}: {c.tabla} {c.clave} {c.columna} ya esta en la linea {antes}")
        cambios.append(c)
    if not cambios:
        raise Para(2, f"{nombre}: ninguna fila")
    # El CHECK de la tabla tambien lo rechaza, pero solo en las filas de la version 2 de la cobertura: el 08-10 es de la 1.
    for c in cambios:
        if c.viejo is not None and (cifra := CUENTA_DE.get(c.columna)) and (c.tabla, c.clave, cifra) not in vistas:
            raise Para(2, f"{nombre}:{c.linea}: {c.clave} {c.columna} sin la linea de {cifra}: una cuenta medida no se cambia sola")
        if c.columna in LIQUIDACIONES and (c.tabla, c.clave, "liquidation_coverage_version") not in vistas:
            raise Para(2, f"{nombre}:{c.linea}: {c.clave} {c.columna} sin la linea de liquidation_coverage_version: una "
                          "suma reconstruida no se escribe sin decir que lo es")
        # y al reves: la version sola pondria «reconstruida» a un importe que se midio (las filas del 08-10, sin certificado)
        if c.columna == "liquidation_coverage_version" and any(
                (c.tabla, c.clave, importe) not in vistas for importe in LIQUIDACIONES[:2]):
            raise Para(2, f"{nombre}:{c.linea}: {c.clave} {c.columna} sin las lineas de los dos importes: no se dice "
                          "reconstruida de una suma que no se escribe")
    return cambios


def _crudo(fichero: Path) -> bytes:
    """Los bytes de un fichero regular: ni enlace, ni tuberia, ni directorio."""
    try:
        fd = os.open(fichero, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise Para(2, f"{fichero}: no se puede abrir como fichero regular ({exc.strerror})") from None
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise Para(2, f"{fichero}: no es un fichero regular")
    with os.fdopen(fd, "rb") as f:
        return f.read()


def lee(fichero: Path, sha256: str) -> list[Cambio]:
    """La huella se mira sobre los bytes que se interpretan y otra vez, releyendo, cuando ya estan interpretados."""
    if not SHA256.fullmatch(sha256):
        raise Para(2, f"--sha256 no es una huella: {sha256[:80]!r}")
    crudo = _crudo(fichero)
    if (suya := hashlib.sha256(crudo).hexdigest()) != sha256:
        raise Para(2, f"{fichero}: el sha256 es {suya} y se pidio {sha256}")
    try:
        cambios = cambios_de(crudo.decode("utf-8"), fichero.name)
    except UnicodeDecodeError as exc:
        raise Para(2, f"{fichero}: no es UTF-8 ({exc.reason} en el byte {exc.start})") from None
    if hashlib.sha256(_crudo(fichero)).hexdigest() != sha256:
        raise Para(2, f"{fichero}: cambio mientras se leia")
    return cambios


# ----------------------------------------------------------------- la base


@contextlib.asynccontextmanager
async def _transaccion(conn: asyncpg.Connection, *, escribe: bool, pregunta: str):
    """Todo o nada, y distingue las dos formas de perder la conexion: ANTES del COMMIT no se escribio nada; EN el COMMIT la
    base pudo confirmarlo sin que llegara su respuesta, y entonces no se afirma ninguna de las dos cosas (rc 4)."""
    tr = conn.transaction(**({} if escribe else {"readonly": True, "isolation": "repeatable_read"}))
    await tr.start()
    try:
        yield
    except BaseException:
        with contextlib.suppress(*SIN_CONEXION):  # sin conexion la deshace el servidor; el error que cuenta es el primero
            await tr.rollback()
        raise
    try:
        await asyncio.wait_for(tr.commit(), PLAZO_CONFIRMAR_S)
    except SIN_CONEXION as exc:  # TimeoutError es un OSError
        if not escribe:
            raise
        raise Para(4, f"la conexion se perdio al confirmar ({type(exc).__name__}): NO SE SABE si se escribio. Lo contesta "
                      f"{pregunta}") from None


async def _filas(conn: asyncpg.Connection, tabla: str, claves: set[str], *, bloquea: bool) -> dict[str, Any]:
    """clave -> su fila. Al escribir la bloquea SIN esperar: quien no espera no puede formar un interbloqueo con el
    ciclo diario, que toca estas mismas filas en una transaccion larga."""
    esperadas = ", expected_samples" if tabla == "open_interest_daily" else ""
    filas = await conn.fetch(
        f"SELECT {CLAVE_SQL[tabla]} AS clave, {', '.join(COLUMNAS[tabla])}{esperadas} FROM {tabla} "
        f"WHERE {CLAVE_SQL[tabla]} = ANY($1::text[]) ORDER BY 1 {'FOR UPDATE NOWAIT' if bloquea else ''}",
        sorted(claves))
    return {f["clave"]: f for f in filas}


async def _actuales(conn: asyncpg.Connection, cambios: list[Cambio], *, bloquea: bool) -> dict[str, dict[str, Any]]:
    claves = defaultdict(set)
    for c in cambios:
        claves[c.tabla].add(c.clave)
    return {t: await _filas(conn, t, claves[t], bloquea=bloquea) for t in COLUMNAS if claves[t]}


def _por_fila(cambios: list[Cambio]) -> dict[tuple[str, str], list[Cambio]]:
    filas = defaultdict(list)
    for c in cambios:
        filas[c.tabla, c.clave].append(c)
    return filas


async def _incumplen(conn: asyncpg.Connection, cambios: list[Cambio], campo: str) -> dict[tuple[str, str], str]:
    """(tabla, clave) -> el CHECK que la fila NO cumpliria con esos valores. Solo lee: sirve igual sin --escribe."""
    malas: dict[tuple[str, str], str] = {}
    filas = _por_fila(cambios)
    for tabla in COLUMNAS:
        parches = {clave: json.dumps({c.columna: texto(getattr(c, campo)) for c in cs})
                   for (t, clave), cs in filas.items() if t == tabla}
        if not parches:
            continue
        reglas = await conn.fetch("SELECT conname, pg_get_expr(conbin, conrelid) AS regla FROM pg_constraint "
                                  "WHERE conrelid = to_regclass($1) AND contype = 'c' ORDER BY conname", tabla)
        for r in reglas:
            for f in await conn.fetch(
                f"SELECT clave FROM (SELECT v.clave, (jsonb_populate_record(t, v.parche)).* FROM {tabla} t "
                f"JOIN unnest($1::text[], $2::jsonb[]) AS v(clave, parche) ON v.clave = {CLAVE_SQL[tabla]}) fila "
                f"WHERE NOT ({r['regla']})", list(parches), list(parches.values())):
                malas.setdefault((tabla, f["clave"]), r["conname"])
    return malas


async def _pon(conn: asyncpg.Connection, cambios: list[Cambio], campo: str) -> None:
    """Una sentencia por fila: los CHECK juzgan el grupo entero (las seis de liquidaciones, el rango del OI)."""
    for (tabla, clave), cs in _por_fila(cambios).items():
        sets = ", ".join(f"{c.columna} = ${i}" for i, c in enumerate(cs, 2))
        hecho = await conn.execute(f"UPDATE {tabla} SET {sets} WHERE {CLAVE_SQL[tabla]} = $1", clave,
                                   *[getattr(c, campo) for c in cs])
        if hecho != "UPDATE 1":
            raise Para(1, f"{tabla} {clave}: {hecho} y se esperaba UPDATE 1")


async def _apunta_lote(conn: asyncpg.Connection, sha256: str, cambios: list[Cambio]) -> int:
    """Lo que habia y lo que se pone, antes de darlo por escrito. Devuelve el numero del lote."""
    lote = await conn.fetchval("SELECT COALESCE(max(lote), 0) + 1 FROM reparacion_diaria")
    await conn.execute(
        """
        INSERT INTO reparacion_diaria (lote, tabla, clave, columna, valor_viejo, valor_nuevo, fuente, sha256)
        SELECT $1, v.*, $2 FROM unnest($3::text[], $4::text[], $5::text[], $6::text[], $7::text[], $8::text[]) AS v
        """,
        lote, sha256, [c.tabla for c in cambios], [c.clave for c in cambios], [c.columna for c in cambios],
        [texto(c.viejo) for c in cambios], [texto(c.nuevo) for c in cambios], [c.fuente for c in cambios])
    return lote


async def _marca_deshechas(conn: asyncpg.Connection, lote: int, claves: list[tuple[str, str, str]]) -> None:
    """(tabla, clave, columna) del lote que ya han vuelto."""
    await conn.execute(
        """
        UPDATE reparacion_diaria r SET deshecha_en = now()
        FROM unnest($2::text[], $3::text[], $4::text[]) AS v(tabla, clave, columna)
        WHERE r.lote = $1 AND r.tabla = v.tabla AND r.clave = v.clave AND r.columna = v.columna
        """,
        lote, *([c[i] for c in claves] for i in range(3)))


async def _cerrojo(conn: asyncpg.Connection) -> None:
    if not await conn.fetchval("SELECT pg_try_advisory_xact_lock(hashtext('repara_diario'))"):
        raise Para(1, "hay otra reparacion en marcha")


def _tabla_de_cuentas(cuentas: dict[tuple[str, str], Counter], mayor: dict[tuple[str, str], tuple], verbo: str) -> None:
    """Con el verbo en pasado (cambiadas, devueltas), solo despues de confirmar."""
    for (tabla, columna), n in cuentas.items():
        m = mayor.get((tabla, columna))
        unidad = " s" if columna in INSTANTES else "" if not m or m[1] is None else f" ({m[1]:.4g} %)"
        cambio = (f"mayor_cambio={m[0]:.10g}{unidad} en {m[2]}" if m
                  else "mayor_cambio=- (no habia valor)" if n["cambia"] else "mayor_cambio=-")
        print(f"{tabla}.{columna}\t{verbo}={n['cambia']}\tya_estaban={n['esta']}\tno_esperadas={n['otra']}\t{cambio}")


def _salto(viejo: Any, nuevo: Any) -> tuple[float, float | None] | None:
    """(cambio, % sobre lo que habia); en un instante, segundos. None si no habia valor."""
    if viejo is None:
        return None
    if isinstance(nuevo, datetime):
        return abs((nuevo - viejo).total_seconds()), None
    return abs(nuevo - viejo), (abs(nuevo / viejo - 1) * 100 if viejo else None)


async def _resultados_de_veredicto(conn: asyncpg.Connection, cierres: list[Cambio]) -> None:
    """Lo unico que no se deshace: cuantos resultados registrara la pasada diaria al ver estos cierres."""
    from app import daily_agg as d

    con, sin = Counter(), Counter()
    for c in cierres:
        r = await conn.fetchrow(
            """
            SELECT count(*) AS n, EXISTS (SELECT 1 FROM ohlcv WHERE symbol = $1 AND interval = '1min' AND ts = $3
                                             AND close = $4) AS firme
            FROM daily_verdict_snapshot v CROSS JOIN unnest($5::int[]) AS h(sesiones)
            JOIN daily_session_agg t ON t.symbol = v.symbol AND t.session_date = v.session_date + h.sesiones
            WHERE v.symbol = $1 AND t.session_date = $2 AND v.logic_version = ANY($6::text[]) AND v.reference_price IS NOT NULL
              AND t.session_coverage_version = 2 AND t.updated_at IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM daily_verdict_outcome o WHERE o.snapshot_id = v.snapshot_id
                                AND o.outcome_version = $7 AND o.horizon_sessions = h.sesiones)
            """,
            c.clave.split("/")[0], c.dia, d.vela_de_cierre(c.dia), c.nuevo, list(d.DAILY_VERDICT_OUTCOME_HORIZONS),
            list(d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS), d.DAILY_VERDICT_OUTCOME_VERSION)
        if r["n"]:
            (con if r["firme"] else sin)[str(c.dia)] += r["n"]

    def lista(cuenta: Counter) -> str:
        return f"{cuenta.total()} ({', '.join(f'{dia}: {n}' for dia, n in sorted(cuenta.items()))})"

    print(f"veredictos: con estos cierres la pasada de daily registrara {lista(con) if con else 0} resultados en "
          f"daily_verdict_outcome, que no se pueden quitar"
          + (f"; {lista(sin)} mas esperan a que aparezca su vela de cierre" if sin else ""))


async def repara(conn: asyncpg.Connection, cambios: list[Cambio], sha256: str, *, escribe: bool,
                 sin_precio: bool = False) -> int:
    """Compara, y con `escribe` guarda y cambia. Una transaccion; Para la deshace entera."""
    fuera = [c for c in cambios if sin_precio and c.columna in PRECIO and c.dia in SESIONES_CON_VEREDICTO]
    pedidos = [c for c in cambios if c not in fuera] if fuera else cambios
    print(f"fichero sha256={sha256} filas={len(cambios)} "
          f"{'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    if sin_precio:
        print(f"--sin-precio: {len(fuera)} fuera (precio y futuros de {', '.join(map(str, sorted(SESIONES_CON_VEREDICTO)))})")
    lote = None
    async with _transaccion(conn, escribe=escribe, pregunta="la misma orden sin --escribe: «cambiaria: 0 cifras» es que se "
                            "escribio entero; cualquier otro numero, que no se escribio nada"):
        if escribe:
            await _cerrojo(conn)
        actuales = await _actuales(conn, pedidos, bloquea=escribe)
        cuentas: dict[tuple[str, str], Counter] = defaultdict(Counter)
        mayor: dict[tuple[str, str], tuple] = {}
        pendientes, otras = [], []
        for c in pedidos:
            fila, cual = actuales[c.tabla].get(c.clave), (c.tabla, c.columna)
            if fila is None:
                cuentas[cual]["otra"] += 1
                otras.append(f"linea {c.linea}: {c.tabla} {c.clave}: la fila no existe")
            elif fila[c.columna] == c.nuevo:
                cuentas[cual]["esta"] += 1
            elif fila[c.columna] != c.viejo:
                cuentas[cual]["otra"] += 1
                otras.append(f"linea {c.linea}: {c.tabla} {c.clave} {c.columna}: vale {texto(fila[c.columna])} y se "
                             f"esperaba {texto(c.viejo)}")
            else:
                cuentas[cual]["cambia"] += 1
                pendientes.append(c)
                if (salto := _salto(c.viejo, c.nuevo)) and salto[0] > mayor.get(cual, (-1,))[0]:
                    mayor[cual] = (*salto, c.clave)
        if otras or not escribe:
            _tabla_de_cuentas(cuentas, mayor, "cambiaria")
        for caso in otras[:MAX_CASOS]:
            print(caso)
        if otras:
            raise Para(3, f"{len(otras)} cifras no valen lo que el fichero espera"
                          + (f" (arriba, las {MAX_CASOS} primeras)" if len(otras) > MAX_CASOS else ""))
        # En la sesion ya lo dijo el fichero (viejo es NULL y la fila vale lo viejo); en el OI lo dice la fila.
        enteras = [c for c in pendientes if c.tabla == "open_interest_daily"
                   and (f := actuales[c.tabla][c.clave])["samples"] >= f["expected_samples"]]
        for c in enteras[:MAX_CASOS]:
            print(f"linea {c.linea}: {c.tabla} {c.clave} {c.columna}: la fila tiene sus "
                  f"{actuales[c.tabla][c.clave]['samples']} muestras")
        if enteras:
            raise Para(3, f"{len(enteras)} cifras son de una fila medida entera: no se cambian")
        if malas := await _incumplen(conn, pendientes, "nuevo"):
            (tabla, clave), regla = next(iter(malas.items()))
            raise Para(3, f"{len(malas)} filas no cumplirian un CHECK; la primera, {tabla} {clave}: {regla}")
        if cierres := [c for c in pendientes if c.columna == "price_close"]:
            await _resultados_de_veredicto(conn, cierres)
        filas = len(_por_fila(pendientes))
        if escribe and pendientes:
            lote = await _apunta_lote(conn, sha256, pendientes)
            await _pon(conn, pendientes, "nuevo")
    if escribe:  # confirmado: ya se puede decir en pasado
        _tabla_de_cuentas(cuentas, mayor, "cambiadas")
    print(f"{'cambiadas' if escribe else 'cambiaria'}: {len(pendientes)} cifras en {filas} filas"
          + (f"; lote={lote} (se deshace con --deshace {lote})" if lote else ""))
    return 0


async def deshace(conn: asyncpg.Connection, lote: int, *, escribe: bool) -> int:
    """Devuelve lo que el lote guardo, cifra a cifra, donde la fila sigue valiendo lo que el lote puso."""
    print(f"deshace lote={lote} {'ESCRIBE' if escribe else 'solo muestra (sin --escribe no se escribe nada)'}")
    async with _transaccion(conn, escribe=escribe, pregunta=f"--deshace {lote} sin --escribe: si las cifras salen en "
                            "ya_deshechas, se deshizo; si salen en devolveria, no"):
        if escribe:
            await _cerrojo(conn)
        guardadas = await conn.fetch("SELECT * FROM reparacion_diaria WHERE lote = $1 ORDER BY tabla, clave, columna",
                                     lote)
        if not guardadas:
            raise Para(2, f"no hay ningun lote {lote}")
        if ajenas := {g["tabla"] for g in guardadas} - set(COLUMNAS):
            raise Para(2, f"el lote {lote} no es de repara_diario.py: es de repone_oi.py ({', '.join(sorted(ajenas))})")
        cambios = [Cambio(0, g["tabla"], g["clave"], g["columna"],
                          None if g["valor_viejo"] is None else valor(g["columna"], g["valor_viejo"]),
                          valor(g["columna"], g["valor_nuevo"]), g["fuente"])
                   for g in guardadas if g["deshecha_en"] is None]
        actuales = await _actuales(conn, cambios, bloquea=escribe)
        # De un lote que otro posterior piso no vuelve nada, ni la parte que el otro no toco: se devuelve del ultimo al
        # primero. Si fue a->b y luego b->a, la cifra parece ya devuelta, y al deshacer el segundo volveria la b.
        encima = await conn.fetch(
            "SELECT p.* FROM reparacion_diaria p JOIN reparacion_diaria r USING (tabla, clave, columna) "
            "WHERE r.lote = $1 AND r.deshecha_en IS NULL AND p.lote > r.lote AND p.deshecha_en IS NULL", lote)
        siguen = Counter(p["lote"] for p in encima if (fila := actuales[p["tabla"]].get(p["clave"])) is not None
                         and fila[p["columna"]] == valor(p["columna"], p["valor_nuevo"]))
        if siguen:
            raise Para(3, f"antes hay que deshacer, en este orden: {', '.join(f'lote {n}' for n in sorted(siguen, reverse=True))} "
                          f"({siguen.total()} cifras de este lote las volvio a cambiar uno posterior y siguen como las dejo)")
        cuentas: dict[tuple[str, str], Counter] = defaultdict(Counter)
        vuelven, estaban, otras = [], [], {}
        for c in cambios:
            fila = actuales[c.tabla].get(c.clave)
            if fila is not None and fila[c.columna] == c.nuevo:
                vuelven.append(c)
            elif fila is not None and fila[c.columna] == c.viejo:
                estaban.append(c)
            else:
                otras[c] = f"vale {texto(fila[c.columna])} y el lote puso {texto(c.nuevo)}" if fila else "la fila no existe"
        # Las seis de liquidaciones son una sola cosa (el CHECK no admite media): si una cambio, no vuelve ninguna.
        # Y si lo que queda de una fila no cumpliria otro CHECK, esa fila se deja como esta.
        tocadas = {c.clave for c in otras if c.columna in LIQUIDACIONES}
        medias = {c: "otra de las seis de liquidaciones cambio despues del lote" for c in vuelven
                  if c.columna in LIQUIDACIONES and c.clave in tocadas}
        malas = await _incumplen(conn, [c for c in vuelven if c not in medias], "viejo")
        medias |= {c: f"la fila no cumpliria {malas[c.tabla, c.clave]}" for c in vuelven
                   if c not in medias and (c.tabla, c.clave) in malas}
        otras |= medias
        vuelven = [c for c in vuelven if c not in medias]
        for tipo, cs in (("cambia", vuelven), ("esta", estaban), ("otra", otras)):
            for c in cs:
                cuentas[c.tabla, c.columna][tipo] += 1
        for c, motivo in list(otras.items())[:MAX_CASOS]:
            print(f"no vuelve {c.tabla} {c.clave} {c.columna}: {motivo}")
        if escribe and (vuelven or estaban):
            await _pon(conn, vuelven, "viejo")
            await _marca_deshechas(conn, lote, [(c.tabla, c.clave, c.columna) for c in vuelven + estaban])
        quedan = await conn.fetchval(
            """
            SELECT count(*) FROM daily_verdict_outcome o JOIN daily_verdict_snapshot v USING (snapshot_id)
            WHERE o.recorded_at >= $2 AND v.symbol || '/' || to_char(o.target_session_date, 'YYYY-MM-DD') = ANY($1)
            """,
            [g["clave"] for g in guardadas if g["columna"] == "price_close"], guardadas[0]["escrita_en"])
    _tabla_de_cuentas(cuentas, {}, "devueltas" if escribe else "devolveria")
    print(f"{'devueltas' if escribe else 'devolveria'}: {len(vuelven)} cifras; ya_deshechas={len(guardadas) - len(cambios)} "
          f"ya_valian_lo_viejo={len(estaban)} no_vuelven={len(otras)}")
    if quedan:
        print(f"veredictos: {quedan} resultados de daily_verdict_outcome registrados con estos cierres se quedan: no se "
              "pueden quitar")
    return 3 if otras else 0


# ----------------------------------------------------------------- el extractor

SERIES = ("open_interest", "oi_bybit", "liquidations", "spot_trades_agg", "ohlcv")
# Lo demas que leen o escriben rollup_open_interest_daily y compute_session.
VACIAS = ("futures_trades_agg", "funding_rate", "pipeline_heartbeat", "orderflow_minuto", "orderflow_minuto_hecha", "orderflow_cobertura",
          *COLUMNAS)


def lee_csv(fichero: Path) -> tuple[list[str], list[dict[str, str]]]:
    """Un COPY ... TO STDOUT CSV HEADER, con o sin gzip."""
    crudo = _crudo(fichero)
    try:
        if fichero.suffix == ".gz":
            crudo = gzip.decompress(crudo)
        cabecera, *filas = csv.reader(io.StringIO(crudo.decode("utf-8")), strict=True)
        return cabecera, [dict(zip(cabecera, f, strict=True)) for f in filas]
    except (OSError, EOFError, zlib.error, csv.Error, ValueError) as exc:
        raise Para(2, f"{fichero.name}: no es un CSV con cabecera ({type(exc).__name__}: {exc})") from None


async def _carga(conn: asyncpg.Connection, tabla: str, columnas: list[str], filas: list[dict[str, Any]]) -> None:
    """A la TEMPORAL de ese nombre, y solo a ella."""
    propias = {r["attname"]: r["attgenerated"] for r in await conn.fetch(
        "SELECT attname, attgenerated::text FROM pg_attribute WHERE attrelid = ('pg_temp.' || $1)::regclass AND attnum > 0", tabla)}
    if ajenas := set(columnas) - set(propias):
        raise Para(2, f"{tabla}: columnas que no son suyas: {', '.join(sorted(ajenas))}")
    columnas = [c for c in columnas if not propias[c]]  # las GENERATED se calculan solas
    salida = io.StringIO()
    csv.writer(salida).writerows([f[c] for c in columnas] for f in filas)
    try:
        await conn.copy_to_table(tabla, schema_name="pg_temp", columns=columnas, format="csv",
                                 source=io.BytesIO(salida.getvalue().encode()))
    except (asyncpg.IntegrityConstraintViolationError, asyncpg.DataError) as exc:
        raise Para(2, f"{tabla}: {exc}; {exc.detail or exc.context or ''}") from None


async def reconstruye(conn: asyncpg.Connection, series: dict[str, tuple[list[str], list[dict[str, str]]]],
                      claves: dict[str, set[str]], *, ahora: datetime | None = None,
                      ) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[int, timedelta]]]:
    """(tabla -> clave -> fila rehecha, clave -> (cubos de liquidaciones, hueco mayor)). Dentro de la transaccion del
    llamante, que la deshace. `ahora` es la hora en que se dice que se rehizo: fijada por quien quiere los mismos bytes.

    Las tablas de verdad no se tocan ni se leen: cada nombre que usan las dos funciones de app/daily_agg.py es aqui una
    TEMPORAL con las mismas columnas y CHECK, y se comprueba antes de llamarlas."""
    from app import daily_agg as d
    from app.ingest import LIQUIDATION_HISTORY_HEARTBEAT, _liquidation_history_observation

    todas = [*SERIES, *VACIAS]
    for t in todas:
        await conn.execute(f"CREATE TEMP TABLE {t} (LIKE {t} INCLUDING ALL) ON COMMIT DROP")
    # una sentencia que esta conexion ya preparo sigue apuntando a la tabla de verdad aunque ahora el nombre sea otro
    await conn.execute("DISCARD PLANS")
    if ajenas := await conn.fetchval(
            "SELECT string_agg(n, ', ') FROM unnest($1::text[]) n LEFT JOIN pg_class c ON c.oid = to_regclass(n) "
            "WHERE c.relnamespace IS DISTINCT FROM pg_my_temp_schema()", todas):
        raise Para(1, f"no se ven como temporales: {ajenas}")
    for t, (columnas, filas) in series.items():
        await _carga(conn, t, columnas, filas)

    hechas: dict[str, dict[str, Any]] = {t: {} for t in COLUMNAS}
    cubos_y_hueco: dict[str, tuple[int, timedelta]] = {}
    if claves.get("open_interest_daily"):
        await d.rollup_open_interest_daily(conn)
        rehechas = await _filas(conn, "open_interest_daily", claves["open_interest_daily"], bloquea=False)
        hechas["open_interest_daily"] = {k: {**f} | ({"built_at": ahora} if ahora else {}) for k, f in rehechas.items()}
    ahora = ahora or datetime.now(UTC)
    for clave in sorted(claves.get("daily_session_agg", ())):
        symbol, dia = clave.split("/")[0], date.fromisoformat(clave[-10:])
        inicio, fin = d.session_bounds(dia)
        cubos = [r["ts"] for r in await conn.fetch(
            "SELECT ts FROM liquidations WHERE symbol = $1 AND ts >= $2 AND ts < $3 ORDER BY ts", symbol, inicio, fin)]
        cubierta = conn.transaction()
        await cubierta.start()
        # compute_session solo suma las liquidaciones de una sesion certificada. El certificado de aqui es de mentira y
        # muere con esta subtransaccion: dice que se leyo NUESTRA serie de la sesion entera, y por eso sale como
        # version 2. Sin un solo cubo no se pone: la suma de nada seria un 0 que nadie midio.
        if cubos and fin <= ahora and dia not in LIQ_SIN_FUENTE:
            estado, detalle = _liquidation_history_observation(
                {symbol: [{}] * len(cubos)}, (symbol,), accepted_rows=len(cubos), source_start=inicio, source_cutoff=fin)
            await _carga(conn, "pipeline_heartbeat", ["service", "updated_at", "status", "detail"], [
                {"service": LIQUIDATION_HISTORY_HEARTBEAT, "updated_at": ahora.isoformat(), "status": estado,
                 "detail": detalle}])
            hueco = max(b - a for a, b in zip([inicio, *cubos], [*cubos, fin], strict=True))
            cubos_y_hueco[clave] = len(cubos), hueco
        await d.compute_session(conn, symbol, d.WS_SYMBOL_MAP[symbol], dia)
        hechas["daily_session_agg"] |= await _filas(conn, "daily_session_agg", {clave}, bloquea=False)
        await cubierta.rollback()
    return hechas, cubos_y_hueco


def diferencias(actuales: dict[str, dict[str, dict[str, Any]]], hechas: dict[str, dict[str, Any]],
                fuente: str, *, ahora: datetime | None = None, solo: tuple[str, ...] | None = None,
                ) -> tuple[list[str], dict[str, str]]:
    """(lineas del fichero, clave -> por que no sale). En el OI, donde la rehecha tiene MAS muestras (la regla del job);
    en la sesion, solo los grupos sin dato: una cifra medida no se cambia por una reconstruida.

    El built_at de un dia que aun tiene algun 5 min vivo lo renueva cada pasada horaria (daily_agg.py, el DO UPDATE de
    rollup_open_interest_daily): el valor esperado caducaria antes de escribir y tumbaria el fichero entero. Si el
    sello es de las ultimas 48 h no sale; las otras cinco cifras si. `solo`: de la sesion, nada mas que esos grupos."""
    lineas, sin = [], {}
    sello_vivo = (ahora or datetime.now(UTC)) - timedelta(hours=48)
    for tabla, filas in actuales.items():
        for clave, a in sorted(filas.items()):
            h, grupos, faltan = hechas[tabla].get(clave), [], []
            if tabla == "open_interest_daily":
                if h is not None and h["samples"] > a["samples"]:
                    grupos.append(OI if a["built_at"] < sello_vivo else OI[:-1])
                else:
                    faltan.append(f"{h['samples'] if h else 0} muestras de 5 min y la guardada tiene {a['samples']}")
            else:
                for nombre, grupo, marca in (("liquidaciones", LIQUIDACIONES, "long_liq_usd"),
                                             ("spot", SPOT, "cvd_spot_usd"), ("precio y futuros", PRECIO, "cvd_fut_usd")):
                    if a[marca] is not None or (solo is not None and nombre not in solo):
                        continue
                    if h is None or h[marca] is None:
                        faltan.append(f"{nombre}: la serie no llega a la cobertura de la sesion")
                    else:
                        grupos.append(grupo)
            if faltan:
                sin[f"{tabla} {clave}"] = "; ".join(faltan)
            for columna in (c for g in grupos for c in g):
                nuevo = VERSION_RECONSTRUIDA if columna == "liquidation_coverage_version" else h[columna]
                if tabla == "daily_session_agg" and a[columna] is not None and (columna not in CUENTA_DE or nuevo <= a[columna]):
                    continue  # medida; la cuenta de minutos si sale, con la cifra que cuenta
                if nuevo != a[columna]:
                    lineas.append("\t".join((tabla, clave, columna, texto(a[columna]) or "\\N", texto(nuevo), fuente)))
    return lineas, sin


def lee_actuales(tabla: str, fichero: Path) -> dict[str, dict[str, Any]]:
    """clave -> valores de hoy, de un COPY de la fila entera (o al menos la clave y las columnas de la lista)."""
    columnas, filas = lee_csv(fichero)
    partes = ("symbol", "session_date") if tabla == "daily_session_agg" else ("symbol", "source", "day")
    if falta := {*partes, *COLUMNAS[tabla]} - set(columnas):
        raise Para(2, f"{fichero.name}: faltan columnas: {', '.join(sorted(falta))}")
    try:
        return {"/".join(f[p] for p in partes): {c: valor(c, f[c]) if f[c] else None for c in COLUMNAS[tabla]}
                for f in filas}
    except ValueError as exc:
        raise Para(2, f"{fichero.name}: {exc}") from None


async def extrae(conn: asyncpg.Connection, args: argparse.Namespace) -> int:
    series = {t: lee_csv(f) for t, f in args.serie}
    actuales = {t: lee_actuales(t, f) for t, f in args.actual}
    tr = conn.transaction()
    await tr.start()
    try:
        hechas, cubos = await reconstruye(conn, series, {t: set(f) for t, f in actuales.items()})
    finally:
        await tr.rollback()
    lineas, sin = diferencias(actuales, hechas, args.fuente)
    avisos = {k: f"liquidaciones: {n} cubos de 5 min, hueco mayor {hueco}" for k, (n, hueco) in cubos.items()}
    for clave, motivo in [*avisos.items(), *sin.items()]:
        print(f"{'sin reconstruir ' if clave in sin else ''}{clave}: {motivo}")
    previo = _crudo(args.salida).decode("utf-8") if args.anade else "\t".join(CABECERA) + "\n"
    if not lineas:
        print("ninguna fila que reparar: no se escribe el fichero")
        return 0
    contenido = previo + "\n".join(lineas) + "\n"
    cambios = cambios_de(contenido, args.salida.name)  # lo que no leeria repara no se escribe
    with args.salida.open("w" if args.anade else "x", encoding="utf-8", newline="") as f:
        f.write(contenido)
    print(f"{args.salida}: {len(cambios)} cifras en {len(_por_fila(cambios))} filas; "
          f"sha256={hashlib.sha256(contenido.encode()).hexdigest()}")
    return 0


# ----------------------------------------------------------------- la linea de ordenes


def _par(tablas: tuple[str, ...]):
    def lee_par(texto_: str) -> tuple[str, Path]:
        tabla, _, fichero = texto_.partition("=")
        if tabla not in tablas or not fichero:
            raise argparse.ArgumentTypeError(f"se espera TABLA=FICHERO, con TABLA en {', '.join(tablas)}")
        return tabla, Path(fichero)
    return lee_par


def _lote(texto_: str) -> int:
    if not re.fullmatch(r"[1-9]\d{0,8}", texto_):
        raise argparse.ArgumentTypeError("se espera un numero de lote")
    return int(texto_)


def argumentos(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ordenes = p.add_subparsers(dest="orden", required=True)
    r = ordenes.add_parser("repara", allow_abbrev=False, help="compara y, con --escribe, cambia; o deshace un lote")
    r.add_argument("fichero", nargs="?", type=Path)
    r.add_argument("--sha256", help="huella del fichero")
    r.add_argument("--sin-precio", action="store_true", help="deja fuera precio y futuros de las sesiones "
                   + " y ".join(map(str, sorted(SESIONES_CON_VEREDICTO))))
    r.add_argument("--deshace", type=_lote, metavar="LOTE")
    r.add_argument("--escribe", action="store_true", help="escribir; sin el, solo muestra")
    r.add_argument("--dsn", default=None, help="por omision, la base de la configuracion (PG_*)")
    e = ordenes.add_parser("extrae", allow_abbrev=False, help="monta el fichero con las funciones del job diario")
    e.add_argument("--dsn", required=True, help="base de TRABAJO con sql/schema.sql (nunca la de produccion)")
    e.add_argument("--serie", action="append", required=True, type=_par(SERIES), metavar="TABLA=CSV")
    e.add_argument("--actual", action="append", required=True, type=_par(tuple(COLUMNAS)), metavar="TABLA=CSV",
                   help="las filas que hay que reparar, como estan hoy")
    e.add_argument("--fuente", required=True, help="de donde salen las series; va en cada linea")
    e.add_argument("--salida", required=True, type=Path)
    e.add_argument("--anade", action="store_true", help="sumar las lineas a un fichero que ya existe")
    args = p.parse_args(argv)
    if args.orden == "repara":
        if (args.deshace is None) == (args.fichero is None):
            r.error("hace falta un fichero o --deshace LOTE, y no los dos")
        if args.fichero is not None and args.sha256 is None:
            r.error("falta --sha256")
        if args.deshace is not None and (args.sha256 is not None or args.sin_precio):
            r.error("--deshace no admite --sha256 ni --sin-precio")
    elif len({t for t, _ in args.serie}) < len(args.serie) or len({t for t, _ in args.actual}) < len(args.actual):
        e.error("una tabla dos veces")
    return args


async def corre(args: argparse.Namespace) -> int:
    dsn = args.dsn
    try:
        cambios = lee(args.fichero, args.sha256) if args.orden == "repara" and args.fichero else []
        if dsn is None:
            from app.config import get_settings

            dsn = get_settings().pg_dsn
        conn = await asyncpg.connect(dsn, server_settings={
            "timezone": "UTC", "statement_timeout": "300s", "lock_timeout": "3s",
            "idle_in_transaction_session_timeout": "60s", "application_name": "repara_diario"})
        try:
            if args.orden == "extrae":
                return await extrae(conn, args)
            if args.deshace is not None:
                return await deshace(conn, args.deshace, escribe=args.escribe)
            return await repara(conn, cambios, args.sha256, escribe=args.escribe, sin_precio=args.sin_precio)
        finally:
            with contextlib.suppress(TimeoutError, *SIN_CONEXION):  # si ya no hay conexion, cerrarla no es otro error
                await conn.close(timeout=10)
    except Para as exc:
        print(f"PARA: {exc}" if exc.rc == 4 else f"PARA sin escribir nada: {exc}")
        return exc.rc
    except asyncpg.LockNotAvailableError:
        print("PARA sin escribir nada: otra transaccion tiene alguna de estas filas (la pasada de daily dura minutos); repite")
        return 1
    except SIN_CONEXION as exc:
        if args.orden != "repara":
            raise
        print(f"PARA sin escribir nada: se perdio la conexion con la base antes de confirmar ({type(exc).__name__}: {exc})")
        return 1


def main(argv: list[str] | None = None) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    return asyncio.run(corre(argumentos(argv)))


if __name__ == "__main__":
    sys.exit(main())
