"""TAB-1: por clases lo que test_ojo4_* y test_ojo6_* prueban caso a caso. Ausente, tarde, repetido, desordenado y el borde exacto."""

import itertools
import random
import re
from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
from base_ojo4 import DIA, HORA, MIN, SEG, S, liquida, mercado, minutos, perdida, salud, vela

from app import edad, liq_escucha, presion
from app.ai_context import _round_number
from app.analysis_prompt import ANALYSIS_PROMPT
from app.config import SPOT_HISTORY_MAP, Settings
from app.flujo_neto import _grupo
from app.giros import giros, patron
from app.interpretation import SETUPS, evaluate_setups, price_barrier_read, racha_diaria
from app.rutas.comun import daily_data
from app.scalp_collector import LATE_TRADE_GRACE_SECONDS
from app.scalp_logic import (
    context_metadata,
    data_quality,
    funding_context,
    hypothesis_evidence,
    liquidation_map,
    market_impact,
    metric_quality,
    price_barriers,
    profile_view,
    scalp_liquidations,
    spot_perp_flow,
)
from app.zones import _precio

# ---------------------------------------------------------------- F1 · el esfuerzo de los quince minutos
FLUJO = ("ohlcv", "futures_trades_agg", "orderbook_snapshot")


async def _tramo(c, segundos=(60,) * 15, sin=()):
    """36 horas de minutos iguales hasta el ultimo que ya se ha podido escribir; los 15 ultimos, con `segundos` oidos. Devuelve [ini, fin)."""
    ahora = await c.fetchval("SELECT now()")
    fin = (ahora - presion.ESCRITO).replace(second=0, microsecond=0) + MIN
    ini = fin - 15 * MIN
    await minutos(c, ini - 36 * HORA, fin, 60_000.0, 40_000.0, sin=[ini + k * MIN for k in sin])
    for k, s in enumerate(segundos):
        await c.execute("UPDATE futures_trades_agg SET covered_seconds=$2 WHERE ts=$1", ini + k * MIN, s)
    for k in range(-1, 18):
        await vela(c, ini + k * MIN, 100 + k)
    return ini, fin


def test_el_minuto_esta_escrito_cuando_dice_el_colector():
    flush = next(m.le for m in Settings.model_fields["SCALP_FLUSH_SECONDS"].metadata if hasattr(m, "le"))
    assert timedelta(seconds=60 + LATE_TRADE_GRACE_SECONDS + flush) == presion.ESCRITO


@pytest.mark.asyncio
async def test_un_solo_tramo_para_el_volumen_el_reparto_y_el_precio():
    async with mercado(*FLUJO) as c, c.transaction():
        ini, fin = await _tramo(c)
        # un minuto que se adelanta a su hora de escritura no entra: el tramo es el que se dice
        await minutos(c, fin, fin + 3 * MIN, 9e9, 0.0)
        v = await presion.presion_viva(c, S)
    assert (v["window_start"], v["window_end"], v["reason"]) == (ini.isoformat(), fin.isoformat(), None)
    assert (v["volume_15m_usd"], v["volume_multiple_15m"], v["delta_ratio_15m"]) == (1.5e6, 1.0, pytest.approx(0.2))
    assert v["price_move_15m_pct"] == pytest.approx((114 / 99 - 1) * 100)  # del cierre de ini - 1 min al de fin - 1 min


@pytest.mark.asyncio
@pytest.mark.parametrize("falta", [0, 7, 14])
async def test_un_minuto_que_falta_calla_el_multiplo_y_lo_dice(falta):
    async with mercado(*FLUJO) as c, c.transaction():
        ini, fin = await _tramo(c, sin=(falta,))
        v = await presion.presion_viva(c, S)
    assert [v[k] for k in ("volume_15m_usd", "volume_multiple_15m", "delta_ratio_15m")] == [None] * 3
    assert v["reason"] == f"sin dato: de los 15 minutos de {ini:%H:%M} a {fin:%H:%M} UTC falta 1 minuto"
    assert v["normal_volume_15m_usd"] == 1.5e6  # la vara es la de siempre


@pytest.mark.asyncio
@pytest.mark.parametrize(("oidos", "hay"), [(42, True), (41, False)])
async def test_el_borde_del_98_por_ciento(oidos, hay):
    async with mercado(*FLUJO) as c, c.transaction():
        await _tramo(c, (60,) * 9 + (oidos,) + (60,) * 5)  # 882 y 881 de 900
        v = await presion.presion_viva(c, S)
    assert (v["volume_multiple_15m"] is not None) is hay
    assert (v["reason"] is None) is hay and (hay or "solo se oyeron 881 de 900 s (hace falta el 98%)" in v["reason"])


@pytest.mark.asyncio
async def test_colector_parado_y_sin_vara():
    async with mercado(*FLUJO) as c, c.transaction():
        v = await presion.presion_viva(c, S)
        assert "faltan 15 minutos" in v["reason"] and v["volume_multiple_15m"] is None and v["price_move_15m_pct"] is None
        await _tramo(c)
        await c.execute("UPDATE futures_trades_agg SET buy_vol_usd = 0, sell_vol_usd = 0")
        v = await presion.presion_viva(c, S)
    assert (v["volume_15m_usd"], v["volume_multiple_15m"], v["delta_ratio_15m"]) == (0, None, None)  # medido y a cero: 0, no «sin dato»
    assert v["reason"].startswith("sin referencia")


def test_la_absorcion_sin_medir_no_es_ninguna():
    filas = [{"open": p, "high": p + 1, "low": p - 1, "close": p, "ts": i, "timestamp": i} for i, p in enumerate((100, 102, 104, 102, 100, 98) * 25)]
    dice = {}
    for nombre, vivo in {"sin": {"volume_multiple_15m": None, "delta_ratio_15m": None, "price_move_15m_pct": 0.1},
                         "con": {"volume_multiple_15m": 0.5, "delta_ratio_15m": 0.01, "price_move_15m_pct": 0.1}}.items():
        dice[nombre] = price_barrier_read(filas, filas, 100.0, vivo)["live_pressure"]["absorption_15m"]
    assert dice == {"sin": None, "con": "ninguna"}


# ---------------------------------------------------------------- F2 · las liquidaciones por ventana
CANAL = ("liquidations_realtime", "market_feed_health", "data_gap", "ohlcv", "futures_trades_realtime", "pipeline_heartbeat")
VENTANAS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "4h": 14400}


@pytest.mark.asyncio
@pytest.mark.parametrize("sordas", [("binance",), ("bybit",), ("binance", "bybit")])
@pytest.mark.parametrize("dura", [MIN, HORA, 5 * HORA])
@pytest.mark.parametrize("acabo", [timedelta(0), 10 * MIN, 2 * HORA])
async def test_cada_ventana_con_su_parte_del_corte(sordas, dura, acabo):
    async with mercado(*CANAL) as c, c.transaction():
        ahora = await c.fetchval("SELECT now()")
        for v in ("binance", "bybit"):
            await salud(c, v)
        for v in sordas:
            await perdida(c, ahora - acabo - dura, ahora - acabo, venue=v, feed="liquidations")
        filas = {f["window"]: f for f in (await scalp_liquidations(c, S))["matrix"]}
    for nombre, s in VENTANAS.items():
        f = filas[nombre]
        if acabo < timedelta(seconds=s):  # el corte pisa la ventana
            assert (f["long_liq"], f["short_liq"], f["events"]) == (None,) * 3, nombre
            assert f["venues"] == [v for v in ("binance", "bybit") if v not in sordas]
            assert f["reason"].startswith("sin dato: el canal de liquidaciones no se escucho")
            minutos_sordos = (min(dura + acabo, timedelta(seconds=s)) - acabo).total_seconds() / 60
            assert f" {round(minutos_sordos, 1):.10g} min (" in f["reason"], (nombre, f["reason"])
        else:
            assert (f["long_liq"], f["short_liq"], f["events"], f["venues"]) == (0, 0, 0, ["binance", "bybit"]), nombre
            assert f["reason"] == "calma: se escucho entera y no hubo ninguna"


@pytest.mark.asyncio
@pytest.mark.parametrize(("desde_el_borde", "oida"), [(timedelta(0), True), (SEG, False)])
async def test_el_borde_de_la_ventana(desde_el_borde, oida):
    async with mercado(*CANAL) as c, c.transaction():
        ahora = await c.fetchval("SELECT now()")
        for v in ("binance", "bybit"):
            await salud(c, v)
        fin = ahora - HORA + desde_el_borde  # el corte acaba justo donde empieza la hora, o un segundo dentro
        await perdida(c, fin - MIN, fin, venue="bybit", feed="liquidations")
        f = (await scalp_liquidations(c, S))["matrix"][4]
    assert (f["window"], f["events"]) == ("1h", 0 if oida else None)


@pytest.mark.asyncio
async def test_lo_oido_a_medias_es_un_minimo_y_repetido_o_en_desorden_no_cambia():
    async with mercado(*CANAL) as c:
        for v in ("binance", "bybit"):
            await salud(c, v)
        await liquida(c, (3 * MIN, "binance", "long", 100_000.0, 100.0), (40 * SEG, "bybit", "short", 20_000.0, 100.0))
        entera = (await scalp_liquidations(c, S))["matrix"]
        await salud(c, "bybit", "error", 2 * MIN)
        f = {x["window"]: x for x in (await scalp_liquidations(c, S))["matrix"]}
    assert [x["events"] for x in entera] == [1, 2, 2, 2, 2, 2] and entera[0]["reason"] is None
    assert f["5m"]["events"] is None and f["5m"]["venues"] == ["binance"]
    assert f["5m"]["reason"] == ("sin dato: el canal de liquidaciones no se escucho 2 min (solo bybit); lo oido en los ultimos 5 min es un "
                                 "minimo: 120,000 USD en 2 eventos")


@pytest.mark.asyncio
async def test_los_tres_textos_dicen_la_misma_regla():
    assert liq_escucha.REGLA in ANALYSIS_PROMPT
    async with mercado(*CANAL, "spot_trades_realtime", "orderbook_snapshot") as c:
        notas = [(await data_quality(c, S))["event_recency"]["note"], str(await context_metadata(c, S))]
    for nota in notas:
        assert liq_escucha.REGLA in nota
        assert "ws esta vivo" not in nota and "sin eventos recientes (calma)" not in nota


# ---------------------------------------------------------------- F3 · los giros
def _serie(*tramos):
    return [float(x) for t in tramos for x in t]


@pytest.mark.parametrize("k", [2, 3, 5])
def test_mesetas_y_distancias(k):
    lado = list(range(k))
    for ancho in (1, 2, 3, k + 1, 2 * k + 3):
        v = _serie(lado, [k] * ancho, reversed(lado))
        assert giros(v, v, range(len(v)), k)[0] == [(k, float(k))], (k, ancho)
        assert giros(v, [-x for x in v], range(len(v)), k)[1] == [(k, -float(k))], (k, ancho)
    for lejos, cuantos in ((k, 1), (k + 1, 2)):  # dos toques a k velas son un giro; a k + 1 son dos
        v = _serie(lado, [k], [0] * (lejos - 1), [k], reversed(lado))
        assert len(giros(v, v, range(len(v)), k)[0]) == cuantos, (k, lejos)


def test_un_giro_se_sabe_a_la_vela_k_y_ya_no_se_mueve():
    azar = random.Random(4)
    for _, k in itertools.product(range(150), (2, 3)):
        v = [float(azar.randint(0, 4)) for _ in range(30)]
        antes: list = []
        for n in range(1, len(v) + 1):
            ahora = giros(v[:n], v[:n], range(n), k)[0]
            assert ahora[:len(antes)] == antes, (v[:n], k)  # lo dicho, dicho esta
            for i, _p in ahora[len(antes):]:
                assert i + k == n - 1, (v[:n], k)  # y se dice en cuanto cierra su vela k de despues: ni antes ni despues
            antes = ahora


def test_sin_empates_son_los_de_siempre():
    azar = random.Random(7)
    for k in (2, 3, 5):
        v = [azar.random() for _ in range(400)]
        crudos = [(i, v[i]) for i in range(k, len(v) - k) if v[i] == max(v[i - k:i + k + 1])]
        assert giros(v, v, range(len(v)), k)[0] == crudos and len(crudos) > 20


def test_una_vela_sin_dato():
    v = [0, 1, 2, None, 3, 1, 0]
    assert giros(v, v, range(7), 2)[0] == [(4, 3)]
    assert patron(v, v, 2) is None


# ---------------------------------------------------------------- F4 y F5 · las capas
def _perfil(capas, sesgo="alcista"):
    m = [{"window": w, "coverage_status": "complete" if p else "unavailable", "spot_delta": p and p[0], "fut_delta": p and p[1]}
         for w, p in zip(("18m", "15m", "5m", "1m", "30s"), capas, strict=True)]
    return profile_view({"timeframes": {"4h": {"bias": sesgo}, "1h": {"bias": sesgo}}}, m, "intradia")


SI, NO, CONTRA = (1e6, 5e6), (-1e6, -5e6), (-1e6, 5e6)


def test_un_conflicto_vota_cero_y_no_falta():
    casos = {(SI, SI, CONTRA): 2 / 3, (SI, CONTRA, CONTRA): 1 / 3, (SI, NO, CONTRA): 0.0, (CONTRA, CONTRA, CONTRA): 0.0, (NO, CONTRA, None): -0.5}
    for capa, nota in casos.items():
        v = _perfil([*capa, SI, SI])
        c = v["layers"]["confirmacion"]
        assert c["score"] == pytest.approx(nota, abs=0.01), capa
        assert v["missing_data"] == (["confirmacion: 2/3"] if None in capa else []), capa
        assert (c["bias"] == "conflicto") is (nota == 0), (capa, c["bias"])


def test_la_capa_en_conflicto_dice_por_que():
    v = _perfil([SI, SI, SI, CONTRA, CONTRA])
    dicho = "contado y futuros no van juntos en 2 de 2 marcos de la capa"
    assert dicho in str(v["contradictions"])
    for d in ("long", "short"):
        e = hypothesis_evidence(None, v, {}, direction=d)["evidence"]
        assert [x["detail"] for x in e["pendiente"] if x["signal"] == "Capa gatillo"] == [dicho]
    assert "las temporalidades de la capa se contradicen entre si" in str(_perfil([SI, SI, SI, SI, NO])["contradictions"])


@pytest.mark.parametrize("sesgo", ["alcista", "bajista", "neutral"])
def test_cada_capa_va_a_una_sola_lista(sesgo):
    v = _perfil([SI] * 5, sesgo)
    donde = {d: [k for k, x in hypothesis_evidence(None, v, {}, direction=d)["evidence"].items() if any(i["signal"] == "Capa contexto" for i in x)]
             for d in ("long", "short")}
    assert donde == {"alcista": {"long": ["a_favor"], "short": ["en_contra"]}, "bajista": {"long": ["en_contra"], "short": ["a_favor"]},
                     "neutral": {"long": ["neutral"], "short": ["neutral"]}}[sesgo]


# ---------------------------------------------------------------- F6 · hasta cuando es «actual»
@pytest.mark.asyncio
@pytest.mark.parametrize(("hace", "hay"), [(900, True), (901, False)])
async def test_el_borde_del_funding_y_cada_tasa_con_su_hora(hace, hay):
    async with mercado("funding_rate", "predicted_funding_rate") as c, c.transaction():
        ahora = await c.fetchval("SELECT now()")
        for t, p, ts, tasa in (("funding_rate", "fr", ahora - hace * SEG, 0.02), ("predicted_funding_rate", "pfr", ahora - 60 * SEG, 0.03)):
            for i, x in ((ts - 5 * MIN, 0.01), (ts, tasa)):
                await c.execute(f"INSERT INTO {t} (ts,symbol,interval,{p}_open,{p}_high,{p}_low,{p}_close) VALUES ($1,$2,'5min',$3,$3,$3,$3)", i, S, x)
        assert await edad.funding_actual(c, S, ahora) == (0.02 if hay else None, (ahora - hace * SEG).isoformat())
        assert await edad.funding_previsto(c, S, ahora) == (0.03, (ahora - 60 * SEG).isoformat())
        assert await edad.funding_actual(c, "OTRA", ahora) == (None, None)
        f = await funding_context(c, S)
    # la ruta lee su reloj un poco despues: solo se le pide lo que no depende de ese instante
    assert f["predicted_pct"] == 0.03 and f["current_ts"] == (ahora - hace * SEG).isoformat()
    if not hay:
        assert (f["current_pct"], f["annualized_pct"]) == (None, None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("hace", "hay"), [(180, True), (181, False)])
async def test_el_borde_del_precio(hace, hay):
    async with mercado("ohlcv") as c, c.transaction():
        ahora = await c.fetchval("SELECT now()")
        await vela(c, ahora - hace * SEG, 123)
        assert await edad.precio_actual(c, S, ahora) == (123 if hay else None)


@pytest.mark.asyncio
@pytest.mark.parametrize(("hace", "hay"), [(2, True), (5, False)])
async def test_el_mapa_y_las_barreras_no_llaman_actual_a_un_precio_viejo(hace, hay):
    async with mercado("ohlcv", "liquidations_realtime", "market_feed_health", "data_gap", "daily_session_agg", "spot_trades_agg",
                       "futures_trades_agg", "orderbook_snapshot") as c:
        ahora = await c.fetchval("SELECT now()")
        await c.executemany(
            "INSERT INTO ohlcv (ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx) VALUES ($1,$2,$3,$4,$5,$6,$4,10,5,1,1)",
            [(ahora.replace(hour=0, minute=0, second=0, microsecond=0) - i * paso, S, iv, 100.0 + i % 7, 101.0 + i % 7, 99.0 + i % 7)
             for iv, paso in (("daily", DIA), ("4hour", 4 * HORA)) for i in range(1, 150)])
        await vela(c, ahora - hace * MIN, 103)
        for v in ("binance", "bybit"):
            await salud(c, v)
        mapa, barreras = await liquidation_map(c, S), await price_barriers(c, S)
    assert mapa.get("current_price") == barreras.get("current_price") == (103 if hay else None)


# ---------------------------------------------------------------- F8 · el desvio del flujo neto
def _dia(neto, bolsas, minutos_=60, sin_oir=0):
    return [{"venue": v, "minutos": minutos_, "sin_oir": sin_oir, "compra": 1000 + neto, "venta": 1000, "compra_grande": 100 + neto,
             "venta_grande": 100} for v in bolsas]


@pytest.mark.parametrize(("grupo", "falta", "hay"), [("futuros", 30, True), ("futuros", 31, False), ("spot", 24, True), ("spot", 25, False)])
def test_el_90_por_ciento_es_el_de_cada_grupo(grupo, falta, hay):
    from app.orderflow import VENUES_CELDA, VENUES_SPOT

    propias = [v for v in VENUES_CELDA if (v in VENUES_SPOT) == (grupo == "spot")]
    hoy = _dia(5, VENUES_CELDA)
    next(f for f in hoy if f["venue"] == propias[0])["minutos"] -= falta
    dias = [hoy] + [_dia(d % 3, VENUES_CELDA) for d in range(8)]
    g = {n: _grupo(dias, n, set(range(1, 9)), 60) for n in ("futuros", "spot")}
    otro = g["spot" if grupo == "futuros" else "futuros"]
    assert (g[grupo]["desvio_z"] is not None) is hay and otro["desvio_z"] is not None
    if not hay:
        assert g[grupo]["motivo"].startswith(f"el rango actual cubre {60 * len(propias) - falta} de {60 * len(propias)} minutos-venue")
        assert g[grupo]["neto_usd"] is not None  # la suma de lo oido sigue: lo que se calla es compararla


# ---------------------------------------------------------------- F10 · el historico contado y futuros
FIN = datetime(2026, 9, 2, tzinfo=UTC)


async def _historico(perp=(), spot=(), desde=-1):
    async with mercado("ohlcv", "data_gap") as c:
        orden = list(range(desde, 12))
        random.Random(3).shuffle(orden)
        for i in orden:
            for simbolo, faltan in ((S, perp), (SPOT_HISTORY_MAP[S], spot)):
                if i not in faltan:
                    await vela(c, FIN - (i + 1) * 4 * HORA, 100, 10, "4hour", simbolo)
        return await spot_perp_flow(c, S, "4hour", 2, FIN - 2 * DIA, FIN)


@pytest.mark.asyncio
@pytest.mark.parametrize("faltan", [{0}, {5}, {11}, {3, 4, 5}])
@pytest.mark.parametrize("pata", ["perp", "spot"])
async def test_un_hueco_se_ve_en_cualquier_sitio_y_pata(faltan, pata):
    r = await _historico(**{pata: faltan})
    assert (r["buckets"], r["buckets_with_both_legs"], r["status"]) == (12, 12 - len(faltan), "PARTIAL"), r["status"]


@pytest.mark.asyncio
async def test_una_vela_que_falta_en_las_dos_patas_tambien():
    r = await _historico(perp={5}, spot={5})
    assert (r["buckets"], r["buckets_with_both_legs"]) == (12, 11)


@pytest.mark.asyncio
async def test_la_historia_que_empieza_despues_no_es_un_hueco():
    r = await _historico(perp=range(6, 12), spot=range(6, 12))
    assert (r["buckets"], r["status"]) == (6, "COMPLETE")


# ---------------------------------------------------------------- F11 y F12 · la edad del basis y los decimales
@pytest.mark.parametrize(("fut", "spot", "edad_s"), [(2.0, 7.0, 7.0), (7.0, 2.0, 7.0), (None, 3.0, 3.0), (0.0, 0.0, 0.0), (None, None, None)])
def test_la_edad_del_basis_es_la_de_la_pata_mas_vieja(fut, spot, edad_s):
    m = metric_quality([], {"basis_detail": {"fut_age_seconds": fut, "spot_age_seconds": spot}})["metrics"]
    assert next(x for x in m if x["metric"] == "Basis perp-spot")["latency_seconds"] == edad_s


@pytest.mark.parametrize(("valor", "texto"), [(118.6, "118.6"), (121.45, "121.45"), (100.0, "100"), (9_999.99, "9,999.99"), (10_000.0, "10,000"),
                                              (87_654.3, "87,654.3"), (0.000123, "0.000123"), (0.5, "0.5"), (1.0, "1")])
def test_los_decimales_del_activo(valor, texto):
    assert _precio(valor) == texto


@pytest.mark.parametrize(("valor", "sale"), [(0.00001234, 0.000012), (-0.00004, -0.00004), (0.0, 0.0), (0.12344, 0.1234), (123456.789, 123457)])
def test_lo_pequeno_no_se_redondea_a_cero(valor, sale):
    assert _round_number(valor) == pytest.approx(sale, rel=1e-3) and (_round_number(valor) == 0) is (valor == 0)


# ---------------------------------------------------------------- OJO6-07 y 08 · la racha, la pendiente y lo que no se pudo mirar
def _sesiones(*dias, flujo=1e6):
    return [{"session_date": date(2026, 9, d), "cvd_spot_usd": flujo, "cumulative_spot": flujo * i, "price_close": 100.0} for i, d in enumerate(dias, 1)]


@pytest.mark.parametrize(("dias", "racha"), [((1, 2, 3), 3), ((1, 3), 1), ((1, 2, 4, 5), 2), ((5,), 1), ((), 0)])
def test_la_racha_acaba_donde_dos_sesiones_no_son_seguidas(dias, racha):
    assert racha_diaria(_sesiones(*dias)) == racha
    assert racha_diaria(_sesiones(*dias, flujo=-1e6)) == -racha


def test_una_sesion_sin_medir_o_a_cero_corta():
    for valor in (None, 0.0):
        filas = _sesiones(1, 2, 3, 4)
        filas[1]["cvd_spot_usd"] = valor
        assert racha_diaria(filas) == 2


def test_la_pendiente_no_cruza_la_fecha_que_no_esta():
    casos = {(1, 2, 3, 4): (4, 1e6), (1, 2, 3, 7): (1, None), (1, 4, 5): (2, 1e6)}
    for dias, dice in casos.items():
        r = evaluate_setups({}, _sesiones(*dias))
        assert (r["daily_streak"], r["daily_slope"]) == dice, dias


ENTERO = {"cvd_spot_24h": 1e6, "price_dir_1h": 1.0, "oi_chg_24h_pct": 1.0, "fr_avg": 0.01, "liq_ratio_24h": 1.0, "oi_vol_24h_ratio": 0.6,
          "btr_15m": 0.5, "btr_1h": 0.5, "btr_24h": 0.5}


def test_lo_que_mira_cada_condicion_es_lo_que_lee():
    leidos: set = set()

    class Espia(dict):
        def get(self, k, d=None):
            leidos.add(k)
            return super().get(k, d)

    for s in SETUPS:
        for c in s["conditions"]:
            leidos.clear()
            for x in (-1e9, 0.0, 1e9):  # a los dos lados de cualquier umbral, para que un «and» no se quede a medias
                for y in (-1e9, 1e9):
                    c.predicate(Espia({k: (x if i % 2 else y) for i, k in enumerate(sorted(c.mira))}))
            assert leidos == set(c.mira), c.text


@pytest.mark.parametrize("quita", [*ENTERO, "daily_streak"])
def test_un_dato_que_falta_solo_calla_sus_condiciones(quita):
    filas = _sesiones(1, 2, 3)
    antes = evaluate_setups(ENTERO, filas)
    ahora = evaluate_setups({k: v for k, v in ENTERO.items() if k != quita}, [] if quita == "daily_streak" else filas)
    for s in ahora["setups"]:
        viejo = next(x for x in antes["setups"] if x["id"] == s["id"])
        assert viejo["sin_dato"] == []
        assert sorted(s["matched"] + s["missing"] + s["sin_dato"]) == sorted(viejo["matched"] + viejo["missing"])
        fuera = {"daily_streak", "daily_slope"} if quita == "daily_streak" else {quita}
        suyas = next(x for x in SETUPS if x["id"] == s["id"])["conditions"]
        assert sorted(s["sin_dato"]) == sorted(c.text for c in suyas if fuera & set(c.mira))


def test_sin_nada_que_mirar_no_hay_confianza_ni_principal():
    r = evaluate_setups({}, [])
    assert r["primary"] is None and {(s["confidence"], s["state"]) for s in r["setups"]} == {(None, None)}
    assert all(not s["missing"] and not s["matched"] for s in r["setups"])


# ---------------------------------------------------------------- sospechas probadas
@pytest.mark.asyncio
@pytest.mark.parametrize(("sin", "lee"), [((), True), ((1,), True), ((1, 2), True), ((1, 2, 3), False), ((7,), False)])
async def test_el_impacto_con_un_minuto_que_falta_no_se_lee(sin, lee, monkeypatch):
    corte = datetime(2026, 9, 2, 16, tzinfo=UTC)
    linea = {"p25": 1.0, "p50": 2.0, "p75": 3.0, "p90": 4.0, "samples": 5000}
    pedida = AsyncMock(return_value={})
    monkeypatch.setattr("app.scalp_logic.load_baselines", pedida)
    vistos = []
    monkeypatch.setattr("app.scalp_logic.baseline_band", lambda v, b: vistos.append(v) or {"band": None if v is None else "normal", **linea})
    async with mercado("ohlcv", "metric_baseline") as c:
        for k in range(1, 61):  # k: minutos antes del corte
            if k not in sin:
                await vela(c, corte - k * MIN, 100 + k % 5, 1000, compra=900)
        r = await market_impact(c, S, corte)
    i = next(n for n, w in enumerate(r["windows"]) if w["window"] == "15m")
    assert (vistos[i] is not None) is lee and (r["windows"][i]["reading"] is not None) is lee
    assert r["windows"][i]["impact_bps_per_musd"] is not None  # la cifra cruda sigue, con su cobertura


def test_el_prompt_no_cuenta_sesiones_que_cambian():
    assert not re.search(r"\b392\b|4 de 185", ANALYSIS_PROMPT)


# ---------------------------------------------------------------- F9 · el acumulado de la diferencia tampoco cruza la fecha que no esta
@pytest.mark.asyncio
async def test_el_acumulado_de_la_diferencia_no_cruza_una_fecha_sin_fila():
    async with mercado("daily_session_agg", "data_gap", "liquidations", "liquidations_realtime") as c:
        for i in (0, 1, 2, 5, 6):  # faltan dos fechas
            await c.execute("INSERT INTO daily_session_agg (session_date,symbol,cvd_spot_usd,cvd_fut_usd,price_open,price_close)"
                            " VALUES ($1,$2,3,1,100,101)", date(2026, 9, 1) + i * DIA, S)
        filas = (await daily_data(c, S, 20))["rows"]
    assert [(f["cumulative_spot"], f["cumulative_diff"]) for f in filas] == [(3, 2), (6, 4), (9, 6), (3, 2), (6, 4)]
