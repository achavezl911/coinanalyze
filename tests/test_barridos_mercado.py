"""PR 16 · T10a: ohlcv y metrics_snapshot dejan de leerse enteras, sin cambiar ni una respuesta.

Las sentencias que leian la tabla entera (o la historia entera de un simbolo) leen ahora por indice: «ultimo por
simbolo» por (symbol, ts DESC) con LATERAL; las de «las N ultimas barras» con una cota de tiempo EXACTA, el inicio
de la N-esima barra con filas, buscada barra a barra por la clave primaria; el barrido historico de rollup_5m solo
agrega las ranuras de 5 min que aun no tienen vela. El SQL de antes es el de f8dfb64e
(tests/fixtures/barridos_mercado_f8dfb64e.py, sacado de `git show f8dfb64e:<fichero>` con `sql_de`).

(b) C2: en una base con filas de sobra y sin VACUUM (una tabla que crece), el plan de cada sentencia cambiada, a
    medida y generico, no tiene «Seq Scan on ohlcv» ni «Seq Scan on metrics_snapshot»; con el SQL de antes, SI.
(c) con la muestra de mercado (MUESTRA_MERCADO): cada sentencia devuelve las MISMAS filas antes y despues.
(a) el comparador de PR 24: la base (RUTAS_BASE, arbol de origin/impl/f2-lote-5) contra este arbol, con la muestra,
    el sintetico y todas las URL de tests/compara_rutas_*.json: 0 diferencias y 0 sin juicio.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import os
import re
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
sys.path.insert(0, str(RAIZ / "tests" / "fixtures"))
BTC, ETH, SOL = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A"
TABLAS = ("ohlcv", "metrics_snapshot")
# nombre -> (fichero, funcion, marca): el texto SQL de la funcion que contiene la marca (uno y solo uno)
SITIOS = {
    "S1 _resample_highs_lows": ("app/scalp_logic.py", "_resample_highs_lows", "FROM ohlcv"),
    "S2 market_structure m15": ("app/scalp_logic.py", "market_structure", "AS bucket"),
    "S3 healthz": ("app/rutas/operacion.py", "health", "metrics_snapshot"),
    "metrics (prometheus)": ("app/rutas/operacion.py", "prometheus_metrics", "metrics_snapshot"),
    "snapshot": ("app/rutas/contexto.py", "snapshot", "metrics_snapshot"),
    "ohlcv (ruta)": ("app/rutas/series.py", "ohlcv", "FROM ohlcv"),
    "cvd (ruta)": ("app/rutas/series.py", "cvd", "FROM ohlcv"),
    "S4 rollup_5m solo faltan": ("app/datos/ohlcv.py", "rollup_5m", None),
    "scripts/backfill_ohlcv_4h": ("scripts/backfill_ohlcv_4h.py", "main", "FROM ohlcv"),
    "scripts/calibrate_signals": ("scripts/calibrate_signals.py", "fetch_rows", "FROM ohlcv"),
}


class _Graba:
    def __init__(self):
        self.sql: list[str] = []

    async def fetchval(self, sql, *_a):
        self.sql.append(sql)
        return 0


def sql_de(fuente: str, funcion: str, marca: str | None) -> str:
    """El texto SQL de `funcion` en `fuente`. Sin marca (rollup_5m, un f-string): se ejecuta el modulo y se graba."""
    if marca is None:
        espacio: dict = {"__name__": "rollup_grabado"}
        exec(compile(fuente, "rollup", "exec"), espacio)  # noqa: S102 - el fichero del propio arbol
        g = _Graba()
        with contextlib.suppress(StopIteration):  # _Graba no espera nada: la corrutina acaba en el primer paso
            espacio[funcion](g, [], 0, 0, True).send(None)
        return g.sql[0]
    arbol = ast.parse(fuente)
    f = next(n for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == funcion)
    textos = [n.value for n in ast.walk(f) if isinstance(n, ast.Constant) and isinstance(n.value, str)
              and marca in n.value and ("SELECT" in n.value or "WITH" in n.value)]
    assert len(textos) == 1, (funcion, marca, len(textos))
    return textos[0]


def despues() -> dict[str, str]:
    return {k: sql_de((RAIZ / f).read_text(encoding="utf-8"), fn, m) for k, (f, fn, m) in SITIOS.items()}


def antes() -> dict[str, str]:
    import barridos_mercado_f8dfb64e as A

    return dict(A.ANTES)


def parametros(t: datetime) -> dict[str, list[tuple]]:
    """Por sentencia, sus juegos de parametros (los de sus llamadores), con `t` como corte. El primero es el control."""
    return {
        "S1 _resample_highs_lows": [(BTC, 3600, 60, "1min", 60, t), (BTC, 14400, 720, "5min", 300, t),
                                    (BTC, 86400, 730, "daily", 86400, t), (BTC, 14400, 720, "4hour", 14400, t),
                                    (BTC, 900, 400, "5min", 300, t), (BTC, 14400, 120, "1min", 60, t),
                                    (ETH, 300, 40, "1min", 60, t - timedelta(hours=7, minutes=3, seconds=5))],
        "S2 market_structure m15": [(BTC, t), (ETH, t - timedelta(hours=30, seconds=7))],
        "S3 healthz": [()],
        "metrics (prometheus)": [()],
        "snapshot": [([BTC, ETH, SOL],), ([SOL, BTC, SOL],)],
        "ohlcv (ruta)": [(BTC, timedelta(minutes=5), 288, 5), (ETH, timedelta(hours=1), 48, 60)],
        # L34-C: ademas, el retraso normal del feed (s) y los minutos del cubo; el SQL de antes no los tiene (`_suyos`)
        "cvd (ruta)": [(BTC, timedelta(minutes=5), 576, 120, 5), (SOL, timedelta(minutes=15), 3000, 120, 15)],
        "S4 rollup_5m solo faltan": [([BTC, ETH, SOL], int((t - timedelta(days=41)).timestamp()), int(t.timestamp())),
                                     ([BTC, BTC], int((t - timedelta(hours=3)).timestamp()) + 17,
                                      int(t.timestamp()) - 61)],
        "scripts/backfill_ohlcv_4h": [()],
        "scripts/calibrate_signals": [(30,)],
    }


def _suyos(sql: str, args: tuple) -> tuple:
    """Los parametros que usa esa sentencia: la de antes de la ruta de cvd tiene 3 de los 5."""
    return args[:max((int(n) for n in re.findall(r"\$(\d+)", sql)), default=0)]


def _lo_comun(antes_: list, despues_: list) -> tuple[list, list]:
    """De la ruta de cvd, el delta de cada cubo con minutos: el acumulado ya no lo pone el SQL sino la regla de los tramos
    (L34-C 1), y la ventana son los ultimos cubos de la rejilla y no los ultimos con filas."""
    nuevas = [f[:2] for f in despues_ if f[1] is not None]
    return [f[:2] for f in antes_ if nuevas and f[0] >= nuevas[0][0]], nuevas


def test_el_sql_de_antes_es_el_de_f8dfb64e_y_cada_sentencia_cambio():
    a, d = antes(), despues()
    assert sorted(a) == sorted(d) == sorted(SITIOS)
    assert {k for k in SITIOS if " ".join(a[k].split()) == " ".join(d[k].split())} == set()


# ----------------------------------------------------------------------------------------------- base de prueba
def _dsn(nombre: str) -> str:
    from test_compara_rutas import _con_base

    return _con_base(os.environ["TEST_DATABASE_URL"], nombre)


T = datetime(2026, 12, 14, 14, 26, tzinfo=UTC)


async def _planta_grande(c: asyncpg.Connection) -> None:
    """La forma de 140 en pequeno: el 1min de un simbolo es casi toda la tabla (90 dias de 1min en 140, el 60 %), y
    metrics_snapshot con sus tres simbolos. Sin VACUUM y sin autovacuum: el mapa de visibilidad vacio, como una tabla
    que no para de crecer; asi un Index Only Scan no gana a un barrido por nada."""
    for t in TABLAS:
        await c.execute(f"ALTER TABLE {t} SET (autovacuum_enabled = false)")
    await c.execute("""
        INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)
        SELECT ts, s, i, 100, 101, 99, 100.5, 10, 4, 7, 3
        FROM (VALUES ($1::text, '1min', interval '1 minute', interval '40 days'),
                     ($1, '5min', interval '5 minutes', interval '40 days'),
                     ($1, '4hour', interval '4 hours', interval '300 days'),
                     ($1, 'daily', interval '1 day', interval '730 days'),
                     ($2, '1min', interval '1 minute', interval '2 days'),
                     ($3, '1min', interval '1 minute', interval '2 days')) v(s, i, paso, largo),
             LATERAL generate_series(date_bin(paso, $4::timestamptz, 'epoch') - largo, $4::timestamptz, paso) ts
        """, BTC, ETH, SOL, T)
    # los minutos que faltan: rollup_5m tiene ranuras sin vela de 5min que construir, y S1/S2 barras con agujeros
    await c.execute("DELETE FROM ohlcv WHERE interval = '5min' AND ts >= $1::timestamptz - interval '3 days'"
                    " AND extract(minute FROM ts)::int % 35 = 0", T)
    await c.execute("DELETE FROM ohlcv WHERE interval = '1min' AND ts >= $1::timestamptz - interval '5 days'"
                    " AND extract(hour FROM ts)::int IN (3, 4)", T)
    fila = {"price": 100.0, "whale_intensity": 0.1, "whale_label": "x" * 40, "regime_score": 1.0, "regime_label": "x" * 60,
            "price_dir_1h": 0}
    cols = await c.fetch("SELECT attname FROM pg_attribute a JOIN pg_class r ON r.oid = a.attrelid"
                         " WHERE r.relname = 'metrics_snapshot' AND a.attnum > 0 AND NOT a.attisdropped"
                         " AND a.attnotnull AND a.atthasdef = false")
    faltan = {x["attname"] for x in cols} - set(fila) - {"ts", "symbol"}
    assert not faltan, faltan
    # el ancho de la fila de 140 (~45 por pagina, no ~80): con filas estrechas leerlas todas por el indice sale barato
    anchas = await c.fetch("SELECT attname FROM pg_attribute WHERE attrelid = 'metrics_snapshot'::regclass"
                           " AND attnum > 0 AND NOT attisdropped AND atttypid = 'float8'::regtype")
    fila |= {x["attname"]: 0.5 for x in anchas if x["attname"] not in fila}
    await c.execute(f"""
        INSERT INTO metrics_snapshot (ts, symbol, {", ".join(fila)})
        SELECT ts, s, {", ".join(f"${i + 3}" for i in range(len(fila)))}
        FROM unnest($1::text[]) s, generate_series($2::timestamptz - interval '30 days', $2::timestamptz,
                                                   interval '50 seconds') ts
        ORDER BY ts, s  -- como las escribe el colector: los tres simbolos de cada pasada juntos
        """, [BTC, ETH, SOL], T, *fila.values())
    await c.execute("ANALYZE ohlcv; ANALYZE metrics_snapshot")


def _nodos(plan: dict) -> list[dict]:
    salida = [plan]
    for h in plan.get("Plans", []):
        salida += _nodos(h)
    return salida


async def _barridos(c: asyncpg.Connection, sql: str, args: tuple, generico: bool) -> list[str]:
    async with c.transaction():
        await c.execute(f"SET LOCAL plan_cache_mode = {'force_generic_plan' if generico else 'force_custom_plan'}")
        plan = json.loads(await c.fetchval("EXPLAIN (FORMAT JSON) " + sql, *args))[0]["Plan"]
    # tambien un indice recorrido entero (sin Index Cond y con Filter): «ultimo por simbolo» por el indice de ts
    return sorted({n["Relation Name"] if n["Node Type"] == "Seq Scan" else f"{n['Relation Name']} entera por {n['Index Name']}"
                   for n in _nodos(plan) if n.get("Relation Name") in TABLAS and (n["Node Type"] == "Seq Scan" or (
                       n["Node Type"] in ("Index Scan", "Index Only Scan") and "Index Cond" not in n and "Filter" in n))})


def planes(dsn: str, textos: dict[str, str]) -> dict[str, list[tuple[int, str, list[str]]]]:
    """Por sentencia: (juego, med|gen, tablas barridas: Seq Scan o un indice entero)."""
    async def mide():
        c = await asyncpg.connect(dsn)
        try:
            salida = {}
            for nombre, juegos in parametros(T).items():
                salida[nombre] = [(i, modo, await _barridos(c, textos[nombre], _suyos(textos[nombre], args),
                                                              modo == "gen"))
                                  for i, args in enumerate(juegos) for modo in ("med", "gen")]
            return salida
        finally:
            await c.close()

    return asyncio.run(mide())


@pytest.fixture(scope="module")
def base_grande():
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")
    from test_compara_rutas import _base, _borra

    origen, nombre = _base("barridos", _planta_grande)
    try:
        yield _dsn(nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


def test_b_c2_ninguna_sentencia_cambiada_barre_y_con_el_sql_de_antes_si(base_grande):
    nuevos, viejos = planes(base_grande, despues()), planes(base_grande, antes())
    for nombre in SITIOS:
        sys.stderr.write(f"(b) {nombre}: antes {viejos[nombre]} | despues {nuevos[nombre]}\n")
    barren = {n: [p for p in ps if p[2]] for n, ps in nuevos.items()}
    assert not any(barren.values()), {n: b for n, b in barren.items() if b}
    # control: con el SQL de antes, el primer juego (el de la historia entera) barre, a medida y generico
    control = {n: [p[2] for p in ps if p[0] == 0] for n, ps in viejos.items()}
    assert {n: [bool(x) for x in c] for n, c in control.items()} == dict.fromkeys(SITIOS, [True, True]), control


# ----------------------------------------------------------------------------------------------- (c) la muestra
async def _filas(c: asyncpg.Connection, sql: str, args: tuple, rollup: bool) -> list:
    """Las filas tal cual, sin redondear: tambien el ultimo bit de una suma de flotantes (el de la ruta de cvd dependia del
    orden en que el plan traia las filas, y otro indice las trae en otro orden)."""
    tr = c.transaction()
    await tr.start()
    try:
        filas = [tuple(r.values()) for r in await c.fetch(sql, *args)]
        if rollup:  # lo que escribio, ademas de lo que conto
            filas += [tuple(r.values()) for r in await c.fetch(
                "SELECT ts, symbol, open, high, low, close, volume, buy_volume, tx, btx FROM ohlcv"
                " WHERE interval = '5min' AND ts >= to_timestamp($1) - interval '5 minutes'"
                " ORDER BY symbol, ts", args[1])]
        return filas
    finally:
        await tr.rollback()


def test_c_cada_sentencia_devuelve_las_mismas_filas_con_la_muestra(capsys):
    muestra = os.environ.get("MUESTRA_MERCADO")
    if not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file() or not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("hacen falta MUESTRA_MERCADO y TEST_DATABASE_URL")
    from test_compara_rutas import _base, _borra, _carga_muestra, _reloj_de

    reloj = _reloj_de(Path(muestra)).replace(second=0, microsecond=0) + timedelta(minutes=1)
    origen, nombre = _base("barridos_muestra", lambda c: _carga_muestra(c, Path(muestra)))
    a, d = antes(), despues()

    async def compara():
        c = await asyncpg.connect(_dsn(nombre))
        try:
            await c.execute("ANALYZE")
            salida = {}
            for sentencia, juegos in parametros(reloj).items():
                for i, args in enumerate(juegos):
                    rollup = sentencia.startswith("S4")
                    async with c.transaction():  # now() es el mismo para las dos (healthz, metrics: lag_seconds)
                        # desde Z3-05 (tren 3) esta lectura acaba en el ultimo minuto cerrado; la de antes, en el abierto
                        de_antes = (args[0], args[1] - timedelta(minutes=1)) if sentencia.startswith("S2") else args
                        fa = await _filas(c, a[sentencia], _suyos(a[sentencia], de_antes), rollup)
                        fd = await _filas(c, d[sentencia], _suyos(d[sentencia], args), rollup)
                    if sentencia.startswith("cvd"):
                        fa, fd = _lo_comun(fa, fd)
                    salida[(sentencia, i)] = (fa == fd, len(fa))
            return salida
        finally:
            await c.close()

    try:
        r = asyncio.run(compara())
    finally:
        asyncio.run(_borra(origen, nombre))
    for (s, i), (igual, n) in sorted(r.items()):
        sys.stderr.write(f"(c) {s} juego {i}: {'IGUAL' if igual else 'DISTINTO'} {n} filas\n")
    assert all(igual for igual, _ in r.values()), {k: v for k, v in r.items() if not v[0]}
    # no es una igualdad vacia: las de dato devuelven filas con la muestra
    con_filas = {s for (s, _), (_, n) in r.items() if n}
    assert con_filas >= set(SITIOS) - {"scripts/calibrate_signals"}, set(SITIOS) - con_filas


# ----------------------------------------------------------------------------------------------- (a) el comparador
def test_a_el_comparador_la_base_contra_la_rama_con_todas_las_urls(capsys, tmp_path):
    base, muestra = os.environ.get("RUTAS_BASE"), os.environ.get("MUESTRA_MERCADO")
    if not base or not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("hacen falta RUTAS_BASE (arbol de origin/impl/f2-lote-5) y MUESTRA_MERCADO")
    import compara_rutas as cr
    from test_compara_rutas import _base, _borra, _carga_muestra, _con_base
    from test_lote5 import _todas_las_urls

    urls = _todas_las_urls(tmp_path / "urls.json")
    origen, nombre = _base("barridos_compara", lambda c: _carga_muestra(c, Path(muestra)))

    async def a_medida():  # la base no es igual a si misma entre planes: la ruta de cvd de antes, tras 5 llamadas en una
        # conexion, pasa al plan generico (Sort + GroupAggregate) y suma cada barra en otro orden: 1 fila a 10 cifras en
        # 1hour, 2 en 30min y 3 en 18min distintas de su propio plan a medida. Con plan a medida, la base es una sola
        c = await asyncpg.connect(origen)
        try:
            await c.execute(f"ALTER DATABASE {nombre} SET plan_cache_mode = force_custom_plan")
        finally:
            await c.close()

    asyncio.run(a_medida())
    try:
        rc = cr.main([base, str(RAIZ), "--dsn", _con_base(origen, nombre), "--urls", str(urls)])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    sys.stderr.write(salida)
    resumen = next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)
    sys.stderr.write(f"(a) {resumen}\n")
    assert rc == 0, salida[-5000:]
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida
    assert re.search(r"\(0 sin juicio\), 0 no estables, .* 0 con diferencias", resumen), resumen


# ------------------------------------------------------------------------- lote 6 C4: sumas de flotantes en orden de ts
T0 = datetime(2026, 12, 14, 14, 0, tzinfo=UTC)
# por minuto T0..T0+4: volume, buy_volume, close. Sumados en orden de ts o al reves dan otro ultimo bit (se comprueba)
VELAS_1M = [(0.1, 0.01, 100.1), (0.2, 0.01, 100.3), (0.3, 0.01, 100.7), (0.4, 0.01, 100.2), (0.7, 0.06, 100.9)]


def _en_orden(valores) -> float:
    """Suma de izquierda a derecha, como sum(float8) de Postgres (el sum() de Python compensa)."""
    total = 0.0
    for v in valores:
        total += v
    return total


async def _ohlcv_al_reves(c: asyncpg.Connection) -> None:
    """ohlcv temporal (tapa a la de public en esta sesion) con los 5 minutos escritos de T0+4 a T0: ctid al reves de ts."""
    await c.execute("CREATE TEMP TABLE ohlcv (LIKE public.ohlcv INCLUDING ALL)")
    for m in reversed(range(5)):
        v, b, p = VELAS_1M[m]
        await c.execute("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                        " VALUES ($1, $2, '1min', $3, $3, $3, $3, $4, $5, 1, 0)", T0 + timedelta(minutes=m), BTC, p, v, b)
    assert [r[0] for r in await c.fetch("SELECT ts FROM ohlcv ORDER BY ctid")] == [
        T0 + timedelta(minutes=m) for m in reversed(range(5))]


def _con_ohlcv_al_reves(prueba):
    if not os.environ.get("TEST_DATABASE_URL"):
        pytest.skip("TEST_DATABASE_URL is not configured")

    async def corre():
        c = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
        try:
            await _ohlcv_al_reves(c)
            await prueba(c)
        finally:
            await c.close()

    asyncio.run(corre())


def test_lote6_rollup_5m_suma_en_orden_de_ts():
    from app.datos import ohlcv as datos_ohlcv

    columnas = {"volume": [v for v, _, _ in VELAS_1M], "buy_volume": [b for _, b, _ in VELAS_1M]}
    for xs in columnas.values():
        assert _en_orden(xs) != _en_orden(reversed(xs))  # los valores distinguen el orden

    async def prueba(c):
        hasta = int((T0 + timedelta(minutes=4)).timestamp())
        assert await datos_ohlcv.rollup_5m(c, [BTC], int(T0.timestamp()), hasta, True) == 1
        vela = await c.fetchrow("SELECT volume, buy_volume FROM ohlcv WHERE interval = '5min' AND ts = $1", T0)
        assert {k: vela[k] for k in columnas} == {k: _en_orden(xs) for k, xs in columnas.items()}

    _con_ohlcv_al_reves(prueba)


def test_lote6_cvd_suma_en_orden_de_ts():
    sumandos = [(2 * b - v) * p for v, b, p in VELAS_1M]
    assert _en_orden(sumandos) != _en_orden(reversed(sumandos))

    async def prueba(c):
        filas = await c.fetch(despues()["cvd (ruta)"], BTC, timedelta(minutes=5), 576, 120, 5)
        assert [(r["bucket"], r["delta_usd"]) for r in filas] == [(T0, _en_orden(sumandos))]

    _con_ohlcv_al_reves(prueba)
