"""T9 (PR 19) · las sentencias mas caras con su fichero:linea, el ajuste de 140 que pide la medida y los temporales.

(a) tools/pg_caras.sh localiza cada sentencia por su texto en un arbol plantado: varias lineas, dos ficheros, ninguno.
(b) con el texto de las 10 mas caras de 140 (12-16, operador) como salida falsa de prodsql, sobre el arbol de la rama.
R1: una coincidencia solo cuenta con texto propio de la sentencia casado tal cual (tools/pg_localiza.py, MINIMO):
    (a) COMMIT, BEGIN, ROLLBACK, «SELECT $1», «SELECT 1» y una inexistente, sin localizar; mas de 5 sitios, ambigua;
    (c) una sentencia real partida por dos huecos de f-string sigue localizada.
(c) K127 con el fichero nuevo: random_page_cost 4 servido es ROJO; 1.1, VERDE.
(d) SUMA_ORDEN_SQL (app/orderflow.py) minuto a minuto: mismas filas que la hora de golpe y menos bloques temporales;
    plantado con work_mem 1MB (la hora no cabe, el minuto si) y, con MUESTRA_MERCADO, sobre la muestra de 140 con el work_mem de 140 (32MB).
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import runpy
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import asyncpg
import pytest
from test_pg_recarga import FILAS, _k127

from app import orderflow as of

RAIZ = Path(__file__).resolve().parents[1]
CARAS = RAIZ / "tools/pg_caras.sh"
LOCALIZA = RAIZ / "tools/pg_localiza.py"


def _caras(arbol: Path, tmp_path: Path, filas: str) -> list[list[str]]:
    """pg_caras.sh del arbol con un prodsql falso que da `filas` en cada consulta de pg_stat_statements."""
    canal = tmp_path / "prodsql"
    canal.write_text('#!/bin/bash\nif [[ $1 == *pg_extension* ]]; then echo t; else printf "%s\\n" "$FILAS"; fi\n')
    canal.chmod(0o755)
    r = subprocess.run([arbol / "tools/pg_caras.sh"], env=dict(os.environ, PRODSQL=str(canal), FILAS=filas),
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr
    lineas = r.stdout.splitlines()
    assert lineas[0] == "total_exec_time | llamadas | sentencia | fichero:linea", lineas
    n = len(filas.splitlines())
    assert len(lineas) == 3 * (n + 1), lineas
    return [fila.split("|") for fila in lineas[1:n + 1]]


def test_a_localiza_por_texto_en_un_arbol_plantado(tmp_path):
    arbol = tmp_path / "arbol"
    for nombre in ("tools", "app/datos", "scripts", "tests"):
        (arbol / nombre).mkdir(parents=True)
    shutil.copy(CARAS, arbol / "tools")
    shutil.copy(LOCALIZA, arbol / "tools")
    (arbol / "app/datos/uno.py").write_text(
        'import x\n\n\nasync def lee(c, tabla):\n    return await c.fetch(\n        f"""\n'
        "        WITH v AS (\n          SELECT ts, sum(usd)\n            FROM {tabla}\n"
        "           WHERE symbol = $1 AND tipo = 'perp'\n             AND ts >= now() - interval '2 hours'\n"
        '        ) SELECT * FROM v""", "BTC")\n')
    dos = "BORRA = \"DELETE FROM marca_plantada WHERE ts < $1 AND nivel > 3\"\n"
    (arbol / "app/dos.py").write_text("# otra\n" + dos)
    (arbol / "scripts/tres.py").write_text("\n\n\n" + dos)
    (arbol / "tests/test_cuatro.py").write_text(dos)  # tests/ no se mira
    filas = "\n".join([
        # varias lineas, cortada a 120 como left(..., 120), un f-string y constantes cambiadas por $n
        "9.5|7| WITH v AS ( SELECT ts, sum(usd) FROM orderflow_minuto WHERE symbol = $1 AND tipo = $2 AND ts >= now() - "
        "interval $3 ) SELECT * FROM v"[:120],
        "3.2|5|DELETE FROM marca_plantada WHERE ts < $1 AND nivel > $2",
        "1.0|2|DELETE FROM marca_que_no_existe WHERE ts < $1",
        "0.5|1|",
    ])
    tabla = _caras(arbol, tmp_path, filas)
    assert [f[-1] for f in tabla] == ["app/datos/uno.py:7", "app/dos.py:2, scripts/tres.py:4", "sin localizar",
                                      "sin localizar"], tabla
    assert [f[:2] for f in tabla] == [["9.5", "7"], ["3.2", "5"], ["1.0", "2"], ["0.5", "1"]]


# Las 10 por tiempo total en 140 (12-16 05:23Z): el texto que dio el operador; donde dio solo el nombre, el de
# pg_stat_statements para ese fichero:linea. La 7 («cvd de spot_trades_agg») llego sin texto: no se adivina.
DIEZ = """58468|11198| SELECT out.outcome_id, out.status, out.finalized_at FROM signal_outcome AS out WHERE out.outcome_id IN ( SELECT fin.outco
18042|48300| WITH b AS ( SELECT date_bin(make_interval(secs => $2::int), ts, $7::timestamptz) AS bucket, MAX(high)
9116|11410| WITH pendientes AS MATERIALIZED ( SELECT obs.observation_id FROM signal_observation AS obs WHERE obs.signal_family=$11 AN
3085|6682|SELECT $1, $2, count(*) FROM orderflow_celda WHERE ts >= $3 AND ts < timestamptz $4 + interval $5
1459|361889|INSERT INTO orderflow_cinta(ts,venue,symbol,precio,base,usd,compra,id)
1288|42102| WITH source AS ( SELECT ts,buy_vol_usd,sell_vol_usd,trade_count FROM futures_trades_realtime WHERE symbol=$1 AND exchang
1250|2069|
989|590| WITH b AS ( SELECT symbol, date_bin(make_interval(secs => $2::int), ts, $6::timestamptz) AS bucket, SUM(delta) AS delta,
913|12455| WITH requested AS ( SELECT * FROM unnest($2::text[], $3::int[]) AS r(horizon, seconds) ), exchanges(exchange) AS ( VALUE
745|8045| WITH requested AS ( SELECT * FROM unnest($2::text[], $3::int[]) AS r(horizon, seconds) ), exchanges(exchange) AS ( VALUE"""  # noqa: E501


def _linea(fichero: str, texto: str, siguiente: str = "") -> str:
    """fichero:linea de la linea con `texto` cuya siguiente lleva `siguiente`."""
    lineas = (RAIZ / fichero).read_text(encoding="utf-8").splitlines() + [""]
    return f"{fichero}:{next(n for n, x in enumerate(lineas, 1) if texto in x and siguiente in lineas[n])}"


def test_b_las_diez_de_140_sobre_el_arbol_de_la_rama(tmp_path):
    tabla = _caras(RAIZ, tmp_path, DIEZ)
    # lote 6: la 1 y la 3 las reescribio PR 17 (T10b) y la 2 PR 16 (T10a, S1): su texto de 140 ya no esta en el arbol
    esperado = [
        "sin localizar",
        "sin localizar",
        "sin localizar",
        "sin localizar",  # harness/checks/K115-archivo.py, fuera de app/, tools/ y scripts/
        _linea("app/orderflow.py", 'CINTA_SQL = """INSERT INTO orderflow_cinta('),
        _linea("app/scalp_logic.py", "WITH source AS ("),
        "sin localizar",
        _linea("app/daily_agg.py", "WITH b AS (", "SELECT symbol,"),
        _linea("app/scalp_logic.py", "WITH requested AS ("),
        _linea("app/scalp_logic.py", "WITH requested AS ("),
    ]
    assert [f[-1] for f in tabla] == esperado, tabla
    assert [f[0] for f in tabla] == [x.split("|")[0] for x in DIEZ.splitlines()]


def test_r1_a_genericas_e_inexistente_sin_localizar(tmp_path):
    """R1 (a): una palabra casaba con cualquier hueco {x}: COMMIT salia en 1.973 sitios y «SELECT $1» en 2.917."""
    tabla = _caras(RAIZ, tmp_path, "\n".join([
        "1|1|COMMIT", "1|1|BEGIN", "1|1|ROLLBACK", "1|1|SELECT $1", "1|1|SELECT 1",
        # no existe; en 8b7db77 casaba con tools/compara_rutas.py («SELECT count(*) FROM {tabla} WHERE ...»)
        "1|1|SELECT count(*) FROM tabla_inventada_r1 WHERE symbol = $1",
    ]))
    assert [f[-1] for f in tabla] == ["sin localizar (generica)"] * 5 + ["sin localizar"], tabla


def test_lote6_podar_temporal_tramo_localizada(tmp_path):
    """Lote 6 C3: la 6.a de 140 por bloques leidos, tal como la da pg_stat_statements; su texto propio mas largo
    («SELECT podar_temporal_tramo(») mide 28 y con MINIMO 30 salia «sin localizar (generica)»."""
    tabla = _caras(RAIZ, tmp_path, "1|1|SELECT podar_temporal_tramo($1, $2, $3, $4, $5)")
    assert [f[-1] for f in tabla] == [_linea("app/partitioning.py", '"SELECT podar_temporal_tramo($1, $2, $3')], tabla


@pytest.mark.parametrize(("esqueleto", "largo"), [
    ("SELECT count(*) FROM $1 WHERE ts >= $2", 21), ("SELECT count(ts) FROM $1 WHERE ts >= $2", 22),
    ("SELECT count(*) FROM x.$1 WHERE ts >= $2", 23)])
def test_lote6_esqueleto_generico_de_21_a_23_sin_localizar(tmp_path, esqueleto, largo):
    """Lote 6 C3: lo generico que casa por casualidad llega a 21; hasta 23 sigue sin localizar con MINIMO 24."""
    espacio = runpy.run_path(str(LOCALIZA))
    assert espacio["tramo_propio"](espacio["patron"](esqueleto)[1], lambda _: True) == largo
    assert _caras(RAIZ, tmp_path, f"1|1|{esqueleto}")[0][-1] == "sin localizar (generica)"


def test_r1_a_mas_de_cinco_sitios_ambigua(tmp_path):
    arbol = tmp_path / "arbol"
    (arbol / "tools").mkdir(parents=True)
    shutil.copy(CARAS, arbol / "tools")
    shutil.copy(LOCALIZA, arbol / "tools")
    for n in range(6):
        (arbol / f"tools/copia{n}.py").write_text('BORRA = "DELETE FROM marca_plantada WHERE ts < $1"\n')
    tabla = _caras(arbol, tmp_path, "1|1|DELETE FROM marca_plantada WHERE ts < $1")
    assert [f[-1] for f in tabla] == ["ambigua (6 sitios)"], tabla
    (arbol / "tools/copia5.py").unlink()
    tabla = _caras(arbol, tmp_path, "1|1|DELETE FROM marca_plantada WHERE ts < $1")
    assert tabla[0][-1] == ", ".join(f"tools/copia{n}.py:1" for n in range(5)), tabla


def test_r1_c_texto_propio_partido_por_dos_huecos(tmp_path):
    """R1 (c): un trozo de la sentencia real de app/scalp_logic.py (la 9 y la 10 de 140) que pasa por {realtime_table}
    y {agg_table}, con las tablas puestas y las constantes como $n, como lo guarda pg_stat_statements."""
    trozo = ("1|1|), rt_span AS ( SELECT e.exchange,s.lo,s.hi FROM exchanges e CROSS JOIN LATERAL ( SELECT MIN(ts) AS "
             "lo,MAX(ts) AS hi FROM futures_trades_realtime WHERE symbol=$1 AND exchange=e.exchange AND (exchange <> $5 "
             "OR venue_count=$6) AND ts <= $4::timestamptz AND last_event_ms <= (EXTRACT(EPOCH FROM $4::timestamptz)*$7)"
             "::bigint ) s WHERE s.lo IS NOT NULL ), agg_span AS ( SELECT "  # SL-A: el texto que sirve desde Z3-27
             "e.exchange,s.lo,s.hi FROM exchanges e CROSS JOIN LATERAL ( SELECT MIN(ts) AS lo,MAX(ts) AS hi FROM "
             "futures_trades_agg WHERE symbol=$1 AND exchange=e.exchange AND interval=$8")
    fuente = (RAIZ / "app/scalp_logic.py").read_text(encoding="utf-8")
    assert "FROM {realtime_table}\n" in fuente and "FROM {agg_table}\n" in fuente
    tabla = _caras(RAIZ, tmp_path, trozo)
    assert [f[-1] for f in tabla] == [_linea("app/scalp_logic.py", "), rt_span AS (")], tabla


def test_c_k127_conoce_random_page_cost(tmp_path):
    otras = "\nshared_buffers|262144|8kB|f\nshared_preload_libraries|pg_stat_statements||f" \
            "\npg_stat_statements.max|5000||f\npg_stat_statements.track|top||f"
    nueve = "\n".join(x for x in FILAS.splitlines() if not x.startswith("random_page_cost|"))
    rc, out = _k127(tmp_path, nueve + "\nrandom_page_cost|4||f" + otras)
    assert rc == 1 and out.startswith("ROJO: random_page_cost esperado 1.1, servido '4'"), out
    rc, out = _k127(tmp_path, nueve + "\nrandom_page_cost|1.1||f" + otras)
    assert rc == 0 and out.startswith("VERDE"), out


# SUMA_ORDEN_SQL de la base (f8dfb64e), la hora de golpe: la referencia de mismas filas.
SUMA_HORA_SQL = f"""
INSERT INTO orderflow_orden(ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo, suelo_usd)
SELECT date_bin(interval '1 millisecond', c.ts, {of.HORA_ORIGEN}), c.venue, $1, c.compra, u.tipo, sum(c.usd),
       sum(c.base), count(*), sum(c.usd) / sum(c.base), max(c.ts), u.suelo
  FROM orderflow_cinta c
  JOIN unnest($3::text[], $4::text[], $5::numeric[]) AS u(venue, tipo, suelo) ON u.venue = c.venue
 WHERE c.symbol = $1 AND c.ts >= $2::timestamptz AND c.ts < $2::timestamptz + interval '1 hour'
 GROUP BY 1, c.venue, c.compra, u.tipo, u.suelo
HAVING sum(c.usd) >= u.suelo"""


async def _mide(c: asyncpg.Connection, sql: str, activo: str, hora: datetime) -> tuple[list[tuple], int]:
    """Filas que la sentencia deja en orderflow_orden para (activo, hora) y bloques temporales escritos; lo deshace."""
    suelos = of.suelos_efectivos({})
    args = (activo, hora, list(of.VENUES_CELDA), [of.tipo_venue(v) for v in of.VENUES_CELDA],
            [suelos[(activo, of.tipo_venue(v))] for v in of.VENUES_CELDA])
    tr = c.transaction()
    await tr.start()
    try:
        await c.execute("DELETE FROM orderflow_orden WHERE symbol=$1 AND ts >= $2 AND ts < $2 + interval '1 hour'",
                        activo, hora)
        plan = json.loads(await c.fetchval("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql, *args))[0]["Plan"]
        filas = await c.fetch("SELECT ts, venue, symbol, compra, tipo, usd, base, trozos, precio_medio, ts_ultimo,"
                              " suelo_usd FROM orderflow_orden WHERE symbol=$1 AND ts >= $2"
                              " AND ts < $2 + interval '1 hour' ORDER BY ts, venue, compra", activo, hora)
    finally:
        await tr.rollback()
    return [tuple(f) for f in filas], plan.get("Temp Written Blocks", 0)


def test_d_minuto_a_minuto_mismas_filas_y_menos_temporales_plantado():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    hora = datetime(2026, 12, 14, 10, tzinfo=UTC)
    azar = random.Random(19)
    filas = []
    for k in range(30000):
        # ~4000 milisegundos con varias ejecuciones cada uno: algunos pasan el suelo, la mayoria no
        ms = azar.randrange(4000) * 900
        ts = hora + timedelta(milliseconds=ms, microseconds=azar.randrange(1000))
        filas.append((ts, azar.choice(of.VENUES_CELDA), "BTC", Decimal(80000), Decimal(1),
                      Decimal(azar.randrange(1, 90000)), azar.random() < 0.5, f"p{k}"))
    # los bordes: el microsegundo antes de un minuto y el minuto (dos milisegundos distintos), y fuera de la hora
    for ts in (hora + timedelta(minutes=7) - timedelta(microseconds=1), hora + timedelta(minutes=7),
               hora - timedelta(microseconds=1), hora + timedelta(hours=1) - timedelta(microseconds=1),
               hora + timedelta(hours=1)):
        filas += [(ts, "okx_swap", "BTC", Decimal(80000), Decimal(1), Decimal(300000), True, f"b{ts}{i}")
                  for i in range(2)]

    async def corre():
        c = await asyncpg.connect(dsn)
        tr = c.transaction()
        await tr.start()
        try:
            await c.execute("SET LOCAL work_mem = '1MB'; SET LOCAL TIME ZONE 'UTC'")
            await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 1, 1)", hora)
            await c.copy_records_to_table("orderflow_cinta", records=filas,
                                          columns=["ts", "venue", "symbol", "precio", "base", "usd", "compra", "id"])
            await c.execute("ANALYZE orderflow_cinta")
            return await _mide(c, SUMA_HORA_SQL, "BTC", hora), await _mide(c, of.SUMA_ORDEN_SQL, "BTC", hora)
        finally:
            await tr.rollback()
            await c.close()

    (antes, t_antes), (despues, t_despues) = asyncio.run(corre())
    print(f"(d) plantado: {len(antes)} filas; temporales {t_antes} -> {t_despues}")
    assert len(antes) > 50 and despues == antes
    ms = timedelta(milliseconds=1)
    siete, fin = hora + timedelta(minutes=7), hora + timedelta(hours=1)
    bordes = [f for f in antes if f[0] in (siete - ms, siete, fin - ms)]
    assert [f[7] for f in bordes] == [2, 2, 2], bordes
    assert t_antes > 0 and t_despues < t_antes


def test_d_minuto_a_minuto_con_la_muestra_de_140(capsys):
    muestra = os.environ.get("MUESTRA_MERCADO")
    if not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("MUESTRA_MERCADO no apunta a la muestra de mercado")
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base

    origen, nombre = _base("pg_ajuste", lambda c: _carga_muestra(c, Path(muestra)))
    # la hora entera de cinta que trae la muestra (13:27:24Z-14:27:24Z) y las dos horas en punto que la cortan
    horas = [datetime(2026, 12, 14, 13, 27, 24, tzinfo=UTC), datetime(2026, 12, 14, 13, tzinfo=UTC),
             datetime(2026, 12, 14, 14, tzinfo=UTC)]

    async def corre():
        c = await asyncpg.connect(_con_base(origen, nombre))
        try:
            await c.execute("ANALYZE orderflow_cinta; SET work_mem = '32MB'; SET jit = off; SET TIME ZONE 'UTC'")
            return [(a, h, await _mide(c, SUMA_HORA_SQL, a, h), await _mide(c, of.SUMA_ORDEN_SQL, a, h))
                    for h in horas for a in ("BTC", "ETH", "SOL")]
        finally:
            await c.close()

    try:
        medidas = asyncio.run(corre())
    finally:
        asyncio.run(_borra(origen, nombre))
    with capsys.disabled():
        for a, h, (antes, t_antes), (_, t_despues) in medidas:
            print(f"(d) muestra {a} {h:%H:%M:%S}Z: {len(antes)} filas; temporales {t_antes} -> {t_despues}")
    assert all(antes == despues and antes for _, _, (antes, _), (despues, _) in medidas)
    assert sum(m[2][1] for m in medidas) > 0 and sum(m[3][1] for m in medidas) == 0
