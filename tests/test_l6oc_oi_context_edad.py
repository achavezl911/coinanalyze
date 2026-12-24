"""L6-OC · /api/oi-context: las cifras "de ahora" llevan tope de edad por pata.

oi_context ancla cada ventana en la ULTIMA barra de cada pata y busca la referencia exactamente
``sec`` antes (eso ya era correcto). Lo que faltaba es la edad de esa ultima barra: con el
proveedor parado 14 h (12-18) y un par contiguo dentro de las 25 h consultadas, la ruta
publicaba un cambio de "5m" de hace 14 h, y lo mismo oi_total_usd, percentile_1y, zscore_1y y
by_venue. La pata de Bybit era ``ORDER BY ts DESC LIMIT 1`` sin cota ninguna.

La regla (la misma de L6 en _oi_change_pct): edad = fin - ts, con ts el inicio del bucket y fin
el ultimo minuto cerrado; la pata es fresca si edad <= tope (el borde, incluido).
  · OI (Binance) y Bybit: OI_CADENCE + OI_HOLGURA = 900 s.
  · precio (ohlcv 1min): PRICE_CADENCE + PRECIO_HOLGURA = 180 s (L6-OC-R1; con 240 s se colaban dos
    pasadas perdidas y la regla es aguantar UNA).
Pata vieja -> todo lo que depende de ella es None (nunca la cifra vieja ni 0); el total y el
reparto de dos venues piden las DOS patas de OI frescas. ``freshness`` dice por que.

Solo importa lo que ya existia en main para que, en la base, cada prueba caiga por su aserto.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import asyncpg
import pytest

from app import scalp_logic
from app.cutoffs import ClosedCutoff
from app.db import INGEST_COMPONENT_MAX_AGES
from app.scalp_logic import _OI_WINDOWS, OI_CADENCE, OI_HOLGURA, PRICE_CADENCE, oi_context

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_SQL = (ROOT / "sql/schema.sql").read_text(encoding="utf-8")
SIMBOLO = "BTCUSDT_PERP.A"
# El reloj plantado: fin = align_down(ahora, 1 min) = 16:00:00 justo.
AHORA = datetime(2026, 9, 1, 16, 0, 30, tzinfo=UTC)
FIN = datetime(2026, 9, 1, 16, 0, tzinfo=UTC)
M = timedelta(minutes=1)
TOPE_OI_S = 900.0
TOPE_PX_S = 180.0
VALOR_OI, VALOR_BY, VALOR_PX = 6_000_000_000.0, 4_000_000_000.0, 50_000.0
# Las cifras de la ventana; las del nivel de arriba que salen de la pata de OI; las de by_venue.
CIFRAS_OI = ("oi_total_usd", "percentile_1y", "zscore_1y")
DOS_VENUES = ("two_venue_total_usd", "bybit_share_of_two_venues_pct")


def _dsn() -> str:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    return dsn


class _Reloj(datetime):
    instante = AHORA

    @classmethod
    def now(cls, tz=None):
        return cls.instante.astimezone(tz) if tz else cls.instante.replace(tzinfo=None)


@pytest.fixture
async def conn(monkeypatch):
    monkeypatch.setattr(scalp_logic, "datetime", _Reloj)
    nombre = f"l6oc_{uuid.uuid4().hex}"
    c = await asyncpg.connect(_dsn())
    await c.execute(f'CREATE SCHEMA "{nombre}"')
    await c.execute(f'SET search_path TO "{nombre}", public')
    await c.execute("SET TIME ZONE 'UTC'")
    await c.execute(SCHEMA_SQL)
    try:
        yield c
    finally:
        await c.execute("SET search_path TO public")
        await c.execute(f'DROP SCHEMA IF EXISTS "{nombre}" CASCADE')
        await c.close()


async def _oi(c, ultima: datetime, n: int, tabla: str = "open_interest", base: float = VALOR_OI) -> None:
    """n barras de 5 min hacia atras desde ``ultima``; la k-esima vale base - 1e6*k (cada una distinta)."""
    await c.executemany(
        f"INSERT INTO {tabla}(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close) "
        "VALUES ($1, $2, '5min', $3, $3, $3, $3)",
        [(ultima - k * OI_CADENCE, SIMBOLO, base - 1e6 * k) for k in range(n)],
    )
    if tabla == "open_interest":  # PAN-2: con el precio de cada barra, siempre el mismo: el % en monedas es el de antes
        await c.executemany(
            "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
            "VALUES ($1, $2, '5min', 100, 100, 100, 100, 1, 0.5, 1, 0)",
            [(ultima - k * OI_CADENCE, SIMBOLO) for k in range(n)],
        )


async def _px(c, ultima: datetime, n: int, base: float = VALOR_PX) -> None:
    await c.executemany(
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
        "VALUES ($1, $2, '1min', $3, $3, $3, $3, 1, 0.5, 1, 0)",
        [(ultima - k * PRICE_CADENCE, SIMBOLO, base - 3.0 * k) for k in range(n)],
    )


async def _diario(c) -> None:
    """30 sesiones: percentile_1y y zscore_1y tienen muestra (>= 20) y salen con cifra."""
    await c.executemany(
        "INSERT INTO daily_session_agg(session_date, symbol, cvd_spot_usd, cvd_fut_usd, inst_delta_usd, "
        "price_open, price_close, oi_open, oi_close) VALUES ($1, $2, 0, 0, 0, 1, 1, $3, $3)",
        [(date(2026, 8, 31) - timedelta(days=k), SIMBOLO, 5.5e9 + 2e7 * k) for k in range(30)],
    )


async def _siembra(c, *, oi: datetime, px: datetime, by: datetime | None, n_oi=300, n_px=1450) -> dict:
    await _oi(c, oi, n_oi)
    await _px(c, px, n_px)
    if by is not None:
        await _oi(c, by, n_oi, "oi_bybit", VALOR_BY)
    await _diario(c)
    salida = await oi_context(c, SIMBOLO)
    assert salida["available"] is True
    return salida


def _fr(salida: dict) -> dict:
    """El bloque de razones; en main no existe y la prueba cae aqui por su aserto, no por KeyError."""
    assert set(salida.get("freshness") or ()) == {"oi", "price", "bybit"}, sorted(salida)
    return salida["freshness"]


def _canonico(salida: dict) -> str:
    return json.dumps({k: v for k, v in salida.items() if k != "freshness"}, sort_keys=True, separators=(",", ":"))


def test_tope_del_precio_es_cadencia_mas_holgura():
    assert getattr(scalp_logic, "PRECIO_HOLGURA", None) == timedelta(minutes=2)
    # El mismo limite que el latido de la ingesta de 1 min: si uno se mueve, el otro se decide a la vez.
    assert (PRICE_CADENCE + scalp_logic.PRECIO_HOLGURA).total_seconds() == TOPE_PX_S == INGEST_COMPONENT_MAX_AGES["ohlcv_1m"]
    assert (OI_CADENCE + OI_HOLGURA).total_seconds() == TOPE_OI_S


# (a) OI parado 14 h, con un par contiguo dentro de las 25 h: nada de la pata de OI sale con cifra.
async def test_a_oi_de_hace_14_horas_no_es_de_ahora(conn) -> None:
    ultima = FIN - timedelta(hours=14)
    s = await _siembra(conn, oi=ultima, px=FIN - M, by=FIN - 10 * M, n_oi=100)
    for lab, _ in _OI_WINDOWS:
        w = s["windows"][lab]
        assert w["oi_change_pct"] is None, (lab, w)
        assert w["oi_reference_ts"] is None, (lab, w)
        assert w["quadrant"] is None, (lab, w)
        assert w["price_change_pct"] is not None, (lab, w)  # la pata de precio esta fresca
    for k in CIFRAS_OI:
        assert s[k] is None, (k, s[k])
    bv = s["by_venue"]
    assert bv["binance_oi_usd"] is None and all(bv[k] is None for k in DOS_VENUES), bv
    assert bv["bybit_oi_usd"] == VALOR_BY  # la de Bybit es de hace 10 min: esa si vale
    assert s["oi_latest_ts"] == ultima.isoformat()  # el ancla se sigue publicando
    assert _fr(s)["oi"] == {
        "latest_ts": ultima.isoformat(), "age_seconds": 14 * 3600.0, "max_age_seconds": TOPE_OI_S, "fresh": False,
    }
    assert _fr(s)["price"]["fresh"] is True and _fr(s)["bybit"]["fresh"] is True


# Huella de la salida (sin `freshness`) sobre la siembra de (b). Era la de main aa328505, 6b6c14da...; PAN-2 la cambia a proposito y solo
# en la pata de precio, que ahora acaba donde la barra de OI y no 5 min despues. El OI, con el precio de las barras quieto, sale igual.
HUELLA_B = "d4083c77fe7eb6c15752633aeb11589c51fe3d399efb18e95f2db4b8d05c0545"


# (b) Retraso normal (OI y Bybit 10 min, precio 1 min): las mismas cifras que hoy, byte a byte.
async def test_b_retraso_normal_da_las_cifras_de_hoy(conn) -> None:
    s = await _siembra(conn, oi=FIN - 10 * M, px=FIN - M, by=FIN - 10 * M)
    huella = hashlib.sha256(_canonico(s).encode()).hexdigest()
    assert huella == HUELLA_B, (huella, _canonico(s))
    w = s["windows"]
    assert w["5m"]["oi_change_pct"] == round((VALOR_OI / (VALOR_OI - 1e6) - 1) * 100, 3)
    assert w["24h"]["price_change_pct"] == round(((VALOR_PX - 15.0) / (VALOR_PX - 15.0 - 3.0 * 1440) - 1) * 100, 3)
    assert s["by_venue"]["two_venue_total_usd"] == VALOR_OI + VALOR_BY
    assert s["by_venue"]["bybit_share_of_two_venues_pct"] == 40.0
    assert _fr(s) == {
        "oi": {"latest_ts": (FIN - 10 * M).isoformat(), "age_seconds": 600.0, "max_age_seconds": TOPE_OI_S, "fresh": True},
        "price": {"latest_ts": (FIN - M).isoformat(), "age_seconds": 60.0, "max_age_seconds": TOPE_PX_S, "fresh": True},
        "bybit": {"latest_ts": (FIN - 10 * M).isoformat(), "age_seconds": 600.0, "max_age_seconds": TOPE_OI_S, "fresh": True},
    }


# (c) El borde: edad == tope es FRESCA (<=, como `ts >= corte - tope` de _oi_change_pct); un segundo mas, vieja.
@pytest.mark.parametrize("pata", ["oi", "price", "bybit"])
@pytest.mark.parametrize("mas", [0, 1])
async def test_c_borde_del_tope(conn, pata, mas) -> None:
    tope = TOPE_PX_S if pata == "price" else TOPE_OI_S
    borde = FIN - timedelta(seconds=tope + mas)
    s = await _siembra(
        conn, oi=borde if pata == "oi" else FIN - 10 * M, px=borde if pata == "price" else FIN - M,
        by=borde if pata == "bybit" else FIN - 10 * M,
    )
    fresca = mas == 0
    cifra = {
        "oi": s["windows"]["5m"]["oi_change_pct"],
        "price": s["windows"]["5m"]["price_change_pct"],
        "bybit": s["by_venue"]["bybit_oi_usd"],
    }[pata]
    assert (cifra is not None) is fresca, (pata, mas, cifra)
    assert (s["by_venue"]["two_venue_total_usd"] is not None) is (fresca or pata == "price"), s["by_venue"]
    assert _fr(s)[pata] == {
        "latest_ts": borde.isoformat(), "age_seconds": tope + mas, "max_age_seconds": tope, "fresh": fresca,
    }


# (d) Bybit de hace dos dias, Binance fresco: Binance sale; total y reparto de dos venues, None.
async def test_d_bybit_viejo_no_suma_con_binance_de_ahora(conn) -> None:
    s = await _siembra(conn, oi=FIN - 10 * M, px=FIN - M, by=FIN - timedelta(days=2))
    bv = s["by_venue"]
    assert bv["binance_oi_usd"] == VALOR_OI and s["oi_total_usd"] == VALOR_OI, bv
    assert bv["bybit_oi_usd"] is None, bv
    for k in DOS_VENUES:
        assert bv[k] is None, (k, bv)
    assert s["windows"]["5m"]["oi_change_pct"] is not None
    assert _fr(s)["bybit"]["fresh"] is False
    assert _fr(s)["bybit"]["age_seconds"] == 2 * 86400.0


# Sin una sola fila de Bybit, el total de "dos venues" tampoco es el de Binance solo.
async def test_d_sin_bybit_no_hay_total_de_dos_venues(conn) -> None:
    s = await _siembra(conn, oi=FIN - 10 * M, px=FIN - M, by=None)
    assert s["by_venue"]["binance_oi_usd"] == VALOR_OI
    assert all(s["by_venue"][k] is None for k in (*DOS_VENUES, "bybit_oi_usd")), s["by_venue"]
    assert _fr(s)["bybit"] == {"latest_ts": None, "age_seconds": None, "max_age_seconds": TOPE_OI_S, "fresh": False}


# (e) Precio parado 14 h, OI fresco: price_change_pct y quadrant None; oi_change_pct sale.
async def test_e_precio_viejo_oi_fresco(conn) -> None:
    s = await _siembra(conn, oi=FIN - 10 * M, px=FIN - timedelta(hours=14), by=FIN - 10 * M, n_px=600)
    for lab, _ in _OI_WINDOWS:
        w = s["windows"][lab]
        assert w["price_change_pct"] is None and w["price_reference_ts"] is None, (lab, w)
        assert w["quadrant"] is None, (lab, w)
    assert s["windows"]["5m"]["oi_change_pct"] is not None
    assert all(s[k] is not None for k in CIFRAS_OI)
    assert _fr(s)["price"]["fresh"] is False and _fr(s)["price"]["age_seconds"] == 14 * 3600.0


# (f) Sin mirar al futuro: una barra con ts >= fin no se usa en ninguna de las tres patas.
async def test_f_nada_con_ts_igual_o_posterior_a_fin(conn) -> None:
    for tabla in ("open_interest", "oi_bybit"):
        await conn.executemany(
            f"INSERT INTO {tabla}(ts, symbol, interval, oi_open, oi_high, oi_low, oi_close) "
            "VALUES ($1, $2, '5min', 1, 1, 1, 1)",
            [(FIN, SIMBOLO), (FIN + OI_CADENCE, SIMBOLO)],
        )
    await conn.executemany(
        "INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) "
        "VALUES ($1, $2, '1min', 1, 1, 1, 1, 1, 0.5, 1, 0)",
        [(FIN, SIMBOLO), (FIN + M, SIMBOLO)],
    )
    s = await _siembra(conn, oi=FIN - 10 * M, px=FIN - M, by=FIN - 10 * M)
    assert s["by_venue"]["bybit_oi_usd"] == VALOR_BY, s["by_venue"]
    assert s["by_venue"]["binance_oi_usd"] == VALOR_OI
    assert s["oi_latest_ts"] == (FIN - 10 * M).isoformat() and s["price_latest_ts"] == (FIN - 6 * M).isoformat()  # PAN-2: donde acaba la barra de OI
    assert all(datetime.fromisoformat(p["latest_ts"]) < FIN for p in _fr(s).values())


# (g) Las pasadas de ohlcv_1m, una a una. La ingesta corre a :05 y escribe la ultima vela cerrada; la lectura es a
# 16:00:03, justo ANTES de la pasada de su minuto: la edad mayor que da cada numero de pasadas perdidas.
async def test_g_una_pasada_perdida_se_aguanta_y_dos_no(conn, monkeypatch) -> None:
    monkeypatch.setattr(_Reloj, "instante", FIN + timedelta(seconds=3))

    def vela_de_la_pasada(perdidas: int) -> datetime:
        pasada = FIN - M + timedelta(seconds=5) - perdidas * M
        return datetime.fromtimestamp(ClosedCutoff.at(pasada, 60).boundary_ts, UTC) - PRICE_CADENCE

    def pata_oi(s: dict) -> dict:
        ventanas = {lab: (w["oi_change_pct"], w["oi_reference_ts"]) for lab, w in s["windows"].items()}
        cifras = {"ventanas": ventanas, "by_venue": s["by_venue"], **{k: s[k] for k in CIFRAS_OI}}
        assert all(None not in v for v in ventanas.values()) and all(v is not None for v in cifras.values()), cifras
        assert None not in s["by_venue"].values(), cifras
        return cifras

    s = await _siembra(conn, oi=FIN - 10 * M, px=vela_de_la_pasada(0), by=FIN - 10 * M)
    oi_sin_perdidas = pata_oi(s)
    for perdidas, edad, fresca in ((0, 120.0, True), (1, 180.0, True), (2, 240.0, False)):
        ultima = vela_de_la_pasada(perdidas)
        await conn.execute("DELETE FROM ohlcv WHERE ts > $1", ultima)
        s = await oi_context(conn, SIMBOLO)
        px = _fr(s)["price"]
        assert (px["latest_ts"], px["age_seconds"]) == (ultima.isoformat(), edad), (perdidas, px)
        assert px["fresh"] is fresca, (perdidas, px)
        for lab, _ in _OI_WINDOWS:
            for k in ("price_change_pct", "price_reference_ts", "quadrant"):
                assert (s["windows"][lab][k] is not None) is fresca, (perdidas, lab, k, s["windows"][lab])
        assert s["price_latest_ts"] == (FIN - 6 * M).isoformat()  # PAN-2: el ultimo minuto de la barra de OI, no la ultima vela
        assert pata_oi(s) == oi_sin_perdidas, perdidas  # la pata de OI no se entera
