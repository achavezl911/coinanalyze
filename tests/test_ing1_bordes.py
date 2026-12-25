"""ING-1 · los bordes de cada limite, y las cinco clases (ausente, tarde, repetido, desordenado y el borde exacto con uno a cada lado)."""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import pytest
from comun_ojo3 import (
    AJUSTES,
    BTC,
    ETH,
    HORA,
    M5,
    SIMBOLOS,
    SOL,
    TABLAS,
    Pool,
    Proveedor,
    arregla,
    en_punto,
    mercado,
    siembra_velas,
)
from test_ratio_posiciones import (  # noqa: F401
    AHORA,
    PASO,
    _Anota,
    _fuente_completa,
    _limpio,
    _siembra,
    _ventana,
    _vuelta,
    conn,
)

from app import ingest, metrics
from app import ratio_posiciones as rp
from app.coinalyze import CoinalyzeError
from app.data_gaps import BLOQUEA_SQL
from app.ingest import ServiceOwnershipLost

INI = datetime(2026, 12, 20, tzinfo=UTC)
CUBOS = 74 * 12
FIN = INI + CUBOS * M5


class Directo:
    """La consulta de los cubos con sucesos de nuestro canal: devuelve los que se le digan, desordenados y con uno de fuera."""

    def __init__(self, *oidos, usd: float = ingest.OIDO_MINIMO_USD) -> None:
        self.oidos, self.usd = oidos, usd

    async def fetch(self, _sql, _symbols, desde, hasta):
        return [{"symbol": s, "cubo": c, "usd": self.usd} for s, c in reversed(self.oidos) if desde <= c < hasta] + [
            {"symbol": "OTRO", "cubo": INI, "usd": 1e9}]


async def _faltan(vacios: dict[str, set[int]], *oidos: tuple[str, int], usd: float = ingest.OIDO_MINIMO_USD) -> ingest.SinLiquidaciones:
    """`vacios`: los cubos sin fila, contados desde el final (0 = el ultimo)."""
    presentes = {s: {FIN - (n + 1) * M5 for n in range(CUBOS) if n not in vacios.get(s, set())} for s in SIMBOLOS}
    directo = Directo(*((s, FIN - (n + 1) * M5) for s, n in oidos), usd=usd)
    return await ingest._liquidaciones_que_faltan(directo, SIMBOLOS, presentes, INI, FIN)


def _tramo(desde: int, hasta: int) -> tuple[datetime, datetime]:
    """[desde, hasta) contados desde el final: _tramo(20, 8) son los cubos 19..8."""
    return FIN - desde * M5, FIN - hasta * M5


@pytest.mark.parametrize(("cuantos", "declara"), [(1, False), (14, False), (23, False), (24, True), (25, True), (35, True), (36, True)])
@pytest.mark.parametrize("al_final", [False, True])
async def test_los_tres_a_la_vez_dos_horas(cuantos, declara, al_final) -> None:
    primero = 0 if al_final else 100
    sin = await _faltan({s: set(range(primero, primero + cuantos)) for s in SIMBOLOS})
    assert sin.tramos == {s: [_tramo(primero + cuantos, primero)] if declara else [] for s in SIMBOLOS}
    assert sin.calla is (cuantos == 36 and al_final), "healthz sigue con el limite del latido"


async def test_24_sin_los_tres_a_la_vez_es_silencio() -> None:
    """24 vacios en cada uno, pero en el ultimo hay una fila de SOL: a la vez solo son 23."""
    vacios = {s: set(range(100, 124)) for s in SIMBOLOS}
    vacios[SOL] -= {123}
    assert not any((await _faltan(vacios)).tramos.values())


@pytest.mark.parametrize(("cuantos", "falta"), [(35, False), (36, True), (37, True)])
async def test_uno_solo_al_final_el_limite_del_latido(cuantos, falta) -> None:
    sin = await _faltan({SOL: set(range(cuantos))})
    assert (sin.tramos[SOL], sin.calla) == (([_tramo(cuantos, 0)], True) if falta else ([], False))
    assert not sin.tramos[BTC] and not sin.tramos[ETH]
    assert not any((await _faltan({SOL: set(range(1, cuantos + 1))})).tramos.values()), "en medio, uno solo callado es silencio"


async def test_un_cubo_vacio_con_un_suceso_nuestro_falta_y_sin_el_no() -> None:
    assert not any((await _faltan({BTC: {50}})).tramos.values())
    assert (await _faltan({BTC: {50}}, (BTC, 50))).tramos == {BTC: [_tramo(51, 50)], ETH: [], SOL: []}
    assert not any((await _faltan({BTC: {50}}, (ETH, 50), (BTC, 51))).tramos.values()), "el suceso es de otro activo, o de otro cubo"
    assert (await _faltan({BTC: {50}, ETH: {50}}, (ETH, 50))).tramos == {BTC: [], ETH: [_tramo(51, 50)], SOL: []}, "cada uno, por lo suyo"
    assert (await _faltan({BTC: {50, 51, 52, 60}}, (BTC, 51), (BTC, 51))).tramos[BTC] == [_tramo(53, 50)], "la racha entera, y solo esa"


async def test_lo_que_oimos_tiene_que_pesar() -> None:
    """Un suceso suelto que el proveedor se deja (91 USD el 12-21) no calla un dia la suma de las tres monedas. Se juzga la racha entera."""
    minimo = ingest.OIDO_MINIMO_USD
    for usd in (91.12, 3919.0, minimo - 0.01):
        assert not any((await _faltan({BTC: {50}}, (BTC, 50), usd=usd)).tramos.values()), usd
    assert (await _faltan({BTC: {50}}, (BTC, 50), usd=minimo)).tramos[BTC] == [_tramo(51, 50)]
    dos = {BTC: {50, 51}}
    assert (await _faltan(dos, (BTC, 50), (BTC, 51), usd=minimo / 2)).tramos[BTC] == [_tramo(52, 50)], "entre los dos cubos si pesan"
    assert not any((await _faltan({BTC: {50, 52}}, (BTC, 50), (BTC, 52), usd=minimo / 2)).tramos.values()), "dos rachas, cada una la suya"
    assert not any((await _faltan({BTC: {0, 1}}, (BTC, 1), usd=91.12)).tramos.values()), "al final igual: no corta el certificado"


async def test_un_suceso_suelto_no_calla_la_foto(monkeypatch) -> None:
    """La forma del 12-21 en 140: BTC sin fila en un cubo de hace 10 h y 91 USD nuestros en el. Con 10.000, si calla."""
    arregla(monkeypatch)
    ahora = en_punto()
    cubo = ahora - 10 * HORA
    async with mercado(*TABLAS) as c:
        await siembra_velas(c, ahora - 26 * HORA, ahora + 2 * M5)
        for usd, hay in ((91.12, True), (ingest.OIDO_MINIMO_USD, False)):
            await c.execute("DELETE FROM liquidations_realtime")
            await c.executemany("INSERT INTO liquidations_realtime(ts,symbol,exchange,side,notional_usd,price,qty,event_id)"
                                " VALUES ($1,$2,'binance','short',$3,45558.9,0.002,$4)",
                                [(cubo + k * M5 / 60, BTC, usd / 2, f"suelto{k}") for k in (1, 2)])
            await _ciclo(c, None, cambia=_sin([BTC], cubo, cubo + M5))
            fotos = await c.fetch("SELECT DISTINCT ON (symbol) symbol, long_liq_24h FROM metrics_snapshot ORDER BY symbol, ts DESC")
            assert [f["long_liq_24h"] is not None for f in fotos] == [hay] * 3, usd
            motivos = [f["detection_reason"] for f in await c.fetch("SELECT detection_reason FROM data_gap WHERE feed='liquidations_history'")]
            assert motivos == ([] if hay else ["liquidation history has no rows: our own realtime channel heard 10000 USD"])


async def test_un_hueco_de_otro_origen_tambien_calla_la_foto(monkeypatch) -> None:
    """El certificado no sabe de el (solo corta por los suyos): lo para la foto, que pregunta a data_gap por su cuenta."""
    arregla(monkeypatch)
    ahora = en_punto()
    async with mercado(*TABLAS) as c:
        await siembra_velas(c, ahora - 26 * HORA, ahora + 2 * M5)
        for hace, hay in ((30, True), (10, False)):  # fuera de las 24 h, y dentro
            await c.execute(
                "INSERT INTO data_gap(feed,feed_class,exchange,market,symbol,granularity,start_ts,end_ts,evidence_type,detection_reason,"
                "detection_source) VALUES ('liquidations_history','event_stream','binance','perpetual',$1,'5min',$2,$3,'source_failure','x','mano')",
                BTC, ahora - hace * HORA, ahora - hace * HORA + M5)
            await _ciclo(c, None)
            fotos = await c.fetch("SELECT DISTINCT ON (symbol) symbol, long_liq_24h FROM metrics_snapshot ORDER BY symbol, ts DESC")
            assert {f["symbol"]: f["long_liq_24h"] is not None for f in fotos} == {BTC: hay, ETH: True, SOL: True}, hace


async def test_el_ultimo_cubo_puede_no_haber_llegado() -> None:
    """El ultimo no se juzga por el directo; el anterior si, y corta el certificado sin degradarlo hasta el limite del latido."""
    assert not any((await _faltan({BTC: {0}}, (BTC, 0))).tramos.values())
    corta = await _faltan({BTC: {0, 1}}, (BTC, 0), (BTC, 1))
    assert corta.tramos[BTC] == [_tramo(2, 0)] and not corta.calla
    for n, calla in ((11, False), (34, False), (35, True)):
        sin = await _faltan({BTC: set(range(n + 1))}, (BTC, n))
        assert sin.tramos[BTC] == [_tramo(n + 1, 0)] and sin.calla is calla, n


def test_lo_certificable() -> None:
    def ventana(*tramos):
        return ingest._lo_certificable(tramos, INI, FIN)
    assert ventana() == (INI, FIN)
    assert ventana(_tramo(20, 0)) == (INI, FIN - 20 * M5)
    assert ventana(_tramo(20, 0), _tramo(30, 0)) == (INI, FIN - 30 * M5)
    assert ventana(_tramo(20, 1)) == (FIN - M5, FIN), "acaba un cubo antes: esta en medio"
    assert ventana(_tramo(300, 200), _tramo(50, 40)) == ventana(_tramo(50, 40), _tramo(300, 200)) == (FIN - 40 * M5, FIN)
    assert ventana(_tramo(50, 40), _tramo(45, 0)) == (FIN - 45 * M5, FIN - 45 * M5), "se pisan: no queda nada que certificar"
    assert ventana((INI, FIN)) == (INI, INI)


def test_el_detalle_del_certificado_se_puede_leer() -> None:
    estado, detalle = ingest._liquidation_history_observation({}, SIMBOLOS, accepted_rows=1, source_start=INI, source_cutoff=FIN, calla=True)
    assert estado == "degraded" and len(detalle) < 500
    assert json.loads(detalle)["reason"] == "missing_symbols+rejected_rows+missing_tail"


async def _ciclo(c, ahora, **como) -> None:
    """`ahora` None: la hora de verdad, que es la que lleva el certificado; con otra la foto no lo lee."""
    await ingest.ingest_metrics_cycle(Pool(c), Proveedor(**como), AJUSTES, now_utc=ahora + M5 / 15 if ahora else datetime.now(UTC))


def _sin(simbolos, desde, hasta, serie="liquidation-history"):
    def cambia(endpoint, r):
        if endpoint == serie:
            for s in r.keys() & set(simbolos):
                r[s] = [f for f in r[s] if not desde.timestamp() <= f["t"] < hasta.timestamp()]
        return r
    return cambia


async def test_el_tramo_se_declara_una_vez_y_se_cierra_cuando_llega(monkeypatch) -> None:
    """Cuatro horas de los tres: una fila por activo aunque se repita la pasada; a medias sigue abierto lo que falta; entero, se cierra."""
    arregla(monkeypatch)
    ahora = en_punto()
    ini, fin = ahora - 10 * HORA, ahora - 6 * HORA

    async def huecos():
        return [tuple(f) for f in await c.fetch(
            f"SELECT symbol, start_ts, end_ts FROM data_gap WHERE feed='liquidations_history' AND {BLOQUEA_SQL} ORDER BY symbol")]  # noqa: S608
    async with mercado(*TABLAS) as c:
        await siembra_velas(c, ahora - 26 * HORA, ahora + 2 * M5)
        for _ in range(3):
            await _ciclo(c, None, cambia=_sin(SIMBOLOS, ini, fin))
            assert await huecos() == [(s, ini, fin) for s in SIMBOLOS]
            foto = await c.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)
            assert foto["long_liq_24h"] is None and foto["price"] is not None
        # por orden: el latido solo da la alarma en la pasada que declara
        assert "alarma" not in await c.fetchval("SELECT detail FROM pipeline_heartbeat WHERE service='ingest:metrics_5m'")
        await _ciclo(c, None, cambia=lambda e, r: _sin([SOL], ini, fin)(e, _sin(SIMBOLOS, ini, ini + 2 * HORA)(e, r)))
        assert await huecos() == [(s, ini, fin) for s in SIMBOLOS], "siguen faltando dos horas"
        await _ciclo(c, None, cambia=_sin([SOL], ini, fin))
        assert await huecos() == [], "eran los tres a la vez: SOL solo, callado, es silencio"
        foto = await c.fetchrow("SELECT * FROM metrics_snapshot WHERE symbol=$1 ORDER BY ts DESC LIMIT 1", BTC)
        assert foto["long_liq_24h"] == 288000
        await _ciclo(c, None)
        assert await huecos() == [] and await c.fetchval("SELECT count(*) FROM data_gap") == 3


@pytest.mark.parametrize(("minutos", "hay"), [(1, True), (2, True), (3, False)])
async def test_la_edad_del_precio(minutos, hay) -> None:
    """Sin ningun hueco declarado. La edad es la de `price_cutoff_at`: con dos minutos que faltan son 3, el borde, que vale."""
    ahora = en_punto()
    async with mercado(*TABLAS) as c:
        await siembra_velas(c, ahora - 26 * HORA, ahora)
        await c.execute("DELETE FROM ohlcv WHERE interval='1min' AND ts >= $1", ahora - minutos * timedelta(minutes=1))
        foto = await metrics.compute_snapshot(c, BTC, "BTCUSDT", ahora, price_cutoff=ahora, metrics_cutoff=ahora)
        assert (foto["price"] == 100.0) if hay else (foto["price"] is None), foto["price"]


@pytest.mark.parametrize("serie", ["open-interest-history", "funding-rate-history", "predicted-funding-rate-history"])
@pytest.mark.parametrize(("faltan", "hay"), [(1, True), (2, True), (3, False)])
async def test_la_edad_de_cada_metrica(monkeypatch, serie, faltan, hay) -> None:
    """Igual con 15 min (dos barras que faltan son el borde), cada serie la suya, y sin que un hueco declarado lo diga antes."""
    arregla(monkeypatch)
    ahora = en_punto()
    async with mercado(*TABLAS) as c:
        await siembra_velas(c, ahora - 26 * HORA, ahora)
        await _ciclo(c, ahora, hasta={serie: ahora - faltan * M5})
        await c.execute("DELETE FROM data_gap")
        foto = await metrics.compute_snapshot(c, BTC, "BTCUSDT", ahora, price_cutoff=ahora, metrics_cutoff=ahora)
    suya = {"open-interest-history": "oi", "funding-rate-history": "fr_avg", "predicted-funding-rate-history": "pfr_avg"}
    for s, campo in suya.items():
        assert (foto[campo] is not None) is (hay or s != serie), (campo, foto[campo])


@pytest.mark.parametrize("error", [ServiceOwnershipLost("perdido"), asyncpg.ConnectionDoesNotExistError("fuera"), asyncio.CancelledError()])
async def test_lo_que_no_es_de_la_fuente_corta_en_el_acto(error) -> None:
    async def bien():
        return {}

    async def mal():
        raise error
    fallos: dict[str, Exception] = {}
    with pytest.raises(type(error)):
        await ingest._lo_que_vino(fallos, a=bien(), b=mal())
    assert not fallos


async def test_varias_series_en_error_se_nombran(monkeypatch) -> None:
    arregla(monkeypatch)
    ahora = en_punto()
    async with mercado(*TABLAS) as c:
        with pytest.raises(CoinalyzeError, match="2 de 6 series sin respuesta: funding: .*; long_short: "):
            await _ciclo(c, ahora, rotos=("funding-rate-history", "long-short-ratio-history"))
        assert await c.fetchval("SELECT count(*) FROM open_interest") and not await c.fetchval("SELECT count(*) FROM funding_rate")
        assert await c.fetchval("SELECT count(*) FROM metrics_snapshot") == 0


async def test_pasado_su_tiempo_no_pide_mas_y_guarda_lo_que_tiene(monkeypatch) -> None:
    arregla(monkeypatch)
    ahora, reloj, pedidas = en_punto(), [0.0], []
    monkeypatch.setattr(ingest, "time", type("T", (), {"monotonic": staticmethod(lambda: reloj[0])}))

    class Lento(Proveedor):
        async def history(self, endpoint, symbols, **k):
            pedidas.append(endpoint)
            reloj[0] += 75.5 if endpoint == "funding-rate-history" else 75  # dos de 75 son los 150 s, el borde justo
            return await super().history(endpoint, symbols, **k)
    async with mercado(*TABLAS) as c:
        with pytest.raises(CoinalyzeError, match="2 de 6 series sin respuesta"):
            await ingest.ingest_metrics_cycle(Pool(c), Lento(), AJUSTES, now_utc=ahora)
        assert pedidas == ["open-interest-history"] * 2 + ["funding-rate-history", "predicted-funding-rate-history"]
        assert await c.fetchval("SELECT count(DISTINCT ts) FROM predicted_funding_rate") > 280


async def test_el_ratio_se_vuelve_a_pedir_con_limite_y_pausa(conn) -> None:  # noqa: F811
    """Cinco veces en total: tras la primera, a los 10, 40, 160 y 640 min. Un minuto antes no se pide, y a la quinta se da por perdido."""
    desde, hasta = _ventana()
    for s in rp.SIMBOLOS:
        await _siembra(conn, s, desde, hasta - 40 * PASO)
    viejo, vacia = int((hasta - 30 * PASO).timestamp() * 1000), _Anota(lambda _p: httpx.Response(200, json=[]))

    async def se_pide(fuente, hora) -> int:
        fuente.urls.clear()
        await _vuelta(conn, fuente, hora)
        return sum(ini <= viejo <= fin for _, ini, fin in fuente.tramos())
    hora, activos = AHORA, len(rp.SIMBOLOS)
    assert await se_pide(vacia, hora) == activos
    for pausa in (10, 40, 160, 640):
        assert await se_pide(vacia, hora + timedelta(minutes=pausa - 1)) == 0, pausa
        assert not [k for k in rp._perdidos if k[1] == hasta - 30 * PASO], pausa
        hora += timedelta(minutes=pausa)
        assert await se_pide(vacia, hora) == activos, pausa
    assert len([k for k in rp._perdidos if k[1] == hasta - 30 * PASO]) == activos
    assert await se_pide(_Anota(_fuente_completa), hora + timedelta(days=1)) == 0


@pytest.mark.parametrize(("cuantos", "perdidos"), [(1, 1), (2, 0), (3, 0)])
async def test_un_cubo_solo_se_pierde_a_la_primera(conn, cuantos, perdidos) -> None:  # noqa: F811
    desde, hasta = _ventana()
    for s in rp.SIMBOLOS:
        await _siembra(conn, s, desde, hasta - 40 * PASO)
        await _siembra(conn, s, hasta - (39 - cuantos) * PASO, hasta)
    await _vuelta(conn, _Anota(lambda _p: httpx.Response(200, json=[])))
    assert len(rp._perdidos) == perdidos * len(rp.SIMBOLOS)


@pytest.mark.parametrize("serie", ["ohlcv-history", "open-interest-history", "funding-rate-history", "long-short-ratio-history"])
async def test_lo_guardado_que_la_respuesta_se_salta_ni_se_declara(monkeypatch, serie) -> None:
    """OJO3-07: ni una fila, tampoco una que nace y se cierra en la misma pasada. Control: lo que no esta guardado si se declara."""
    arregla(monkeypatch)
    ahora = en_punto()
    ciclo = ingest.ingest_ohlcv_cycle if serie == "ohlcv-history" else ingest.ingest_metrics_cycle
    falta = Proveedor(cambia=_sin(SIMBOLOS, ahora - 6 * M5, ahora - 3 * M5, serie))
    for guardado in (True, False):
        async with mercado(*TABLAS) as c:
            await siembra_velas(c, ahora - 26 * HORA, ahora - 8 * M5)
            if guardado:
                await ciclo(Pool(c), Proveedor(), AJUSTES, now_utc=ahora + M5 / 60)
            await ciclo(Pool(c), falta, AJUSTES, now_utc=ahora + M5 / 60)
            assert (await c.fetchval("SELECT count(*) FROM data_gap") == 0) is guardado
