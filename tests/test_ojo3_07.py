"""OJO3-07 · Una respuesta que se salta cubos QUE YA TENEMOS abre un hueco «la fuente no lo publica» y lo archiva. La respuesta siguiente, entera,
no lo quita (solo se recupera lo «unresolved»): con la tabla completa, las cifras de 24 h se quedan sin dato y el hueco sigue declarado."""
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
from app.data_gaps import declared_gap_windows

DENSAS = ("open-interest-history", "funding-rate-history")


@pytest.mark.parametrize("donde", ["en_medio", "al_final"])
async def test_un_salto_de_la_respuesta_no_borra_lo_guardado(donde, monkeypatch) -> None:
    """Tres pasadas: entera, con un salto de una hora, y entera otra vez. `al_final` (control): lo saltado son los cubos mas nuevos."""
    arregla(monkeypatch)
    ahora = en_punto()
    fin = ahora - (2 * HORA if donde == "en_medio" else 0 * HORA)
    ini = fin - HORA

    def salta(endpoint, r):
        if endpoint in DENSAS:
            for s in r:
                r[s] = [f for f in r[s] if not ini.timestamp() <= f["t"] < fin.timestamp()]
        return r
    async with mercado(*TABLAS) as conn:
        await siembra_velas(conn, ahora - 26 * HORA, ahora + 2 * M5)
        for fuente, cuando in ((Proveedor(), ahora - M5), (Proveedor(cambia=salta), ahora), (Proveedor(), ahora + M5)):
            await ingest.ingest_metrics_cycle(Pool(conn), fuente, AJUSTES, now_utc=cuando + M5 / 15)
        hasta = ahora + M5
        for tabla in ("open_interest", "funding_rate"):
            assert await conn.fetchval(f"SELECT count(*) FROM {tabla} WHERE symbol=$1 AND ts >= $2 AND ts < $3",  # noqa: S608
                                       BTC, hasta - 24 * HORA, hasta) == 288, "la tabla esta entera"
        foto = await conn.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)
        huecos = await declared_gap_windows(conn, feed="funding_rate", exchanges=["binance"], market="perpetual", symbol=BTC,
                                            start=hasta - 24 * HORA, end=hasta)
        estado = await conn.fetchval("SELECT status FROM pipeline_heartbeat WHERE service='ingest:metrics_5m'")
        assert (foto["fr_avg"], foto["oi_chg_24h_pct"], huecos) == (1e6, 0, []), (
            f"288 de 288 cubos guardados y la ultima respuesta entera (latido {estado}), pero fr_avg={foto['fr_avg']}, "
            f"oi_chg_24h_pct={foto['oi_chg_24h_pct']} y se declara un hueco {huecos[0]['status']} de {huecos[0]['start'][11:16]} a "
            f"{huecos[0]['end'][11:16]}: «{huecos[0]['reason'][:90]}»")
