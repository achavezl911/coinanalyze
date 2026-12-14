"""COMPARADOR DE RESPUESTAS (fase 2, PR 24 · T16a, R1): compara con DATO, no esqueleto contra esqueleto.

Base propia del modulo (sql/schema.sql en una base nueva, porque el comparador planta el reloj de la base con ALTER
DATABASE y la app escribe al arrancar) con un dato PLANTADO aqui con la forma de la muestra de mercado de 140
(velas de 1 min de ohlcv; celdas de orderflow_celda por minuto, venue y nivel): dos horas de velas y una de celdas
del activo de muestra. Con eso: este arbol contra si mismo da rc 0; siete mutantes de DATO, uno por clase, dan
rc 1 nombrando ruta y campo; y en /api/ai/context un reloj que cambia en cada corrida se enmascara POR CAMPO
(rc 0) sin tapar un campo real (rc 1).

MUESTRA_MERCADO=<directorio de la muestra> anade la prueba con los 7 dias reales (se salta si no esta).
"""

from __future__ import annotations

import asyncio
import gzip
import itertools
import json
import os
import re
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base  # noqa: E402
from test_contrato_rutas import MUEVE_OHLCV, _arbol_plantado  # noqa: E402

INICIO = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)  # dos horas de velas; la ultima, tambien de celdas
RELOJ_DEL_DATO = "2026-12-14T14:00:00+00:00"  # el minuto siguiente a la ultima vela (13:59)
# Las rutas que el dato plantado alimenta: tienen que salir CON dato; las demas leen tablas que aqui no se plantan.
CUBIERTAS = {"/api/ohlcv", "/api/orderflow/footprint", "/api/orderflow/perfil", "/api/orderflow/tpo",
             "/api/ai/context"}
OHLCV = "/api/ohlcv?symbol=BTCUSDT_PERP.A"
FOOTPRINT = "/api/orderflow/footprint?symbol=BTC&desde=2026-12-14T13%3A00%3A00Z&hasta=2026-12-14T14%3A00%3A00Z"
CELDAS = """sum(compras)::bigint AS nc, sum(ventas)::bigint AS nv
  FROM orderflow_celda
"""
VENTANA_CELDAS = """ WHERE symbol = $1 AND venue = ANY($2::text[]) AND ts >= $3 AND ts < $4
 GROUP BY 1, 2 ORDER BY 1, 2
"""
# Uno por clase. Ninguno se ve en una base vacia: solo con dato.
MUTANTES = {
    "campo": ("orderflow_lectura.py", '"total": texto(compra + venta), "operaciones": ops}',
              '"total": texto(compra + venta), "ops": ops}'),
    "orden": ("round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct\n"
              "            FROM grouped ORDER BY bucket\n",
              "round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct\n"
              "            FROM grouped ORDER BY bucket DESC\n"),
    "compra_venta": ("orderflow_lectura.py", '    c, v = ("cb", "vb") if u == "base" else ("cu", "vu")\n    velas = []',
                     '    c, v = ("vb", "cb") if u == "base" else ("vu", "cu")\n    velas = []'),
    "quita_vela": ("        result = records(rows)\n        # Un bucket con hueco declarado",
                   "        result = records(rows)[1:]\n        # Un bucket con hueco declarado"),
    "valor": ("SUM(volume * close) AS volume_usd,", "SUM(volume * open) AS volume_usd,"),
    "borde_ventana": ("orderflow_lectura.py", VENTANA_CELDAS, VENTANA_CELDAS.replace("ts >= $3", "ts > $3")),
    "agregado": ("orderflow_lectura.py", CELDAS + VENTANA_CELDAS,
                 (CELDAS + VENTANA_CELDAS).replace("sum(compras)::bigint", "count(*)::bigint")),
}
# Lo que cada mutante tiene que mover: (URL, principio de la ruta de campo).
CAZA = {
    "campo": (FOOTPRINT, "cuerpo.velas[0].niveles[0].ops: forma: sobra en B"),
    "orden": (OHLCV, "cuerpo.rows[0]"),
    "compra_venta": (FOOTPRINT, "cuerpo.velas[0].compra"),
    "quita_vela": (OHLCV, "cuerpo.rows"),
    "valor": (OHLCV, "cuerpo.rows[0].volume_usd"),
    "borde_ventana": (FOOTPRINT, "cuerpo.velas[0]"),
    "agregado": (FOOTPRINT, "cuerpo.velas[0].operaciones"),
}
# /api/ai/context con un reloj sin plantar, una edad y un id que cambian en cada corrida (lo que el reloj plantado no
# alcanza), y con un campo real cambiado.
AI = "        return await build_ai_symbol_context(\n            conn, selected, profile=selected_profile, bucket_bps=bucket_bps\n        )\n"
AI_CON_RELOJES = (AI, AI.replace("return await", "contexto = await") + (
    '        return {**contexto, "construccion": {"reloj_ns": __import__("time").perf_counter_ns(),'
    ' "edad_s": __import__("time").monotonic(), "peticion": __import__("uuid").uuid4().hex}}\n'))
AI_CAMPO_REAL = ('"peticion": __import__("uuid").uuid4().hex}}\n',
                 '"peticion": __import__("uuid").uuid4().hex}, "asset": contexto["asset"].lower()}\n')


async def _planta(c: asyncpg.Connection) -> None:
    """Con la forma de la muestra: ohlcv de 1 min (open/high/low/close/volume/buy_volume/tx/btx; sell_volume y delta
    las genera la tabla) y orderflow_celda por (minuto, venue, nivel) con base, usd y numero de operaciones."""
    await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 1, 1)", INICIO)
    velas = []
    for i in range(120):
        apertura = 47000 + (i * 7) % 23
        cierre = apertura + (i * 5) % 11 - 5
        volumen = 10 + i % 7
        velas.append((INICIO + timedelta(minutes=i), "BTCUSDT_PERP.A", "1min", apertura, max(apertura, cierre) + 3,
                      min(apertura, cierre) - 3, cierre, volumen, volumen * 0.55, 300 + i, 160 + i))
    await c.executemany("INSERT INTO ohlcv (ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                        " VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)", velas)
    celdas = []
    for m in range(60):
        for k in range(5):
            compra, venta = round(0.1 * (k + 1) + m / 1000, 6), round(0.05 * (k + 2), 6)
            celdas.append((INICIO + timedelta(hours=1, minutes=m), "binance_usdm", "BTC", 47000 + k, compra, venta,
                           round(compra * (47000 + k), 4), round(venta * (47000 + k), 4), k + 2, k + 3))
    await c.executemany("INSERT INTO orderflow_celda (ts, venue, symbol, nivel, compra_base, venta_base, compra_usd,"
                        " venta_usd, compras, ventas) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)", celdas)


def _base(prefijo: str, llena):
    origen = os.environ.get("TEST_DATABASE_URL")
    if not origen:
        pytest.skip("TEST_DATABASE_URL is not configured")
    nombre = f"{prefijo}_{uuid.uuid4().hex[:10]}"

    async def crea():
        adm = await asyncpg.connect(origen)
        try:
            await adm.execute(f"CREATE DATABASE {nombre} TEMPLATE template0")
        finally:
            await adm.close()
        c = await asyncpg.connect(_con_base(origen, nombre))
        try:
            await c.execute((RAIZ / "sql" / "schema.sql").read_text(encoding="utf-8"))
            await llena(c)
        finally:
            await c.close()

    asyncio.run(crea())
    return origen, nombre


@pytest.fixture(scope="module")
def dsn():
    origen, nombre = _base("compara_rutas", _planta)
    try:
        yield _con_base(origen, nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


@pytest.fixture
def solo_cubiertas(monkeypatch):
    """Lo que el dato plantado no alimenta se declara SIN DATO con su motivo; lo que alimenta tiene que dar dato."""
    real = cr.sin_dato_declarada

    def declarada(url: str) -> str | None:
        if url.split("?", 1)[0] in CUBIERTAS:
            return None
        return real(url) or "el dato plantado de la prueba solo llena ohlcv y orderflow_celda"

    monkeypatch.setattr(cr, "sin_dato_declarada", declarada)


def _sin_dato(salida: str) -> set[str]:
    """Los caminos de las lineas «SIN DATO <url>: ...»."""
    return {re.split(r"[?:]", linea.split(" ", 3)[2])[0] for linea in salida.splitlines() if linea.startswith("SIN DATO ")}


def _resumen(salida: str) -> str:
    return next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)


def test_el_arbol_contra_si_mismo_con_dato(dsn, capsys, solo_cubiertas):
    """(b) main contra main: rc 0, con el reloj y la ventana sacados del dato y las rutas cubiertas CON dato."""
    assert cr.main([str(RAIZ), str(RAIZ), "--dsn", dsn]) == 0, capsys.readouterr().out
    salida = capsys.readouterr().out
    n = len(cr.urls_del_contrato(json.loads(cr.CONTRATO.read_text(encoding="utf-8")))[0])
    assert n >= 99, n
    assert f"RELOJ {RELOJ_DEL_DATO} (del dato)" in salida, salida
    assert ("VENTANA orderflow_celda BTC 2026-12-14T13:00:00Z - 2026-12-14T14:00:00Z: 300 filas;"
            " /api/orderflow/footprint") in salida, salida
    sin_dato = _sin_dato(salida)
    assert not CUBIERTAS & sin_dato, CUBIERTAS & sin_dato
    resumen = _resumen(salida)
    assert re.search(rf"^{n} URL pedidas, {n} comparadas, \d+ con dato, \d+ sin dato \(0 sin declarar\), 0 no"
                     r" estables, 0 campos enmascarados en 0 URL, 3 rutas excluidas, 0 con diferencias;", resumen), resumen
    assert "500" not in resumen.split("estados de A ")[1], resumen
    assert "EXCLUIDA GET /metrics" not in salida  # D3: /metrics se compara


def test_siete_mutantes_de_dato_dan_rc_1(dsn, tmp_path, capsys):
    """(b) cada mutante de DATO, uno por clase, se caza con su ruta y su campo; ninguno se veia en la base vacia."""
    arboles = {clase: _arbol_plantado(tmp_path / clase, cambio) for clase, cambio in MUTANTES.items()}
    rc = cr.main([str(RAIZ), *map(str, arboles.values()), "--dsn", dsn, "--solo", r"^/api/(ohlcv|orderflow/footprint)\?"])
    salida = capsys.readouterr().out
    assert rc == 1, salida
    assert "SIN DATO" not in salida and ", 0 no estables," in _resumen(salida), salida
    for clase, arbol in arboles.items():
        url, campo = CAZA[clase]
        bloque = salida.split(f"DIFERENCIA [{arbol}] {url}\n", 1)
        assert len(bloque) == 2, (clase, salida)
        campos = [x.strip() for x in itertools.takewhile(lambda x: x.startswith("    "), bloque[1].split("\n"))]
        assert any(linea.startswith(campo) for linea in campos), (clase, campos[:5])
        assert re.search(rf"^ARBOL {re.escape(str(arbol))}: [12] URL con diferencias$", salida, re.M), (clase, salida)


def test_mover_ohlcv_a_un_apirouter_no_cambia_lo_que_responde(dsn, tmp_path, capsys):
    """(a) lo que haran PR 25-27, con dato: la ruta movida se sigue pidiendo y responde lo mismo."""
    movido = _arbol_plantado(tmp_path, *MUEVE_OHLCV)
    assert cr.main([str(RAIZ), str(movido), "--dsn", dsn, "--solo", r"^/api/ohlcv\?"]) == 0, capsys.readouterr().out
    assert "1 URL pedidas, 1 comparadas, 1 con dato, 0 sin dato" in _resumen(capsys.readouterr().out)


def test_con_la_base_vacia_no_hay_verde(tmp_path, capsys):
    """D4: sin dato, el mutante de compra/venta no mueve nada; el comparador no lo da por bueno: SIN DATO, rc 1."""

    async def nada(_c):
        return None

    origen, nombre = _base("compara_vacia", nada)
    try:
        mutante = _arbol_plantado(tmp_path / "m", MUTANTES["compra_venta"])
        rc = cr.main([str(RAIZ), str(mutante), "--dsn", _con_base(origen, nombre), "--solo", r"^/api/orderflow/footprint\?"])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    assert rc == 1, salida
    assert f"RELOJ {cr.RELOJ} (fijo: la base no tiene filas)" in salida, salida
    assert re.search(r"^SIN DATO /api/orderflow/footprint\?.*: igual que con la base vacia; NO DECLARADA", salida, re.M)
    assert f"ARBOL {mutante}: 0 URL con diferencias" in salida, salida


def test_ai_context_se_enmascara_por_campo(dsn, tmp_path, capsys):
    """(c) D5: los relojes de /api/ai/context se enmascaran campo a campo; un campo real cambiado sigue dando rc 1."""
    con_relojes = _arbol_plantado(tmp_path / "a", AI_CON_RELOJES)
    igual = _arbol_plantado(tmp_path / "b", AI_CON_RELOJES)
    campo_real = _arbol_plantado(tmp_path / "c", AI_CON_RELOJES, (AI_CON_RELOJES[1], AI_CON_RELOJES[1].replace(
        *AI_CAMPO_REAL)))
    solo = ["--dsn", dsn, "--solo", r"^/api/ai/context\?"]
    assert cr.main([str(con_relojes), str(igual), *solo]) == 0, capsys.readouterr().out
    salida = capsys.readouterr().out
    assert ("ENMASCARADO /api/ai/context?symbol=BTCUSDT_PERP.A: cuerpo.construccion.edad_s,"
            " cuerpo.construccion.peticion, cuerpo.construccion.reloj_ns\n") in salida, salida
    assert "SIN DATO" not in salida and "1 URL pedidas, 1 comparadas, 1 con dato," in _resumen(salida), salida

    assert cr.main([str(con_relojes), str(campo_real), *solo]) == 1
    salida = capsys.readouterr().out
    assert ("DIFERENCIA /api/ai/context?symbol=BTCUSDT_PERP.A\n"
            '    cuerpo.asset: "BTC" -> "btc"\n') in salida, salida
    assert ", 1 con diferencias;" in _resumen(salida), salida


def test_el_reloj_de_la_base_se_planta_y_se_quita(dsn):
    async def ahora():
        c = await asyncpg.connect(dsn)
        try:
            return await c.fetchval("SELECT now() = clock_timestamp() AND now() = timestamptz '2026-12-10 12:00 UTC'"
                                    " AND current_setting('max_parallel_workers_per_gather') = '0'")
        finally:
            await c.close()

    with cr.reloj_plantado(dsn, cr.RELOJ):
        assert asyncio.run(ahora()) is True
    assert asyncio.run(ahora()) is False


def test_las_diferencias_nombran_ruta_y_campo_y_la_mascara_es_por_campo():
    a = {"/x": {"estado": 200, "cabeceras": {"cache-control": "no-store"}, "cuerpo": {"v": [1.0, 2.0], "k": 1}}}
    b = {"/x": {"estado": 200, "cabeceras": {"cache-control": "no-cache"}, "cuerpo": {"v": [1.0, 2.5], "j": 1}}}
    assert cr.diferencias(a, b) == {"/x": [
        ("cabeceras.cache-control", '"no-store" -> "no-cache"'), ("cuerpo.j", "forma: sobra en B"),
        ("cuerpo.k", "forma: falta en B"), ("cuerpo.v[1]", "2.0 -> 2.5")]}
    assert cr.normaliza(0.1 + 0.2) == cr.normaliza(0.3)
    campos, no_estables = cr.mascara({"/x": [("cuerpo.v[1]", "2.0 -> 2.5")],
                                      "/y": [("cuerpo.filas", "forma: longitud 2 -> 3")], "/z": [("estado", "200 -> 500")]})
    assert campos == {"/x": {"cuerpo.v[1]"}} and set(no_estables) == {"/y", "/z"}
    assert cr.enmascara(cr.diferencias(a, b), campos) == {"/x": cr.diferencias(a, b)["/x"][:3]}


# ----------------------------------------------------------------- (d) con la muestra de 140, si esta

def _reloj_de(muestra: Path) -> datetime:
    linea = next(x for x in (muestra / "MANIFIESTO.tsv").read_text(encoding="utf-8").splitlines() if "reloj" in x)
    return datetime.fromisoformat(linea.split(": ", 1)[1].strip())


async def _carga_muestra(c: asyncpg.Connection, muestra: Path) -> None:
    """Como carga.sh, mas lo que carga.sh no hace con este esquema: las particiones de sus fechas, las columnas
    generadas (no entran por COPY) y por trozos (el disparador de liquidations_realtime toma un candado por fila)."""
    await c.execute("SELECT ensure_temporal_partitions($1::timestamptz, 8, 1)", _reloj_de(muestra))
    for f in sorted(muestra.glob("*.csv.gz")):
        tabla = f.name.removesuffix(".csv.gz")
        if not await c.fetchval("SELECT to_regclass($1) IS NOT NULL", f"public.{tabla}"):
            continue
        with gzip.open(f, "rt", encoding="utf-8") as g:
            cols = g.readline().strip().split(",")
        generadas = set(await c.fetch("SELECT attname FROM pg_attribute WHERE attrelid = $1::regclass"
                                      " AND attgenerated <> ''", tabla))
        generadas = {g["attname"] for g in generadas}
        lista = ", ".join(cols)
        quedan = ", ".join(x for x in cols if x not in generadas)
        await c.execute(f"DROP TABLE IF EXISTS _m; CREATE TEMP TABLE _m AS SELECT {lista} FROM {tabla} LIMIT 0")
        with gzip.open(f, "rb") as g:
            await c.copy_to_table("_m", source=g, columns=cols, format="csv", header=True)
        await c.execute("ALTER TABLE _m ADD COLUMN _n bigserial")
        total = await c.fetchval("SELECT count(*) FROM _m")
        for i in range(0, total, 5000):
            await c.execute(f"INSERT INTO {tabla} ({quedan}) OVERRIDING SYSTEM VALUE SELECT {quedan} FROM _m"
                            f" WHERE _n > {i} AND _n <= {i + 5000}")


def test_con_la_muestra_de_mercado(capsys):
    """(d) los 7 dias reales: cuantas URL comparan con dato y cuantas sin; las de orderflow/libro, con dato."""
    muestra = os.environ.get("MUESTRA_MERCADO")
    if not muestra or not Path(muestra, "MANIFIESTO.tsv").is_file():
        pytest.skip("MUESTRA_MERCADO no apunta a la muestra de mercado")
    origen, nombre = _base("compara_muestra", lambda c: _carga_muestra(c, Path(muestra)))
    try:
        rc = cr.main([str(RAIZ), str(RAIZ), "--dsn", _con_base(origen, nombre)])
        salida = capsys.readouterr().out
        sys.stderr.write(salida)
        assert rc == 0, salida
        sin = _sin_dato(salida)
        de_activo = [u.split("?")[0] for u in cr.urls_del_contrato(json.loads(cr.CONTRATO.read_text(encoding="utf-8")))[0]
                     if u.startswith(cr.MUESTRA_ACTIVO)]
        assert len(de_activo) == 22, de_activo
        # las tres que no leen la base (la referencia de cada una y el relevo vivo); las otras 19, con dato
        assert sorted(set(de_activo) & sin) == ["/api/libro/referencia", "/api/libro/ultimo",
                                                "/api/orderflow/referencia"], sorted(set(de_activo) & sin)
        assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin declarar\), 0 no estables,", _resumen(salida)), salida
        assert re.search(r"^VENTANA libro_foto BTC .*: [1-9]\d* filas; /api/libro/fotos, /api/libro/mapa$", salida, re.M)
    finally:
        asyncio.run(_borra(origen, nombre))
