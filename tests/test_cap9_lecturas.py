"""CAP-9 · 6, 8 y la cuarta sospecha: desde cuando se cuentan los minutos esperados, el tope de huecos de cada bolsa, y una ventana sin cinta no
es un 0. Con PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from cap9_util import Base

from app import libro_lectura as ll
from app import orderflow_lectura as ol
from app.config import get_settings

M = timedelta(minutes=1)
DOS = [(ll, "libro_cobertura", "LIBRO_RETENTION_DAYS", "bybit_linear"), (ol, "orderflow_cobertura", "ORDERFLOW_CELL_RETENTION_DAYS", "bybit_linear")]


def _corte(modulo, clave: str) -> datetime:
    """El primer minuto entero que la poda de ahora mismo no se lleva."""
    t = datetime.now(UTC) - timedelta(days=getattr(get_settings(), clave))
    return t.replace(second=0, microsecond=0) + M


async def _siembra(c, tabla: str, venue: str, desde: datetime, n: int, segundos: int = 60) -> None:
    extra = ("fotos, saltos, resincronizaciones, reconexiones", "12, 0, 0, 0") if tabla.startswith("libro") else ("operaciones, definitivo", "5, true")
    await c.execute(f"INSERT INTO {tabla}(ts, venue, symbol, segundos, {extra[0]}) SELECT $1::timestamptz + k * interval '1 minute', $2, 'BTC', $3, "
                    f"{extra[1]} FROM generate_series(0, $4 - 1) k", desde, venue, segundos, n)


async def _cob(modulo, c, venue, a, b) -> tuple[dict, str]:
    r = await modulo.cobertura(c, symbol="BTC", desde=ol.iso(a), hasta=ol.iso(b), venues=venue)
    (v,), dicho = r["venues"], r["completos_desde"]
    return v, dicho


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
@pytest.mark.parametrize(("antes", "despues", "esperados"), [(0, 10, 10), (1, 10, 10), (10, 10, 10), (0, 1, 1), (10, 0, 0), (10, -5, 0), (-3, 10, 7)])
async def test_se_cuentan_desde_el_primer_minuto_que_se_guarda(modulo, tabla, clave, venue, antes, despues, esperados):
    """`antes`: minutos de la ventana anteriores al corte de la poda. Los cortos de antes del corte siguen y se siguen contando en `filas`."""
    corte = None
    while corte != _corte(modulo, clave):  # si el minuto cambia en medio, otra vez
        corte = _corte(modulo, clave)
        async with Base() as base:
            await _siembra(base.conn, tabla, venue, corte, 10)
            await _siembra(base.conn, tabla, venue, corte - 10 * M, 1, 31)
            v, dicho = await _cob(modulo, base.conn, venue, corte - antes * M, corte + despues * M)
    assert v["minutos_esperados"] == esperados == v["completos"]
    assert dicho == ol.iso(corte) and v["filas"] == esperados + (antes == 10)


@pytest.mark.parametrize(("modulo", "tabla", "clave", "venue"), DOS, ids=["libro", "orderflow"])
async def test_lo_que_la_poda_aun_no_se_ha_llevado_tambien_cuenta(modulo, tabla, clave, venue):
    """La poda va cada hora: entre dos hay minutos completos mas viejos que el plazo. Nunca mas completos que esperados."""
    async with Base() as base:
        corte = _corte(modulo, clave)
        await _siembra(base.conn, tabla, venue, corte - 30 * M, 40)
        v, dicho = await _cob(modulo, base.conn, venue, corte - 50 * M, corte + 10 * M)
        assert (v["minutos_esperados"], v["completos"], dicho) == (40, 40, ol.iso(corte - 30 * M))
        await base.conn.execute(f"DELETE FROM {tabla} WHERE ts = $1", corte + 3 * M)
        v, _ = await _cob(modulo, base.conn, venue, corte - 50 * M, corte + 10 * M)
        assert (v["minutos_esperados"], v["completos"]) == (40, 39)  # uno que falta de verdad se sigue viendo


@pytest.mark.parametrize(("binance", "bybit", "truncados"), [(0, 0, False), (200, 200, False), (201, 1, True), (1, 201, True), (260, 260, True)])
async def test_cada_exchange_tiene_su_tope_de_huecos(binance, bybit, truncados):
    ahora = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    a = ahora - timedelta(hours=12)
    async with Base() as base:
        for ex, n in (("binance", binance), ("bybit", bybit)):
            await base.conn.execute(
                """INSERT INTO data_gap(feed, feed_class, detection_source, exchange, market, symbol, granularity, start_ts, end_ts, detection_reason,
                                        evidence_type, status)
                   SELECT 'liquidations', 'event_stream', 'x', $1, 'futures', $2, 'event', $3::timestamptz + k * interval '2 minutes',
                          $3::timestamptz + k * interval '2 minutes' + interval '1 minute', 'x', 'disconnect', 'unresolved'
                     FROM generate_series(0, $4 - 1) k""", ex, ol.COINALYZE["BTC"], a, n)
        s = (await ol.indicadores(base.conn, symbol="BTC", desde=ol.iso(a), hasta=ol.iso(ahora), marco="1h"))["sueltas"]
    por = {ex: [h["desde"] for h in s["huecos"] if h["exchange"] == ex] for ex in ("binance", "bybit")}
    assert {ex: len(x) for ex, x in por.items()} == {"binance": min(200, binance), "bybit": min(200, bybit)}
    assert s.get("huecos_truncados", False) is truncados and ("huecos_truncados" in s) is truncados
    assert [h["desde"] for h in s["huecos"]] == sorted(h["desde"] for h in s["huecos"]) and all(set(h) == {"exchange", "desde", "hasta", "evidencia", "estado"}
                                                                                               for h in s["huecos"])


async def _ahora(monkeypatch, atras_s: float | None) -> dict:
    """Los U rigen desde hace un dia y la ultima operacion de la cinta es de hace `atras_s` antes de `hasta`."""
    ahora = datetime.now(UTC).replace(microsecond=0)
    monkeypatch.setattr(ol, "_ahora", lambda: ahora)
    b = ahora - ol.MARGEN_ORDENES
    async with Base() as base:
        await base.conn.execute("UPDATE orderflow_umbral SET desde = $1", ahora - timedelta(days=1))  # los del esquema rigen desde hoy
        if atras_s is not None:
            await base.conn.execute("INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id) VALUES "
                                    "($1, 'bybit_linear', 'BTC', 81000, 1, 81000, true, '1')", b - timedelta(seconds=atras_s))
        return await ol.grandes_ahora(base.conn, symbol="BTC")


@pytest.mark.parametrize(("atras", "con_dato"), [(None, set()), (0.0, {1, 3, 5, 15, 60}), (59.999, {1, 3, 5, 15, 60}), (60.0, {3, 5, 15, 60}),
                                                (600.0, {15, 60}), (3600.0, set())])
async def test_una_ventana_sin_una_sola_operacion_no_es_un_cero(monkeypatch, atras, con_dato):
    """Cuarta sospecha de la revision, probada: con el colector parado salian 0 ordenes y 0 USD, y «HECHO»."""
    r = await _ahora(monkeypatch, atras)
    for w in r["ventanas"]:
        hay = w["minutos"] in con_dato
        for t in ol.TIPOS:
            assert (w[t]["volumen_usd"]["total"] is not None) is hay
            assert (w[t]["grande"].get("estado") == ol.FALTA_DATO) is not hay
        if hay:
            assert w["perp"]["volumen_usd"] == {"compra": "81000", "venta": "0", "total": "81000"} and w["perp"]["grande"]["total"]["n"] == 0
    assert (r["estado"]["conteos"] == ol.HECHO) is (1 in con_dato)
