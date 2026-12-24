"""NV-1 · lo que la base escribe de mas en el disco del nodo.

(a) el fichero recargable con sus dos lineas, por coin-op pg-conf-instala contra un Postgres 17 de verdad: el verbo ensena
    los dos cambios, no queda nada pendiente de reinicio, y el fichero de antes vuelve (release anterior, o fallo al instalar).
(b) las dos sentencias que mas temporales escribian, contra su texto de la base (125ce71a) en 200 llamadas al azar cada una:
    las mismas filas, y ni un bloque temporal con una memoria en la que la de antes no cabe. Una sola cifra admite el ruido
    de sumar flotantes en otro orden: delta_ratio, cuya suma ya dependia en la base del plan que tocara (hasta 10 ulp).
"""

from __future__ import annotations

import json
import math
import os
import random
import shutil
import subprocess
import tempfile
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest
from test_coin_op import CONF, SHA, Maquina

from app import daily_agg
from app import orderflow as of
from app.datos import ohlcv as datos_ohlcv
from tools.banco_carga.banco import Cluster

RAIZ = Path(__file__).resolve().parents[1]
FUENTE = RAIZ / "deploy/140/postgresql" / CONF
NUEVOS = {"wal_compression": "lz4", "checkpoint_timeout": "10min"}
VIEJO = "b" * 40
SERVIDO = "SELECT name || '=' || current_setting(name) FROM pg_settings WHERE name IN ({}) ORDER BY name"


# ------------------------------------------------------------------------------------------------ (a) la configuracion
class PgDeVerdad(Maquina):
    """coin-op con sus dobles, salvo psql y la recarga: van a un cluster propio cuyo include_dir es su conf.d."""

    def __init__(self, tmp: Path, c: Cluster):
        super().__init__(tmp)
        self.c = c
        for f in [*self.conf.iterdir(), *(self.release / "postgresql").iterdir()]:
            f.unlink()
        (self.bin / "runuser").write_text(
            f"#!/bin/bash\nset -eu\nshift 3\nshift\nexec {c.bin}/psql -h {c.raiz} -p {c.puerto} -U banco \"$@\"\n")
        (self.bin / "systemctl").write_text(
            f"#!/bin/bash\nset -eu\n[[ $* == 'reload postgresql@17-main' ]]\n{c.bin}/pg_ctl -D {c.datos} reload\n")
        (self.bin / "mv").write_text('#!/bin/bash\nexec /usr/bin/mv "$@"\n')
        (self.bin / "install").write_text('#!/bin/bash\nexec /usr/bin/install "$@"\n')
        with (c.datos / "postgresql.conf").open("a") as f:
            f.write(f"include_dir = '{self.conf}'\n")

    def release_con(self, texto: str) -> None:
        (self.release / "postgresql" / CONF).write_text(texto)

    def sirve(self, esperado: dict[str, str]) -> None:
        """Lo que contesta una sesion nueva: la recarga es una senal, y el servidor la atiende un poco despues."""
        sql = SERVIDO.format(", ".join(f"'{n}'" for n in esperado))
        for _ in range(200):
            visto = dict(x.split("=", 1) for x in subprocess.run(
                [self.c.bin / "psql", "-h", self.c.raiz, "-p", str(self.c.puerto), "-U", "banco", "-d", "postgres", "-XAtqc", sql],
                check=True, capture_output=True, text=True).stdout.splitlines())
            if visto == esperado:
                return
            time.sleep(0.05)
        assert visto == esperado


@pytest.fixture
def pg(tmp_path):
    padre = Path(tempfile.mkdtemp(prefix="nv1-"))
    padre.chmod(0o755)
    c = Cluster(padre, 5432)
    try:
        c.arranca()
        yield PgDeVerdad(tmp_path, c)
    finally:
        c.para()
        shutil.rmtree(padre, ignore_errors=True)


def _sin_nv1() -> str:
    return "".join(x for x in FUENTE.read_text().splitlines(keepends=True) if x.split(" ")[0] not in NUEVOS)


def test_a_el_verbo_ensena_los_dos_cambios_sin_reinicio_y_el_fichero_de_antes_vuelve(pg):
    viejo = _sin_nv1()
    assert len(FUENTE.read_text().splitlines()) == len(viejo.splitlines()) + 2
    (pg.conf / CONF).write_text(viejo)
    pg.release_con(FUENTE.read_text())
    texto = pg.llama("pg-conf-instala")
    assert texto == "server signaled\ncambios:\n  ahora checkpoint_timeout|10min\n  ahora wal_compression|lz4\npending_restart:\n"
    pg.sirve(NUEVOS)
    assert (pg.conf / CONF).read_bytes() == FUENTE.read_bytes()
    # repetida: nada que ensenar
    assert pg.llama("pg-conf-instala") == "server signaled\ncambios:\npending_restart:\n"
    # la vuelta que ya existe: el release de antes activo y el mismo verbo
    otro = pg.release.parents[1].with_name(VIEJO)
    shutil.copytree(pg.release.parents[1], otro)
    (otro / "deploy/140/postgresql" / CONF).write_text(viejo)
    pg.actual.unlink()
    pg.actual.symlink_to(f"releases/{VIEJO}")
    pg.release = otro / "deploy/140"
    texto = subprocess.run([RAIZ / "deploy/140/coin-op", "pg-conf-instala"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env=dict(PATH=f"{pg.bin}:/usr/bin:/bin", TRAZA=str(pg.traza), COINOP_RAIZ=str(pg.raiz), FALLO=""))
    assert texto.returncode == 0, texto.stderr
    assert "  antes checkpoint_timeout|10min\n  antes wal_compression|lz4\npending_restart:\n" in texto.stdout
    assert (pg.conf / CONF).read_text() == viejo
    pg.sirve({"wal_compression": "off", "checkpoint_timeout": "5min"})
    assert SHA != VIEJO


def test_a_un_valor_que_el_servidor_no_acepta_deja_el_fichero_de_antes(pg):
    viejo = _sin_nv1()
    (pg.conf / CONF).write_text(viejo)
    pg.release_con(FUENTE.read_text().replace("wal_compression = lz4", "wal_compression = lz5"))
    texto = pg.llama("pg-conf-instala", rc=1)
    assert "wal_compression" in texto and "Restaurando conf.d" in texto and "cambios:" not in texto
    assert (pg.conf / CONF).read_text() == viejo
    pg.sirve({"wal_compression": "off", "checkpoint_timeout": "5min"})


def test_a_lo_que_protege_lo_confirmado_no_se_toca():
    ajustes = [x.split("=")[0].strip() for f in FUENTE.parent.glob("*.conf") for x in f.read_text().splitlines()
               if x.strip() and not x.startswith("#")]
    assert {"wal_compression", "checkpoint_timeout"} <= set(ajustes) and len(ajustes) == len(set(ajustes))
    assert not {"fsync", "synchronous_commit", "full_page_writes", "wal_sync_method"} & set(ajustes)


def test_a_la_consulta_de_operations_corre_en_una_sesion_que_solo_lee():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    seccion = (RAIZ / "docs/OPERATIONS.md").read_text().split("(NV-1)", 1)[1].split("\n### ", 1)[0]
    sql = seccion.split("```sql\n", 1)[1].split("```", 1)[0]
    r = subprocess.run(["psql", dsn, "-XAt", "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True,
                       env=dict(os.environ, PGOPTIONS="-c default_transaction_read_only=on"))
    assert r.returncode == 0, r.stderr
    que = [x.split("|")[2] for x in r.stdout.splitlines()]
    assert {"wal", "tablas: checkpointer", "puntos de control", "temporales"} <= set(que) and len(que) == len(set(que)), que


# ------------------------------------------------------------------------------------------- (b) las dos sentencias
# Los textos de la base, 125ce71a: la referencia de mismas filas.
TAMANO_BASE = f"""
SELECT o.venue, o.compra, CASE WHEN abs(x.x - round(x.x)) > 1e-9 THEN floor(x.x)::int
                               WHEN round(x.x) >= 0 THEN round(x.x)::int
                                    - (o.m * o.m < 2::numeric ^ round(x.x)::int)::int
                               ELSE round(x.x)::int - (o.m * o.m * 2::numeric ^ (-round(x.x))::int < 1)::int END AS k,
       count(*) AS n, sum(o.m) AS usd
  FROM (SELECT c.venue, c.compra, sum(c.usd) AS m
          FROM orderflow_cinta c
         WHERE c.symbol = $1 AND c.ts >= $2::timestamptz AND c.ts < $2::timestamptz + interval '1 hour'
         GROUP BY date_bin(interval '1 millisecond', c.ts, {of.HORA_ORIGEN}), c.venue, c.compra
        HAVING sum(c.usd) > 0) o,
       LATERAL (SELECT 2 * ln(o.m::float8) / ln(2::float8) AS x) x
 GROUP BY 1, 2, 3"""


def _basal_base(source: str, expression: str) -> str:
    origen = (f"unnest($1::text[]) s(activo) CROSS JOIN LATERAL (SELECT symbol,interval,ts,open,high,low,close,volume,buy_volume,delta FROM ohlcv {datos_ohlcv.finales('s.activo', '4hour', '$5')}) ohlcv"  # noqa: E501
              if source == "4hour" else "ohlcv")
    return f"""
        WITH b AS (
          SELECT symbol,
                 date_bin(make_interval(secs => $2::int), ts, '1970-01-01'::timestamptz) AS bucket,
                 SUM(delta) AS delta, SUM(volume) AS volume, COUNT(*) AS parts,
                 (array_agg(open ORDER BY ts))[1] AS px_open,
                 (array_agg(close ORDER BY ts DESC))[1] AS px_close
          FROM {origen}
          WHERE interval=$3 AND symbol = ANY($1::text[])
            AND ts + CASE WHEN $3='4hour' THEN interval '4 hours' ELSE interval '1 minute' END <= $5
          GROUP BY 1,2
        ), r AS (
          SELECT symbol, ({expression}) AS ratio, bucket
          FROM b
          WHERE volume > 0 AND parts = $4::int
            AND bucket + make_interval(secs => $2::int) <= $5
        ), agg AS (
          SELECT symbol, count(*)::int AS n,
                 percentile_cont(0.50) WITHIN GROUP (ORDER BY ratio) AS p50,
                 percentile_cont(0.75) WITHIN GROUP (ORDER BY ratio) AS p75,
                 percentile_cont(0.90) WITHIN GROUP (ORDER BY ratio) AS p90,
                 percentile_cont(0.95) WITHIN GROUP (ORDER BY ratio) AS p95,
                 min(bucket) AS lo, max(bucket) AS hi
          FROM r WHERE ratio IS NOT NULL GROUP BY symbol
        )
        SELECT agg.*,
               (SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY abs(r.ratio-agg.p50))
                FROM r WHERE r.symbol=agg.symbol AND r.ratio IS NOT NULL) AS mad
        FROM agg"""


class Espia:
    """La conexion que ve _store_baseline: guarda la sentencia y no escribe nada."""

    async def fetch(self, sql, *args):
        self.sql, self.args = sql, args
        return []


async def _sentencia(etiqueta: str, metrica: str, simbolos: tuple[str, ...], corte: datetime) -> tuple[str, str, tuple]:
    segundos, fuente = next((s, f) for e, s, f in daily_agg.BASELINE_WINDOWS if e == etiqueta)
    espia, expresion = Espia(), daily_agg.BASELINE_METRICS[metrica]
    partes = max(segundos // (60 if fuente == "1min" else 14400), 1)
    await daily_agg._store_baseline(espia, simbolos, etiqueta, segundos, fuente, partes, metrica, expresion, corte)
    return _basal_base(fuente, expresion), espia.sql, espia.args


async def _temporales(c, sql, *args) -> int:
    plan = json.loads(await c.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args))[0]["Plan"]
    return plan.get("Temp Written Blocks", 0)


def _filas(rs) -> list[tuple]:
    """repr: dos flotantes iguales al imprimir entero son el mismo flotante."""
    return sorted(repr(tuple(sorted(dict(r).items()))) for r in rs)


def _mismas(vieja, nueva, metrica: str) -> bool:
    """impact_bps_per_musd suma en orden de ts en las dos: bit a bit. delta_ratio: filas, cuentas y fechas exactas, y las
    cifras a 1e-13 en relativo."""
    if metrica != "delta_ratio":
        return _filas(vieja) == _filas(nueva)
    x, y = ({r["symbol"]: dict(r) for r in rs} for rs in (vieja, nueva))
    return len(vieja) == len(nueva) and x.keys() == y.keys() and all(
        math.isclose(v, y[s][k], rel_tol=1e-13, abs_tol=0) if isinstance(v, float) else v == y[s][k]
        for s, r in x.items() for k, v in r.items())


@pytest.fixture
async def c():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    tr = c.transaction()
    await tr.start()
    await c.execute("SET LOCAL TIME ZONE 'UTC'")
    try:
        yield c
    finally:
        await tr.rollback()
        await c.close()


PERPS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
FIN = datetime(2026, 12, 20, 12, tzinfo=UTC)
VELAS = ("ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx")


async def _velas(c, azar: random.Random, dias: int) -> None:
    await c.execute("DELETE FROM ohlcv")
    filas = []
    for s, p in zip(PERPS, (47000.0, 1450.0, 90.0), strict=True):
        for intervalo, paso, n, falta in (("1min", 60, dias * 1440, 0.004), ("4hour", 14400, 90, 0.02)):
            for k in range(n + 5):  # cinco velas mas alla del corte
                if azar.random() < falta:
                    continue
                o, v = p * (1 + azar.uniform(-.01, .01)), 0.0 if azar.random() < 0.01 else azar.expovariate(1 / 40)
                cierre = o * (1 + azar.uniform(-.002, .002))
                filas.append((FIN + timedelta(seconds=paso * (k - n)), s, intervalo, o, max(o, cierre), min(o, cierre), cierre, v,
                              v * azar.random(), 10, 5))
    await c.copy_records_to_table("ohlcv", records=filas, columns=list(VELAS))
    await c.execute("ANALYZE ohlcv")


async def test_b_las_distribuciones_son_las_mismas_en_200_llamadas_al_azar(c):
    azar = random.Random(1912)
    await _velas(c, azar, 4)
    etiquetas = [e for e, _, _ in daily_agg.BASELINE_WINDOWS]
    con_filas = 0
    for i in range(200):
        # cortes en cualquier sitio y, uno de cada tres, en el borde exacto de una vela o a un microsegundo
        corte = FIN - timedelta(seconds=azar.randrange(3 * 86400)) if i % 3 else (
            FIN - timedelta(minutes=azar.randrange(4000)) + timedelta(microseconds=azar.choice((-1, 0, 1))))
        simbolos = azar.choice((PERPS, PERPS[:1], (PERPS[2], PERPS[0]), (PERPS[1], PERPS[1]), (*PERPS, "NADA_PERP.A")))
        etiqueta, metrica = etiquetas[i % len(etiquetas)], azar.choice(tuple(daily_agg.BASELINE_METRICS))
        antes, ahora, args = await _sentencia(etiqueta, metrica, simbolos, corte)
        vieja, nueva = await c.fetch(antes, *args), await c.fetch(ahora, *args)
        assert _mismas(vieja, nueva, metrica), (etiqueta, metrica, simbolos, corte, vieja, nueva)
        con_filas += len(nueva)
    assert con_filas > 300


@pytest.mark.parametrize("zona", ["America/Mexico_City", "America/New_York"])
async def test_b_las_distribuciones_en_una_sesion_que_no_es_utc(c, zona):
    """El origen de los cubos es medianoche de la sesion: los dias tienen que partirse por el mismo sitio."""
    azar = random.Random(7)
    await _velas(c, azar, 2)
    await c.execute(f"SET LOCAL TIME ZONE '{zona}'")
    for etiqueta in ("1m", "18m", "1h", "4h", "1d"):
        antes, ahora, args = await _sentencia(etiqueta, "impact_bps_per_musd", PERPS, FIN)
        vieja = _filas(await c.fetch(antes, *args))
        assert vieja and _filas(await c.fetch(ahora, *args)) == vieja, etiqueta


async def test_b_las_distribuciones_ya_no_escriben_temporales(c):
    await _velas(c, random.Random(3), 21)
    await c.execute("SET LOCAL work_mem = '1536kB'")
    antes, ahora, args = await _sentencia("1m", "impact_bps_per_musd", PERPS, FIN)
    assert await _temporales(c, antes, *args) > 100
    assert await _temporales(c, ahora, *args) == 0


HORA = datetime(2026, 12, 14, 10, tzinfo=UTC)


async def _cinta(c, azar: random.Random, n: int) -> None:
    await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 1, 1)", HORA)
    filas = []
    for k in range(n):
        ts = HORA + timedelta(milliseconds=azar.randrange(-300, 3 * 14600) * 250, microseconds=azar.randrange(1000))
        usd = Decimal(2) ** azar.randrange(-4, 21) if k % 5 == 0 else Decimal(azar.randrange(1, 10 ** 9)) / 10 ** azar.randrange(2, 9)
        filas.append((ts, azar.choice(of.VENUES_CELDA), azar.choice(of.ACTIVOS), Decimal(100), usd / 100, usd, azar.random() < .5, f"p{k}"))
    us = timedelta(microseconds=1)
    for h in range(3):  # a los dos lados de cada borde de hora y de un minuto, y repetidas
        for ts in (HORA + timedelta(hours=h), HORA + timedelta(hours=h, minutes=7)):
            filas += [(x, "okx_swap", "BTC", Decimal(100), Decimal(1), Decimal(100), True, "b") for x in (ts - us, ts, ts, ts + us)]
    azar.shuffle(filas)
    await c.copy_records_to_table("orderflow_cinta", records=filas,
                                  columns=["ts", "venue", "symbol", "precio", "base", "usd", "compra", "id"])
    await c.execute("ANALYZE orderflow_cinta")


async def test_b_la_hora_de_tamanos_es_la_misma_en_200_llamadas_al_azar(c):
    azar = random.Random(2312)
    await _cinta(c, azar, 40000)
    con_filas = 0
    for i in range(200):
        # el escritor pide horas en punto; cualquier minuto entero vale igual, y una hora sin cinta no da filas
        hora = HORA + (timedelta(hours=azar.randrange(-1, 4)) if i % 2 else timedelta(minutes=azar.randrange(-70, 200)))
        activo = azar.choice((*of.ACTIVOS, "XRP"))
        vieja, nueva = _filas(await c.fetch(TAMANO_BASE, activo, hora)), _filas(await c.fetch(of.TAMANO_HORA_SQL, activo, hora))
        assert nueva == vieja, (activo, hora)
        con_filas += bool(nueva)
    assert con_filas > 80


async def test_b_la_hora_de_tamanos_ya_no_escribe_temporales(c):
    await _cinta(c, random.Random(5), 90000)
    await c.execute("SET LOCAL work_mem = '512kB'; SET LOCAL hash_mem_multiplier = 1")
    assert await _temporales(c, TAMANO_BASE, "BTC", HORA) > 0
    assert await _temporales(c, of.TAMANO_HORA_SQL, "BTC", HORA) == 0


async def test_b_las_24_horas_del_dia_se_leen_sin_compilar_la_consulta(c):
    """En 140 el JIT le sumaba 0,7-0,9 s a cada hora (auditoria de NV-1). Se mira en la sesion que la lee, no en el texto."""
    class Bastan(Exception):
        pass

    class Mira:
        jit: list[str] = []
        transaction, execute = c.transaction, c.execute

        async def fetch(self, sql, *args, timeout):
            assert sql is of.TAMANO_HORA_SQL
            self.jit.append(await c.fetchval("SHOW jit"))
            if len(self.jit) == 24:
                raise Bastan
            await c.execute("SET LOCAL jit = on")  # cada hora la quita ella, no la herencia de la anterior
            return []

    await c.execute("SET LOCAL jit = on")
    with pytest.raises(Bastan):
        await of._tamano_dia(Mira(), None, "BTC", HORA, HORA.date(), 0, Decimal(1), None)
    assert Mira.jit == ["off"] * 24
