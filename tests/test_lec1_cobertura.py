"""LEC-1 · TAB1-N19: la cobertura de una serie sana es el 100 % a cualquier segundo, y ningun estado cambia. PostgreSQL de verdad."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from slc_base import MIN, SEG, S, mercado, vela

from app import scalp_logic as sl

SERIES = ("ohlcv_1min", "open_interest_5min", "funding_rate")
TABLAS = ("ohlcv", "open_interest", "funding_rate", "futures_trades_realtime", "spot_trades_realtime", "liquidations_realtime",
          "orderbook_depth", "market_feed_health", "data_gap", "pipeline_heartbeat")
ORIGEN = datetime(1970, 1, 1, tzinfo=UTC)
T0 = datetime(2026, 12, 14, 14, 20, tzinfo=UTC)
PRONTO, TARDA = dict.fromkeys(SERIES, 2), {"ohlcv_1min": 45, "open_interest_5min": 250, "funding_rate": 318}


async def _pon(c, feed: str, ts: datetime) -> None:
    if feed == "ohlcv_1min":
        return await vela(c, ts, 100)
    t, p = ("open_interest", "oi") if feed.startswith("open") else ("funding_rate", "fr")
    await c.execute(f"INSERT INTO {t} (ts,symbol,interval,{p}_open,{p}_high,{p}_low,{p}_close) VALUES ($1,$2,'5min',1,1,1,1)"
                    " ON CONFLICT DO NOTHING", ts, S)


class _Plantada:
    """La conexion, con el now() de las sentencias en el instante de la prueba."""

    def __init__(self, c, ahora):
        self.c, self.ahora = c, f"'{ahora.isoformat()}'::timestamptz"

    def __getattr__(self, k):
        f = getattr(self.c, k)
        return (lambda q, *a, **kw: f(q.replace("now()", self.ahora), *a, **kw)) if k.startswith("fetch") else f


async def _calidad(monkeypatch, ahora: datetime, demora: dict, sin=(), hasta: datetime | None = None, desorden=False) -> dict:
    """Las tres series con cada barra escrita `demora` segundos despues de cerrarse, leidas a `ahora`."""
    class Fecha(type):
        def __instancecheck__(cls, x):
            return isinstance(x, datetime)

    class Reloj(datetime, metaclass=Fecha):
        @classmethod
        def now(cls, tz=None):
            return ahora

    async with mercado(*TABLAS) as c:
        await c.execute("INSERT INTO pipeline_heartbeat (service,updated_at,status,detail) VALUES ('ingest',$1,'ok','{}')", ahora)
        for feed in SERIES:
            paso = 60 if feed == "ohlcv_1min" else 300
            nueva = ahora - (ahora - ORIGEN) % timedelta(seconds=paso)
            tss = [t for i in range(40) if (t := nueva - i * paso * SEG) + (paso + demora[feed]) * SEG <= ahora
                   and (feed, t) not in sin and (hasta is None or t <= hasta)]
            for t in (tss + tss[:2] if desorden else tss[::-1]):
                await _pon(c, feed, t)
        with monkeypatch.context() as m:
            m.setattr(sl, "datetime", Reloj)
            q = await sl.feed_quality(_Plantada(c, ahora), S)
    return {f["feed"]: f for f in q["feeds"] if f["feed"] in SERIES}


@pytest.mark.parametrize("segundo", [0, 1, 17, 59, 60, 119, 180, 217, 250, 299, 317, 318, 319, 600])
@pytest.mark.parametrize("demora", [PRONTO, TARDA], ids=["pronto", "lo que tarda"])
async def test_sana_da_el_cien_a_cualquier_segundo(monkeypatch, segundo, demora):
    q = await _calidad(monkeypatch, T0 + segundo * SEG, demora)
    assert {f: q[f]["coverage_pct"] for f in SERIES} == dict.fromkeys(SERIES, 100.0)
    assert [(q[f]["samples_observed"], q[f]["samples_expected"]) for f in SERIES] == [(15, 15), (3, 3), (3, 3)]


@pytest.mark.parametrize(("feed", "falta"), [("ohlcv_1min", 5), ("open_interest_5min", 15), ("funding_rate", 15)])
async def test_una_barra_que_falta_se_ve(monkeypatch, feed, falta):
    q = await _calidad(monkeypatch, T0 + 30 * SEG, TARDA, sin={(feed, T0 - falta * MIN)})
    n = q[feed]["samples_expected"]
    assert (q[feed]["samples_observed"], q[feed]["coverage_pct"]) == (n - 1, round((n - 1) / n * 100, 1))
    assert {q[f]["coverage_pct"] for f in SERIES if f != feed} == {100.0}


@pytest.mark.parametrize("hace", [961, 1500, 86400])
async def test_muerta_cae_igual_que_antes(monkeypatch, hace):
    """Sin ninguna barra en los ultimos 15 minutos: 0 %, y no lo que hubiera en una ventana corrida hacia atras. Entre los 15 y los 16 una
    serie de 5 min que acaba de pararse no se distingue de una que tarda lo normal (abajo): su estado ya es STALE."""
    ahora = T0 + 30 * SEG
    q = await _calidad(monkeypatch, ahora, PRONTO, hasta=ahora - hace * SEG)
    assert {(q[f]["coverage_pct"], q[f]["samples_observed"], q[f]["status"]) for f in SERIES} == {(0.0, 0, "STALE")}


@pytest.mark.parametrize("segundo", [1, 17, 59])
async def test_la_que_tarda_lo_normal_no_esta_a_cero(monkeypatch, segundo):
    """Escrita 318 s despues de cerrarse: hay unos segundos sin ninguna barra de los ultimos 15 minutos, y estan las tres que tocan."""
    q = await _calidad(monkeypatch, T0 + segundo * SEG, TARDA)
    assert (q["funding_rate"]["coverage_pct"], q["funding_rate"]["samples_observed"]) == (100.0, 3)


async def test_la_que_se_para_baja_barra_a_barra(monkeypatch):
    vistas = [(await _calidad(monkeypatch, T0 + 30 * SEG, PRONTO, hasta=T0 - m * MIN))["ohlcv_1min"]["samples_observed"] for m in range(3, 16)]
    assert vistas == [*range(15, 3, -1), 0]


async def test_ningun_estado_cambia(monkeypatch):
    """El estado lo decide lo de siempre: con lo mismo sembrado, el de la cuenta «hasta ahora»."""
    visto = []
    de_verdad = sl._feed_status

    def mira(spec, latidos, latencia, muestras, ausentes):
        visto.append((spec["feed"], muestras))
        return de_verdad(spec, latidos, latencia, muestras, ausentes)

    monkeypatch.setattr(sl, "_feed_status", mira)
    for hasta in (None, T0 - 6 * MIN, T0 - 14 * MIN, T0 - 30 * MIN):
        await _calidad(monkeypatch, T0 + 30 * SEG, TARDA, hasta=hasta)
    n = {f: [m for x, m in visto if x == f] for f in SERIES}
    assert n == {"ohlcv_1min": [13, 9, 1, 0], "open_interest_5min": [1, 1, 0, 0], "funding_rate": [1, 1, 0, 0]}


async def test_repetido_y_fuera_de_orden_da_lo_mismo(monkeypatch):
    a, b = [await _calidad(monkeypatch, T0 + 30 * SEG, TARDA, desorden=d) for d in (False, True)]
    assert a == b


@pytest.mark.parametrize(("paso", "llega"), [(60, 180), (300, 660)])
def test_el_borde_de_lo_que_ya_tiene_que_estar(paso, llega):
    from app import llegada
    barra = T0 - 3600 * SEG
    assert llegada.ultima_escrita(barra + llega * SEG, paso) == barra
    assert llegada.ultima_escrita(barra + llega * SEG - timedelta(microseconds=1), paso) == barra - paso * SEG


def test_los_plazos_son_los_de_quien_escribe():
    from app import db, llegada
    assert llegada.LLEGA[60] == sl.PRICE_CADENCE + sl.PRECIO_HOLGURA
    assert llegada.LLEGA[300] >= sl.OI_HOLGURA and llegada.LLEGA[300].total_seconds() >= 300 + db.CADENCIAS_S["ingest:metrics_5m"]
