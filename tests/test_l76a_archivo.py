"""L76-A (MED-6, punto 20): coinalyze-recupera cierra una vez al dia lo que la fuente ya no sirve, con su prueba.

Postgres de verdad, una fuente doblada que apunta cada peticion, y K04 ENTERO juzgando las filas que quedan cerradas.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from l76a_base import ayer, esquema, k04, nombre  # noqa: F401 -- las fixtures

import scripts.recupera_huecos as rh
from app.coinalyze import CoinalyzeError, Historial
from app.data_gaps import (
    GapRequirement,
    blocking_requirement_keys,
    record_data_gap,
    record_event_stream_loss,
)
from scripts.archive_beyond_horizon import _sondea_ancho

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
MIN, HORA, DIA = timedelta(minutes=1), timedelta(hours=1), timedelta(days=1)
PERMITIDOS = frozenset({BTC, ETH})


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global AHORA, VIEJO, LI, LF
    AHORA = datetime.now(UTC).replace(second=0, microsecond=0)
    VIEJO = datetime.fromtimestamp(ayer(), UTC) - 20 * DIA + 6 * HORA  # fuera de todos los horizontes
    LI, LF = VIEJO + 2 * MIN, VIEJO + 38 * MIN  # el hueco de liquidaciones


class Fuente:
    """Sirve un bucket por cadencia desde `desde` (y lo de `extra`), menos lo de `salta`. `falla`: que peticiones dan error."""

    def __init__(self, desde=None, *, salta=(), extra=(), muda=False, falla=lambda n: None):
        self.desde, self.salta, self.extra, self.muda, self.falla = desde or AHORA - 23 * HORA, set(salta), set(extra), muda, falla
        self.pedidas: list[tuple[str, str, datetime, datetime]] = []

    async def history(self, endpoint, symbols, *, interval, start_ts, end_ts):
        ini, fin = datetime.fromtimestamp(start_ts, UTC), datetime.fromtimestamp(end_ts, UTC)
        self.pedidas.append((endpoint, symbols[0], ini, fin))
        if (exc := self.falla(len(self.pedidas))) is not None:
            raise exc
        paso = {"1min": MIN, "5min": 5 * MIN}[interval]
        marcas, t = {x for x in self.extra if ini <= x <= fin}, max(ini, rh._techo(self.desde, paso))
        while t <= fin:
            marcas.add(t)
            t += paso
        sale = Historial()
        sale[symbols[0]] = [] if self.muda else [{"t": int(t.timestamp())} for t in sorted(marcas - self.salta)]
        return sale


async def hueco(c, ini, fin, *, feed="ohlcv_1min", symbol=BTC, exchange="binance", gran="1min", origen="prueba") -> int:
    return await record_data_gap(c, feed=feed, feed_class="cadence", exchange=exchange, market="perpetual", symbol=symbol,
                                 granularity=gran, start=ini, end=fin, evidence_type="missing_interval", detection_reason="r",
                                 detection_source=origen, expected_cadence={"1min": MIN, "5min": 5 * MIN}[gran])


async def pasada(c, fuente, **k) -> dict:
    return await rh.archiva_lo_agotado(c, fuente, ahora=k.pop("ahora", AHORA), permitidos=PERMITIDOS, **k)


async def estados(c) -> dict[int, tuple[str, str | None]]:
    return {f["id"]: (f["status"], f["m"]) for f in await c.fetch(
        "SELECT id, status, recovery_metadata->>'method' AS m FROM data_gap ORDER BY id")}


ABIERTO, HORIZONTE, AUSENCIA = ("unresolved", None), ("unrecoverable", "provider_horizon_exhausted"), ("unrecoverable", "source_response_absence")
SIN_EVENTOS = ("unrecoverable", "liquidaciones_sin_eventos")


# --------------------------------------------------------------------------------------------- lo que la fuente no sirve
async def test_la_corrida_del_timer_cierra_lo_que_lleva_dias_sin_resolver(esquema, k04, monkeypatch, tmp_path):  # noqa: F811
    """La regresion de MED-6: 794 filas de mas de 24 h y 0 intentos. La corrida entera, sin nada del arreglo por su nombre."""
    esq, c = esquema
    for d in range(3):
        await hueco(c, VIEJO + d * DIA, VIEJO + d * DIA + 5 * MIN)
    fuente = Fuente()

    class Cliente:
        def __init__(self, *_):
            pass

        async def __aenter__(self):
            return fuente

        async def __aexit__(self, *_):
            return None

    async def crea(*_a, **_k):
        return await asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=1, max_size=2, server_settings={
            "search_path": f"{esq},public", "timezone": "UTC"})
    monkeypatch.delenv("RECUPERA_ARCHIVA", raising=False)
    for que, valor in {"LATIDO": tmp_path / "latido.json", "CoinalyzeClient": Cliente, "create_pool": crea,
                       "get_settings": lambda: SimpleNamespace(COINALYZE_RATE_LIMIT_UNITS=35, COINALYZE_BASE_URL="x", API_KEY="x",
                                                               SYMBOLS=[BTC], DERIVADOS_RETENTION_DAYS=90)}.items():
        monkeypatch.setattr(rh, que, valor)
    rh.escribe_latido(rh.LATIDO, await rh.run(60))
    assert [f["status"] for f in await c.fetch("SELECT status FROM data_gap")] == ["unrecoverable"] * 3
    rc, texto = k04()
    assert rc == 0, texto
    assert json.loads(rh.LATIDO.read_text())["archivo"]["horizonte"] == 3


async def test_cierra_lo_agotado_por_serie_y_dia_y_k04_lo_sostiene(esquema, k04, capsys):  # noqa: F811
    _, c = esquema
    for i in (300, 0, 60):  # en desorden: un dia de BTC
        await hueco(c, VIEJO + i * MIN, VIEJO + (i + 5) * MIN)
    await hueco(c, VIEJO, VIEJO + 5 * MIN, symbol=ETH)
    await hueco(c, VIEJO + DIA, VIEJO + DIA + 5 * MIN)
    await hueco(c, VIEJO, VIEJO + 5 * MIN, feed="open_interest_5min", exchange="bybit", gran="5min")
    assert k04()[0] == 1
    f = Fuente()
    pide = [GapRequirement(str(i), "ohlcv_1min", "binance", "perpetual", BTC, VIEJO + i * MIN, VIEJO + (i + 1) * MIN) for i in range(400)]
    tapaban = await blocking_requirement_keys(c, pide)
    estado = await pasada(c, f)
    assert set((await estados(c)).values()) == {HORIZONTE}
    assert estado == {"cursor": 0, "pasada": AHORA.isoformat(), "mirados": 6, "horizonte": 6}
    assert len(f.pedidas) == 8  # cuatro grupos: una pregunta ancha y un control cada uno
    assert f.pedidas[0][2:] == (VIEJO - 2 * HORA, VIEJO + 305 * MIN + 2 * HORA - timedelta(seconds=1))
    assert ("open-interest-history", "BTCUSDT.6") in {p[:2] for p in f.pedidas}  # a cada bolsa, su simbolo
    lineas = [x for x in capsys.readouterr().err.splitlines() if ": archivo " in x]
    assert len(lineas) == 4 and "ohlcv_1min@binance BTCUSDT_PERP.A" in lineas[0] and "3 hueco(s), horizonte 3; control 1" in lineas[0]
    rc, texto = k04()
    assert rc == 0, texto
    # diferencial: 'unrecoverable' tapa lo mismo que 'unresolved', asi que ninguna cifra servida cambia
    assert await blocking_requirement_keys(c, pide) == tapaban and len(tapaban) == 15
    # repetida, no toca nada ni pregunta
    antes, f = await c.fetch("SELECT * FROM data_gap ORDER BY id"), Fuente()
    assert await pasada(c, f) == {"cursor": 0, "pasada": AHORA.isoformat()}
    assert await c.fetch("SELECT * FROM data_gap ORDER BY id") == antes and f.pedidas == []


async def test_rodeado_es_ausencia_y_servido_o_en_la_frontera_sigue_abierto(esquema, k04):  # noqa: F811
    _, c = esquema
    ini = rh._techo(AHORA - 40 * HORA, HORA)
    rodeado, servido = await hueco(c, ini, ini + 5 * MIN), await hueco(c, ini + 60 * MIN, ini + 65 * MIN)
    frontera = await hueco(c, ini - 5 * HORA, ini - 5 * HORA + 5 * MIN, symbol=ETH)
    f = Fuente(ini - 5 * HORA + 5 * MIN, salta=[ini + k * MIN for k in range(5)])
    estado = await pasada(c, f)
    e = await estados(c)
    assert (e[rodeado], e[servido], e[frontera]) == (AUSENCIA, ABIERTO, ABIERTO)
    assert {k: estado[k] for k in ("ausencia", "la_fuente_lo_sirve", "en_la_frontera")} == {
        "ausencia": 1, "la_fuente_lo_sirve": 1, "en_la_frontera": 1}
    meta = json.loads(await c.fetchval("SELECT recovery_metadata FROM data_gap WHERE id=$1", rodeado))
    assert meta["proof_source"] == rh.ARCHIVO_PROOF and meta["window_returned_rows"] == 0
    assert ": 2 sin resolver de mas de 24 h" in k04()[1]


RED, LIMITE = CoinalyzeError("Network failure calling x"), CoinalyzeError("Retries exhausted calling x")


@pytest.mark.parametrize(("fuente", "motivo"), [
    pytest.param(lambda: Fuente(falla=lambda n: RED), "error", id="red en la pregunta"),
    pytest.param(lambda: Fuente(falla=lambda n: LIMITE if n % 2 == 0 else None), "error", id="429 en el control"),
    pytest.param(lambda: Fuente(falla=lambda n: httpx.RemoteProtocolError("Server disconnected")), "error", id="conexion cortada"),
    pytest.param(lambda: Fuente(muda=True), "control_vacio", id="fuente muda"),
    pytest.param(lambda: Fuente(AHORA + HORA), "control_vacio", id="control vacio"),
])
async def test_sin_prueba_no_cierra_nada(esquema, fuente, motivo):  # noqa: F811
    _, c = esquema
    for symbol in (BTC, ETH):
        for d in range(3):
            await hueco(c, VIEJO + d * DIA, VIEJO + d * DIA + 5 * MIN, symbol=symbol)
    antes, f = await c.fetch("SELECT * FROM data_gap ORDER BY id"), fuente()
    estado = await pasada(c, f)
    assert await c.fetch("SELECT * FROM data_gap ORDER BY id") == antes
    if motivo == "error":  # dos fallos seguidos y no se pide mas: sigue ahi en la corrida siguiente
        assert estado["error"] == 2 and estado["cursor"] == 2
    else:
        assert estado["control_vacio"] == 6 and estado["cursor"] == 0


async def test_una_serie_que_falla_no_para_a_las_demas(esquema):  # noqa: F811
    _, c = esquema
    a, b = await hueco(c, VIEJO, VIEJO + 5 * MIN), await hueco(c, VIEJO, VIEJO + 5 * MIN, symbol=ETH)
    estado = await pasada(c, Fuente(falla=lambda n: RED if n == 1 else None))
    e = await estados(c)
    assert (e[a], e[b], estado["error"], estado["horizonte"]) == (ABIERTO, HORIZONTE, 1, 1)


async def test_una_respuesta_con_filas_ilegibles_no_prueba_nada(esquema):  # noqa: F811
    _, c = esquema
    await hueco(c, VIEJO, VIEJO + 5 * MIN)

    class Rota(Fuente):
        async def history(self, *a, **k):
            sale = await super().history(*a, **k)
            sale.descartadas = 1
            return sale
    assert (await pasada(c, Rota()))["error"] == 1
    assert set((await estados(c)).values()) == {ABIERTO}


async def test_con_buckets_nuestros_dentro_no_se_cierra_entero(esquema):  # noqa: F811
    _, c = esquema
    medio, vacio = await hueco(c, VIEJO, VIEJO + 5 * MIN), await hueco(c, VIEJO + 10 * MIN, VIEJO + 15 * MIN)
    await c.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                    " VALUES($1,$2,'1min',1,1,1,1,1,1,1,1)", VIEJO + 4 * MIN, BTC)
    estado = await pasada(c, Fuente())
    e = await estados(c)
    assert (e[medio], e[vacio], estado["con_dato_dentro"]) == (ABIERTO, HORIZONTE, 1)
    assert await c.fetchval("SELECT count(*) FROM ohlcv") == 1


async def test_el_borde_del_horizonte(esquema):  # noqa: F811
    _, c = esquema
    borde = AHORA - 24 * HORA
    justo = await hueco(c, borde - 5 * MIN, borde)
    dentro = await hueco(c, borde - 4 * MIN, borde + MIN, symbol=ETH)
    ls = AHORA.replace(minute=0) - 200 * HORA
    otro = await hueco(c, ls - 5 * MIN, ls, feed="long_short_ratio", gran="5min")
    joven = await hueco(c, ls + 60 * MIN, ls + 65 * MIN, feed="long_short_ratio", gran="5min")
    await pasada(c, Fuente(AHORA - 3 * HORA))
    e = await estados(c)
    assert (e[justo], e[dentro], e[otro], e[joven]) == (HORIZONTE, ABIERTO, HORIZONTE, ABIERTO)


async def test_el_maximo_y_el_cursor(esquema):  # noqa: F811
    _, c = esquema
    ids = [await hueco(c, VIEJO + d * DIA, VIEJO + d * DIA + 5 * MIN) for d in range(5)]
    previo, vueltas = None, []
    for _ in range(3):
        previo = await pasada(c, Fuente(), previo=previo, maximo=2)
        vueltas.append((previo["cursor"], [i for i, e in (await estados(c)).items() if e == HORIZONTE]))
    assert vueltas == [(ids[1], ids[:2]), (ids[3], ids[:4]), (0, ids)]


async def test_las_anidadas_cuentan_para_el_maximo(esquema):  # noqa: F811
    """El archivador cierra tambien las filas que caben en la ventana: el tope es de filas cerradas, no de preguntas."""
    _, c = esquema
    await hueco(c, VIEJO, VIEJO + 30 * MIN)
    for k in range(3):
        await hueco(c, VIEJO + k * MIN, VIEJO + (k + 1) * MIN, origen="otro")
    estado = await pasada(c, Fuente(), maximo=3)
    cerradas = sum(e == HORIZONTE for e in (await estados(c)).values())
    assert cerradas <= 3 and estado["sin_sitio"] == 1
    await pasada(c, Fuente(), maximo=4)
    assert set((await estados(c)).values()) == {HORIZONTE}


async def test_el_reloj_corta_y_la_siguiente_sigue(esquema):  # noqa: F811
    _, c = esquema
    ids = [await hueco(c, VIEJO + d * DIA, VIEJO + d * DIA + 5 * MIN) for d in range(3)]
    estado = await pasada(c, f := Fuente(), tope_s=-1)
    assert (estado["cursor"], f.pedidas) == (ids[0] - 1, [])
    assert (await pasada(c, Fuente(), previo=estado))["horizonte"] == 3


async def test_un_grupo_que_no_acaba_no_se_come_la_corrida(esquema, capsys):  # noqa: F811
    """429 con esperas de 60 s: el grupo se deja, abierto, y el siguiente sigue; la conexion queda sana."""
    _, c = esquema
    a, b = await hueco(c, VIEJO, VIEJO + 5 * MIN), await hueco(c, VIEJO, VIEJO + 5 * MIN, symbol=ETH)

    class Lenta(Fuente):
        async def history(self, endpoint, symbols, **k):
            if symbols == [BTC]:
                await asyncio.sleep(3600)
            return await super().history(endpoint, symbols, **k)
    estado = await pasada(c, Lenta(), tope_grupo_s=2)
    e = await estados(c)
    assert (e[a], e[b], estado["error"], estado["horizonte"]) == (ABIERTO, HORIZONTE, 1, 1)
    assert "control error: TimeoutError" in capsys.readouterr().err


async def test_si_la_respuesta_del_grupo_trae_otras_horas_se_le_pregunta_a_el_solo(esquema):  # noqa: F811
    """Una respuesta cortada por el proveedor se leeria igual que un horizonte agotado."""
    _, c = esquema
    a, b = await hueco(c, VIEJO, VIEJO + 5 * MIN), await hueco(c, VIEJO + 10 * HORA, VIEJO + 10 * HORA + 5 * MIN)
    f = Fuente(extra=[VIEJO + 10 * HORA + k * MIN for k in range(-60, 60) if not 0 <= k < 5])
    await pasada(c, f)
    e = await estados(c)
    assert (e[a], e[b], len(f.pedidas)) == (HORIZONTE, AUSENCIA, 3)
    assert f.pedidas[2][2:] == (VIEJO - 2 * HORA, VIEJO + 5 * MIN + 2 * HORA - timedelta(seconds=1))


async def test_el_sondeo_del_grupo_es_el_de_la_pregunta_suelta():
    """Diferencial contra scripts/archive_beyond_horizon.py: mismos numeros y mismo veredicto, hueco a hueco."""
    azar = random.Random(20)
    vistos = set()
    for _ in range(150):
        densidad = azar.choice((0, .003, .02, .9))
        marcas = {VIEJO + k * MIN for k in range(-400, 900) if azar.random() < densidad}
        f = Fuente(AHORA + DIA, extra=marcas)
        gaps = []
        for k in range(4):
            ini = VIEJO + azar.randrange(0, 600) * MIN
            gaps.append(rh.DataGap(k, "ohlcv_1min", "cadence", "binance", "perpetual", BTC, "1min", ini,
                                   ini + azar.randrange(1, 90) * MIN, MIN, "unresolved"))
        todas = await rh._marcas(f, gaps[0], min(g.start for g in gaps) - 2 * HORA, max(g.end for g in gaps) + 2 * HORA)
        for g in gaps:
            suelto = await _sondea_ancho(f, g)
            assert rh._sondeo(g, todas) == suelto
            vistos.add(rh.decidir(g, sondeo=suelto, filas_control=1).accion)
    assert vistos == {"archivar_horizonte", "archivar_ausencia", "rechazar"}


# ------------------------------------------------------------------------------------------------------- las liquidaciones
async def evento(c, ts, *, venue="binance", symbol=BTC) -> None:
    await c.execute("INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)"
                    " VALUES ($1,$2,$3,'long',500,100,5,$4)", ts, symbol, venue, f"{venue}{symbol}{ts.isoformat()}")


async def cubo(c, ts, usd=500.0, symbol=BTC) -> None:
    await c.execute("INSERT INTO liquidations(ts,symbol,interval,long_liq,short_liq) VALUES ($1,$2,'5min',$3,0)", ts, symbol, usd)


@pytest.fixture
async def liq(esquema, nombre):  # noqa: F811
    """Un hueco [LI, LF) de binance con las dos tablas vivas a los lados y el agregado certificado hasta ayer."""
    _, c = esquema
    await c.execute("CREATE TABLE IF NOT EXISTS liq_resto PARTITION OF liquidations_realtime DEFAULT")
    await evento(c, LI - 4 * MIN)
    await evento(c, LF + 3 * MIN)
    await cubo(c, VIEJO - 5 * MIN)
    await cubo(c, VIEJO + 40 * MIN)
    await certifica(c, AHORA - DIA)
    return c


async def certifica(c, hasta: datetime, status: str = "ok") -> None:
    await c.execute("INSERT INTO pipeline_heartbeat(service,updated_at,status,detail) VALUES ('ingest:liquidations_history',now(),$1,$2) "
                    "ON CONFLICT (service) DO UPDATE SET status=EXCLUDED.status, detail=EXCLUDED.detail", status,
                    json.dumps({"source_cutoff_ts": int(hasta.timestamp())}))


async def hueco_liq(c, *, evidencia="collector_outage", venue="binance", ini=None, fin=None) -> int:
    return await record_event_stream_loss(c, feed="liquidations", exchange=venue, market="perpetual", symbol=BTC, start=ini or LI,
                                          end=fin or LF, evidence_type=evidencia, detection_reason="r", detection_source="prueba")


async def _nada(c) -> None:
    pass


@pytest.mark.parametrize(("prepara", "evidencia", "motivo"), [
    pytest.param(_nada, "collector_outage", None, id="nada que perder"),
    pytest.param(lambda c: evento(c, LF), "collector_outage", None, id="borde: un evento en el fin"),
    # HUE1-S: el unico suceso de dentro, en los ultimos 2 s, es el que termino el silencio: se juzga hasta el
    pytest.param(lambda c: evento(c, LF - timedelta(microseconds=1)), "collector_outage", None, id="borde: y un instante antes"),
    pytest.param(lambda c: evento(c, LF - rh.COLA_OIDA - timedelta(microseconds=1)), "collector_outage", "no_concuerdan", id="borde: un instante antes de la cola"),
    pytest.param(lambda c: evento(c, LI), "collector_outage", "no_concuerdan", id="borde: un evento en el inicio"),
    pytest.param(lambda c: evento(c, LI + MIN, symbol=ETH), "collector_outage", "no_concuerdan", id="otro simbolo del mismo venue"),
    pytest.param(lambda c: evento(c, LI + MIN, venue="bybit"), "collector_outage", None, id="otro venue"),
    pytest.param(lambda c: cubo(c, VIEJO, 1), "collector_outage", "sucesos_perdidos", id="borde: el primer cubo que lo toca"),
    pytest.param(lambda c: cubo(c, VIEJO + 35 * MIN, 1), "collector_outage", "sucesos_perdidos", id="borde: el ultimo cubo que lo toca"),
    pytest.param(lambda c: cubo(c, VIEJO + 10 * MIN, 9e5), "source_failure", "sucesos_perdidos", id="el canal mudo de C2"),
    pytest.param(lambda c: cubo(c, VIEJO + 10 * MIN, 1, ETH), "collector_outage", None, id="el agregado de otro simbolo"),
    pytest.param(_nada, "queue_full", "evento_tirado", id="un evento tirado por la cola"),
    pytest.param(lambda c: c.execute("DELETE FROM liquidations_realtime WHERE ts < $1", LI), "collector_outage", "sin_tabla_ahi", id="eventos podados"),
    pytest.param(lambda c: c.execute("DELETE FROM liquidations WHERE ts < $1", LI), "collector_outage", "sin_tabla_ahi", id="agregado podado"),
    pytest.param(lambda c: c.execute("DELETE FROM liquidations WHERE ts > $1", LF), "collector_outage", "aun_no", id="tarde: el agregado no ha llegado"),
    pytest.param(lambda c: certifica(c, LF - timedelta(seconds=1)), "collector_outage", "aun_no", id="borde: sin certificar por un segundo"),
    pytest.param(lambda c: certifica(c, LF), "collector_outage", None, id="borde: certificado justo"),
    pytest.param(lambda c: certifica(c, AHORA, "degraded"), "collector_outage", "aun_no", id="agregado degradado"),
])
async def test_las_liquidaciones(liq, k04, prepara, evidencia, motivo):  # noqa: F811
    await prepara(liq)
    n = await hueco_liq(liq, evidencia=evidencia)
    f = Fuente()
    estado = await pasada(liq, f)
    assert f.pedidas == []
    cerrado = {None: SIN_EVENTOS, "sucesos_perdidos": ("unrecoverable", "liquidaciones_sucesos_perdidos")}  # HUE-1: antes, no_concuerdan
    assert (await estados(liq))[n] == cerrado.get(motivo, ABIERTO)
    assert estado[motivo or "sin_eventos"] == 1
    assert estado.get("liquidaciones_que_no_concuerdan") == ([n] if motivo == "no_concuerdan" else None)
    rc, texto = k04()
    assert rc == (0 if motivo in cerrado else 1) and (motivo in cerrado or ": 1 sin resolver" in texto), texto


async def test_lo_que_llega_despues_lo_desmiente_k04(liq, k04):  # noqa: F811
    await hueco_liq(liq)
    await pasada(liq, Fuente())
    assert k04()[0] == 0
    await cubo(liq, VIEJO + 20 * MIN, 1)
    rc, texto = k04()
    assert rc == 1 and ": 1 archivados cuya prueba" in texto


async def test_las_marcas_de_alrededor_son_las_del_venue_entero(liq):
    """Diferencial de LIQUIDACIONES_SQL, que busca simbolo a simbolo, contra min() y max() sobre todo el venue."""
    azar, ids = random.Random(76), []
    for k in range(120):
        await evento(liq, VIEJO + azar.randrange(-9 * 1440, 9 * 1440) * MIN + timedelta(seconds=k % 60),
                     venue=azar.choice(("binance", "bybit")), symbol=azar.choice((BTC, ETH)))
    for k in range(80):
        ini = VIEJO + azar.randrange(-9 * 1440, 9 * 1440) * MIN + timedelta(microseconds=k + 1)
        if k % 4 == 0:  # el borde: un evento en el primer instante del hueco es de dentro, no de antes
            await evento(liq, ini)
        ids.append(await hueco_liq(liq, venue=azar.choice(("binance", "bybit")), ini=ini, fin=ini + azar.randrange(1, 300) * MIN))
    assert len(set(ids)) > 40
    q = "SELECT {}(ts) FROM liquidations_realtime WHERE exchange=$1 AND ts >= $2 AND ts < $3"
    vistos = set()
    for f in await liq.fetch(rh.LIQUIDACIONES_SQL, ids):
        antes = await liq.fetchval(q.format("max"), f["exchange"], f["start_ts"] - 7 * DIA, f["start_ts"])
        despues = await liq.fetchval(q.format("min"), f["exchange"], f["end_ts"], f["end_ts"] + 7 * DIA)
        assert (f["evento_antes"], f["evento_despues"]) == (antes, despues)
        vistos.add((antes is None, despues is None))
    assert (False, False) in vistos and len(vistos) > 1


async def test_la_lectura_va_sin_jit_y_la_conexion_queda_como_estaba(liq, monkeypatch):
    """Con JIT y una particion por dia la consulta pasaba de los 20 s de statement_timeout: se lee con el apagado, y solo ella."""
    n = await hueco_liq(liq)
    await liq.execute("SET jit = on")
    monkeypatch.setattr(rh, "LIQUIDACIONES_SQL", rh.LIQUIDACIONES_SQL.replace("SELECT g.id,", "SELECT current_setting('jit') AS jit, g.id,", 1))
    vistos, de_verdad = [], rh.decide_liquidaciones
    monkeypatch.setattr(rh, "decide_liquidaciones", lambda f, *a: vistos.append(f["jit"]) or de_verdad(f, *a))
    await pasada(liq, Fuente())
    assert vistos == ["off"] and await liq.fetchval("SHOW jit") == "on"
    assert (await estados(liq))[n] == SIN_EVENTOS


async def test_varias_de_un_dia_en_una_linea_y_los_dos_mundos_juntos(liq, capsys):
    a, b = await hueco_liq(liq), await hueco_liq(liq, venue="bybit")
    await evento(liq, LI - MIN, venue="bybit")
    await evento(liq, LF + MIN, venue="bybit")
    v = await hueco(liq, VIEJO, VIEJO + 5 * MIN)
    estado = await pasada(liq, Fuente(falla=lambda n: RED))  # sin proveedor, las liquidaciones se cierran igual
    e = await estados(liq)
    # HUE1-S: el agregado es de Binance, y su cero no dice que en Bybit no hubiera nada
    assert (e[a], e[b], e[v]) == (SIN_EVENTOS, ("unrecoverable", "liquidaciones_perdidas_sin_importe"), ABIERTO)
    assert (estado["sin_eventos"], estado["perdidas_sin_importe"], estado["error"], estado["mirados"]) == (1, 1, 1, 3)
    assert sum(": archivo " in x for x in capsys.readouterr().err.splitlines()) == 3


# --------------------------------------------------------------------------------------------- ritmo, interruptor y latido
async def test_el_ritmo_no_llega_a_20_por_minuto():
    reloj, momentos = [0.0], []

    async def duerme(s):
        reloj[0] += s

    class Dentro:
        async def acquire(self, units):
            momentos.append(reloj[0])
            reloj[0] += .01 if len(momentos) % 40 else 9  # el limitador de la casa a veces hace esperar

    r = rh.Ritmo(Dentro(), duerme=duerme, reloj=lambda: reloj[0])
    for _ in range(200):
        await r.acquire(1)
    assert max(sum(1 for x in momentos if t <= x < t + 60) for t in momentos) in (18, 19)


@pytest.mark.parametrize(("valor", "va"), [(None, True), ("1", True), ("si", True), ("0", False), (" No ", False), ("off", False)])
def test_el_interruptor(monkeypatch, valor, va):
    monkeypatch.delenv("RECUPERA_ARCHIVA", raising=False)
    if valor is not None:
        monkeypatch.setenv("RECUPERA_ARCHIVA", valor)
    assert rh.archiva_activado() is va


def _con_fecha(previo: dict | None) -> dict | None:
    """El latido de una pasada de hace `pasada`: la fecha se pone en la prueba."""
    if previo and isinstance(previo["pasada"], timedelta):
        return previo | {"pasada": (AHORA - previo["pasada"]).isoformat()}
    return previo


@pytest.mark.parametrize(("previo", "toca"), [
    (None, True), ({}, True), ({"cursor": 0, "pasada": "ayer"}, True), ({"cursor": 7, "pasada": 0 * DIA}, True),
    ({"cursor": 0, "pasada": DIA}, True), ({"cursor": 0, "pasada": DIA - timedelta(seconds=1)}, False),
])
def test_una_pasada_al_dia(previo, toca):
    assert rh.toca_archivar(_con_fecha(previo), AHORA) is toca


@pytest.mark.parametrize(("interruptor", "previo", "aplazada", "pasa"), [
    ("1", None, 0, True), ("0", None, 0, False), ("0", {"cursor": 9, "pasada": 0 * DIA}, 0, False),
    ("1", {"cursor": 0, "pasada": 0 * DIA, "horizonte": 4}, 0, False),
    ("1", {"cursor": 9, "pasada": 0 * DIA}, 1, False),  # un relleno nuestro a medias: primero ese dato
])
async def test_la_corrida_entera_y_su_latido(monkeypatch, tmp_path, interruptor, previo, aplazada, pasa):
    """run(): primero recupera; despues la pasada, con otro cliente al ritmo lento; y el estado sobrevive en el latido."""
    orden, clientes, previo = [], [], _con_fecha(previo)

    class Cliente:
        def __init__(self, _url, _key, limitador):
            clientes.append(limitador)
            self.limitador = limitador

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    class Conexion:
        async def __aenter__(self):
            return "conn"

        async def __aexit__(self, *_):
            return None

    class Pool:
        def acquire(self):
            return Conexion()

        async def close(self):
            orden.append("cierra")

    async def crea(*_a, **_k):
        return Pool()

    async def recupera(_conn, _client, **_k):
        orden.append("recupera")
        return {"pedidas": 0} | ({"captura_aplazada": aplazada} if aplazada else {})

    async def archiva(_conn, client, *, ahora, permitidos, previo, tope_s):
        orden.append("archiva")
        assert isinstance(client.limitador, rh.Ritmo) and tope_s == rh.TOPE_ARCHIVO_S
        return {"cursor": 0, "pasada": ahora.isoformat()}

    latido = tmp_path / "latido.json"
    if previo:
        rh.escribe_latido(latido, {"archivo": previo})
    monkeypatch.setenv("RECUPERA_ARCHIVA", interruptor)
    for nombre_, valor in {"LATIDO": latido, "CoinalyzeClient": Cliente, "create_pool": crea, "recupera": recupera,
                           "archiva_lo_agotado": archiva, "PostgresSlidingWindowRateLimiter": lambda *_: "casa",
                           "get_settings": lambda: SimpleNamespace(COINALYZE_RATE_LIMIT_UNITS=35, COINALYZE_BASE_URL="x", API_KEY="x",
                                                                   SYMBOLS=[BTC], DERIVADOS_RETENTION_DAYS=90)}.items():
        monkeypatch.setattr(rh, nombre_, valor)
    resumen = await rh.run(60)
    assert orden == (["recupera", "archiva", "cierra"] if pasa else ["recupera", "cierra"])
    if not pasa:
        assert resumen.get("archivo") == previo and len(clientes) == 1


def test_un_latido_roto_empieza_otra_pasada(tmp_path):
    for texto in ("", "[]", "{", '{"archivo": 3}', "{}"):
        (tmp_path / "l").write_text(texto)
        assert rh.archivo_del_latido(tmp_path / "l") is None
    assert rh.archivo_del_latido(tmp_path / "no") is None
