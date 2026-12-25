"""OJO3-02 · El barrido de liquidaciones se certifica «complete_observation» aunque el proveedor no haya traido ni una fila de las ultimas
horas: el MISMO ciclo dice en su latido que las liquidaciones no llegan y publica la suma de 24 h y el cero de la serie como medidos."""
from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
import test_l34_series as l34
from comun_ojo3 import (
    AJUSTES,
    BTC,
    HORA,
    M5,
    TABLAS,
    Pool,
    Proveedor,
    arregla,
    en_punto,
    mercado,
    siembra_velas,
)

from app import ingest
from app.coinalyze import Historial
from app.rutas import series


@pytest.mark.parametrize("como", ["calla", "sin_simbolo"])
async def test_seis_horas_sin_liquidaciones_no_son_un_cero_medido(como, monkeypatch) -> None:
    """`calla`: devuelve los simbolos con lo de hace mas de 6 h. `sin_simbolo` (control): no los devuelve; ahi si se cierra."""
    arregla(monkeypatch)
    ahora = en_punto()  # la ultima pasada va con la hora de verdad: el certificado lleva la de la base y con otra no se lee

    def vacia(endpoint, r):
        return Historial() if endpoint == "liquidation-history" else r
    async with mercado(*TABLAS, "daily_session_agg") as conn:
        await siembra_velas(conn, ahora - 26 * HORA, ahora)
        await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(), AJUSTES, now_utc=ahora - 6 * HORA + M5 / 15)
        fuente = Proveedor(hasta={"liquidation-history": ahora - 6 * HORA}) if como == "calla" else Proveedor(cambia=vacia)
        await ingest.ingest_metrics_cycle(Pool(conn), fuente, AJUSTES, now_utc=datetime.now(UTC))
        latidos = {f["service"]: f for f in await conn.fetch("SELECT * FROM pipeline_heartbeat")}
        assert latidos["ingest:metrics_5m"]["status"] == "degraded"
        if como == "calla":
            assert "alarma=liquidations@binance BTC faltan los 72 ultimos" in latidos["ingest:metrics_5m"]["detail"]
        foto = await conn.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)
        r = await series.liquidation_series(l34.peticion(conn), l34.ACTIVO, "1hour", 24)
        cert = latidos["ingest:liquidations_history"]
        assert cert["status"] != "ok" and foto["long_liq_24h"] is None, (
            f"certificado {cert['status']}/{json.loads(cert['detail'])['reason']}; long_liq_24h={foto['long_liq_24h']:.0f} (la fuente tiene "
            f"288000); /api/liquidations status={r['data_gaps']['status']} con {len(r['rows'])} velas y as_of={r['data_gaps']['as_of'][11:16]} "
            f"a las {ahora:%H:%M}, cubos que dice que faltan: {r['data_gaps']['undeclared_buckets']}")


@pytest.mark.parametrize("donde", ["en_medio", "al_final"])
async def test_seis_horas_que_no_vinieron_las_dice_alguien(donde, monkeypatch) -> None:
    """Las mismas 72 filas que faltan a los tres activos. `al_final` (control): el latido las dice. `en_medio`: el proveedor ha vuelto, no las
    trae, y ningun latido ni hueco lo dice, con nuestro directo lleno de liquidaciones de Binance en esas horas."""
    arregla(monkeypatch)
    ahora = en_punto()
    fin = ahora - (3 * HORA if donde == "en_medio" else 0 * HORA)
    ini = fin - 6 * HORA

    def sin_seis_horas(endpoint, r):
        if endpoint == "liquidation-history":
            for s in r:
                r[s] = [f for f in r[s] if not ini.timestamp() <= f["t"] < fin.timestamp()]
        return r
    async with mercado(*TABLAS, "daily_session_agg") as conn:
        await siembra_velas(conn, ahora - 26 * HORA, ahora)
        await conn.execute(
            "INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)"
            " SELECT g, $3, 'binance', 'long', 1000, 100, 10, 'e' || g FROM"
            " generate_series($1::timestamptz, $2::timestamptz - interval '5 minutes', interval '5 minutes') g", ini, fin, BTC)
        await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(), AJUSTES, now_utc=ini + M5 / 15)
        await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(cambia=sin_seis_horas), AJUSTES, now_utc=datetime.now(UTC))
        estados = dict(await conn.fetch("SELECT service, status FROM pipeline_heartbeat WHERE service LIKE 'ingest:%'"))
        foto = await conn.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)
        directo = await conn.fetchval("SELECT sum(notional_usd) FROM liquidations_realtime WHERE symbol=$1", BTC)
        huecos = await conn.fetchval("SELECT count(*) FROM data_gap WHERE feed LIKE 'liquidations%'")
        assert "degraded" in estados.values(), (
            f"latidos {estados}, huecos {huecos}; long_liq_24h={foto['long_liq_24h']:.0f} (la fuente tiene 288000) y el directo de binance "
            f"guarda {directo:.0f} USD en esas seis horas")
