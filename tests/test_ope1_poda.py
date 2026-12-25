"""OPE1-N1 (segunda red) · la poda diaria no se lleva de golpe mas fechas de las que explica el paso del tiempo.

apply_retention, el ciclo y la orden de acortar, contra Postgres de verdad en un esquema propio. El reloj es una funcion now() delante
de la de Postgres: corre una hora por pasada sin tocar las filas."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import daily_agg as D
from app.datos import (
    funding_rate,
    liquidations,
    long_short_ratio,
    metrics_snapshot,
    ohlcv,
    oi_bybit,
    open_interest,
    predicted_funding_rate,
    spot_trades_agg,
)

ESQUEMA = (Path(__file__).resolve().parents[1] / "sql/schema.sql").read_text(encoding="utf-8")
DIA, HORA = timedelta(days=1), timedelta(hours=1)
S = "BTCUSDT_PERP.A"
OHLC = ("open_interest", "oi_bybit", "funding_rate", "predicted_funding_rate")
HARD = (*OHLC, "liquidations", "long_short_ratio", "spot_trades_agg")
SUYA = {"open_interest": "oi", "oi_bybit": "oi", "funding_rate": "fr", "predicted_funding_rate": "pfr"}


@pytest.fixture(scope="module", autouse=True)
def _hoy():
    """La hora de las pruebas, leida al empezarlas y no al importar el fichero (tests/test_reloj_al_importar.py)."""
    global HOY
    HOY = datetime.now(UTC).replace(minute=20, second=0, microsecond=0)


@pytest.fixture
async def base():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    esquema = f"ope1_{uuid.uuid4().hex}"
    c = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    await c.execute(f'CREATE SCHEMA "{esquema}"')
    try:
        await c.execute(f'SET search_path TO "{esquema}", public')
        await c.execute(ESQUEMA)
        await c.execute(f'''CREATE TABLE "{esquema}".el_reloj(t timestamptz NOT NULL); INSERT INTO el_reloj VALUES (pg_catalog.now());
            CREATE FUNCTION "{esquema}".now() RETURNS timestamptz LANGUAGE sql STABLE AS 'SELECT t FROM "{esquema}".el_reloj';''')
        await c.execute(f'SET search_path TO "{esquema}", pg_catalog, public')
        yield c
    finally:
        await c.execute(f'RESET search_path; DROP SCHEMA "{esquema}" CASCADE')
        await c.close()


async def a_las(c, t: datetime) -> None:
    await c.execute("UPDATE el_reloj SET t = $1", t)


async def siembra(c, desde: datetime, hasta: datetime, paso: timedelta = HORA) -> None:
    """Una fila cada `paso` en cada tabla que poda apply_retention (y en la vela diaria, que no se poda nunca)."""
    serie = "generate_series($1::timestamptz, $2::timestamptz, $3::interval) ts"
    for iv in ("1min", "5min", "4hour", "daily"):
        await c.execute(f"INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) SELECT ts,'{S}','{iv}',1,1,1,1,2,1,2,1 FROM {serie} ON CONFLICT DO NOTHING",
                        desde, hasta, paso)
    for t, p in SUYA.items():
        await c.execute(f"INSERT INTO {t}(ts,symbol,interval,{p}_open,{p}_high,{p}_low,{p}_close) SELECT ts,'{S}','5min',1,1,1,1 FROM {serie} ON CONFLICT DO NOTHING", desde, hasta, paso)
    await c.execute(f"INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) SELECT ts,'{S}','5min',1,2 FROM {serie} ON CONFLICT DO NOTHING", desde, hasta, paso)
    await c.execute(f"INSERT INTO long_short_ratio(ts,symbol,interval,long_pct,short_pct,ratio) SELECT ts,'{S}','5min',60,40,1.5 FROM {serie} ON CONFLICT DO NOTHING", desde, hasta, paso)
    await c.execute("INSERT INTO spot_trades_agg(ts,symbol,exchange,venue_count,interval,buy_vol_usd,sell_vol_usd,inst_buy_usd,inst_sell_usd,mid_buy_usd,"
                    f"mid_sell_usd,retail_buy_usd,retail_sell_usd,trade_count,covered_seconds) SELECT ts,'BTC','binance',1,'1min',1,1,0,0,0,0,1,1,2,60 FROM {serie} ON CONFLICT DO NOTHING",
                    desde, hasta, paso)
    await c.execute(f"INSERT INTO metrics_snapshot(ts,symbol,whale_label,regime_label,price_dir_1h) SELECT ts,'{S}','x','y',0 FROM {serie} ON CONFLICT DO NOTHING", desde, hasta, paso)


async def queda(c) -> dict[str, tuple[int, datetime | None]]:
    sale = {}
    for iv in ("1min", "5min", "4hour", "daily"):
        sale[f"ohlcv {iv}"] = tuple(await c.fetchrow("SELECT count(*), min(ts) FROM ohlcv WHERE interval=$1", iv))
    for t in (*HARD, "metrics_snapshot"):
        sale[t] = tuple(await c.fetchrow(f"SELECT count(*), min(ts) FROM {t}"))
    return sale


async def como_la_base(c, hard: int, htf: int, snap: int) -> None:
    """Los mismos DELETE que habia, sin mirar nada antes: lo que hacia el arbol de antes."""
    await ohlcv.retencion(c, hard, htf)
    for m in (open_interest, oi_bybit, funding_rate, predicted_funding_rate, liquidations, long_short_ratio, spot_trades_agg):
        await m.retencion(c, hard)
    await metrics_snapshot.retencion(c, snap)


async def pasa(c, hard: int, htf: int = 1500, snap: int = 90, diario: int = 0) -> str:
    return await D.retencion_o_aplazar(c, hard, htf, snap, 2, diario)


@pytest.mark.parametrize("hard,htf,snap", [(14, 30, 14), (90, 90, 30), (365, 400, 90)])
async def test_diez_dias_seguidos_se_poda_lo_mismo_que_antes(base, hard, htf, snap):
    """Diferencial: cada hora de diez dias, con las tablas llenas hasta el borde, quedan las filas que dejaban los DELETE solos."""
    for dias in (hard, htf, snap):
        await siembra(base, HOY - dias * DIA - 3 * DIA + timedelta(minutes=dias % 7), HOY - dias * DIA + 11 * DIA, timedelta(hours=3))
    await a_las(base, HOY)
    await como_la_base(base, hard, htf, snap)  # al dia, como esta produccion
    for n in range(1, 241):
        await a_las(base, HOY + n * HORA)
        tr = base.transaction()
        await tr.start()
        await como_la_base(base, hard, htf, snap)
        antes = await queda(base)
        await tr.rollback()
        assert await pasa(base, hard, htf, snap) == "aplicada", n
        assert await queda(base) == antes, n


@pytest.mark.parametrize("a_las_h", [0, 13, 23])
@pytest.mark.parametrize("hard", [14, 90, 365])
async def test_la_maquina_apagada_cinco_dias_se_pone_al_dia_sola(base, hard, a_las_h):
    """La peor hora: cinco dias y las dos horas que tarda la primera pasada con poda tocan hasta siete fechas."""
    t0 = HOY.replace(hour=a_las_h, minute=59)
    await siembra(base, t0 - hard * DIA, t0 - hard * DIA + 8 * DIA)
    await a_las(base, t0 + 5 * DIA + 2 * HORA)
    assert await pasa(base, hard, snap=hard) == "aplicada"
    assert (await queda(base))["ohlcv 1min"][1] >= t0 + 5 * DIA + 2 * HORA - hard * DIA


@pytest.mark.parametrize("fechas,sale", [(6, "aplicada"), (7, "aplicada"), (8, "parada:")])
async def test_el_borde_exacto_son_siete_fechas_con_filas(base, fechas, sale):
    ini = (HOY - 100 * DIA).replace(hour=0, minute=0)
    await siembra(base, ini, ini + fechas * DIA - timedelta(minutes=1), timedelta(hours=6))
    await a_las(base, HOY)
    antes = await queda(base)
    assert (await pasa(base, 90)).startswith(sale)
    ahora = await queda(base)
    assert (ahora == antes) == (sale == "parada:") and ahora["ohlcv daily"] == antes["ohlcv daily"]


@pytest.mark.parametrize("de,a", [(365, 14), (90, 14), (365, 90), (30, 14)])
async def test_una_retencion_acortada_no_borra_nada_de_ninguna_tabla(base, de, a):
    await siembra(base, HOY - de * DIA + HORA, HOY, DIA)
    await base.execute("SELECT ensure_temporal_partitions($1::timestamptz, 0, 0)", HOY - 5 * DIA)
    await a_las(base, HOY)
    antes = await queda(base)
    particiones = await base.fetchval("SELECT count(*) FROM pg_inherits WHERE inhparent = 'spot_trades_realtime'::regclass")
    for _ in range(2):  # y sigue parada en la pasada siguiente
        dice = await pasa(base, a, snap=730)
        assert dice.startswith("parada:") and f"HARD_DATA_RETENTION_DAYS:{a}" in dice and f"{HOY - de * DIA + HORA:%F}" in dice, dice
        assert await queda(base) == antes
        assert await base.fetchval("SELECT count(*) FROM pg_inherits WHERE inhparent = 'spot_trades_realtime'::regclass") == particiones
    assert await pasa(base, de, snap=730) == "aplicada"  # devuelta a su sitio, sigue como si nada
    assert await queda(base) == antes


@pytest.mark.parametrize("tabla,ajuste", [("ohlcv 5min", "HTF_DATA_RETENTION_DAYS"), ("ohlcv 4hour", "HTF_DATA_RETENTION_DAYS"),
                                          *((t, "HARD_DATA_RETENTION_DAYS") for t in ("ohlcv 1min", *HARD)),
                                          ("metrics_snapshot", "SNAPSHOT_RETENTION_DAYS")])
async def test_basta_una_tabla_y_dice_su_ajuste(base, tabla, ajuste):
    await siembra(base, HOY - 60 * DIA, HOY, DIA)
    nombre, _, iv = tabla.partition(" ")
    for t in {"ohlcv", *HARD, "metrics_snapshot"} - {nombre}:
        await base.execute(f"DELETE FROM {t}")
    if iv:
        await base.execute("DELETE FROM ohlcv WHERE interval <> $1", iv)
    await a_las(base, HOY)
    dice = await pasa(base, 30, 30, 30)
    assert dice.startswith("parada:") and ajuste in dice and "en 1 tablas" in dice and (await queda(base))[tabla][0] == 61


async def test_las_sesiones_diarias_cuentan_si_tienen_retencion(base):
    await a_las(base, HOY)
    hoy = datetime.now(UTC).date()
    for tabla in ("daily_session_agg", "daily_verdict"):
        await base.execute(f"INSERT INTO {tabla}(symbol, session_date) SELECT $1, d::date FROM generate_series($2::date - 40, $2::date, interval '1 day') d", S, hoy)
    assert await pasa(base, 14, diario=0) == "aplicada" and await base.fetchval("SELECT count(*) FROM daily_session_agg") == 41
    assert "DAILY_SESSION_RETENTION_DAYS:20" in await pasa(base, 14, diario=20) and await base.fetchval("SELECT count(*) FROM daily_session_agg") == 41
    assert await pasa(base, 14, diario=34) == "aplicada" and await base.fetchval("SELECT count(*) FROM daily_session_agg") == 35


async def test_unas_filas_sueltas_de_hace_anos_no_paran_la_poda(base):
    for anos in (3, 5, 9):
        await siembra(base, HOY - anos * 365 * DIA, HOY - anos * 365 * DIA)
    await siembra(base, HOY - 14 * DIA - HORA, HOY - 14 * DIA + HORA)
    await a_las(base, HOY)
    assert await pasa(base, 14) == "aplicada" and (await queda(base))["open_interest"][0] == 2


class _Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class _Cliente:
    async def history(self, *_a, **_k):
        return {}


async def test_el_latido_lo_dice_en_degraded_y_vuelve_solo(base, monkeypatch):
    await siembra(base, HOY - 60 * DIA, HOY - DIA, DIA)
    await a_las(base, datetime.now(UTC))
    antes = await queda(base)
    ajustes = D.get_settings()
    for dias, estado, dice in ((14, "degraded", "retencion=parada: mas de 7 fechas de golpe"), (365, "ok", "retencion=aplicada")):
        monkeypatch.setattr(ajustes, "HARD_DATA_RETENTION_DAYS", dias)
        monkeypatch.setattr(ajustes, "SNAPSHOT_RETENTION_DAYS", 90)
        await D.cycle(_Pool(base), _Cliente(), None)
        latido = await base.fetchrow("SELECT status, detail FROM pipeline_heartbeat WHERE service='daily'")
        assert latido["status"] == estado and dice in latido["detail"] and len(latido["detail"]) <= 500, latido
        assert {k: v for k, v in (await queda(base)).items() if k != "ohlcv 5min"} == {k: v for k, v in antes.items() if k != "ohlcv 5min"}


# ---------------------------------------------------------------------------------------------- quien la acorta a proposito
@pytest.fixture
async def acorta(base, monkeypatch):
    esquema = await base.fetchval("SELECT current_schemas(false)")
    dsn = os.environ["TEST_DATABASE_URL"]
    con = f"{dsn}{'&' if '?' in dsn else '?'}options=-csearch_path%3D{esquema[0]}%2Cpg_catalog%2Cpublic"

    class Ajustes:
        pg_dsn, HARD_DATA_RETENTION_DAYS, HTF_DATA_RETENTION_DAYS, SNAPSHOT_RETENTION_DAYS = con, 14, 1500, 90
        REALTIME_RETENTION_HOURS, DAILY_SESSION_RETENTION_DAYS = 2, 0
    monkeypatch.setattr(D, "get_settings", lambda: Ajustes)
    await siembra(base, HOY - 60 * DIA, HOY - DIA, DIA)
    await a_las(base, HOY)
    return Ajustes


async def test_la_orden_de_acortar_mira_y_solo_con_escribe_borra(base, acorta, capsys):
    antes = await queda(base)
    assert await D.acorta_retencion(False) == 0
    dice = capsys.readouterr().out
    assert await queda(base) == antes and f"ohlcv 1min: 46 fechas con filas, desde {HOY - 60 * DIA:%F %H:%MZ}, fuera de HARD_DATA_RETENTION_DAYS=14" in dice
    assert "no se ha borrado nada" in dice
    assert await D.acorta_retencion(True) == 0
    ahora = await queda(base)
    assert ahora["ohlcv 1min"][0] == 14 and ahora["ohlcv 5min"] == antes["ohlcv 5min"] and await pasa(base, 14) == "aplicada"


async def test_con_daily_en_marcha_no_borra(base, acorta, capsys):
    antes = await queda(base)
    suyo = await D.acquire_service_lock(acorta, "daily")
    try:
        assert await D.acorta_retencion(True) == 1 and "paralo antes" in capsys.readouterr().out and await queda(base) == antes
    finally:
        await suyo.close()
