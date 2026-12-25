"""OJO3-01 · Un endpoint del proveedor que falla tumba el ciclo ANTES de mirar la cadencia: lo que falta no se declara en data_gap, y la
foto que publica el OTRO ciclo da por actual lo ultimo que haya, de cualquier edad."""
from __future__ import annotations

import pytest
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
from app.coinalyze import CoinalyzeError

SEIS_H = 6 * HORA


def _cambia(desde):
    """La fuente: desde `desde`, el funding pasa de 0,01 a 0,05 y el precio de 100 a 90 con veinte veces el volumen."""
    t0 = desde.timestamp()

    def cambia(endpoint, r):
        for filas in r.values():
            for f in filas:
                if endpoint == "funding-rate-history":
                    f.update(dict.fromkeys("ohlc", 0.05 if f["t"] >= t0 else 0.01))
                elif endpoint == "ohlcv-history" and f["t"] >= t0:
                    f.update(dict.fromkeys("ohlc", 90.0), v=200.0, bv=20.0)
        return r
    return cambia


async def _mundo(conn, monkeypatch, corte):
    """Todo en marcha hasta `corte`: los dos ciclos, con el proveedor entero."""
    arregla(monkeypatch)
    await siembra_velas(conn, corte - 26 * HORA, corte)
    await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(cambia=_cambia(corte)), AJUSTES, now_utc=corte + 20 * (M5 / 300))


async def _foto(conn):
    return await conn.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)


async def _huecos(conn, feed, exchange="binance"):
    return await conn.fetchval("SELECT count(*) FROM data_gap WHERE feed=$1 AND exchange=$2 AND symbol=$3", feed, exchange, BTC)


@pytest.mark.parametrize("como", ["roto", "roto_el_suyo", "corto"])
async def test_el_oi_de_hace_seis_horas_no_se_publica_como_el_de_ahora(como, monkeypatch) -> None:
    """`corto` (control): el proveedor contesta sin las ultimas seis horas. `roto`: solo long/short da 500 durante esas seis horas.

    ING-1: la prueba de la revision daba por hecho en `roto` que el OI se quedaba en la barra de hace seis horas, que es el fallo. Curado,
    las cinco series que contestan se guardan: la foto trae las de ahora. `roto_el_suyo`: el que da 500 es el OI, y con el la financiacion."""
    ahora = en_punto()
    async with mercado(*TABLAS) as conn:
        await _mundo(conn, monkeypatch, ahora - SEIS_H)
        await siembra_velas(conn, ahora - SEIS_H, ahora)  # las velas han seguido llegando
        if como != "corto":
            rotos = ["long-short-ratio-history"] if como == "roto" else ["open-interest-history", "funding-rate-history"]
            for k in range(6 * 12 + 1):
                with pytest.raises(CoinalyzeError):
                    await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(rotos=rotos, cambia=_cambia(ahora - SEIS_H)), AJUSTES,
                                                      now_utc=ahora - SEIS_H + k * M5 + M5 / 15)
        else:
            corto = {"open-interest-history": ahora - SEIS_H, "funding-rate-history": ahora - SEIS_H}
            await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(hasta=corto), AJUSTES, now_utc=ahora + M5 / 15)
        await ingest.ingest_ohlcv_cycle(Pool(conn), Proveedor(), AJUSTES, now_utc=ahora + M5 / 60)
        foto, oi_ts = await _foto(conn), await conn.fetchval("SELECT max(ts) FROM open_interest WHERE symbol=$1", BTC)
        if como == "roto":
            assert ahora - oi_ts == M5, "la respuesta entera del OI se guarda aunque falle otra serie"
            assert foto["oi"] == 1e6 and foto["fr_avg"] == pytest.approx(0.02), (foto["oi"], foto["fr_avg"])
            assert await _huecos(conn, "open_interest_5min") == 0 and await _huecos(conn, "long_short_ratio") > 0
            return
        assert ahora - oi_ts == SEIS_H + M5, "la ultima barra guardada es de hace seis horas"
        assert foto["oi"] is None and foto["fr_avg"] is None, (
            f"publica oi={foto['oi']:.0f} de hace seis horas y fr_avg={foto['fr_avg']:.4f} (la media de 24 h de la fuente es 0.0200) con regimen "
            f"«{foto['regime_label']}»; data_gap tiene {await _huecos(conn, 'open_interest_5min')} filas de OI y "
            f"{await _huecos(conn, 'funding_rate')} de funding")


@pytest.mark.parametrize("como", ["roto", "corto"])
async def test_el_precio_de_hace_40_minutos_no_se_publica_como_el_de_ahora(como, monkeypatch) -> None:
    """Lo mismo al reves: solo ohlcv-history da 500 y el ciclo de metricas publica la foto."""
    ahora = en_punto()
    antes = ahora - 8 * M5
    async with mercado(*TABLAS) as conn:
        await _mundo(conn, monkeypatch, antes)
        if como == "roto":
            for k in range(41):
                with pytest.raises(CoinalyzeError):
                    await ingest.ingest_ohlcv_cycle(Pool(conn), Proveedor(rotos=["ohlcv-history"]), AJUSTES,
                                                    now_utc=antes + k * M5 / 5 + M5 / 60)
        else:
            await ingest.ingest_ohlcv_cycle(Pool(conn), Proveedor(hasta={"ohlcv-history": antes}), AJUSTES, now_utc=ahora + M5 / 60)
        await ingest.ingest_metrics_cycle(Pool(conn), Proveedor(), AJUSTES, now_utc=ahora + M5 / 15)
        foto = await _foto(conn)
        ultima = await conn.fetchval("SELECT max(ts) FROM ohlcv WHERE symbol=$1 AND interval='1min'", BTC)
        assert ahora - ultima == 8 * M5 + M5 / 5
        assert foto["price"] is None and foto["vol_24h"] is None, (
            f"publica price={foto['price']} (en la fuente, 90) y vol_24h={foto['vol_24h']:.0f} (en la fuente, 2120000) 40 min despues de la "
            f"ultima vela; data_gap tiene {await _huecos(conn, 'ohlcv_1min')} filas de ese hueco")
