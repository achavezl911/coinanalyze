"""L39-P · una vela de 4hour o daily recien cerrada no se lee sin su ultima hora (app/datos/ohlcv.py finales).

`daily_agg` reescribe la vela en curso una vez por hora (a los 45 s): a las 04:00:31Z la de 00:00-04:00 ya ha cerrado y la
fila guarda lo de las 03:01. Medido en produccion: 45.467,1 guardado y 45.828,6 el cierre de verdad.

El banco es la tuberia real en pequeno: los minutos llegan 5 s despues de cerrar, las de 5min las hace rollup_5m y cada
pasada de `daily` escribe con upsert_ohlcv lo que el proveedor sabia al empezar. Volumenes enteros: las sumas son exactas.
  (a) la rejilla de relojes y pasadas: un segundo antes, el cierre, 30 s, 2 min y 61 min; hecha, sin hacer, fallida y
      empezada antes del cierre; el corte de once horas; el reloj de la maquina 2 s adelantado;
  (b) un simbolo refrescado y dos no; 47 de 48; las de 1min cuando falta una de 5min; una marca desalineada;
  (c) TODAS las lectoras: sin la pasada responden lo mismo que con ella; con 47 de 48, lo mismo que sin la vela;
  (d) con el corte en el pasado o la vela en curso guardada nada cambia; el latido de `daily` dice ok sin haber refrescado.

Con Postgres de prueba (TEST_DATABASE_URL): todo dentro de una transaccion que se deshace.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import asyncpg
import pytest

from app import daily_agg, delta_profile, scalp_logic
from app.config import SPOT_HISTORY_MAP
from app.datos import ohlcv as datos_ohlcv
from app.ingest import upsert_ohlcv
from app.rutas import contexto

BTC, ETH, SOL = PERPS = ("BTCUSDT_PERP.A", "ETHUSDT_PERP.A", "SOLUSDT_PERP.A")
SPOT = tuple(SPOT_HISTORY_MAP[s] for s in PERPS)
M, H, D = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
DUR = {"4hour": 4 * H, "daily": D}
DIA = datetime(2026, 12, 21, tzinfo=UTC)  # desde aqui hay minutos; antes, solo velas nativas ya definitivas
MEDIANOCHE = DIA + D
CIERRE = MEDIANOCHE + 4 * H  # 2026-12-22 04:00Z, el cierre de la vela medida
A_LAS_0301, DE_VERDAD = 45467.1, 45828.6


def _minuto(simbolo: str, ts: datetime) -> dict[str, float]:
    """La verdad de un minuto. Volumenes enteros y precios con un decimal, distintos por simbolo."""
    n = int((ts - DIA).total_seconds() // 60)
    k = 1 + (PERPS + SPOT).index(simbolo)
    abre = 45000 + 10 * k + (n * 37 % 9001) / 10
    cierra = 45000 + 10 * k + ((n + 1) * 37 % 9001) / 10
    if simbolo == BTC and ts == CIERRE - H:
        cierra = A_LAS_0301
    if simbolo == BTC and ts == CIERRE - M:
        cierra = DE_VERDAD
    v = 100 + (n * 7919 + k) % 50
    return {"t": ts.timestamp(), "o": abre, "h": max(abre, cierra) + 3, "l": min(abre, cierra) - 3, "c": cierra,
            "v": v, "bv": (n * 31 + k) % v, "tx": 10, "btx": 5}


def _agrega(simbolo: str, ts: datetime, hasta: datetime, marca: int = 0) -> dict[str, float]:
    """La vela que abre en ts con lo ocurrido antes de `hasta` (el minuto empezado, solo con su apertura)."""
    ms = [_minuto(simbolo, ts + i * M) for i in range(int((hasta - ts) // M))]
    if not ms:
        o = _minuto(simbolo, ts)["o"]
        ms = [{"o": o, "h": o, "l": o, "c": o, "v": 1, "bv": 0}]
    return {"t": ts.timestamp(), "o": ms[0]["o"], "h": max(m["h"] for m in ms), "l": min(m["l"] for m in ms),
            "c": ms[-1]["c"], "v": sum(m["v"] for m in ms) + marca, "bv": sum(m["bv"] for m in ms), "tx": 10, "btx": 5}


@lru_cache(None)
def _verdad(simbolo: str, intervalo: str, ts: datetime) -> dict[str, float]:
    return _agrega(simbolo, ts, ts + DUR[intervalo])


async def _pasada(c, empieza: datetime, simbolos=PERPS, *, sabe: datetime | None = None, marca: int = 0,
                  intervalos=("4hour", "daily")) -> None:
    """Una pasada de `daily` que empieza en `empieza` (el reloj de la maquina) y el proveedor conoce hasta `sabe`."""
    sabe = sabe or empieza
    fin = int(empieza.timestamp())
    for iv in intervalos:
        quien = (*simbolos, *(SPOT_HISTORY_MAP[s] for s in simbolos))
        n = int((sabe - DIA) // DUR[iv]) + 1
        carga = {s: [_agrega(s, DIA + i * DUR[iv], min(sabe, DIA + (i + 1) * DUR[iv]), marca) for i in range(n)]
                 for s in quien}
        # el inicio de la ventana, DIA: la de verdad es de 3 y 7 dias
        await upsert_ohlcv(c, carga, {s: s for s in quien}, int(DIA.timestamp()), fin, iv)


@lru_cache(None)
def _velas_1min(hasta: datetime) -> tuple:
    return tuple((DIA + i * M, s, "1min", *(_minuto(s, DIA + i * M)[k] for k in ("o", "h", "l", "c", "v", "bv", "tx", "btx")))
                 for s in PERPS for i in range(int((hasta - DIA) // M)))


@lru_cache(None)
def _historia() -> tuple:
    filas = []
    for s in PERPS + SPOT:
        for iv, n in (("4hour", 400), ("daily", 200)):
            for i in range(1, n + 1):
                m = _minuto(s, DIA - i * 173 * M)  # el paso de la serie: basta con que no sea plana
                filas.append((DIA - i * DUR[iv], s, iv, m["o"], m["h"], m["l"], m["c"], 1000 + i % 97, 300 + i % 251, 10, 5))
    return tuple(filas)


async def _siembra(c, ahora: datetime, pasadas=()) -> None:
    """Lo guardado a las `ahora`: la historia, los minutos que cerraron hace 5 s o mas y sus de 5min, y esas pasadas."""
    await c.execute("DELETE FROM ohlcv")
    await datos_ohlcv.upsert(c, list(_historia()))
    hasta = ahora - timedelta(seconds=5)
    await datos_ohlcv.upsert(c, list(_velas_1min(DIA + (hasta - DIA) // M * M)))
    await datos_ohlcv.rollup_5m(c, list(PERPS), int(DIA.timestamp()), int(ahora.timestamp()), False)
    for p in pasadas:
        await _pasada(c, **p) if isinstance(p, dict) else await _pasada(c, p)


@pytest.fixture
async def c():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    tx = conn.transaction()
    await tx.start()
    try:
        yield conn
    finally:
        await tx.rollback()
        await conn.close()


def _reloj(monkeypatch, ahora: datetime) -> None:
    class Reloj(datetime):
        @classmethod
        def now(cls, tz=None):
            return ahora.astimezone(tz)

    for modulo in (scalp_logic, delta_profile, contexto):
        monkeypatch.setattr(modulo, "datetime", Reloj)


async def _barra(c, simbolo: str, intervalo: str, corte: datetime) -> tuple:
    """(apertura, maximo, minimo, cierre, volumen en USD) de la ultima vela que _resample_highs_lows da por cerrada."""
    a = (await scalp_logic._resample_highs_lows(c, simbolo, int(DUR[intervalo].total_seconds()), 5, intervalo, corte))[-1]
    return a["bucket"], a["high"], a["low"], a["close"], a["volume_usd"]


def _espera(simbolo: str, intervalo: str, ts: datetime, marca: int = 0) -> tuple:
    v = _verdad(simbolo, intervalo, ts)
    return ts, v["h"], v["l"], v["c"], (v["v"] + marca) * v["c"]


S = timedelta(seconds=1)


# ----------------------------------------------------------------------------------------------------------- (a)
async def test_a_el_caso_medido_a_las_04_00_31(c):
    ahora = CIERRE + 31 * S
    await _siembra(c, ahora, [CIERRE - H + 61 * S])
    guardada = await c.fetchrow("SELECT close, volume FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND ts=$2",
                                BTC, MEDIANOCHE)
    assert guardada["close"] == A_LAS_0301  # lo que estaba guardado a las 04:00:31
    leida = await _barra(c, BTC, "4hour", ahora)
    assert leida[0] == MEDIANOCHE and leida[3] == DE_VERDAD
    assert leida == _espera(BTC, "4hour", MEDIANOCHE) and leida[4] > guardada["volume"] * DE_VERDAD


ANTES = -H + 45 * S  # la pasada de la hora anterior
CASOS = [
    # (reloj respecto al cierre, pasadas respecto al cierre, la ultima vela cerrada que se sirve: 0 la que cierra, -1 la anterior)
    ("un_segundo_antes", -S, [ANTES], -1),
    ("el_cierre", 0 * S, [ANTES], -1),  # el minuto 03:59 aun no ha llegado: 47 de 48
    ("4s", 4 * S, [ANTES], -1),
    ("5s", 5 * S, [ANTES], 0),
    ("30s_sin_hacer", 30 * S, [ANTES], 0),
    ("30s_empezada_antes_del_cierre", 30 * S, [ANTES, -S], 0),
    ("30s_empezada_en_el_cierre", 30 * S, [ANTES, 0 * S], 0),
    ("2min_hecha", 120 * S, [ANTES, 45 * S], 0),
    ("2min_fallida", 120 * S, [ANTES], 0),
    ("2min_empezada_antes_del_cierre", 120 * S, [ANTES, -S], 0),
    ("61min_hecha", 61 * M, [ANTES, 45 * S], 0),
    ("61min_hecha_dos_veces", 61 * M, [ANTES, 45 * S, 45 * S, H + 45 * S], 0),
    ("61min_fallida_y_luego_hecha", 61 * M, [ANTES, H + 45 * S], 0),
    ("61min_sin_hacer", 61 * M, [ANTES], 0),
]


@pytest.mark.parametrize("intervalo", ["4hour", "daily"])
@pytest.mark.parametrize(("reloj", "pasadas", "cual"), [x[1:] for x in CASOS], ids=[x[0] for x in CASOS])
async def test_a_la_rejilla_de_relojes_y_pasadas(c, intervalo, reloj, pasadas, cual):
    cierre = CIERRE if intervalo == "4hour" else MEDIANOCHE
    ahora = cierre + reloj
    await _siembra(c, ahora, [cierre + p for p in pasadas])
    ts = cierre - DUR[intervalo] + cual * DUR[intervalo]
    leida = await _barra(c, BTC, intervalo, ahora)
    if ts >= DIA:
        assert leida == _espera(BTC, intervalo, ts)
    else:
        assert leida[0] == ts  # la diaria anterior a los minutos: la de la historia


async def test_a_el_corte_de_once_horas_rehace_todas_las_que_cerraron(c):
    """2026-12-18: el proveedor fallo once horas. La vela en curso se quedo a medias y las siguientes no se escribieron."""
    ahora = CIERRE + 8 * H + 31 * S
    await _siembra(c, ahora, [CIERRE - H + 45 * S])
    velas = await scalp_logic._resample_highs_lows(c, BTC, 14400, 4, "4hour", ahora)
    assert [(v["bucket"], v["close"]) for v in velas] == [
        (t, _verdad(BTC, "4hour", t)["c"]) for t in (CIERRE - 8 * H, CIERRE - 4 * H, CIERRE, CIERRE + 4 * H)]
    # y vuelve: una pasada buena y todo es del proveedor
    await _pasada(c, CIERRE + 8 * H + 45 * S, marca=1)
    assert await _barra(c, BTC, "4hour", CIERRE + 8 * H + 2 * M) == _espera(BTC, "4hour", CIERRE + 4 * H, marca=1)


async def test_a_el_reloj_de_la_maquina_dos_segundos_adelantado(c):
    """A las 03:59:59 de verdad la maquina marca 04:00:01: ni el minuto 03:59 ni la vela siguiente existen."""
    maquina = CIERRE + S
    await _siembra(c, maquina - 2 * S, [CIERRE + ANTES, {"empieza": maquina, "sabe": maquina - 2 * S}])
    assert await _barra(c, BTC, "4hour", maquina) == _espera(BTC, "4hour", MEDIANOCHE - 4 * H)


# ----------------------------------------------------------------------------------------------------------- (b)
async def test_b_un_simbolo_refrescado_y_dos_no(c):
    ahora = CIERRE + 2 * M
    await _siembra(c, ahora, [CIERRE + ANTES, {"empieza": CIERRE + 45 * S, "simbolos": (BTC,), "marca": 7}])
    assert await _barra(c, BTC, "4hour", ahora) == _espera(BTC, "4hour", MEDIANOCHE, marca=7)  # la del proveedor
    for s in (ETH, SOL):
        assert await _barra(c, s, "4hour", ahora) == _espera(s, "4hour", MEDIANOCHE)  # rehecha con lo nuestro


async def test_b_un_intervalo_refrescado_y_el_otro_no(c):
    """El proveedor da las diarias y falla en las de 4 h: cada intervalo tiene su testigo."""
    ahora = MEDIANOCHE + 2 * M
    await _siembra(c, ahora, [MEDIANOCHE + ANTES,
                              {"empieza": MEDIANOCHE + 45 * S, "intervalos": ("daily",), "marca": 7}])
    assert await _barra(c, BTC, "daily", ahora) == _espera(BTC, "daily", DIA, marca=7)
    assert await _barra(c, BTC, "4hour", ahora) == _espera(BTC, "4hour", MEDIANOCHE - 4 * H)


@pytest.mark.parametrize("intervalo", ["4hour", "daily"])
@pytest.mark.parametrize("cual", [0, 20, -1])
@pytest.mark.parametrize("con_1min", [True, False])
async def test_b_con_una_vela_de_5min_menos(c, intervalo, cual, con_1min):
    """47 de 48 (287 de 288): con sus minutos se rehace desde 1min; sin ellos la vela falta. Da igual cual falte."""
    cierre = CIERRE if intervalo == "4hour" else MEDIANOCHE
    ahora = cierre + 31 * S
    await _siembra(c, ahora, [cierre + ANTES])
    ts = cierre + 5 * cual * M if cual < 0 else cierre - DUR[intervalo] + 5 * cual * M
    await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='5min' AND ts=$2", BTC, ts)
    # una marca que no cae en la rejilla no completa la cuenta
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                    " VALUES($1,$2,'5min',1,1,1,1,1,1,1,1)", ts + 30 * S, BTC)
    if not con_1min:
        await c.execute("DELETE FROM ohlcv WHERE symbol=$1 AND interval='1min' AND ts=$2", BTC, ts)
    leida = await _barra(c, BTC, intervalo, ahora)
    if con_1min:
        assert leida == _espera(BTC, intervalo, cierre - DUR[intervalo])
    else:
        assert leida[0] == cierre - 2 * DUR[intervalo]


# ----------------------------------------------------------------------------------------------------------- (c)
def _espia(monkeypatch, modulo, nombre: str) -> list:
    """Lo que la lectora le da a su calculo puro: ahi se ve la ultima vela aunque la respuesta no la ensene."""
    vistas: list = []
    original = getattr(modulo, nombre)

    def pasa(*a, **k):
        vistas.append((a, k))
        return original(*a, **k)

    monkeypatch.setattr(modulo, nombre, pasa)
    return vistas


async def _con_espia(monkeypatch, modulo, nombre, corrutina):
    with monkeypatch.context() as m:
        vistas = _espia(m, modulo, nombre)
        respuesta = await corrutina
    assert vistas
    return respuesta, vistas


async def _zona(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "zone_character_read", scalp_logic.zone_analysis(c, BTC, 45000, 46000, 60))


async def _rango_ventana(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "range_validate_read", scalp_logic.range_validate(c, BTC, 45000, 46000, 30))


async def _rango_previas(c, mp, ahora):
    # el tramo empieza hoy: la recien cerrada es la ultima de las 90 de referencia
    return await _con_espia(mp, scalp_logic, "range_validate_read", scalp_logic.range_validate(
        c, BTC, 45000, 46000, start_date=ahora.date(), end_date=ahora.date() + D))


async def _rango_fechas(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "range_validate_read", scalp_logic.range_validate(
        c, BTC, 45000, 46000, start_date=ahora.date() - 30 * D, end_date=ahora.date()))


async def _rango_previas_ventana(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "range_validate_read", scalp_logic.range_validate(c, BTC, 45000, 46000, 0))


async def _wyckoff(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "wyckoff_auto_read", scalp_logic.wyckoff_context(c, BTC))


async def _ruptura(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "breakout_read", scalp_logic.level_breakout(c, BTC, 45500, True))


async def _memoria(c, mp, ahora):
    return await _con_espia(mp, scalp_logic, "market_memory_read", scalp_logic.market_memory(c, BTC))


async def _barreras(c, mp, ahora):
    return await scalp_logic.price_barriers(c, BTC)


async def _confirmacion(c, mp, ahora):
    return await scalp_logic.setup_confirmation_bundle(c, BTC, "swing")


async def _perfil(c, mp, ahora):
    return await _con_espia(mp, delta_profile, "profile_read", delta_profile.delta_profile(c, BTC, "4hour", 60))


def _basal(etiqueta, segundos, partes):
    async def lee(c, mp, ahora):
        await c.execute("DELETE FROM metric_baseline")
        for metrica, expresion in daily_agg.BASELINE_METRICS.items():
            assert await daily_agg._store_baseline(c, PERPS, etiqueta, segundos, "4hour", partes, metrica, expresion,
                                                   ahora) == 3
        return [{k: v for k, v in dict(f).items() if k != "updated_at"}
                for f in await c.fetch("SELECT * FROM metric_baseline ORDER BY symbol, metric")]
    return lee


FILA_FIJA_SQL = """
SELECT 150::bigint AS bloques, 300::bigint AS observaciones, 300::bigint AS pares_bloque_lado,
       0.01::numeric AS ventaja_bruta_pct, 0.001::numeric AS ventaja_neta_pct, 0.05::numeric AS coste_entrada_pct,
       0.05::numeric AS coste_entrada_por_obs_pct, 2::numeric AS t_neta,
       $3::timestamptz - interval '149 hours' AS arco_desde, $3::timestamptz - interval '1 hour' AS arco_hasta,
       300::bigint AS filas_resultado, 200::bigint AS filas_calculadas, 7::bigint AS filas_sin_libro,
       $1::text AS s, $2::timestamptz AS d, $4::int AS h
"""


async def _alcance(c, mp, ahora):
    with mp.context() as m:
        m.setattr(contexto, "BASE_RATE_SQL", FILA_FIJA_SQL)
        m.setattr(contexto, "_BASE_RATE_CACHE", {})
        r = await contexto.signal_base_rate(c, BTC)
    assert r["alcance"]["available"] or "sin el cierre de" in r["alcance"]["motivo"], r
    # las ventanas comparadas cuentan ademas la diaria EN CURSO en cuanto esta guardada (ya era asi; no es de L39-P)
    return r["alcance"].get("ret_de_la_ventana_pct"), r["alcance"].get("dias_de_la_ventana")


LECTORAS_4H = {"barreras": _barreras, "zona": _zona, "ruptura": _ruptura, "confirmacion": _confirmacion,
               "perfil": _perfil, "basal_4h": _basal("4h", 14400, 1), "basal_8h": _basal("8h", 28800, 2),
               "basal_1d": _basal("1d", 86400, 6)}
LECTORAS_1D = {"barreras": _barreras, "rango_ventana": _rango_ventana, "rango_previas": _rango_previas,
               "rango_fechas": _rango_fechas, "rango_previas_ventana": _rango_previas_ventana, "wyckoff": _wyckoff,
               "memoria": _memoria, "alcance": _alcance}
TODAS = [("4hour", CIERRE, n, f) for n, f in LECTORAS_4H.items()] + [("daily", MEDIANOCHE, n, f) for n, f in LECTORAS_1D.items()]
# basal_8h y basal_1d agregan varias de 4 h: su cubo cierra a las 08:00 y a las 00:00
DONDE = {"basal_8h": MEDIANOCHE + 8 * H, "basal_1d": MEDIANOCHE}


@pytest.mark.parametrize(("intervalo", "cierre", "nombre", "lee"), TODAS, ids=[f"{x[0]}-{x[2]}" for x in TODAS])
async def test_c_cada_lectora_responde_sin_la_pasada_lo_mismo_que_con_ella(c, monkeypatch, intervalo, cierre, nombre, lee):
    cierre = DONDE.get(nombre, cierre)
    ahora = cierre + 31 * S
    _reloj(monkeypatch, ahora)
    await _siembra(c, ahora, [cierre + ANTES])
    sin_pasada = await lee(c, monkeypatch, ahora)
    # 47 de 48 y sin sus minutos: lo mismo que si la fila de esa vela no estuviera
    async with _deshace(c):
        await c.execute("DELETE FROM ohlcv WHERE interval IN ('5min','1min') AND ts=$1", cierre - 5 * M)
        incompleta = await lee(c, monkeypatch, ahora)
        # la vela ausente de antes: sin su fila y con la siguiente ya guardada, que es lo que hace definitivas a las demas
        await _pasada(c, cierre + 45 * S)
        await c.execute("DELETE FROM ohlcv WHERE (interval='4hour' AND ts=$1) OR (interval='daily' AND ts=$2)",
                        cierre - 4 * H, cierre - D)  # las barreras leen los dos intervalos
        ausente = await lee(c, monkeypatch, ahora)
    await _pasada(c, cierre + 45 * S)
    con_pasada = await lee(c, monkeypatch, ahora)
    assert sin_pasada == con_pasada
    assert incompleta == ausente
    assert incompleta != con_pasada  # la vela pesa en la respuesta: si no, lo de arriba no probaria nada


@asynccontextmanager
async def _deshace(c):
    tx = c.transaction()
    await tx.start()
    try:
        yield
    finally:
        await tx.rollback()


@pytest.mark.parametrize("intervalo", ["4hour", "daily"])
async def test_c_spot_contra_perp_rehace_el_perp_y_el_spot_falta(c, monkeypatch, intervalo):
    """Del spot del proveedor no hay velas de 5min ni de 1min: su pata sale como el hueco que la ruta ya declara."""
    cierre = CIERRE if intervalo == "4hour" else MEDIANOCHE
    ahora = cierre + 31 * S
    _reloj(monkeypatch, ahora)
    await _siembra(c, ahora, [cierre + ANTES])
    r = await scalp_logic.spot_perp_flow(c, BTC, intervalo, 30)
    v = _verdad(BTC, intervalo, cierre - DUR[intervalo])
    ultima = r["rows"][-1]
    assert (ultima["ts"], ultima["close"]) == (cierre - DUR[intervalo], v["c"])
    assert ultima["perp_volume_usd"] == v["v"] * v["c"] and ultima["perp_delta_usd"] == (2 * v["bv"] - v["v"]) * v["c"]
    assert ultima["spot_volume_usd"] is None and ultima["spot_delta_usd"] is None and ultima["vote"] is None
    assert r["status"] == "PARTIAL" and r["buckets_with_both_legs"] == r["buckets"] - 1
    await _pasada(c, cierre + 45 * S)
    con = await scalp_logic.spot_perp_flow(c, BTC, intervalo, 30)
    assert con["status"] == "COMPLETE" and con["rows"][:-1] == r["rows"][:-1]


# ----------------------------------------------------------------------------------------------------------- (d)
@pytest.mark.parametrize("intervalo", ["4hour", "daily"])
async def test_d_en_el_pasado_y_con_la_vela_en_curso_guardada_nada_cambia(c, intervalo):
    """Todas las filas guardadas, tal cual: la regla solo mira la ultima, y esta en curso. Sin velas de 5min ni de 1min."""
    await _siembra(c, CIERRE + 2 * M, [CIERRE + 45 * S])
    await c.execute("DELETE FROM ohlcv WHERE interval IN ('5min','1min')")
    columnas = "symbol,interval,ts,open,high,low,close,volume,buy_volume,delta"
    for s in PERPS + SPOT:
        todas = await c.fetch(f"SELECT {columnas} FROM ohlcv WHERE symbol=$1 AND interval=$2 ORDER BY ts", s, intervalo)
        for corte in (CIERRE + 2 * M, CIERRE, CIERRE - S, MEDIANOCHE, MEDIANOCHE - 9 * D):
            assert await c.fetch(f"SELECT {columnas} FROM (SELECT {columnas} FROM ohlcv"
                                 f" {datos_ohlcv.finales('$1', intervalo, '$2')}) v ORDER BY ts", s, corte) == todas


async def test_d_sin_ninguna_fila_no_se_inventa_ninguna(c):
    await _siembra(c, CIERRE + 31 * S)
    await c.execute("DELETE FROM ohlcv WHERE interval='4hour'")
    assert await scalp_logic._resample_highs_lows(c, BTC, 14400, 5, "4hour", CIERRE + 31 * S) == []


async def test_d_el_latido_de_daily_dice_ok_sin_haber_refrescado_y_la_regla_no_le_cree(c, monkeypatch):
    """La pasada de verdad (daily_agg.cycle) con el proveedor caido: latido ok y posterior al cierre, vela a medias."""
    class Caido:
        async def history(self, *a, **k):
            raise RuntimeError("el proveedor no contesta")

    class Pool:
        @asynccontextmanager
        async def acquire(self):
            yield c

    ahora = CIERRE + 31 * S
    await _siembra(c, ahora, [CIERRE + ANTES])
    await daily_agg.cycle(Pool(), Caido(), None, aplicar_retencion=False)
    latido = await c.fetchrow("SELECT status, detail, updated_at > $1 AS posterior FROM pipeline_heartbeat"
                              " WHERE service='daily'", datetime.now(UTC) - H)
    assert latido["status"] == "ok" and latido["posterior"]
    assert latido["detail"].startswith("daily_candles=0,h4_candles=0,spot_candles=0,")
    assert (await c.fetchval("SELECT close FROM ohlcv WHERE symbol=$1 AND interval='4hour' AND ts=$2", BTC, MEDIANOCHE)
            != DE_VERDAD)
    assert (await _barra(c, BTC, "4hour", ahora))[3] == DE_VERDAD


def test_d_las_lectoras_de_scalp_logic_pasan_por_la_regla():
    """Una lectora nueva de 4hour o daily que no la use cae aqui: la rejilla de arriba solo ve las que conoce."""
    import inspect
    import re

    for modulo in (scalp_logic, delta_profile):
        fuente = inspect.getsource(modulo)
        for m in re.finditer(r"FROM ohlcv\s+\"?\s*\"?WHERE symbol=\$\d AND interval='(4hour|daily)'", fuente):
            pytest.fail(f"{modulo.__name__}:{fuente[: m.start()].count(chr(10)) + 1} lee {m[1]} sin finales()")
