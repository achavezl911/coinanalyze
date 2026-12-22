"""COMPARADOR DE RESPUESTAS (fase 2, PR 24 · T16a, R1 y R2): compara con DATO, no esqueleto contra esqueleto.

Base propia del modulo (sql/schema.sql en una base nueva, porque el comparador planta el reloj de la base con ALTER
DATABASE y la app escribe al arrancar) con un dato PLANTADO aqui con la forma de la muestra de mercado de 140
(velas de 1 min de ohlcv; celdas de orderflow_celda por minuto, venue y nivel): dos horas de velas y una de celdas
del activo de muestra. Con eso: este arbol contra si mismo da rc 0; siete mutantes de DATO, uno por clase, dan
rc 1 nombrando ruta y campo; y en /api/ai/context un reloj que cambia en cada corrida se enmascara POR CAMPO
(rc 0) sin tapar un campo real (rc 1).

R2: las 15 rutas que leen tablas que la muestra no trae comparan con el DATO SINTETICO que planta el comparador
(tools/dato_sintetico.py): un mutante de campo en cada una da rc 1 con su ruta y su campo; sin el dato de una tabla,
rc 3 «sin juicio» con su nombre (nunca 0); y dos bases con el mismo dato de partida acaban con las mismas filas.
El dato plantado es de AYER (12-14 h UTC): carry/matriz y external-macro filtran con current_date, la fecha de la
maquina, que el reloj plantado no alcanza.

R3: «sin juicio» POR TABLA. Cada tabla de dato_sintetico.MAPA, una a una, sin plantar o vaciada tras plantar: rc 3 con
sus rutas y su nombre; un mutante en la parte que lee external_macro_observation, entrada_registro o
daily_verdict_outcome: rc 1 con todo el sintetico y rc 3 sin esa tabla; y /api/entradas, con una sonda por consulta,
devuelve filas en cada una (la rama de resultado, resolutor y barrido incluida).

MUESTRA_MERCADO=<directorio de la muestra> anade la prueba con los 7 dias reales (se salta si no esta).
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import io
import itertools
import json
import os
import re
import sys
import urllib.parse
import uuid
from contextlib import contextmanager, redirect_stdout
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "tools"))
import compara_rutas as cr  # noqa: E402
from conftest import _borra, _con_base, _copia  # noqa: E402
from test_contrato_rutas import MUEVE_UNA, _arbol_plantado  # noqa: E402

# dos horas de velas (ayer, 12-14 h UTC); la ultima, tambien de celdas
INICIO = datetime.now(UTC).replace(hour=12, minute=0, second=0, microsecond=0) - timedelta(days=1)
RELOJ_DEL_DATO = (INICIO + timedelta(hours=2)).isoformat()  # el minuto siguiente a la ultima vela (13:59)
# Las 15 rutas que leen tablas que la muestra de mercado no trae: comparan con el dato sintetico.
QUINCE = {"/api/signals/execution", "/api/signals/ledger", "/api/signals/outcomes", "/api/signals/replay",
          "/api/signals/visibility", "/api/scalp/signals", "/api/verdicts", "/api/daily", "/api/macro-context",
          "/api/external-macro", "/api/swing-score", "/api/baselines", "/api/carry/matriz", "/api/entradas",
          "/api/level/breakout"}
# PR 25: las de sesion (la sesion asia, que la muestra no trae) y las dos del lote 2 que leen tablas de fuera de ella
DE_PR25 = {"/api/orderflow/sesiones", "/api/orderflow/tpo", "/api/orderflow/vwap", "/api/derivados/vivo", "/api/posicion"}
SOLO_QUINCE = "^(" + "|".join(re.escape(c) for c in sorted(QUINCE)) + r")(\?|$)"
# Las rutas que el dato plantado alimenta: tienen que salir CON dato; las demas leen tablas que aqui no se plantan.
CUBIERTAS = {"/api/ohlcv", "/api/orderflow/footprint", "/api/orderflow/perfil", "/api/orderflow/tpo",
             "/api/ai/context"} | QUINCE
OHLCV = "/api/ohlcv?symbol=BTCUSDT_PERP.A"
FOOTPRINT = "/api/orderflow/footprint?" + urllib.parse.urlencode(
    {"symbol": "BTC", "desde": cr._iso(INICIO + timedelta(hours=1)), "hasta": cr._iso(INICIO + timedelta(hours=2))})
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
    "orden": ("rutas/series.py", "round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct\n"
              "            FROM grouped ORDER BY bucket\n",
              "round(sample_count::numeric * 100 / expected_count, 1) AS coverage_pct\n"
              "            FROM grouped ORDER BY bucket DESC\n"),
    "compra_venta": ("orderflow_lectura.py", '    c, v = ("cb", "vb") if u == "base" else ("cu", "vu")\n    velas = []',
                     '    c, v = ("vb", "cb") if u == "base" else ("vu", "cu")\n    velas = []'),
    "quita_vela": ("rutas/series.py", "        result = records(rows)\n        # Un bucket con hueco declarado",
                   "        result = records(rows)[1:]\n        # Un bucket con hueco declarado"),
    "valor": ("rutas/series.py", "SUM(volume * close) AS volume_usd,", "SUM(volume * open) AS volume_usd,"),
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
# R2 · uno por cada una de las 15, y solo se ve CON filas: (cambio en app/, ruta de campo que tiene que salir).
MUTANTES_15 = {
    "/api/signals/ledger": (("rutas/senales.py", "WHEN direction = prev_direction THEN 'same_direction'",
                             "WHEN direction = prev_direction THEN 'same_dir'"),
                            r'cuerpo\.observations\[\d+\]\.transition_type: "same_direction" -> "same_dir"'),
    "/api/signals/outcomes": (("rutas/senales.py", "so.directional_return_pct, so.mfe_pct, so.mae_pct, so.created_at",
                               "so.directional_return_pct, so.mfe_pct AS mfe, so.mae_pct, so.created_at"),
                              r"cuerpo\.outcomes\[0\]\.mfe: forma: sobra en B"),
    "/api/signals/execution": (("rutas/senales.py", "s.best_bid_px, s.best_ask_px, s.mid_px, s.spread_bps,",
                                "s.best_bid_px, s.best_ask_px, s.mid_px AS mid, s.spread_bps,"),
                               r"cuerpo\.snapshots\[0\]\.mid: forma: sobra en B"),
    "/api/signals/replay": (("rutas/senales.py", "fr.context_version, fr.context_as_of, fr.context_hash,",
                             "fr.context_version, fr.context_as_of, fr.context_hash AS hash_contexto,"),
                            r"cuerpo\.frames\[0\]\.hash_contexto: forma: sobra en B"),
    "/api/signals/visibility": (("rutas/senales.py", "v.source_status, v.source_finalized_at, v.verified_visible_at, v.created_at",
                                 "v.source_status AS estado_fuente, v.source_finalized_at, v.verified_visible_at,"
                                 " v.created_at"),
                                r"cuerpo\.certificates\[0\]\.estado_fuente: forma: sobra en B"),
    "/api/scalp/signals": (("rutas/scalp.py", "spot_fut_divergence_norm,book_status,book_lag_seconds,",
                            "spot_fut_divergence_norm,book_status AS libro,book_lag_seconds,"),
                           r"cuerpo\.rows\[0\]\.libro: forma: sobra en B"),
    "/api/verdicts": (("rutas/estructura.py", "d14.return_pct AS fwd_return_14s_pct",
                       "d7.return_pct AS fwd_return_14s_pct"),
                      r"cuerpo\.rows\[\d+\]\.fwd_return_14s_pct: "),
    "/api/daily": (("rutas/comun.py", "s.volume_usd,s.long_liq_usd,s.short_liq_usd,", "s.volume_usd,s.long_liq_usd AS liq_largos,"
                    "s.short_liq_usd,"), r"cuerpo\.rows\[0\]\.liq_largos: forma: sobra en B"),
    "/api/macro-context": (("scalp_logic.py", '"sessions": len(rows),', '"sesiones": len(rows),'),
                           r"cuerpo\.sesiones: forma: sobra en B"),
    "/api/external-macro": (("external_macro.py", '"importance": int(item["importance"]),',
                             '"importancia": int(item["importance"]),'),
                            r"cuerpo\.event_risk\.upcoming\[0\]\.importancia: forma: sobra en B"),
    "/api/swing-score": (("scalp_logic.py",
                          '"unavailable" if fp is None else ("signal" if (fp >= 80 or fp <= 20) else "neutral"),',
                          '"unavailable" if fp is None else "medido",'),
                         r'cuerpo\.components\[\d+\]\.status: "(signal|neutral)" -> "medido"'),
    "/api/baselines": (("scalp_logic.py", "p50,p75,p90,p95,mad,", "p50,p75,p90,p95 AS p_95,mad,"),
                       r"cuerpo\.windows\.1m\.p_95: forma: sobra en B"),
    "/api/carry/matriz": (("carry.py", '"chg_pct": round(100.0 * (oi_f / oi_i - 1.0), 3),',
                           '"cambio_pct": round(100.0 * (oi_f / oi_i - 1.0), 3),'),
                          r"cuerpo\.\w+\[0\]\.valores\.BTCUSDT_PERP\.A\.cambio_pct: forma: sobra en B"),
    "/api/entradas": (("entradas/ruta.py", '"vela_cierre": fila["vela_cierre"].isoformat(),',
                       '"vela": fila["vela_cierre"].isoformat(),'),
                      r"cuerpo\.por_lado\.\w+\.\w+\.\w+\[0\]\.vela: forma: sobra en B"),
    "/api/level/breakout": (("breakout.py", '"atr_4h": round(atr, 8) if atr else None,',
                             '"atr": round(atr, 8) if atr else None,'),
                            r"cuerpo\.setup\.atr: forma: sobra en B"),
}
# R3 · las tablas que el sintetico planta, una a una (dato_sintetico.PLANTAS); las de mercado las trae la muestra.
TABLAS_DE_DATO = ("ohlcv", "funding_rate", "open_interest", "futures_trades_realtime", "spot_trades_agg",
                  "spot_trades_realtime", "signal_observation", "signal_outcome", "signal_execution_snapshot",
                  "signal_replay_frame", "signal_outcome_final_visibility", "scalp_signal_snapshot", "daily_session_agg",
                  "daily_verdict_snapshot", "daily_verdict_outcome", "metric_baseline", "external_macro_observation",
                  "macro_event", "entrada_reglamento", "entrada_registro", "entrada_resultado", "entrada_latido")
# Las rutas que leen cada una, segun una sonda por consulta de las 15 (independiente de dato_sintetico.MAPA).
_SENALES = {"/api/signals/ledger", "/api/signals/outcomes", "/api/signals/execution", "/api/signals/replay",
            "/api/signals/visibility"}
_SWING = {"/api/swing-score", "/api/external-macro"}
RUTAS_DE_TABLA = {
    "ohlcv": {"/api/level/breakout", "/api/entradas", *_SWING}, "funding_rate": {"/api/entradas"},
    "open_interest": _SWING, "futures_trades_realtime": _SWING, "spot_trades_agg": _SWING,
    "spot_trades_realtime": _SWING, "signal_observation": _SENALES,
    "signal_outcome": {"/api/signals/outcomes", "/api/signals/visibility"},
    "signal_execution_snapshot": {"/api/signals/execution"}, "signal_replay_frame": {"/api/signals/replay"},
    "signal_outcome_final_visibility": {"/api/signals/visibility"}, "scalp_signal_snapshot": {"/api/scalp/signals"},
    "daily_session_agg": {"/api/daily", "/api/macro-context", "/api/carry/matriz", *_SWING},
    "daily_verdict_snapshot": {"/api/verdicts"}, "daily_verdict_outcome": {"/api/verdicts"},
    "metric_baseline": {"/api/baselines"}, "external_macro_observation": {"/api/external-macro"},
    "macro_event": {"/api/external-macro"}, **dict.fromkeys(
        ("entrada_reglamento", "entrada_registro", "entrada_resultado", "entrada_latido"), {"/api/entradas"}),
}
MERCADO = {"ohlcv", "funding_rate", "open_interest", "futures_trades_realtime", "spot_trades_agg", "spot_trades_realtime"}
# R3 (c) · un mutante en la parte que lee UNA tabla: (ruta, cambio en app/). Sin esa tabla no mueve nada.
MUTANTES_TABLA = {
    "external_macro_observation": ("/api/external-macro", (
        "external_macro.py", '(observed, float(row["value"]), str(row["source"]), row.get("fetched_at"))',
        '(observed, float(row["value"]) * 1.01, str(row["source"]), row.get("fetched_at"))')),
    "entrada_registro": ("/api/entradas", MUTANTES_15["/api/entradas"][0]),
    "daily_verdict_outcome": ("/api/verdicts", MUTANTES_15["/api/verdicts"][0]),
}
# /api/ai/context con un reloj sin plantar, una edad y un id que cambian en cada corrida (lo que el reloj plantado no
# alcanza), y con un campo real cambiado. En app/rutas/operacion.py desde PR 27.
AI = "        return await build_ai_symbol_context(\n            conn, selected, profile=selected_profile, bucket_bps=bucket_bps\n        )\n"
AI_CON_RELOJES = ("rutas/operacion.py", AI, AI.replace("return await", "contexto = await") + (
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
        return real(url) or "el dato plantado de la prueba solo llena ohlcv, orderflow_celda y el sintetico"

    monkeypatch.setattr(cr, "sin_dato_declarada", declarada)


def _sin_dato(salida: str) -> set[str]:
    """Los caminos de las lineas «SIN DATO <url>: ...»."""
    return {re.split(r"[?:]", linea.split(" ", 3)[2])[0] for linea in salida.splitlines() if linea.startswith("SIN DATO ")}


def _resumen(salida: str) -> str:
    return next(linea for linea in salida.splitlines() if " URL pedidas, " in linea)


def _sinteticas(salida: str) -> dict[str, int]:
    """Las filas de cada «SINTETICO <tabla>: N filas sinteticas»."""
    return {m[1]: int(m[2]) for m in re.finditer(r"^SINTETICO (\w+): (\d+) filas sinteticas$", salida, re.M)}


def _tablas(salida: str) -> dict[str, dict[str, int]]:
    """Por ruta, las filas de cada tabla de «TABLAS <ruta>: tabla N, ...» (sin la marca de hueco)."""
    return {m[1]: {t.split()[0]: int(t.split()[1]) for t in m[2].split(", ")}
            for m in re.finditer(r"^TABLAS (\S+): (.*)$", salida, re.M)}


def _todas_con_filas(salida: str) -> dict[str, dict[str, int]]:
    """R3 (a): las 15 (y las 5 de PR 25) con su mapa y cada tabla suya (salvo las de hueco) con filas > 0."""
    tablas = _tablas(salida)
    assert set(tablas) == QUINCE | DE_PR25, sorted(set(tablas) ^ (QUINCE | DE_PR25))
    for ruta, filas in tablas.items():
        assert set(filas) == {t for t, rutas in cr.dato_sintetico.MAPA.items() if ruta in rutas}, (ruta, filas)
        assert all(n > 0 for t, n in filas.items() if t not in cr.dato_sintetico.HUECO), (ruta, filas)
    return tablas


def _bloques(salida: str, arbol: Path) -> dict[str, list[str]]:
    """Por URL, las lineas de campo de «DIFERENCIA [arbol] <url>»."""
    por_url = {}
    for m in re.finditer(rf"^DIFERENCIA \[{re.escape(str(arbol))}\] (\S+)\n((?:    .*\n)*)", salida, re.M):
        por_url[m[1]] = [x.strip() for x in m[2].splitlines()]
    return por_url


def _dia_del_motor(dsn: str) -> tuple:
    """La fecha del servidor (`current_date`) y la de las dos zonas que usa la app."""
    async def lee():
        c = await asyncpg.connect(dsn)
        try:
            return tuple(await c.fetchrow("SELECT current_date, (now() AT TIME ZONE 'UTC')::date,"
                                          " (now() AT TIME ZONE 'America/New_York')::date"))
        finally:
            await c.close()
    return asyncio.run(lee())


def _corre(args: list[str]) -> int:
    """`cr.main` con UN solo dia de principio a fin. La herramienta planta el reloj de Python y el now() de la base,
    pero `current_date` es una palabra de la gramatica de SQL y no se puede tapar: /api/carry/matriz (app/carry.py) la
    lee, y si el dia cambia entre sus dos lecturas sale «no estable» y se queda sin comparar. No se quita la ruta ni
    su campo: si el dia cambio mientras corria, se corre otra vez, entera, y solo cuenta esa. La segunda va sobre una copia
    de la base de antes de la primera, que ya planto en la suya el sintetico. Una vez y no mas: lo que siga
    moviendose con el dia quieto es un defecto y tiene que verse."""
    i = args.index("--dsn") + 1
    dsn = args[i]
    with _copia_de((dsn, urllib.parse.urlsplit(dsn).path.lstrip("/"))) as reserva:
        for base in (dsn, reserva):
            antes, salida = _dia_del_motor(dsn), io.StringIO()
            with redirect_stdout(salida):
                rc = cr.main([*args[:i], base, *args[i + 1:]])
            if base == reserva or _dia_del_motor(dsn) == antes:
                break
    print(salida.getvalue(), end="")
    return rc


def test_el_arbol_contra_si_mismo_con_dato(dsn, capsys, solo_cubiertas):
    """(b) main contra main: rc 0, con el reloj y la ventana sacados del dato y las rutas cubiertas CON dato.
    R2 (a): con el sintetico, las 15 CON dato, 0 sin juicio."""
    assert _corre([str(RAIZ), str(RAIZ), "--dsn", dsn]) == 0, capsys.readouterr().out
    salida = capsys.readouterr().out
    sys.stderr.write(salida)
    n = len(cr.urls_del_contrato(json.loads(cr.CONTRATO.read_text(encoding="utf-8")))[0])
    assert n >= 99, n
    assert f"RELOJ {RELOJ_DEL_DATO} (del dato)" in salida, salida
    assert (f"VENTANA orderflow_celda BTC {cr._iso(INICIO + timedelta(hours=1))} -"
            f" {cr._iso(INICIO + timedelta(hours=2))}: 300 filas; /api/orderflow/footprint") in salida, salida
    sin_dato = _sin_dato(salida)
    assert not CUBIERTAS & sin_dato, CUBIERTAS & sin_dato
    filas = _sinteticas(salida)
    assert set(filas) == set(cr.dato_sintetico.TABLAS) - {"ohlcv"} and min(filas.values()) > 0, filas
    assert "SINTETICO ohlcv: 720 velas 4hour sinteticas cerradas" in salida, salida  # sin velas de 4 h en el plantado
    _todas_con_filas(salida)
    assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida, salida
    resumen = _resumen(salida)
    assert re.search(rf"^{n} URL pedidas, {n} comparadas, \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no"
                     r" estables, 0 campos enmascarados en 0 URL, 3 rutas excluidas, 0 con diferencias;", resumen), resumen
    assert "500" not in resumen.split("estados de A ")[1], resumen
    assert "EXCLUIDA GET /metrics" not in salida  # D3: /metrics se compara


def test_siete_mutantes_de_dato_dan_rc_1(dsn, tmp_path, capsys):
    """(b) cada mutante de DATO, uno por clase, se caza con su ruta y su campo; ninguno se veia en la base vacia."""
    arboles = {clase: _arbol_plantado(tmp_path / clase, cambio) for clase, cambio in MUTANTES.items()}
    rc = _corre([str(RAIZ), *map(str, arboles.values()), "--dsn", dsn, "--solo", r"^/api/(ohlcv|orderflow/footprint)\?"])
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


def test_mover_una_ruta_a_un_apirouter_no_cambia_lo_que_responde(dsn, tmp_path, capsys):
    """(a) lo que haran PR 25-27, con dato: la ruta movida se sigue pidiendo y responde lo mismo (PR 25 ya movio
    /api/ohlcv: se planta /api/ai/context, que el dato plantado cubre)."""
    movido = _arbol_plantado(tmp_path, *MUEVE_UNA)
    assert _corre([str(RAIZ), str(movido), "--dsn", dsn, "--solo", r"^/api/ai/context\?"]) == 0, capsys.readouterr().out
    assert "1 URL pedidas, 1 comparadas, 1 con dato, 0 sin dato" in _resumen(capsys.readouterr().out)


def test_con_la_base_vacia_no_hay_verde(tmp_path, capsys):
    """D4: sin dato, el mutante de compra/venta no mueve nada; el comparador no lo da por bueno: SIN JUICIO, rc 3."""

    async def nada(_c):
        return None

    origen, nombre = _base("compara_vacia", nada)
    try:
        mutante = _arbol_plantado(tmp_path / "m", MUTANTES["compra_venta"])
        rc = _corre([str(RAIZ), str(mutante), "--dsn", _con_base(origen, nombre), "--solo", r"^/api/orderflow/footprint\?"])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    assert rc == 3, salida
    assert f"RELOJ {cr.RELOJ} (fijo: la base no tiene filas)" in salida, salida
    assert re.search(r"^SIN DATO /api/orderflow/footprint\?.*: igual que con la base vacia; SIN JUICIO", salida, re.M)
    assert re.search(r"^RC 3: sin juicio en 1 rutas: /api/orderflow/footprint\?", salida, re.M), salida
    assert f"ARBOL {mutante}: 0 URL con diferencias" in salida, salida


def test_el_dia_que_cambia_a_mitad_se_repite_una_vez_y_lo_inestable_se_ve(monkeypatch, capsys):
    """LR4 punto 1. Con el dia quieto, una vuelta; si cambia durante la vuelta, otra y solo sale esa; y nunca una
    tercera: lo que sigue inestable en la segunda llega a la prueba. La segunda, sobre la copia sin tocar."""
    @contextmanager
    def copia(_plantilla):
        yield "copia"

    monkeypatch.setattr(sys.modules[__name__], "_copia_de", copia)
    for dias, vueltas in ((["a", "a"], 1), (["a", "b", "b"], 2)):
        dias, corridas = iter(dias), []
        monkeypatch.setattr(sys.modules[__name__], "_dia_del_motor", lambda dsn, dias=dias: next(dias))

        def main(args, corridas=corridas):
            corridas.append(args)
            print(f"vuelta {len(corridas)}")
            return len(corridas)

        monkeypatch.setattr(cr, "main", main)
        assert _corre(["x", "--dsn", "d"]) == vueltas
        assert capsys.readouterr().out == f"vuelta {vueltas}\n"
        assert corridas == [["x", "--dsn", "d"], ["x", "--dsn", "copia"]][:vueltas] and next(dias, None) is None


def test_un_mutante_de_campo_en_cada_una_de_las_15(dsn, tmp_path, capsys):
    """R2 (b): con el dato sintetico, el mutante de cada una de las 15 sale con SU ruta y SU campo, uno a uno."""
    arboles = {camino: _arbol_plantado(tmp_path / f"m{i}", cambio)
               for i, (camino, (cambio, _)) in enumerate(sorted(MUTANTES_15.items()))}
    rc = _corre([str(RAIZ), *map(str, arboles.values()), "--dsn", dsn, "--solo", SOLO_QUINCE])
    salida = capsys.readouterr().out
    sys.stderr.write(salida)
    assert rc == 1, salida
    assert "SIN DATO" not in salida and ", 0 no estables," in _resumen(salida), salida
    assert "15 URL pedidas, 15 comparadas, 15 con dato, 0 sin dato" in _resumen(salida), _resumen(salida)
    for camino, arbol in arboles.items():
        bloques = {u.split("?")[0]: lineas for u, lineas in _bloques(salida, arbol).items()}
        assert camino in bloques, (camino, sorted(bloques))
        assert any(re.match(MUTANTES_15[camino][1], linea) for linea in bloques[camino]), (camino, bloques[camino][:5])


def test_sin_el_sintetico_de_una_tabla_no_hay_verde(tmp_path, capsys):
    """R2 (c): sin las filas de metric_baseline, /api/baselines compara vacio contra vacio: rc 3 con su nombre."""
    origen, nombre = _base("compara_sin", _planta)
    try:
        rc = _corre([str(RAIZ), str(RAIZ), "--dsn", _con_base(origen, nombre), "--solo", SOLO_QUINCE,
                      "--sin-sintetico", "metric_baseline"])
        salida = capsys.readouterr().out
    finally:
        asyncio.run(_borra(origen, nombre))
    assert rc == 3, salida
    assert "SINTETICO metric_baseline: no se planta (--sin-sintetico)" in salida, salida
    assert re.search(r"^SIN DATO /api/baselines\?symbol=BTCUSDT_PERP\.A: igual que con la base vacia; SIN JUICIO",
                     salida, re.M), salida
    assert ("RC 3: sin juicio en 1 rutas: /api/baselines?symbol=BTCUSDT_PERP.A (tabla vacia: metric_baseline)\n"
            in salida), salida
    assert "15 URL pedidas, 15 comparadas, 14 con dato, 1 sin dato (1 sin juicio)," in _resumen(salida), salida


async def _huellas(dsn: str) -> dict[str, str]:
    c = await asyncpg.connect(dsn)
    try:
        return {t: hashlib.sha256("\n".join(r[0] for r in await c.fetch(f"SELECT x::text FROM {t} x ORDER BY 1"))
                                  .encode()).hexdigest() for t in cr.dato_sintetico.TABLAS}
    finally:
        await c.close()


def test_el_sintetico_es_determinista(capsys):
    """R2 (d): dos bases con el mismo dato de partida acaban con las mismas filas (sha256 de un SELECT ordenado por
    tabla), y una segunda corrida sobre la misma base no planta otra vez ni cambia nada."""
    huellas, bases = [], [_base("compara_det", _planta) for _ in range(2)]
    try:
        for origen, nombre in [*bases, bases[0]]:
            assert _corre([str(RAIZ), str(RAIZ), "--dsn", _con_base(origen, nombre), "--solo", "^/api/symbols$"]) == 0
            huellas.append(asyncio.run(_huellas(_con_base(origen, nombre))))
        salida = capsys.readouterr().out
    finally:
        for origen, nombre in bases:
            asyncio.run(_borra(origen, nombre))
    assert huellas[0] == huellas[1] == huellas[2], huellas
    assert salida.count("SINTETICO signal_observation: 60 filas sinteticas") == 2, salida
    assert "SINTETICO signal_observation: ya tiene filas (signal_observation: 60); no se planta" in salida, salida
    assert "SINTETICO ohlcv: 0 velas 4hour sinteticas cerradas" in salida, salida


def test_ai_context_se_enmascara_por_campo(dsn, tmp_path, capsys):
    """(c) D5: los relojes de /api/ai/context se enmascaran campo a campo; un campo real cambiado sigue dando rc 1."""
    con_relojes = _arbol_plantado(tmp_path / "a", AI_CON_RELOJES)
    igual = _arbol_plantado(tmp_path / "b", AI_CON_RELOJES)
    campo_real = _arbol_plantado(tmp_path / "c", AI_CON_RELOJES, ("rutas/operacion.py", AI_CON_RELOJES[2],
                                                                   AI_CON_RELOJES[2].replace(*AI_CAMPO_REAL)))
    solo = ["--dsn", dsn, "--solo", r"^/api/ai/context\?"]
    assert _corre([str(con_relojes), str(igual), *solo]) == 0, capsys.readouterr().out
    salida = capsys.readouterr().out
    assert ("ENMASCARADO /api/ai/context?symbol=BTCUSDT_PERP.A: cuerpo.construccion.edad_s,"
            " cuerpo.construccion.peticion, cuerpo.construccion.reloj_ns\n") in salida, salida
    assert "SIN DATO" not in salida and "1 URL pedidas, 1 comparadas, 1 con dato," in _resumen(salida), salida

    assert _corre([str(con_relojes), str(campo_real), *solo]) == 1
    salida = capsys.readouterr().out
    assert ("DIFERENCIA /api/ai/context?symbol=BTCUSDT_PERP.A\n"
            '    cuerpo.asset: "BTC" -> "btc"\n') in salida, salida
    assert ", 1 con diferencias;" in _resumen(salida), salida


def test_ai_context_un_campo_enmascarado_que_desaparece_es_diferencia(dsn, tmp_path, capsys):
    """L53 (Z5-24), de punta a punta: B quita `edad_s`, que cambia en cada corrida de A. La mascara no lo tapa: rc 1."""
    con_relojes = _arbol_plantado(tmp_path / "a", AI_CON_RELOJES)
    sin_edad = _arbol_plantado(tmp_path / "b", (*AI_CON_RELOJES[:2], AI_CON_RELOJES[2].replace(
        ' "edad_s": __import__("time").monotonic(),', "")))
    assert _corre([str(con_relojes), str(sin_edad), "--dsn", dsn, "--solo", r"^/api/ai/context\?"]) == 1
    salida = capsys.readouterr().out
    assert ("DIFERENCIA /api/ai/context?symbol=BTCUSDT_PERP.A\n"
            "    cuerpo.construccion.edad_s: forma: falta en B\n") in salida, salida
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


def _dato(**cuerpo) -> dict:
    return {"/dato": {"estado": 200, "cabeceras": {"x-edad": "1"}, "cuerpo": cuerpo}}


@pytest.mark.parametrize(("b", "que"), [
    ({"precio": 100, "edad": 5}, None), ({"precio": 100, "edad": 6}, None), ({"precio": 100, "edad": 7000}, None),
    ({"precio": 100, "edad": None}, None),                       # el valor varia: lo tapa la mascara, sea cual sea
    ({"precio": 100}, ("cuerpo.edad", "forma: falta en B")),
    ({"precio": 100, "edad": 5, "edad_s": 5}, ("cuerpo.edad_s", "forma: sobra en B")),
    ({"precio": 100, "edad": {"s": 5}}, ("cuerpo.edad", 'forma: 5 -> {"s": 5}')),
    ({"precio": 100, "edad": [5]}, ("cuerpo.edad", "forma: 5 -> [5]")),
    ({"precio": 101, "edad": 6}, ("cuerpo.precio", "100 -> 101"))])
def test_la_mascara_tapa_el_valor_y_no_el_campo(b, que):
    """L53 (Z5-24): `edad` cambia entre dos lecturas de A y se enmascara; que B la quite sigue siendo una diferencia."""
    campos, no_estables = cr.mascara(cr.diferencias(_dato(precio=100, edad=5), _dato(precio=100, edad=6)))
    assert campos == {"/dato": {"cuerpo.edad"}} and no_estables == {}
    quedan = cr.enmascara(cr.diferencias(_dato(precio=100, edad=5), _dato(**b)), campos)
    assert quedan == ({"/dato": [que]} if que else {})


def test_un_campo_que_solo_tiene_una_de_las_dos_lecturas_de_a_no_se_enmascara():
    """Falta en una de las dos lecturas de A: no es un valor que varia, es NO ESTABLE (rc 1), en los dos sentidos."""
    con, sin = _dato(precio=100, edad=5), _dato(precio=100)
    for a1, a2, que in ((con, sin, "forma: falta en B"), (sin, con, "forma: sobra en B")):
        assert cr.mascara(cr.diferencias(a1, a2)) == ({}, {"/dato": [("cuerpo.edad", que)]})


def test_la_mascara_no_tapa_un_campo_que_falta_dentro_de_una_lista_ni_una_cabecera():
    a1, a2 = _dato(filas=[{"id": 1, "v": 1}, {"id": 2, "v": 1}]), _dato(filas=[{"id": 8, "v": 1}, {"id": 9, "v": 1}])
    a2["/dato"]["cabeceras"] = {"x-edad": "2"}
    campos, _ = cr.mascara(cr.diferencias(a1, a2))
    assert campos == {"/dato": {"cabeceras.x-edad", "cuerpo.filas[0].id", "cuerpo.filas[1].id"}}
    b = _dato(filas=[{"id": 3, "v": 1}, {"v": 1}])
    b["/dato"]["cabeceras"] = {}
    assert cr.enmascara(cr.diferencias(a1, b), campos) == {"/dato": [
        ("cabeceras.x-edad", "forma: falta en B"), ("cuerpo.filas[1].id", "forma: falta en B")]}


# ----------------------------------------------------------------- R3 · sin juicio por tabla

@pytest.fixture(scope="module")
def plantilla():
    """Una base con el dato plantado de la prueba y sin sintetico: cada prueba de R3 corre en una copia suya."""
    origen, nombre = _base("compara_tpl", _planta)
    try:
        yield origen, nombre
    finally:
        asyncio.run(_borra(origen, nombre))


@contextmanager
def _copia_de(plantilla):
    origen, tpl = plantilla
    nombre = f"compara_r3_{uuid.uuid4().hex[:10]}"
    asyncio.run(_copia(origen, tpl, nombre))
    try:
        yield _con_base(origen, nombre)
    finally:
        asyncio.run(_borra(origen, nombre))


def _solo(caminos) -> str:
    return "^(" + "|".join(re.escape(c) for c in sorted(caminos)) + r")(\?|$)"


def _marcadas(salida: str) -> dict[str, set[str]]:
    """Por ruta, las tablas de «SIN JUICIO <url>: tabla vacia: t1, t2 (...)»."""
    return {m[1].split("?")[0]: set(m[2].split(", "))
            for m in re.finditer(r"^SIN JUICIO (\S+): tabla vacia: ([\w, ]+) \(", salida, re.M)}


async def _vacia(dsn: str, tabla: str) -> None:
    """TRUNCATE de la tabla (y de sus hijas): las solo-anadir lo rechazan con un disparador, que se apaga mientras en
    toda tabla con disparadores propios (la cascada llega a hijas de fuera del mapa)."""
    c = await asyncpg.connect(dsn)
    try:
        async with c.transaction():
            con_disparador = [r[0] for r in await c.fetch(
                "SELECT DISTINCT t.tgrelid::regclass::text FROM pg_trigger t JOIN pg_class k ON k.oid = t.tgrelid"
                " WHERE NOT t.tgisinternal AND NOT k.relispartition ORDER BY 1")]
            for t in con_disparador:
                await c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
            await c.execute(f"TRUNCATE {tabla} CASCADE")
            for t in con_disparador:
                await c.execute(f"ALTER TABLE {t} ENABLE TRIGGER USER")
    finally:
        await c.close()


@pytest.mark.parametrize("modo", ["sin_sintetico", "vaciada_tras_plantar"])
@pytest.mark.parametrize("tabla", TABLAS_DE_DATO)
def test_cada_tabla_del_mapa_a_cero_da_sin_juicio(tabla, modo, plantilla, monkeypatch, capsys):
    """R3 (b): con UNA tabla del mapa a 0 (sin plantarla, o vaciada entre plantar y servir), sus rutas son SIN
    JUICIO con su nombre y rc 3, aunque su URL difiera de la base vacia por las otras tablas."""
    rutas = RUTAS_DE_TABLA[tabla]
    args = ["--solo", _solo(rutas)]
    if modo == "sin_sintetico":
        args += ["--sin-sintetico", tabla]
    else:
        real = cr.sintetico

        def planta_y_vacia(dsn, reloj, fuera):
            lineas = real(dsn, reloj, fuera)
            asyncio.run(_vacia(dsn, tabla))
            return lineas

        monkeypatch.setattr(cr, "sintetico", planta_y_vacia)
    with _copia_de(plantilla) as d:
        rc = _corre([str(RAIZ), str(RAIZ), "--dsn", d, *args])
    salida = capsys.readouterr().out
    assert rc == 3, salida
    if tabla == "ohlcv" and modo == "sin_sintetico":  # la plantilla trae velas de 1 min: solo faltan las de 4 h
        rutas = {"/api/level/breakout"}
    marcadas = {r for r, ts in _marcadas(salida).items() if tabla in ts}
    assert marcadas == rutas, (sorted(marcadas), sorted(rutas), salida)
    rc3 = next(x for x in salida.splitlines() if x.startswith("RC 3: sin juicio en "))
    for r in rutas:
        assert re.search(rf"{re.escape(r)}\S* \(tabla vacia: [\w, ]*\b{tabla}\b", rc3), (r, rc3)
    assert set(cr.dato_sintetico.MAPA[tabla]) == RUTAS_DE_TABLA[tabla] and tabla in cr.dato_sintetico.PLANTAS
    sys.stderr.write(f"R3 (b) {tabla} {modo}: rc {rc}; {rc3}\n")


@pytest.mark.parametrize("tabla", sorted(MUTANTES_TABLA))
def test_un_mutante_en_la_parte_que_lee_una_tabla(tabla, plantilla, tmp_path, capsys):
    """R3 (c): el mutante se caza con todo el sintetico (rc 1); sin su tabla no mueve nada y la red no da verde (rc 3,
    no 0)."""
    ruta, cambio = MUTANTES_TABLA[tabla]
    mutante = _arbol_plantado(tmp_path / "m", cambio)
    salidas = []
    for fuera in ([], ["--sin-sintetico", tabla]):
        with _copia_de(plantilla) as d:
            rc = _corre([str(RAIZ), str(mutante), "--dsn", d, "--solo", _solo({ruta}), *fuera])
            salidas.append((rc, capsys.readouterr().out))
    (rc, con), (rc_sin, sin) = salidas
    assert rc == 1 and f"ARBOL {mutante}: 1 URL con diferencias" in con, con
    assert re.search(rf"^DIFERENCIA {re.escape(ruta)}\S*$", con, re.M), con
    assert rc_sin == 3 and f"ARBOL {mutante}: 0 URL con diferencias" in sin, sin
    assert re.search(rf"^RC 3: sin juicio en 1 rutas: {re.escape(ruta)}\S* \(tabla vacia: [\w, ]*\b{tabla}\b", sin,
                     re.M), sin
    sys.stderr.write(f"R3 (c) {tabla}: con el sintetico rc {rc}; sin {tabla} rc {rc_sin}\n")


class _Sonda:
    """La conexion que la ruta recibe, con una sonda: cada consulta y las filas que devuelve."""

    def __init__(self, c: asyncpg.Connection):
        self.c, self.consultas = c, []

    async def _mide(self, metodo: str, sql: str, *args):
        r = await getattr(self.c, metodo)(sql, *args)
        filas = len(r) if metodo == "fetch" else r if metodo == "execute" else int(r is not None)
        self.consultas.append((" ".join(sql.split()), filas))
        return r

    async def fetch(self, sql, *args):
        return await self._mide("fetch", sql, *args)

    async def fetchrow(self, sql, *args):
        return await self._mide("fetchrow", sql, *args)

    async def fetchval(self, sql, *args):
        return await self._mide("fetchval", sql, *args)

    async def execute(self, sql, *args):
        return await self._mide("execute", sql, *args)


async def _sonda_entradas(dsn: str) -> tuple[list[tuple[str, int]], dict]:
    from app.entradas import ruta

    c = await asyncpg.connect(dsn)
    try:
        sonda = _Sonda(c)
        respuesta = await ruta.construir(sonda, lado="ambos", desde=None, hasta=None, version=None, symbol=None,
                                         limite=200, foto=False)
        return sonda.consultas, respuesta
    finally:
        await c.close()


def _entradas_con_filas(dsn: str) -> list[tuple[str, int]]:
    """R3 (d): /api/entradas (app/entradas/ruta.construir, lo que la ruta sirve) con el sintetico y el reloj de la
    corrida: CADA consulta devuelve filas, salvo la de huecos de data_gap (declarada: 0 es que no hay hueco), y no
    escribe nada (los FINALES ya estan guardados). Y lo que sirve recorre la rama de resultado, resolutor y barrido."""
    reloj = cr.ventanas_del_dato(dsn, None)[0]
    with cr.reloj_plantado(dsn, reloj):
        cr.sintetico(dsn, reloj, set())
        consultas, r = asyncio.run(_sonda_entradas(dsn))
    huecos = [q for q, _ in consultas if "FROM data_gap" in q]
    assert len(huecos) == 1, consultas
    assert [(q, n) for q, n in consultas if not n and q not in huecos] == [], consultas
    assert all(q.startswith(("SELECT", "WITH")) for q, _ in consultas), consultas
    for tabla in ("entrada_reglamento", "entrada_registro", "entrada_resultado", "entrada_latido", "ohlcv",
                  "funding_rate"):
        assert any(re.search(rf"\bFROM {tabla}\b", q) for q, _ in consultas), tabla
    largo = r["por_lado"]["largo"]
    assert [d["resultado"]["estado"] for d in largo["vivos"]["disparados"]] == ["abierto"], largo["vivos"]
    acabados = [d["resultado"] for d in largo["ventana"]["disparados"] if d["resultado"]["estado"] == "acabado"]
    assert [(x["salida"], x["firmeza"]) for x in acabados] == [("stop", "final")], acabados
    planes = r["resultados"]["barrido_emparejado"]["planes"]
    assert len(planes) == 1 and planes[0]["pareja"]["firmeza"] == "final", planes
    assert sum(c["resueltos"] for c in r["cuentas"]) == 1, r["cuentas"]
    assert {x["estado"] for x in r["reglamento"]["registro_en_base"]} == {"registrado", "OTRA HUELLA", "sin registrar"}
    assert r["papel"]["v2"]["operaciones"], r["papel"]
    sys.stderr.write("".join(f"R3 (d) {n} filas: {q[:110]}\n" for q, n in consultas))
    return consultas


def test_entradas_cada_consulta_devuelve_filas(plantilla):
    """R3 (d) con el dato de la prueba; con la muestra, en test_con_la_muestra_de_mercado."""
    with _copia_de(plantilla) as d:
        assert len(_entradas_con_filas(d)) == 16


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
        rc = _corre([str(RAIZ), str(RAIZ), "--dsn", _con_base(origen, nombre)])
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
        assert re.search(r", \d+ con dato, \d+ sin dato \(0 sin juicio\), 0 no estables,", _resumen(salida)), salida
        # R2 (a): las 15 que leen tablas que la muestra no trae, CON dato (el sintetico) y con sus filas
        assert not QUINCE & sin, sorted(QUINCE & sin)
        filas = _sinteticas(salida)
        assert set(filas) == set(cr.dato_sintetico.TABLAS) - MERCADO and min(filas.values()) > 0, filas
        assert re.search(r"^SINTETICO ohlcv: [1-9]\d* velas 4hour sinteticas cerradas", salida, re.M), salida
        tablas = _todas_con_filas(salida)  # R3 (a): las 15 con cada tabla de su mapa con filas
        sys.stderr.write("".join(f"R3 (a) {r}: {f}\n" for r, f in sorted(tablas.items())))
        assert "RC 0: todas comparadas con dato (salvo SIN_DATO) y sin diferencias\n" in salida, salida
        assert re.search(r"^VENTANA libro_foto BTC .*: [1-9]\d* filas; /api/libro/fotos, /api/libro/mapa$", salida, re.M)
        assert len(_entradas_con_filas(_con_base(origen, nombre))) == 16  # R3 (d) con la muestra
    finally:
        asyncio.run(_borra(origen, nombre))
