"""Banco de tools/archivo/restaura.sh (L52): un esquema desechable con copias VACIAS de las tablas del archivo, ficheros
.tsv.gz hechos a mano y el guion corrido por su ruta. `barrera` planta un zcat que se para a mitad de la carga, para
escribir a la vez o matar el proceso antes del COMMIT."""

from __future__ import annotations

import asyncio
import contextlib
import gzip
import hashlib
import os
import signal
import subprocess
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg

RAIZ = Path(__file__).resolve().parents[1]
GUION = RAIZ / "tools/archivo/restaura.sh"
HORA = datetime(2026, 10, 5, 7, tzinfo=UTC)
MES = datetime(2026, 10, 1, tzinfo=UTC)
MANIFIESTO = "signal_walk_forward_manifest"
CARGA = 3  # la tercera llamada a zcat es la de la carga (1: contar las filas; 2: contar las columnas)

ZCAT = r"""#!/bin/bash
# zcat de verdad, salvo en la llamada numero CUAL: suelta BYTES bytes, avisa, espera el fichero `sigue` y suelta el resto
n=$(( $(cat "$BARRERA/n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$BARRERA/n"
[ "$n" = "$CUAL" ] || exec /usr/bin/zcat "$@"
/usr/bin/zcat "$1" | head -c "$BYTES"
echo $$ > "$BARRERA/pid"; mv "$BARRERA/pid" "$BARRERA/llego"
while [ -z "$GOTEO" ] && [ ! -e "$BARRERA/sigue" ]; do sleep 0.02; done
[ -n "$GOTEO" ] || { /usr/bin/zcat "$1" | tail -c "+$((BYTES + 1))"; exit; }
# con GOTEO no se para: 20 filas por segundo, escritas por este mismo proceso (matarlo corta la entrada)
while IFS= read -r l; do printf '%s\n' "$l"; sleep 0.05 > /dev/null; done < <(/usr/bin/zcat "$1" | tail -c "+$((BYTES + 1))")
"""


def iso(t: datetime) -> str:
    return f"{t:%Y-%m-%d %H:%M:%S.%f}+00"


def fila_oi(n: int, t: datetime) -> str:
    return f"{iso(t)}\tS{n:03}\t5min\t{n}\t{n}.5\t0\t{n}.25"


def fila_man(n: int, t: datetime, nombre: str | None = None) -> str:
    h = hashlib.sha256((nombre or f"m{n}").encode()).hexdigest()
    return (f"{n}\t1\t{nombre or f'm{n}'}\t{iso(t)}\t{iso(t + timedelta(days=1))}\t1\t1\t1\t1\t"
            f"fixed_kernel_no_selection_v1\t{h}\t{{}}")


class Banco:
    def __init__(self, conn, esquema: str, tmp: Path):
        self.conn, self.esquema, self.tmp = conn, esquema, tmp
        self.lanzados: list[subprocess.Popen] = []
        self.env = {**os.environ, "PGOPTIONS": f"-c search_path={esquema},public"}

    def fichero(self, tabla: str, cuando: datetime, filas: list[str], version: int = 1) -> Path:
        f = self.tmp / f"{tabla}-{cuando:%Y%m%dT%H}Z{'' if version == 1 else f'.v{version}'}.tsv.gz"
        f.write_bytes(gzip.compress("".join(x + "\n" for x in filas).encode(), mtime=0))
        return f

    def _orden(self, f: Path, mes: bool) -> list[str]:
        return ["bash", str(GUION), *(["--mes"] if mes else []), str(f), os.environ["TEST_DATABASE_URL"]]

    def corre(self, f: Path, *, mes: bool = False) -> subprocess.CompletedProcess:
        return subprocess.run(self._orden(f, mes), env=self.env, capture_output=True, text=True, timeout=120)

    async def lanza(self, f: Path, *, mes: bool = False, bytes_: int | None = None, cual: int = CARGA,
                    goteo: bool = False, antes=None, pass_fds=(), start_new_session: bool = True,
                    process_group: int | None = None, **entorno: str) -> subprocess.Popen:
        """El guion en su grupo de procesos; con bytes_, parado en la barrera tras soltar esos bytes de la carga
        (goteo: sin pararse, poco a poco). antes: preexec_fn; entorno: variables de mas para el guion."""
        env = {**self.env, **entorno}
        self.barrera = self.tmp / f"barrera-{uuid.uuid4().hex[:6]}"
        self.barrera.mkdir()
        if bytes_ is not None:
            (self.barrera / "zcat").write_text(ZCAT)
            (self.barrera / "zcat").chmod(0o755)
            env.update(PATH=f"{self.barrera}:{env['PATH']}", BARRERA=str(self.barrera), CUAL=str(cual), BYTES=str(bytes_),
                       GOTEO="1" if goteo else "")
        with open(self.barrera / "out", "wb") as out, open(self.barrera / "err", "wb") as err:
            p = subprocess.Popen(self._orden(f, mes), env=env, stdout=out, stderr=err, preexec_fn=antes, pass_fds=pass_fds,
                                 start_new_session=start_new_session, process_group=process_group)
        self.lanzados.append(p)
        if bytes_ is not None:
            await hasta(lambda: (self.barrera / "llego").exists() or p.poll() is not None)
            assert p.poll() is None, (self.barrera / "err").read_text()
            await self._psql_en("COPY")  # el zcat ya solto sus bytes, pero psql puede ir por detras
        return p

    async def _psql_en(self, orden: str) -> None:
        fin = time.monotonic() + 60
        while not await self.conn.fetchval("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                           "AND application_name = 'psql' AND state = 'active' AND query LIKE $1", orden + "%"):
            assert time.monotonic() < fin, f"psql no llego a {orden}"
            await asyncio.sleep(0.02)

    def sigue(self) -> None:
        (self.barrera / "sigue").touch()

    async def acaba(self, p: subprocess.Popen) -> tuple[int, str, str]:
        await hasta(lambda: p.poll() is not None)
        return p.returncode, (self.barrera / "out").read_text(), (self.barrera / "err").read_text()

    async def mata(self, p: subprocess.Popen, quien: str) -> None:
        """quien: «todo» (el grupo entero) o «zcat» (solo quien lee el fichero: la carga acaba antes de tiempo)."""
        if quien == "todo":
            os.killpg(p.pid, signal.SIGKILL)
        else:
            os.kill(int((self.barrera / "llego").read_text()), signal.SIGKILL)
        await hasta(lambda: p.poll() is not None)

    async def sin_psql(self) -> None:
        fin = time.monotonic() + 60
        while await self.conn.fetchval("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                       "AND application_name = 'psql'"):
            assert time.monotonic() < fin, "el psql muerto sigue en la base"
            await asyncio.sleep(0.05)

    async def huella(self) -> dict:
        """Todo lo que hay en el esquema: relaciones (particiones y secuencias), sus filas como texto y el estado de cada
        secuencia. Lo que tiene que quedar identico tras una carga rechazada."""
        out = {}
        for nombre, tipo in await self.conn.fetch(
                "SELECT relname, relkind::text FROM pg_class WHERE relnamespace = $1::regnamespace ORDER BY 1", self.esquema):
            if tipo == "S":
                out[nombre] = tuple(await self.conn.fetchrow(f'SELECT last_value, is_called FROM {self.esquema}."{nombre}"'))
            elif tipo in "rp":
                out[nombre] = [r[0] for r in await self.conn.fetch(
                    f'SELECT x::text FROM {self.esquema}."{nombre}" x ORDER BY 1')]
            else:
                out[nombre] = tipo
        return out

    async def cuantas(self, tabla: str) -> int:
        return await self.conn.fetchval(f"SELECT count(*) FROM {self.esquema}.{tabla}")

    async def secuencia(self, tabla: str, columna: str) -> tuple[int, bool]:
        s = await self.conn.fetchval("SELECT pg_get_serial_sequence($1, $2)", f"{self.esquema}.{tabla}", columna)
        return tuple(await self.conn.fetchrow(f"SELECT last_value, is_called FROM {s}"))

    async def alta(self, nombre: str, conn=None) -> int:
        """Un manifiesto nuevo por la via de la aplicacion: el id lo da la secuencia."""
        t = datetime(2026, 11, 2, tzinfo=UTC)
        return await (conn or self.conn).fetchval(f"""
            INSERT INTO {self.esquema}.{MANIFIESTO}(manifest_version, manifest_name, created_at, cutoff_at, warmup_days,
              test_days, fold_count, min_group_n, selection_policy, manifest_hash, spec)
            VALUES (1, $1, $2, $3, 1, 1, 1, 1, 'fixed_kernel_no_selection_v1', $4, '{{}}') RETURNING manifest_id
        """, nombre, t, t + timedelta(days=1), hashlib.sha256(nombre.encode()).hexdigest())


async def hasta(cond, tope: float = 60) -> None:
    fin = time.monotonic() + tope
    while not cond():
        assert time.monotonic() < fin, "se acabo la espera"
        await asyncio.sleep(0.02)


async def abre(tmp: Path, tablas: tuple[str, ...]):
    """-> (Banco, cierra). Las tablas, vacias, copiadas de public con sus claves, comprobaciones e identidades."""
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"], server_settings={"timezone": "UTC"})
    esquema = "l52_" + uuid.uuid4().hex[:12]
    await conn.execute(f"CREATE SCHEMA {esquema}")
    for t in tablas:
        parte = await conn.fetchval("SELECT pg_get_partkeydef(('public.' || $1)::regclass)", t)
        await conn.execute(f"CREATE TABLE {esquema}.{t} (LIKE public.{t} INCLUDING ALL)"
                           + (f" PARTITION BY {parte}" if parte else ""))

    banco = Banco(conn, esquema, tmp)

    async def cierra() -> None:
        for p in banco.lanzados:  # una prueba caida no deja un guion parado, ni un psql suyo sin guion, con su candado puesto
            with contextlib.suppress(ProcessLookupError):
                os.killpg(p.pid, signal.SIGKILL)
        try:
            await conn.execute("SELECT pg_advisory_unlock_all()")  # el candado con el que una prueba frena la carga
            await conn.execute(f"DROP SCHEMA {esquema} CASCADE")
        finally:
            await conn.close()

    return banco, cierra
