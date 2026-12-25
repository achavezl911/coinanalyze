"""ING-1 · diez ciclos seguidos con el proveedor averiado al azar acaban igual que con el proveedor sano.

Los dos ciclos de verdad (velas y metricas), el cliente de verdad y PostgreSQL de verdad; solo el transporte es un doble (ing1_fuente.py). En
cada pasada cada una de las siete respuestas viene entera, tarde, a trozos, vacia, con 500, con 429 o cortada sin contestar, una vez, dos o
hasta agotar los cinco intentos. Despues, una pasada entera. Las tablas tienen que ser las mismas y no puede quedar ni un hueco abierto."""
from __future__ import annotations

import os
import random
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from comun_ojo3 import AJUSTES, HORA, M5, TABLAS, Pool, arregla, en_punto, mercado
from ing1_fuente import METRICAS, SERIES, TABLA, Averia, Fuente, cliente

from app import ingest
from app.data_gaps import BLOQUEA_SQL

SEMILLAS = int(os.environ.get("ING1_SEMILLAS", "10"))
DESDE = int(os.environ.get("ING1_DESDE", "0"))
PASADAS = 10
MIN = timedelta(minutes=1)
GUARDADAS = ("ohlcv", *TABLA.values())


async def _pasada(conn, c, cuando) -> list[str]:
    """Los dos ciclos de esa hora; devuelve los que acabaron en error."""
    mal = []
    async with c:
        for nombre, ciclo, tras in (("ohlcv", ingest.ingest_ohlcv_cycle, 5), ("metricas", ingest.ingest_metrics_cycle, 15)):
            try:
                await ciclo(Pool(conn), c, AJUSTES, now_utc=cuando + tras * MIN / 60)
            except Exception as exc:  # el error del ciclo: run_aligned_feed lo apunta y sigue
                assert type(exc).__name__ in ("CoinalyzeError", "RemoteProtocolError"), repr(exc)
                mal.append(nombre)
    return mal


async def _acaba(conn, ahora) -> dict[str, list]:
    """Lo que queda: cada tabla, y la foto que se publica con ella."""
    await conn.execute("UPDATE pipeline_heartbeat SET updated_at=$1", ahora + MIN)
    await PUBLICA(conn, None, AJUSTES.SYMBOLS, now_utc=ahora + MIN, price_cutoff=ahora, metrics_cutoff=ahora)
    sale = {t: [tuple(f) for f in await conn.fetch(f"SELECT * FROM {t} ORDER BY symbol, interval, ts")] for t in GUARDADAS}  # noqa: S608
    sale["foto"] = [tuple(f.values())[1:] for f in await conn.fetch("SELECT * FROM metrics_snapshot ORDER BY symbol")]
    sale["certificado"] = [tuple(f) for f in await conn.fetch(
        "SELECT status, detail FROM pipeline_heartbeat WHERE service='ingest:liquidations_history'")]
    return sale


PUBLICA = ingest.publish_snapshot


@asynccontextmanager
async def _mundo(monkeypatch, fuente: Fuente):
    """Todo en marcha una hora antes, y guardado aparte para volver a empezar cada semilla por el mismo sitio."""
    arregla(monkeypatch)

    async def sin_foto(*_a, **_k):  # solo se compara la ultima
        return None
    monkeypatch.setattr(ingest, "publish_snapshot", sin_foto)
    ahora = en_punto()
    antes = ahora - PASADAS * M5 - M5
    async with mercado(*TABLAS) as conn:
        await fuente.siembra_directo(conn, ahora - 75 * HORA, ahora)
        await conn.executemany(
            "INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES($1,$2,'1min',$3,$4,$5,$6,$7,$8,$9,$10)",
            [(antes - 26 * HORA + k * MIN, s, *(f[c] for c in ("o", "h", "l", "c", "v", "bv", "tx", "btx"))) for s in AJUSTES.SYMBOLS
             for k in range(26 * 60) if (f := fuente.filas("ohlcv", s, int((antes - 26 * HORA + k * MIN).timestamp())))])
        await ingest.rollup_ohlcv_5m(conn, AJUSTES.SYMBOLS, int((antes - 26 * HORA).timestamp()), int(antes.timestamp()) - 1)
        assert await _pasada(conn, cliente(fuente), antes) == []
        for t in (*GUARDADAS, "pipeline_heartbeat"):
            await conn.execute(f"CREATE TEMP TABLE de_{t} AS SELECT * FROM {t}")  # noqa: S608

        async def empieza() -> None:
            await conn.execute(f"TRUNCATE {', '.join((*GUARDADAS, 'pipeline_heartbeat', 'data_gap', 'metrics_snapshot'))}")
            for t in GUARDADAS:
                cols = await conn.fetchval(
                    "SELECT string_agg(quote_ident(attname), ',' ORDER BY attnum) FROM pg_attribute WHERE attrelid=$1::regclass"
                    " AND attnum>0 AND NOT attisdropped AND attgenerated=''", t)
                await conn.execute(f"INSERT INTO {t}({cols}) SELECT {cols} FROM de_{t}")  # noqa: S608
        yield conn, ahora, empieza


@pytest.mark.parametrize("trozo", range(2))
async def test_diez_ciclos_averiados_acaban_como_el_proveedor_sano(monkeypatch, trozo) -> None:
    fuente = Fuente(trozo)
    async with _mundo(monkeypatch, fuente) as (conn, ahora, empieza):
        horas = [ahora - (PASADAS - k) * M5 for k in range(PASADAS)]
        await empieza()
        for h in (*horas, ahora):
            assert await _pasada(conn, cliente(fuente), h) == []
        sano = await _acaba(conn, ahora)
        assert [f[0] for f in sano["certificado"]] == ["ok"] and all(f[1] is not None and f[2] is not None for f in sano["foto"])
        assert await conn.fetchval("SELECT count(*) FROM data_gap") == 0, "con el proveedor sano no se declara nada"
        errores = declarados = 0
        for semilla in range(DESDE + trozo, DESDE + SEMILLAS, 2):
            azar = random.Random(semilla)
            await empieza()
            seguidas = 0
            for h in horas:
                averias = {s: Averia.al_azar(azar, h, 60 if s == "ohlcv" else 300) for s in SERIES if azar.random() < 0.5}
                # las velas se vuelven a pedir 40 min (OHLCV_1M_REFRESH_LOOKBACK_SECONDS): lo de antes lo trae recupera_huecos, no el ciclo
                seguidas = seguidas + 1 if "ohlcv" in averias else 0
                if seguidas > 5:
                    seguidas = averias.pop("ohlcv") and 0
                errores += len(await _pasada(conn, cliente(fuente, averias), h))
            declarados += await conn.fetchval("SELECT count(*) FROM data_gap")
            assert await _pasada(conn, cliente(fuente), ahora) == [], semilla
            queda = await _acaba(conn, ahora)
            for t in sano:
                assert queda[t] == sano[t], (semilla, t)
            abiertos = await conn.fetch(
                f"SELECT feed, exchange, symbol, start_ts, end_ts, status, detection_reason FROM data_gap WHERE {BLOQUEA_SQL}")  # noqa: S608
            assert abiertos == [], (semilla, [tuple(f) for f in abiertos[:5]])
        assert errores and declarados, "si nada falla ni se declara, la prueba no prueba nada"


@pytest.mark.parametrize("modo", ["500", "429", "corta"])
@pytest.mark.parametrize("rota", METRICAS)
async def test_una_serie_rota_no_toca_las_otras_cinco(monkeypatch, rota, modo) -> None:
    """Media hora con UNA de las seis sin contestar: las otras, enteras; la suya, declarada; el ciclo, en error."""
    fuente = Fuente()
    async with _mundo(monkeypatch, fuente) as (conn, ahora, empieza):
        await empieza()
        for k in range(6, 0, -1):
            assert await _pasada(conn, cliente(fuente, {rota: Averia(modo)}), ahora - k * M5) == ["metricas"]
        fin = ahora - M5
        faltan = {}
        for serie, tabla in TABLA.items():
            hay = {tuple(f) for f in await conn.fetch(f"SELECT symbol, ts FROM {tabla} WHERE ts >= $1", fin - 24 * HORA)}  # noqa: S608
            debe = {(s, fin - n * M5) for s in AJUSTES.SYMBOLS for n in range(1, 289)
                    if fuente.filas(serie, s, int((fin - n * M5).timestamp()))}
            faltan[serie] = len(debe - hay)
        assert {s for s, n in faltan.items() if n} == {rota}, faltan
        huecos = {(f["feed"], f["exchange"]) for f in await conn.fetch(f"SELECT feed, exchange FROM data_gap WHERE {BLOQUEA_SQL}")}  # noqa: S608
        suyo = {"oi": {("open_interest_5min", "binance")}, "oi_bybit": {("open_interest_5min", "bybit")},
                "funding": {("funding_rate", "binance")}, "predicted": {("predicted_funding_rate", "binance")},
                "long_short": {("long_short_ratio", "binance")}, "liquidations": set()}[rota]
        assert huecos == suyo
