"""L46: el contexto macro externo no adivina la hora de un evento (Z2-15), no habla de la respuesta del precio sin un
retorno medido (Z2-18) y no cuenta una observacion fechada despues del corte (Z2-20)."""

from __future__ import annotations

import logging
import os
from datetime import UTC, date, datetime, timedelta, timezone

import asyncpg
import pytest
from reloj_fijo import RelojFijo

from app.external_macro import (
    build_external_macro_context,
    external_macro_context,
    parse_bls_calendar,
    tramo_del_flujo,
    ultima_del_flujo,
)


# --------------------------------------------------------------------------------------------- Z2-15
def _ics(dtstart: str) -> str:
    return f"BEGIN:VEVENT\r\nSUMMARY:Consumer Price Index\r\nDTSTART{dtstart}\r\nEND:VEVENT\r\n"


@pytest.mark.parametrize(("dtstart", "utc"), [
    # fuera del horario de verano (diciembre)
    (":20261217T133000Z", datetime(2026, 12, 17, 13, 30)),
    (";TZID=America/New_York:20261217T083000", datetime(2026, 12, 17, 13, 30)),
    (";TZID=US-Eastern:20261217T083000", datetime(2026, 12, 17, 13, 30)),  # el nombre que usa BLS
    (";TZID=US/Eastern:20261217T083000", datetime(2026, 12, 17, 13, 30)),
    (";TZID=Europe/London:20261217T133000", datetime(2026, 12, 17, 13, 30)),
    (":20261217T083000", datetime(2026, 12, 17, 13, 30)),
    # en horario de verano (julio)
    (":20260714T123000Z", datetime(2026, 7, 14, 12, 30)),
    (";TZID=America/New_York:20260714T083000", datetime(2026, 7, 14, 12, 30)),
    (";TZID=US-Eastern:20260714T083000", datetime(2026, 7, 14, 12, 30)),
    (";TZID=Europe/London:20260714T133000", datetime(2026, 7, 14, 12, 30)),
    (":20260714T083000", datetime(2026, 7, 14, 12, 30)),
    # la forma del parametro: comillas, minusculas, otro parametro delante; con Z manda la Z
    (';VALUE=DATE-TIME;tzid="Europe/London":20260714T133000', datetime(2026, 7, 14, 12, 30)),
    (";TZID=Europe/London:20260714T123000Z", datetime(2026, 7, 14, 12, 30)),
])
def test_dtstart_en_su_zona(dtstart, utc):
    evento, = parse_bls_calendar(_ics(dtstart))
    assert evento[1] == utc.replace(tzinfo=UTC)
    assert evento[0] == f"bls-cpi-{utc:%Y%m%d%H%M}"  # la misma clave se escriba como se escriba la hora


@pytest.mark.parametrize("tzid", ["Marte/Olympus", "", "../etc/passwd", "(UTC-05:00) Eastern"])
def test_tzid_desconocido_se_descarta_y_se_dice(caplog, tzid):
    with caplog.at_level(logging.WARNING, logger="app.external_macro"):
        eventos = parse_bls_calendar(_ics(f";TZID={tzid}:20261217T083000") + _ics(":20261218T133000Z"))
    assert [e[1] for e in eventos] == [datetime(2026, 12, 18, 13, 30, tzinfo=UTC)]  # el otro evento sigue
    avisos = [r.getMessage() for r in caplog.records]
    assert len(avisos) == 1 and "tzid_desconocido" in avisos[0] and "CPI EE.UU." in avisos[0]
    assert repr(tzid.split(":")[0]) in avisos[0]


def test_una_fecha_sin_hora_sigue_sin_dar_evento():
    assert parse_bls_calendar(_ics(";VALUE=DATE:20261217")) == []


# --------------------------------------------------------------------------------------------- Z2-18
AHORA = datetime(2026, 12, 12, 12, tzinfo=UTC)
SIN_MEDIR = "el precio de BTC en cinco sesiones no está medido"


def _institucional(cierres: list[float | None], flujo: float = 40e6, fechas: list[date] | None = None) -> dict:
    entradas = [{"series": "btc_etf_flow_usd", "value": flujo, "source": "serie",
                 "observed_on": AHORA.date() - timedelta(days=i)} for i in range(1, 6)]
    precios = [{"price_close": c} for c in cierres]
    for fila, fecha in zip(precios, fechas or [], strict=False):
        fila["session_date"] = fecha
    # LEC-1 (REV2-N4): la frase se lee contra BTC en las sesiones del flujo; aqui, el mismo primer y ultimo cierre
    tramo = tramo_del_flujo(ultima_del_flujo(entradas, AHORA.date()))
    dos = {t: c for t, c in zip(tramo, (cierres[-6], cierres[-1]), strict=True) if c is not None} if len(cierres) >= 6 and None not in cierres[-6:] else {}
    return build_external_macro_context(entradas, [], precios, now=AHORA, etf_configured=True, btc_cierres=dos)["institutional_flows"]


def test_regresion_z2_18_cierres_nulos_no_son_precio_plano():
    plano, ausente = _institucional([100.0] * 6), _institucional([None] * 6)
    assert plano["btc_return_5d_pct"] == 0 and "absorbida por oferta" in plano["interpretation"]
    assert ausente["btc_return_5d_pct"] is None and ausente["flow_5d_usd"] == 200e6
    assert ausente["interpretation"] == f"Entradas ETF materiales en cinco sesiones; {SIN_MEDIR}."


@pytest.mark.parametrize(("flujo", "inicio"), [(40e6, "Entradas ETF"), (-40e6, "Salidas ETF"), (1e6, "Flujo ETF")])
@pytest.mark.parametrize("cierres", [[None] * 6, [], [100.0] * 5])
def test_sin_retorno_el_texto_solo_dice_el_flujo(flujo, inicio, cierres):
    lectura = _institucional(cierres, flujo)
    assert lectura["btc_return_5d_pct"] is None
    assert lectura["interpretation"].startswith(inicio) and lectura["interpretation"].endswith(f"{SIN_MEDIR}.")
    for palabra in ("absorbida", "fortaleza", "confirma", "débil", "avance", "caída"):
        assert palabra not in lectura["interpretation"]


@pytest.mark.parametrize(("flujo", "ultimo", "texto"), [
    (40e6, 99.0, "Entradas ETF sin avance de BTC"), (40e6, 101.0, "Entradas ETF y precio respondiendo"),
    (-40e6, 101.0, "Salidas ETF sin caída de BTC"), (-40e6, 99.0, "Salidas ETF y precio débil"),
    (1e6, 101.0, "Flujo ETF de cinco sesiones sin desequilibrio material."),
])
def test_control_con_retorno_medido_los_textos_de_siempre(flujo, ultimo, texto):
    lectura = _institucional([100.0] * 5 + [ultimo], flujo)
    assert lectura["btc_return_5d_pct"] == pytest.approx(ultimo - 100)
    assert lectura["interpretation"].startswith(texto) and SIN_MEDIR not in lectura["interpretation"]


@pytest.mark.parametrize("falta", [0, 3, 5])
def test_un_cierre_nulo_dentro_del_tramo_no_se_salta(falta):
    # 10 sesiones; el tramo son las 6 ultimas. La base saltaba el nulo y media contra una sesion mas atras.
    cierres: list[float | None] = [float(100 + i) for i in range(10)]
    cierres[4 + falta] = None
    lectura = _institucional(cierres)
    assert lectura["btc_return_5d_pct"] is None and SIN_MEDIR in lectura["interpretation"]
    assert (lectura["btc_closes_usados"], lectura["btc_closes_ausentes"]) == (9, 1)


def test_un_cierre_nulo_antes_del_tramo_no_estorba():
    cierres = [100.0, 100.0, 100.0, None, 200.0, 201.0, 202.0, 203.0, 204.0, 210.0]
    assert _institucional(cierres)["btc_return_5d_pct"] == pytest.approx(5.0)


def test_una_sesion_sin_fila_es_un_cierre_que_falta():
    ayer = AHORA.date() - timedelta(days=1)
    seguidas = [ayer - timedelta(days=i) for i in range(5, -1, -1)]
    con_hueco = [ayer - timedelta(days=6), *seguidas[1:]]
    cierres: list[float | None] = [100.0, 101.0, 102.0, 103.0, 104.0, 105.0]
    assert _institucional(cierres, fechas=seguidas)["btc_return_5d_pct"] == pytest.approx(5.0)
    assert _institucional(cierres, fechas=con_hueco)["btc_return_5d_pct"] is None


# --------------------------------------------------------------------------------------------- Z2-20
def _obs(serie: str, dias: int, valor: float) -> dict:
    return {"series": serie, "observed_on": AHORA.date() + timedelta(days=dias), "value": valor, "source": "serie",
            "fetched_at": AHORA + timedelta(minutes=dias)}


def _nucleo() -> list[dict]:
    """Cuatro series de siete: los dos indices suben 2 % en 7 dias, los tipos quietos."""
    return [_obs(s, d, v) for s, antes, hoy in (("nasdaq", 100, 102), ("sp500", 100, 102), ("treasury_2y", 4, 4),
                                                ("real_yield_10y", 4, 4)) for d, v in ((-7, antes), (0, hoy))]


def _metricas(contexto: dict) -> dict:
    return {m["key"]: m for p in contexto["pillars"].values() for m in p["metrics"]}


def test_futura_junto_a_validas_no_cambia_nada_mas_que_el_aviso():
    antes = build_external_macro_context(_nucleo(), [], [], now=AHORA)
    despues = build_external_macro_context(
        [*_nucleo(), _obs("nasdaq", 1, 95), _obs("sp500", 1, 95), _obs("sp500", 9, 90)], [], [], now=AHORA)
    assert antes["regime"] == "favorable"
    limites = despues.pop("limitations")
    assert limites == [*antes.pop("limitations"),
                       "Observaciones con fecha posterior al corte, descartadas: nasdaq (1), sp500 (2)."]
    assert despues == antes  # regimen, votos, cobertura, as_of y fetched_at


def test_futura_sola_ni_vota_ni_cuenta_en_cobertura():
    contexto = build_external_macro_context([_obs("nasdaq", -6, 100), _obs("vix", 1, 20)], [], [], now=AHORA)
    vix = _metricas(contexto)["vix"]
    assert (vix["value"], vix["observed_on"], vix["vote"], vix["stale"]) == (None, None, None, True)  # L75: sin dato no vota 0
    assert contexto["coverage_pct"] == 14  # una de siete: solo nasdaq
    solo = build_external_macro_context([_obs("vix", 1, 20)], [], [], now=AHORA)
    assert solo["coverage_pct"] == 0 and solo["as_of"] is None and solo["fetched_at"] is None


def test_futura_de_etf_no_entra_en_el_flujo():
    filas = [_obs("btc_etf_flow_usd", -1, 10e6), _obs("btc_etf_flow_usd", 1, 900e6)]
    flujos = build_external_macro_context(filas, [], [], now=AHORA, etf_configured=True)["institutional_flows"]
    # REV-2: hasta aqui esta prueba fijaba flow_5d_usd == 10e6, un solo dia vendido como la suma de cinco
    assert (flujos["flow_1d_usd"], flujos["flow_5d_usd"], flujos["flow_5d_observaciones"]) == (10e6, None, 1)
    assert flujos["observed_on"] == (AHORA.date() - timedelta(days=1)).isoformat()


def test_el_corte_es_el_dia_utc_aunque_now_venga_en_otra_zona():
    # 22:00 en Nueva York (UTC-5) ya es el dia siguiente en UTC: la de ese dia UTC cuenta, la del siguiente no.
    now = datetime(2026, 12, 11, 22, tzinfo=timezone(timedelta(hours=-5)))
    contexto = build_external_macro_context(
        [_obs("stablecoin_supply_usd", 0, 100), _obs("stablecoin_supply_usd", 1, 50)], [], [], now=now)
    stable = _metricas(contexto)["stablecoin_supply_usd"]
    assert (stable["observed_on"], stable["value"], stable["age_days"]) == ("2026-12-12", 100.0, 0)


async def test_regresion_z2_20_una_observacion_de_manana_no_cambia_el_regimen(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        RelojFijo(monkeypatch, await conn.fetchval("SELECT now()"))  # el current_date de esta transaccion
        await conn.execute("DELETE FROM external_macro_observation")
        await conn.execute("""
            INSERT INTO external_macro_observation(series, observed_on, value, source)
            SELECT serie, current_date - dias,
                   CASE WHEN serie IN ('treasury_2y', 'real_yield_10y') THEN 4 WHEN dias = 0 THEN 102 ELSE 100 END, 'serie'
            FROM unnest(ARRAY['nasdaq', 'sp500', 'treasury_2y', 'real_yield_10y']) serie
            CROSS JOIN unnest(ARRAY[7, 0]) dias""")
        antes = await external_macro_context(conn)
        await conn.execute("INSERT INTO external_macro_observation(series, observed_on, value, source)"
                           " VALUES ('nasdaq', current_date + 1, 95, 'serie'), ('sp500', current_date + 1, 95, 'serie')")
        despues = await external_macro_context(conn)
    finally:
        await tx.rollback()
        await conn.close()
    assert antes["regime"] == "favorable" and despues["regime"] == "favorable"
    assert despues["coverage_pct"] == antes["coverage_pct"] == 57
