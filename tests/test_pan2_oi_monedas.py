"""PAN-2 · el cambio de interes abierto mide posiciones, no precio.

`open_interest` guarda USD: los contratos por el ultimo precio de la barra. El mercado plantado aqui es el caso malo, con cifras a mano:
en 24 h el precio sube un 6 % y se CIERRA un 0,5 % de los contratos. En USD el interes abierto «sube» en todas las ventanas; en monedas
baja en todas. Cada lector tiene que decir que baja, y sin el precio de una barra, que no lo sabe.
"""

from __future__ import annotations

import math
import os
import random
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import pytest

from app import carry, metrics, rango, scalp_logic
from app.oi_monedas import cambio_de_sesion, cambio_pct, cambio_pct_sql, monedas, monedas_sql
from app.wyckoff import _bias_read
from app.zones import _oi_behaviour

BTC = "BTCUSDT_PERP.A"
CORTE = datetime(2026, 9, 1, 16, 0, tzinfo=UTC)
M, CINCO = timedelta(minutes=1), timedelta(minutes=5)
ANTES = 26 * 60  # minutos sembrados antes del corte


def precio(t: datetime) -> float:
    """El precio al ACABAR el minuto que empieza en t: 60.000 al empezar las 24 h y 63.600 (+6 %) al acabar."""
    return 60000.0 + 2.5 * ((t + M - CORTE).total_seconds() / 60 + 1440)


def contratos(t: datetime) -> float:
    """Los contratos al ACABAR la barra que empieza en t: 100.000 hace 24 h y 99.500 (-0,5 %) ahora."""
    return 100000.0 - 500.0 * ((t + CINCO - CORTE).total_seconds() / 60 + 1440) / 1440


def esperado(seg: int, fin: datetime = CORTE) -> float:
    a, b = contratos(fin - CINCO - timedelta(seconds=seg)), contratos(fin - CINCO)
    return (b / a - 1) * 100


async def _barras(c: asyncpg.Connection, filas, tabla: str = "open_interest") -> None:
    await c.executemany(f"INSERT INTO {tabla}(ts,symbol,interval,oi_open,oi_high,oi_low,oi_close) VALUES($1,$2,'5min',$3,$3,$3,$3)"
                        " ON CONFLICT(symbol,interval,ts) DO UPDATE SET oi_close=EXCLUDED.oi_close, oi_open=EXCLUDED.oi_open", filas)


async def _velas(c: asyncpg.Connection, intervalo: str, filas) -> None:
    await c.executemany("INSERT INTO ohlcv(symbol,interval,ts,open,high,low,close,volume,buy_volume,tx,btx)"
                        " VALUES($1,$2,$3,$4,$4,$4,$4,10,5,10,5)", [(BTC, intervalo, t, p) for t, p in filas])


@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    tr = c.transaction()
    await tr.start()
    try:
        await c.execute("SET LOCAL TIME ZONE 'UTC'")
        for tabla in ("open_interest", "oi_bybit", "ohlcv", "daily_session_agg"):  # se deshace al acabar
            await c.execute(f"DELETE FROM {tabla}")
        minutos = [CORTE - k * M for k in range(ANTES, 0, -1)]
        await _velas(c, "1min", [(t, precio(t)) for t in minutos])
        cincos = [t for t in minutos if t.minute % 5 == 0]
        await _velas(c, "5min", [(t, precio(t + 4 * M)) for t in cincos])
        await _barras(c, [(t, BTC, contratos(t) * precio(t + 4 * M)) for t in cincos])
        yield c
    finally:
        await tr.rollback()
        await c.close()


async def _sin_precio(c: asyncpg.Connection, t: datetime) -> None:
    assert await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='5min' AND ts=$2", BTC, t) == "DELETE 1"


# --- la cuenta -------------------------------------------------------------------------------------------------------------

async def test_sql_y_python_dan_el_mismo_flotante(conn):
    azar = random.Random(20261224)
    nada, inf, nan = None, math.inf, math.nan
    raros = [nada, 0.0, -1.0, 1.0, 5e-324, 1.7e308, inf, -inf, nan]
    filas = [(azar.uniform(1e8, 1e10), azar.uniform(50, 1e5), azar.uniform(1e8, 1e10), azar.uniform(50, 1e5)) for _ in range(3000)]
    filas += [(a, b, 6.1e9, 61000.0) for a in raros[:4] + raros[6:] for b in raros[:4] + raros[6:]]
    filas += [(6e9, 60000.0, a, b) for a in raros[:4] + raros[6:] for b in raros[:4] + raros[6:]]
    en_sql = await conn.fetch(
        f"""SELECT m0, m1, {cambio_pct_sql("m0", "m1")} AS cambio FROM (
              SELECT i, {monedas_sql("a", "pa")} AS m0, {monedas_sql("b", "pb")} AS m1
              FROM unnest($1::float8[],$2::float8[],$3::float8[],$4::float8[]) WITH ORDINALITY AS x(a, pa, b, pb, i)) y ORDER BY i""",
        *([f[k] for f in filas] for k in range(4)))
    for (a, pa, b, pb), fila in zip(filas, en_sql, strict=True):
        m0, m1 = monedas(a, pa), monedas(b, pb)
        assert (m0, m1, cambio_pct(m0, m1)) == (fila["m0"], fila["m1"], fila["cambio"]), (a, pa, b, pb)


@pytest.mark.parametrize("usd,px", [(None, 1.0), (1.0, None), (1.0, 0.0), (1.0, -1.0), (-1.0, 1.0), (math.nan, 1.0), (1.0, math.inf),
                                    ("x", 1.0), (True, 1.0)])
def test_sin_usd_o_sin_precio_no_hay_monedas(usd, px):
    assert monedas(usd, px) is None
    assert cambio_pct(monedas(usd, px), 5.0) is None and cambio_pct(5.0, monedas(usd, px)) is None


def test_un_cero_medido_es_un_cero_y_de_cero_no_sale_porcentaje():
    assert monedas(0.0, 60000.0) == 0.0
    assert cambio_pct(5.0, 0.0) == -100.0
    assert cambio_pct(0.0, 5.0) is None


# --- cada lector, con el precio +6 % y los contratos -0,5 % ------------------------------------------------------------------

VENTANAS = [("5m", 300), ("15m", 900), ("1h", 3600), ("4h", 14400), ("24h", 86400)]


async def test_las_matrices_miden_contratos(conn):
    for nombre, seg in VENTANAS:
        assert await scalp_logic._oi_change_pct(conn, BTC, seg, CORTE) == pytest.approx(esperado(seg), abs=1e-9), nombre
    filas = await scalp_logic.delta_matrix(conn, BTC, VENTANAS, CORTE)
    assert [f["oi_change_pct"] < 0 for f in filas] == [True] * 5
    tendencia = await scalp_logic.trend_matrix(conn, BTC, CORTE)
    assert tendencia["timeframes"]["4h"]["oi_change_pct"] == round(esperado(14400), 2) < 0
    pasivo = await scalp_logic.passive_flow(conn, BTC, CORTE)
    assert {k: v["oi_change_pct"] < 0 for k, v in pasivo["horizons"].items()} == dict.fromkeys(pasivo["horizons"], True)


async def test_el_scalp_de_15_minutos_mide_contratos_y_no_vota_a_favor(conn):
    ctx = await scalp_logic.scalp_context(conn, BTC, CORTE)
    resumen = scalp_logic.compute_scalp_summary(ctx)
    assert resumen["oi_chg_15m_pct"] == pytest.approx(esperado(900), abs=1e-9)
    # el nivel sigue en USD
    assert resumen["oi_now"] == contratos(CORTE - CINCO) * precio(CORTE - M)
    # 0,06 % de subida en USD pasaba el piso de 0,05: «expansion» con el precio al alza, y votaba largo. En monedas es plano.
    assert resumen["oi_state"] == "FLAT" and abs(resumen["oi_now"] / resumen["oi_start"] - 1) * 100 > 0.05


async def test_la_capa_media_no_vota_con_el_precio(conn, monkeypatch):
    """El voto «oi» de la capa media existe si el interes abierto SUBE; aqui baja, y en USD subia y confirmaba la subida."""
    r = await scalp_logic.market_structure(conn, BTC, CORTE)
    assert next(c for c in r["layers"] if c["layer"] == "mid")["components"]["oi"] is None


async def _contexto(conn, monkeypatch, ahora=CORTE + 20 * timedelta(seconds=1)):
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return ahora.astimezone(tz) if tz else ahora
    monkeypatch.setattr(scalp_logic, "datetime", Reloj)
    return await scalp_logic.oi_context(conn, BTC)


async def test_oi_context_en_monedas_y_su_cuadrante(conn, monkeypatch):
    r = await _contexto(conn, monkeypatch)
    for nombre, seg in VENTANAS:
        w = r["windows"][nombre]
        assert w["oi_change_pct"] == round(esperado(seg), 3) < 0 < w["price_change_pct"], nombre
        assert w["quadrant"].startswith("precio sube, OI baja"), nombre
    assert r["oi_total_usd"] == contratos(CORTE - CINCO) * precio(CORTE - M)  # el nivel, en USD


async def test_rango_vota_cierre_y_no_traspaso(conn):
    v = await rango._ventana(conn, BTC, "BTCUSDT", CORTE - timedelta(hours=4), CORTE)
    a, b = contratos(CORTE - timedelta(hours=4)), contratos(CORTE - CINCO)
    assert v["oi_pct"] == round((b / a - 1) * 100, 3) < 0
    assert v["oi_fin"] > v["oi_inicio"]  # en USD subia: ese era el voto de antes
    prueba = next(p for p in rango._pruebas(v, {}) if p["prueba"] == "interes_abierto")
    assert prueba["vota"] == "cierre" and "en monedas" in prueba["cifra"]


async def test_la_foto_publica_monedas_y_el_regimen_sigue_siendo_la_regla_3(conn, monkeypatch):
    votos = []
    monkeypatch.setattr(metrics, "compute_regime", lambda s: votos.append(s["oi_chg_24h_pct"]) or (0.0, "x"))
    async def sin_huecos(*_a, **_k):
        return set()
    monkeypatch.setattr(metrics, "blocking_requirement_keys", sin_huecos)
    monkeypatch.setattr(metrics, "cobertura_suficiente", lambda *_a, **_k: True)
    async def oidas(*_a, **_k):
        return SimpleNamespace(source_start_at=CORTE - timedelta(days=3), source_cutoff_at=CORTE + CINCO)
    monkeypatch.setattr(metrics, "liquidation_history_observation", oidas)
    foto = await metrics.compute_snapshot(conn, BTC, "BTCUSDT", CORTE + timedelta(seconds=5), price_cutoff=CORTE, metrics_cutoff=CORTE)
    assert foto["oi_chg_24h_pct"] == pytest.approx(esperado(86400), abs=1e-9)
    # la etiqueta sigue siendo 3, y con ella su regla: el voto del regimen es el cambio en USD, +5,5 %
    assert foto["regime_logic_version"] == 3
    usd = lambda t: contratos(t) * precio(t + 4 * M)  # noqa: E731
    assert votos == [pytest.approx((usd(CORTE - CINCO) / usd(CORTE - CINCO - timedelta(days=1)) - 1) * 100, abs=1e-9)] and votos[0] > 5
    assert foto["oi"] == usd(CORTE - CINCO)
    await _sin_precio(conn, CORTE - CINCO)
    foto = await metrics.compute_snapshot(conn, BTC, "BTCUSDT", CORTE + timedelta(seconds=5), price_cutoff=CORTE, metrics_cutoff=CORTE)
    assert foto["oi_chg_24h_pct"] is None and foto["oi"] is not None


@pytest.mark.parametrize(("barras_que_faltan", "hay"), [(0, True), (2, True), (3, False), (5, False)])
async def test_la_cabecera_no_da_un_cambio_de_24_h_con_la_barra_atrasada(conn, monkeypatch, barras_que_faltan, hay):
    """Con el proveedor atras y el hueco aun sin declarar, la ultima barra es vieja y la de referencia no: serian menos de 24 h."""
    async def sin_huecos(*_a, **_k):
        return set()
    monkeypatch.setattr(metrics, "blocking_requirement_keys", sin_huecos)
    assert metrics.OI_EDAD_MAXIMA == scalp_logic.OI_CADENCE + scalp_logic.OI_HOLGURA
    await conn.execute("DELETE FROM open_interest WHERE ts >= $1", CORTE - barras_que_faltan * CINCO)
    foto = await metrics.compute_snapshot(conn, BTC, "BTCUSDT", CORTE + timedelta(seconds=5), price_cutoff=CORTE, metrics_cutoff=CORTE)
    # OJO3-01: con la barra a mas de 15 min tampoco se publica su interes abierto como el de ahora
    assert (foto["oi_chg_24h_pct"] is not None, foto["oi"] is not None) == (hay, hay)


def test_las_versiones_suben_y_el_regimen_no():
    from app import daily_agg, signal_replay
    assert signal_replay.SCALP_SIGNAL_LOGIC_VERSION == "scalp-summary-v3"
    assert (daily_agg.DAILY_VERDICT_LOGIC_VERSION, daily_agg.DAILY_VERDICT_LOGIC_VERSION_ANTERIOR) == ("daily-verdict-v6", "daily-verdict-v5")
    assert daily_agg.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS == ("daily-verdict-v4", "daily-verdict-v5", "daily-verdict-v6")
    assert metrics.REGIME_LOGIC_VERSION == 3


# --- sin el precio de una barra: sin dato, en todos --------------------------------------------------------------------------

@pytest.mark.parametrize("cual", ["ultima", "referencia"])
async def test_sin_el_precio_de_una_barra_no_hay_cambio(conn, monkeypatch, cual):
    quita = {"ultima": [CORTE - CINCO], "referencia": [CORTE - CINCO - timedelta(seconds=s) for _, s in VENTANAS]}[cual]
    for t in quita:
        await _sin_precio(conn, t)
    for nombre, seg in VENTANAS:
        assert await scalp_logic._oi_change_pct(conn, BTC, seg, CORTE) is None, nombre
    r = await _contexto(conn, monkeypatch)
    assert {(w["oi_change_pct"], w["quadrant"], w["oi_reference_ts"]) for w in r["windows"].values()} == {(None, None, None)}
    assert r["oi_total_usd"] is not None  # el nivel si se sabe
    resumen = scalp_logic.compute_scalp_summary(await scalp_logic.scalp_context(conn, BTC, CORTE))
    assert (resumen["oi_chg_15m_pct"], resumen["oi_state"]) == (None, "NO_EVALUABLE")


async def test_rango_sin_precio_dice_que_falta_y_no_vota(conn):
    await _sin_precio(conn, CORTE - CINCO)
    v = await rango._ventana(conn, BTC, "BTCUSDT", CORTE - timedelta(hours=4), CORTE)
    prueba = next(p for p in rango._pruebas(v, {}) if p["prueba"] == "interes_abierto")
    assert v["oi_pct"] is None and prueba["vota"] is None and "falta el precio" in prueba["no_vota_porque"]


async def test_tarde_repetido_y_desordenado(conn):
    antes = await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE)
    # repetido: la misma barra escrita dos veces; desordenado: la de hace una hora, reescrita la ultima
    for t in (CORTE - CINCO, CORTE - CINCO, CORTE - CINCO - timedelta(hours=1)):
        await _barras(conn, [(t, BTC, contratos(t) * precio(t + 4 * M))])
    assert await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE) == antes
    # tarde: la barra de OI ya esta y su vela no. No se usa el precio de al lado; cuando llega, sale la cifra.
    await _sin_precio(conn, CORTE - CINCO)
    assert await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE) is None
    await _velas(conn, "5min", [(CORTE - CINCO, precio(CORTE - M))])
    assert await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE) == antes


async def test_borde_la_barra_cuenta_al_cerrar_y_no_un_microsegundo_antes(conn):
    justo = await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE)
    antes = await scalp_logic._oi_change_pct(conn, BTC, 3600, CORTE - timedelta(microseconds=1))
    assert justo == pytest.approx(esperado(3600), abs=1e-9)
    assert antes == pytest.approx(esperado(3600, CORTE - CINCO), abs=1e-9) and antes != justo


# --- decision 4: el OI y el precio de al lado, en la misma ventana -------------------------------------------------------------

async def test_el_precio_del_cuadrante_cubre_la_ventana_del_oi(conn, monkeypatch):
    """OI hasta las 16:00 y precio hasta las 16:07, que en esos 7 min se da la vuelta: el cuadrante es el de las 16:00."""
    await _velas(conn, "1min", [(CORTE + k * M, 50000.0) for k in range(7)])
    r = await _contexto(conn, monkeypatch, CORTE + 7 * M + timedelta(seconds=5))
    assert (datetime.fromisoformat(r["oi_latest_ts"]) + 4 * M).isoformat() == r["price_latest_ts"] == (CORTE - M).isoformat()
    for nombre, seg in VENTANAS:
        w = r["windows"][nombre]
        assert w["price_change_pct"] == round((precio(CORTE - M) / precio(CORTE - M - timedelta(seconds=seg)) - 1) * 100, 3) > 0, nombre
        assert (datetime.fromisoformat(w["price_reference_ts"]) - datetime.fromisoformat(w["oi_reference_ts"])) == 4 * M


# --- las sesiones diarias -------------------------------------------------------------------------------------------------------

def _dia(d: int, usd, px, **otros):
    return {"session_date": date(2026, 9, d), "oi_close": usd, "price_close": px, **otros}


def test_la_sesion_va_de_cierre_a_cierre():
    assert cambio_de_sesion(_dia(1, 6e9, 60000.0), _dia(2, 6.3e9, 63630.0)) == pytest.approx(-0.9900990099, abs=1e-9)  # en USD, +5 %
    assert cambio_de_sesion(None, _dia(2, 6e9, 6e4)) is None
    assert cambio_de_sesion(_dia(1, 6e9, 6e4), _dia(3, 6e9, 6e4)) is None  # falta la vispera
    assert cambio_de_sesion(_dia(1, 6e9, None), _dia(2, 6e9, 6e4)) is None
    assert cambio_de_sesion(_dia(1, 6e9, 6e4), _dia(2, None, 6e4)) is None


async def _sesiones(c, filas):
    await c.executemany(
        """INSERT INTO daily_session_agg(session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close,
             oi_open,oi_close,fr_avg) VALUES($1,$2,0,0,0,$3,$3,$4,$4,0.01)""", [(d, BTC, px, usd) for d, usd, px in filas])


async def test_el_carry_no_compara_dos_definiciones_de_sesion(conn):
    # hasta el 2026-06-28 la sesion era el dia UTC (metrics.SESION_COMPARABLE_SQL): la del 29 no tiene vispera de las suyas; la del 30, si
    dias = [date(2026, 6, d) for d in (27, 28, 29, 30)]
    await _sesiones(conn, [(d, (1000 + 10 * k) * 60000.0, 60000.0) for k, d in enumerate(dias)])
    hoy = await conn.fetchval("SELECT current_date")
    m = await carry.matriz_de_carry(conn, [BTC], (hoy - dias[0]).days + 1)
    cambio = {f["fecha"]: (f["valores"][BTC] or {}).get("chg_pct") for f in m["oi_por_dia"]}
    assert [cambio[d.isoformat()] for d in dias] == [None, 1.0, None, 0.98]


async def test_el_mapa_de_carry_y_los_percentiles_en_monedas(conn):
    hoy = await conn.fetchval("SELECT current_date")
    # 25 sesiones: el precio sube 100 al dia y los contratos bajan 10 al dia, menos en la penultima, que falta
    filas = [(hoy - timedelta(days=k), (100000 - 10 * (24 - k)) * (60000.0 + 100 * (24 - k)), 60000.0 + 100 * (24 - k)) for k in range(24, -1, -1) if k != 1]
    await _sesiones(conn, filas)
    m = await carry.matriz_de_carry(conn, [BTC], 5)
    valores = {f["fecha"]: f["valores"][BTC] for f in m["oi_por_dia"]}
    assert [v["chg_pct"] if v else None for v in valores.values()] == [-0.01, -0.01, -0.01, None]
    falta = next(s for s in m["sin_dato"] if s["grupo"] == "interes_abierto")
    assert falta["fecha"] == hoy.isoformat() and "anterior" in falta["por_que"]
    macro = await scalp_logic.macro_context(conn, BTC, as_of=datetime(hoy.year, hoy.month, hoy.day, 23, tzinfo=UTC))
    oi = next(x for x in macro["metrics"] if x["key"].startswith("oi_chg"))
    assert (oi["key"], oi["value"]) == ("oi_chg_pct", None)  # la ultima sesion no tiene vispera: sin dato, no 0


async def test_la_tendencia_y_los_percentiles_dividen_cada_cierre_entre_su_precio(conn):
    # ocho sesiones seguidas: el precio sube 1.000 por sesion y los contratos bajan 100 de 100.000; en USD, el interes abierto sube siempre
    dias = [date(2026, 8, 25) + timedelta(days=k) for k in range(8)]
    await _sesiones(conn, [(d, (100000 - 100 * k) * (60000.0 + 1000 * k), 60000.0 + 1000 * k) for k, d in enumerate(dias)])
    tendencia = (await scalp_logic.trend_matrix(conn, BTC, CORTE))["timeframes"]
    assert tendencia["1d"]["oi_change_pct"] == round((99300 / 99400 - 1) * 100, 2) == -0.1
    assert tendencia["3d"]["oi_change_pct"] == round((99300 / 99600 - 1) * 100, 2) == -0.3
    macro = await scalp_logic.macro_context(conn, BTC, as_of=CORTE)
    assert next(x for x in macro["metrics"] if x["key"] == "oi_chg_pct")["value"] == pytest.approx((99300 / 99400 - 1) * 100, abs=1e-9)


def test_wyckoff_en_monedas_y_la_sesion_sin_precio_no_cuenta():
    barras = [{"ts": datetime(2026, 9, d, tzinfo=UTC), "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 10.0,
               "buy_volume": 5.0} for d in range(1, 21)]
    sesiones = [_dia(d, (1000 - d) * (100.0 + d), 100.0 + d, cvd_spot_usd=1.0, fr_avg=0.01) for d in range(1, 21)]
    sesiones[-1]["price_close"] = None
    r = _bias_read(barras, sesiones, [])
    assert r["supporting_metrics"]["oi_change_pct"] == round((981 / 999 - 1) * 100, 2) < 0  # en USD subia un 15 %


async def test_wyckoff_lee_el_precio_de_cada_sesion(conn, monkeypatch):
    vistas = []
    monkeypatch.setattr(scalp_logic, "wyckoff_auto_read", lambda barras, sesiones: vistas.extend(sesiones) or {})
    await _sesiones(conn, [(date(2026, 9, 1), 6e9, 60000.0)])
    await scalp_logic.wyckoff_context(conn, BTC)
    assert [(x["oi_close"], x["price_close"]) for x in vistas] == [(6e9, 60000.0)]


async def test_la_zona_mide_contratos_entre_su_primera_y_su_ultima_sesion(conn):
    dia = datetime(2026, 8, 1, tzinfo=UTC)
    await conn.executemany(  # seis dias dentro de la zona, con el precio quieto
        "INSERT INTO ohlcv(symbol,interval,ts,open,high,low,close,volume,buy_volume,tx,btx)"
        " VALUES($1,'4hour',$2,60000,60200,59800,59990,10,6,10,6)", [(BTC, dia + timedelta(hours=4 * k)) for k in range(36)])
    # el precio de cierre sube 1.000 por sesion y los contratos bajan 1.000 de 100.000: en USD, +2,8 %; en monedas, -5 %
    await _sesiones(conn, [(date(2026, 8, d), (100000 - 1000 * d) * (60000.0 + 1000 * d), 60000.0 + 1000 * d) for d in range(1, 7)])
    z = await scalp_logic.zone_analysis(conn, BTC, 59000.0, 61000.0, desde=dia, hasta=dia + timedelta(days=7))
    visita = z["visits"][0]
    assert visita["measurements"]["oi_cambio_pct"] == round((94000 / 99000 - 1) * 100, 2) == -5.05
    assert next(c for c in visita["components"] if c["key"] == "open_interest")["value"] == 0.5
    assert "cayó 5.1%" in " ".join(visita["narrative"])


def test_los_umbrales_de_la_zona_no_cambian():
    assert [_oi_behaviour(x, 0.0) for x in (1.0, 1.0001, -2.0, -2.0001)] == [0.0, 1.0, 0.0, 0.5]
    assert [_oi_behaviour(x, 0.1) for x in (2.0, 2.0001)] == [0.0, -0.5]
