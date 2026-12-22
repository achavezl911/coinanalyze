"""L25 punto 5 (L1-K67): K67 recalcula solo los dias que conservan todos sus 5min, y dice cuantos deja sin juzgar.

El check se corre entero, con su ruta fija /srv/coinanalyze cambiada por un arnes de mentira cuyo bin/prodsql es un psql
contra un esquema propio. El resumen lo escribe rollup_open_interest_daily y lo purgado se borra por ts, como la purga.
"""
from __future__ import annotations

import os
import re
import subprocess
import uuid
from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import asyncpg
import pytest
from reloj_fijo import RelojFijo

from app.daily_agg import rollup_open_interest_daily

ROOT = Path(__file__).resolve().parents[1]
CHECK = ROOT / "harness/checks/K67-oi-diario-recalculado.sh"
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLO = "BTCUSDT_PERP.A"


def dia(n: int) -> datetime:
    return HOY - timedelta(days=n)


@pytest.fixture
async def banco(tmp_path, monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"k67_{uuid.uuid4().hex}"
    conn = await asyncpg.connect(dsn)
    await conn.execute(f'CREATE SCHEMA "{esquema}"')
    await conn.execute(f'SET search_path TO "{esquema}", public')
    await conn.execute("SET TIME ZONE 'UTC'")
    await conn.execute(SCHEMA_SQL)
    await conn.execute("INSERT INTO market_assets(base_asset) VALUES('BTC') ON CONFLICT DO NOTHING")
    await conn.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,'BTC') ON CONFLICT DO NOTHING", SIMBOLO)
    # el de la prueba, el del resumen y el del check: con uno vivo, a medianoche el dia 0 se cierra
    global HOY
    ahora = datetime.now(UTC)
    HOY = datetime.combine(ahora.date(), time(), UTC)
    await RelojFijo(monkeypatch, ahora).en(conn)
    b = tmp_path / "harness"
    (b / "bin").mkdir(parents=True)
    (b / "env").write_text("")
    # to_regclass('public...') mira public: en el banco, el esquema de la prueba
    (b / "bin/prodsql").write_text(
        "#!/bin/bash\nq=${1//public./" + esquema + ".}\n"
        f"PGOPTIONS='-c search_path={esquema},pg_catalog,public -c timezone=America/Mexico_City' "
        f"exec psql -X -A -F'|' -t -v ON_ERROR_STOP=1 -q -d '{dsn}' -c \"$q\"\n")
    (b / "bin/prodsql").chmod(0o755)
    guion = tmp_path / "K67.sh"
    guion.write_text(CHECK.read_text(encoding="utf-8").replace("/srv/coinanalyze/harness", str(b)))

    async def siembra(n: int, filas: int = 288, tabla: str = "open_interest", desde: int = 0) -> None:
        await conn.executemany(
            f"INSERT INTO {tabla}(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$4,$5,$3)",
            [(dia(n) + timedelta(minutes=5 * i), SIMBOLO, 100.0 + i % 7 + n, 110.0 + i % 11 + n, 90.0 - i % 5)
             for i in range(desde, desde + filas)])

    async def purga(antes: datetime, tabla: str = "open_interest") -> None:
        await conn.execute(f"DELETE FROM {tabla} WHERE ts < $1", antes)

    def corre() -> tuple[int, str]:
        r = subprocess.run(["bash", str(guion)], capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout

    banco.conn, banco.siembra, banco.purga, banco.corre = conn, siembra, purga, corre
    try:
        yield banco
    finally:
        await conn.execute("SET search_path TO public")
        await conn.execute(f'DROP SCHEMA IF EXISTS "{esquema}" CASCADE')
        await conn.close()


def cifras(texto: str) -> tuple[int, int, int, int]:
    """(recalculados, sin juzgar, a medias, sin fuente) del VERDE"""
    a = re.match(r"(\d+) dias-simbolo-fuente recalculados cuadran; (\d+) SIN JUZGAR\n", texto)
    b = re.search(r"SIN JUZGAR (\d+): (\d+) con parte de sus 5min ya borrada y (\d+) sin ninguno", texto)
    assert a and b and a[2] == b[1] and len(texto.splitlines()[0]) <= 70, texto
    return int(a[1]), int(a[2]), int(b[2]), int(b[3])


async def test_sin_purga_se_juzgan_todos(banco):
    for n in (1, 2, 3):
        await banco.siembra(n)
        await banco.siembra(n, tabla="oi_bybit")
    await rollup_open_interest_daily(banco.conn)
    rc, out = banco.corre()
    assert rc == 0 and cifras(out) == (6, 0, 0, 0), out


async def test_original_l1_la_purga_a_mitad_de_dia_no_es_rojo(banco):
    """El defecto: el dia mas viejo a medio purgar no se puede rehacer y K67 salia ROJO con el resumen bien."""
    for n in (1, 2, 3, 4):
        await banco.siembra(n)
    await rollup_open_interest_daily(banco.conn)
    await banco.purga(dia(3) + timedelta(hours=7))  # se lleva el dia 4 entero y 84 filas del 3
    await rollup_open_interest_daily(banco.conn)  # la pasada siguiente no encoge el resumen (L1)
    rc, out = banco.corre()
    assert rc == 0 and cifras(out) == (2, 2, 1, 1), out


@pytest.mark.parametrize("borradas,espera", [(0, (2, 0, 0, 0)), (1, (1, 1, 1, 0)), (287, (1, 1, 1, 0)), (288, (1, 1, 0, 1))])
async def test_borde_una_fila(banco, borradas, espera):
    await banco.siembra(1)
    await banco.siembra(5)
    await rollup_open_interest_daily(banco.conn)
    await banco.purga(dia(5) + timedelta(minutes=5 * borradas))
    rc, out = banco.corre()
    assert rc == 0 and cifras(out) == espera, out


async def test_un_dia_con_huecos_de_recogida_sigue_entero_y_se_juzga(banco):
    """Entero no es 288: es lo que se resumio. El dia corto se juzga, y si su resumen miente es ROJO."""
    await banco.siembra(2, filas=100, desde=150)
    await rollup_open_interest_daily(banco.conn)
    rc, out = banco.corre()
    assert rc == 0 and cifras(out) == (1, 0, 0, 0), out
    await banco.conn.execute("UPDATE open_interest_daily SET oi_open = oi_open - 1")
    rc, out = banco.corre()
    assert rc == 1 and out.startswith("1 resumenes NO cuadran") and "de 1 juzgados" in out, out


@pytest.mark.parametrize("campo", ["oi_open", "oi_high", "oi_low", "oi_close"])
async def test_un_resumen_que_no_cuadra_es_rojo_aunque_haya_dias_purgados(banco, campo):
    for n in (1, 2, 3):
        await banco.siembra(n)
    await rollup_open_interest_daily(banco.conn)
    await banco.purga(dia(3) + timedelta(hours=1))
    delta = {"oi_high": 0.5, "oi_low": -0.5}.get(campo, 0.25)
    await banco.conn.execute(f"UPDATE open_interest_daily SET {campo} = {campo} + $1 WHERE day = $2", delta, dia(2).date())
    rc, out = banco.corre()
    assert rc == 1 and out.startswith("1 resumenes NO cuadran") and "de 2 juzgados; SIN JUZGAR 1: 1 con parte" in out, out


async def test_fila_que_llega_tarde_deja_corto_el_resumen_y_es_rojo(banco):
    """Tardia: hay MAS 5min vivos que samples. La fuente esta entera, asi que se juzga."""
    await banco.siembra(1, filas=287)
    await rollup_open_interest_daily(banco.conn)
    await banco.siembra(1, filas=1, desde=287)
    rc, out = banco.corre()
    assert rc == 1 and out.startswith("1 resumenes NO cuadran"), out
    await rollup_open_interest_daily(banco.conn)
    assert banco.corre()[0] == 0


async def test_fuentes_por_separado(banco):
    """El dia purgado en una fuente no arrastra al de la otra."""
    await banco.siembra(1)
    await banco.siembra(1, tabla="oi_bybit")
    await rollup_open_interest_daily(banco.conn)
    await banco.purga(dia(1) + timedelta(hours=3), tabla="oi_bybit")
    rc, out = banco.corre()
    assert rc == 0 and cifras(out) == (1, 1, 1, 0), out


@pytest.mark.parametrize("hasta", [timedelta(minutes=5), timedelta(days=1)], ids=["a_medias", "sin_fuente"])
async def test_si_no_se_puede_juzgar_ninguno_no_es_verde(banco, hasta):
    await banco.siembra(1)
    await rollup_open_interest_daily(banco.conn)
    await banco.purga(dia(1) + hasta)
    rc, out = banco.corre()
    assert rc == 2 and out.startswith("NO MEDIDO: no queda ningun dia cerrado") and "SIN JUZGAR 1:" in out, out


async def test_vacio_no_es_verde(banco):
    rc, out = banco.corre()
    assert rc == 2 and "SIN JUZGAR 0:" in out, out


async def test_dia_sin_resumir_y_dia_en_curso_siguen_en_rojo(banco):
    await banco.siembra(1)
    rc, out = banco.corre()
    assert rc == 1 and out.startswith("1 dias cerrados con 5min vivos NO tienen resumen"), out
    await rollup_open_interest_daily(banco.conn)
    await banco.siembra(0, filas=1)
    assert banco.corre()[0] == 0  # el dia en curso con 5min y sin fila es lo normal
    await banco.conn.execute("INSERT INTO open_interest_daily SELECT $1, symbol, source, oi_open, oi_high, oi_low, oi_close,"
                             " samples, expected_samples, now() FROM open_interest_daily", HOY.date())
    rc, out = banco.corre()
    assert rc == 1 and "EN CURSO" in out, out
