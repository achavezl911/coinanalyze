"""PAN-2, auditoria · el regimen 3 sigue votando con el interes abierto en DOLARES, y nadie puede leerlo como si fueran monedas.

metrics_snapshot.oi_chg_24h_pct va en monedas desde PAN-2 y el score que se guarda a su lado no. K59 rehacia el score con esa columna: en
produccion habria salido rojo en todas las fotos. Aqui el precio sube un 5 % en 24 h y se cierra un 1 % de los contratos, las fotos las
calcula y escribe el programa y el check corre tal cual con su SQL. Las paginas y el prompt dicen la unidad del voto."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from banco_checks import ROOT, SQL_DE_VERDAD, arnes, corre, esquema
from test_hal3_k59_cobertura import K59, SIMBOLO, SOBRADO, _cinta

from app import metrics
from app.analysis_prompt import ANALYSIS_PROMPT

TABLAS = ("spot_trades_agg", "metrics_snapshot", "data_gap", "open_interest", "ohlcv", "funding_rate", "liquidations")
CINCO = timedelta(minutes=5)
UNIDAD = "en dólares, incluye el precio"


async def _mercado(con) -> None:
    """26 h: el precio de 60.000 a 63.000 y los contratos de 100.000 a 99.000 en las ultimas 24 h, linea recta."""
    precio = "(60000 * (1 + 0.05 * (1 - extract(epoch FROM now() - t) / 86400)))"
    contratos = "(100000 * (1 - 0.01 * (1 - extract(epoch FROM now() - t) / 86400)))"
    for simbolo in SIMBOLO.values():
        for intervalo, paso in (("1min", 1), ("5min", 5)):
            await con.execute(
                f"INSERT INTO ohlcv(symbol,interval,ts,open,high,low,close,volume,buy_volume,tx,btx) SELECT $1, '{intervalo}', t, p, p, p, p,"
                f" 10, 6, 10, 6 FROM (SELECT t, {precio} AS p FROM generate_series(date_bin('5 minutes', now(), 'epoch') - interval '26 hours',"
                f" now(), interval '{paso} minutes') t) v", simbolo)
        await con.execute(
            "INSERT INTO open_interest(symbol,interval,ts,oi_open,oi_high,oi_low,oi_close) SELECT $1, '5min', t, u, u, u, u FROM (SELECT t,"
            f" {precio} * {contratos} AS u FROM generate_series(date_bin('5 minutes', now(), 'epoch') - interval '26 hours',"
            " now() - interval '5 minutes', interval '5 minutes') t) v", simbolo)
        await con.execute(
            "INSERT INTO funding_rate(symbol,interval,ts,fr_open,fr_high,fr_low,fr_close) SELECT $1, '5min', t, 0.01, 0.01, 0.01, 0.01 "
            "FROM generate_series(now() - interval '26 hours', now(), interval '5 minutes') t", simbolo)


async def _k59(tmp_path, monkeypatch, *, antes=None, despues=None, atras=timedelta(0)):
    async def sin_huecos(*_a, **_k):
        return set()

    async def oidas(*_a, **_k):
        ahora = datetime.now(UTC)
        return SimpleNamespace(source_start_at=ahora - timedelta(days=3), source_cutoff_at=ahora)

    monkeypatch.setattr(metrics, "blocking_requirement_keys", sin_huecos)
    monkeypatch.setattr(metrics, "liquidation_history_observation", oidas)
    arnes(tmp_path, SQL_DE_VERDAD)
    async with esquema(*TABLAS) as (con, dsn):
        for base, importe in SOBRADO.items():
            await _cinta(con, base, importe)
        await _mercado(con)
        if antes:
            await antes(con)
        ahora = datetime.now(UTC)
        for hace in (24, 17, 9, 2):
            t = ahora - timedelta(minutes=hace)
            corte = t.replace(minute=t.minute // 5 * 5, second=0, microsecond=0) - atras
            for base, simbolo in SIMBOLO.items():
                foto = await metrics.compute_snapshot(con, simbolo, base, t, metrics_cutoff=corte)
                await metrics.insert_snapshot(con, foto)
                await con.execute("UPDATE metrics_snapshot SET ts=$1 WHERE ts > $2 AND symbol=$3", t, ahora, simbolo)
        if despues:
            await despues(con)
        fotos = await con.fetch("SELECT * FROM metrics_snapshot ORDER BY ts")
        return *corre(tmp_path, K59, dsn=dsn), fotos


def _verde(rc, sale, fotos) -> None:
    assert all(f["regime_score"] is not None for f in fotos) and len(fotos) == 12
    assert rc == 0 and "12 replicados desde sus cinco entradas" in sale, sale


async def test_k59_rehace_el_score_con_dolares_aunque_la_foto_guarde_monedas(tmp_path, monkeypatch):
    rc, sale, fotos = await _k59(tmp_path, monkeypatch)
    assert all(f["oi_chg_24h_pct"] == pytest.approx(-1.0, abs=0.02) for f in fotos)  # monedas: se cerro un 1 %
    _verde(rc, sale, fotos)


async def test_k59_en_los_segundos_en_que_la_foto_se_corta_una_barra_antes(tmp_path, monkeypatch):
    """certified_metrics_cutoff: hasta que llega el certificado de liquidaciones, la foto se corta 5 min antes."""
    _verde(*await _k59(tmp_path, monkeypatch, atras=CINCO))


async def test_k59_con_el_interes_abierto_veinte_minutos_tarde(tmp_path, monkeypatch):
    """OJO3-01: con la ultima barra a mas de 15 min la foto va sin interes abierto y sin regimen, como con el hueco declarado; antes daba
    por actual esa barra. Las de hace 24 y 17 min aun la tenian a tiempo, y K59 rehace los doce, los seis sin score tambien."""
    async def tarde(con):
        await con.execute("DELETE FROM open_interest WHERE ts > now() - interval '25 minutes'")

    rc, sale, fotos = await _k59(tmp_path, monkeypatch, antes=tarde)
    assert [(f["regime_score"] is None, f["oi"] is None) for f in fotos] == [(False, False)] * 6 + [(True, True)] * 6
    assert rc == 0 and "12 replicados desde sus cinco entradas" in sale, sale


async def test_k59_sin_el_precio_de_la_barra_la_foto_no_trae_cambio_y_el_score_se_rehace(tmp_path, monkeypatch):
    async def sin_precio(con):
        await con.execute("DELETE FROM ohlcv WHERE interval='5min' AND ts > now() - interval '1 hour'")

    rc, sale, fotos = await _k59(tmp_path, monkeypatch, antes=sin_precio)
    assert {f["oi_chg_24h_pct"] for f in fotos} == {None}
    _verde(rc, sale, fotos)


async def test_k59_es_rojo_si_el_regimen_pasa_a_monedas_sin_subir_su_version(tmp_path, monkeypatch):
    async def en_monedas(con):
        for f in await con.fetch("SELECT * FROM metrics_snapshot"):
            await con.execute("UPDATE metrics_snapshot SET regime_score=$1 WHERE symbol=$2 AND ts=$3",
                              metrics.compute_regime(dict(f))[0], f["symbol"], f["ts"])

    rc, sale, _ = await _k59(tmp_path, monkeypatch, despues=en_monedas)
    assert rc == 1 and "12 de 12 scores NO se replican desde sus cinco entradas" in sale, sale


async def test_k59_no_acepta_la_barra_de_al_lado(tmp_path, monkeypatch):
    """Con la foto cortada en su hora no hay duda de cual es la barra de 24 h antes: un score con la anterior es rojo."""
    async def corrida(con):
        for f in await con.fetch("SELECT m.*, (m.oi / o.oi_close - 1) * 100 AS usd FROM metrics_snapshot m JOIN open_interest o ON o.symbol=m.symbol"
                                 " AND o.interval='5min' AND o.ts = m.metrics_cutoff_at - interval '24 hours 5 minutes'"):
            await con.execute("UPDATE metrics_snapshot SET regime_score=$1 WHERE symbol=$2 AND ts=$3",
                              metrics.compute_regime({**dict(f), "oi_chg_24h_pct": f["usd"]})[0], f["symbol"], f["ts"])

    rc, sale, _ = await _k59(tmp_path, monkeypatch, despues=corrida)
    assert rc == 1 and "12 de 12 scores NO se replican" in sale, sale


def test_donde_se_pinta_o_se_explica_el_regimen_se_dice_que_va_en_dolares():
    indice = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
    panel = indice[indice.index('class="panel replay-panel"'):]
    assert "<th>Régimen</th>" in panel and UNIDAD in panel[:panel.index("</article>")]
    manual = (ROOT / "static" / "manual.html").read_text(encoding="utf-8")
    assert UNIDAD in manual[manual.index('id="9-regime-score-y-etiqueta"'):manual.index('id="10-historico-diario-y-diff-acumulado"')]
    guia = (ROOT / "docs" / "MANUAL_INTERPRETACION.md").read_text(encoding="utf-8")
    assert UNIDAD in re.sub(r"\s+", " ", guia[guia.index("### 9. Regime score"):guia.index("### 10.")])
    assert "snapshot.regime_score y snapshot.regime_label" in ANALYSIS_PROMPT and "en dolares, incluye el precio" in ANALYSIS_PROMPT
