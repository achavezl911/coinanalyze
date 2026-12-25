"""L62, puntos 1 y 3 · un hueco de open_interest_5min se rellena con derivados_vivo (binance_usdm), que es la misma serie.

La fuente manda: lo nuestro entra cuando ella contesta sin el bucket, cuando ya no sirve ese tramo o cuando a la captura
le quedan menos de 6 h. Solo con 54 de las 60 muestras y ningun agujero de mas de 30 s. Nada guardado se sustituye, la
fila acaba `recovered` con recovered_by diciendo de donde sale, y la ingesta ni la reabre ni pisa el valor.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import asyncpg
import pytest
from l62_apoyo import (
    BTC,
    ETH,
    FUNDING,
    OI,
    P5,
    SOL,
    Proveedor,
    S,
    conecta,
    corre,
    esquema_nuevo,
    fila,
    foto,
    hueco,
)
from test_l62_fila_nula import ciclo

import app.data_gaps as G
from app.coinalyze import CoinalyzeError
from app.data_gaps import CAPTURA_POR, GapRequirement, barra_de_captura, blocking_requirement_keys
from app.ingest import upsert_ohlc_metric
from scripts.recupera_huecos import APURO_CAPTURA, HORIZONTE_METRICAS

T = datetime(2026, 12, 20, 12, tzinfo=UTC)
B = T - timedelta(hours=3)  # el bucket que falta
AHORA = T
TABLAS = ("open_interest", "data_gap", "derivados_vivo")


@pytest.fixture
async def base():
    async with esquema_nuevo() as b:
        await b[0].execute("SELECT ensure_temporal_partitions($1, 12, 3)", T)
        G._DIFERENCIAS.clear()
        yield b


def _muestras(ini: datetime = B, cuantas=range(60), desfase=timedelta(milliseconds=1500)) -> list[tuple[datetime, Decimal]]:
    """Una cada 5 s. El valor sube hasta la 30 y baja: apertura, maximo, minimo y cierre salen distintos."""
    return [(ini + i * 5 * S + desfase, Decimal(1_000_000 + (i if i <= 30 else 45 - i) * 10) + Decimal("0.25")) for i in cuantas]


ENTERA = (1_000_000.25, 1_000_300.25, 999_860.25, 999_860.25)


async def _captura(conn, muestras, activo="BTC", venue="binance_usdm", funding=Decimal("0.0001")) -> None:
    """A precio 1: los contratos y su valor en dolares son el mismo numero (con precio, tests/test_l62r_formula.py)."""
    await conn.executemany(
        "INSERT INTO derivados_vivo(ts,recibido,venue,symbol,oi_base,oi_usd,marca,indice,funding_previsto,funding_proximo)"
        " VALUES($1,$1,$2,$3,$4,$4,1,1,$5,$1)", [(t, venue, activo, v, funding) for t, v in muestras])


async def _oi(conn, tabla="open_interest") -> dict:
    return {r["ts"]: tuple(r)[1:] for r in await conn.fetch(
        f"SELECT ts, oi_open, oi_high, oi_low, oi_close FROM {tabla} ORDER BY ts")}


# ------------------------------------------------------------------------------------------ la regla de un bucket


@pytest.mark.parametrize("n,llega", [(60, True), (54, True), (53, False), (0, False)])
def test_minimo_de_muestras(n, llega) -> None:
    quitadas = range(1, 60, 9)[:60 - n] if n else range(60)  # repartidas: el agujero se queda en 10 s
    quedan = [i for i in range(60) if i not in quitadas]
    assert len(quedan) == n
    barra = barra_de_captura(_muestras(cuantas=quedan), B)
    assert (barra is not None) is llega
    if n == 60:
        assert tuple(float(barra[k]) for k in "ohlc") == ENTERA and barra["muestras"] == 60


@pytest.mark.parametrize("donde", ["dentro", "al_principio", "al_final"])
@pytest.mark.parametrize("segundos,llega", [(30, True), (30.001, False), (31, False)])
def test_agujero_de_30_segundos(donde, segundos, llega) -> None:
    """60 muestras y un solo agujero: solo decide el agujero, tambien contra los bordes del bucket."""
    a = {"dentro": 100.0, "al_principio": 0.0, "al_final": 300.0 - segundos}[donde]
    resto = [x for x in (i * 300 / 80 for i in range(80)) if not a < x < a + segundos]
    puntos = sorted({*resto, a, a + segundos} - ({0.0} if donde == "al_principio" else set()) - {300.0})
    assert len(puntos) >= 60
    barra = barra_de_captura([(B + timedelta(seconds=x), Decimal(5)) for x in puntos], B)
    assert (barra is not None) is llega
    if llega:
        assert barra["agujero_s"] == segundos


def test_bordes_del_bucket_el_inicio_entra_y_el_final_es_del_siguiente() -> None:
    m = _muestras(desfase=timedelta(0))
    con_fin = [*m, (B + P5, Decimal(9_999_999))]
    assert con_fin[0][0] == B
    assert barra_de_captura(con_fin, B) == barra_de_captura(m, B)
    assert tuple(float(barra_de_captura(con_fin, B)[k]) for k in "ohlc") == ENTERA
    assert barra_de_captura([(B - timedelta(microseconds=1), Decimal(1)), *m], B) == barra_de_captura(m, B)


def test_ausentes_repetidas_y_desordenadas() -> None:
    m = _muestras()
    for nada in (None, Decimal("NaN"), Decimal("Infinity"), Decimal(0)):  # un dato que falta no es un cero
        con = [(t, nada if i % 10 == 5 else v) for i, (t, v) in enumerate(m)]
        assert barra_de_captura(con, B, Decimal(0))["muestras"] == 54
        assert barra_de_captura([(t, nada if i == 7 else v) for i, (t, v) in enumerate(con)], B, Decimal(0)) is None
    assert barra_de_captura(m[:50] + m[:50], B) is None  # 100 filas, 50 instantes
    assert barra_de_captura(m[::-1], B) == barra_de_captura(m, B)


# ------------------------------------------------------------------------------------------ el relleno


async def test_se_rellena_cuando_la_fuente_contesta_sin_el_bucket_y_repetir_no_cambia_nada(base) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    req = GapRequirement("oi", "open_interest_5min", "binance", "perpetual", BTC, B - P5, B + P5)
    await _captura(conn, _muestras())
    await _captura(conn, [(t, v * 3) for t, v in _muestras()], venue="bybit_linear")  # no es su gemela: no entra
    assert await blocking_requirement_keys(conn, [req]) == {"oi"}
    p = Proveedor(salta={B})
    r = await corre(conn, p, AHORA)
    assert await _oi(conn) == {B: ENTERA}
    f = await fila(conn, gid)
    assert (f["status"], f["recovered_by"], r["rellenados_captura"]) == ("recovered", CAPTURA_POR, 1)
    assert CAPTURA_POR == "captura.derivados_vivo@binance_usdm"
    meta = json.loads(f["recovery_metadata"])
    assert meta["buckets"] == [B.isoformat()] and (meta["min_samples"], meta["max_hole_s"]) == (60, 5.0)
    assert meta["previous"]["status"] == "unrecoverable"  # la fuente lo salto en esta corrida: archivado y luego relleno
    assert await blocking_requirement_keys(conn, [req]) == set() and r["pendientes"] == 0

    antes = await foto(conn, *TABLAS)
    r = await corre(conn, p, AHORA)
    assert await foto(conn, *TABLAS) == antes and "rellenados_captura" not in r


@pytest.mark.parametrize("quitadas,llega", [
    (range(3, 60, 10), True), (range(3, 60, 9), False), (range(3, 8), True), (range(3, 9), False),
], ids=["54_repartidas", "53_repartidas", "agujero_30s", "54_agujero_35s"])
async def test_un_bucket_que_no_llega_deja_el_hueco_como_esta(base, quitadas, llega) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    antes = await fila(conn, gid)
    await _captura(conn, _muestras(cuantas=[i for i in range(60) if i not in quitadas]))
    await corre(conn, Proveedor(), B + HORIZONTE_METRICAS + P5)  # fuera del horizonte: ya nos toca
    if llega:
        assert (await fila(conn, gid))["status"] == "recovered" and list(await _oi(conn)) == [B]
    else:
        assert await fila(conn, gid) == antes and await _oi(conn) == {}


async def test_muestras_sin_precio(base) -> None:
    """El esquema no admite nulos; si un dia los admite, una muestra sin `marca` cuenta como que falta (6 pasan, 7 no). NaN si
    cabe ya. Sin contratos es otra cosa: con una basta para no rellenar (tests/test_l62r_formula.py)."""
    conn, _ = base
    await conn.execute("ALTER TABLE derivados_vivo ALTER COLUMN marca DROP NOT NULL")
    for ini, faltan in ((B, 6), (B + 2 * P5, 7)):
        await _captura(conn, _muestras(ini))
        malas = [t for i, (t, _) in enumerate(_muestras(ini)) if i // 8 < faltan and i % 8 == 1 + i // 8 % 2]
        await conn.execute("UPDATE derivados_vivo SET marca = CASE WHEN ts = ANY($2::timestamptz[]) THEN NULL ELSE 'NaN'::numeric END"
                           " WHERE ts = ANY($1::timestamptz[])", malas, malas[::2])
        await hueco(conn, ini)
    malas = await conn.fetch("SELECT date_bin('5 min', ts, 'epoch') b, count(*) n FROM derivados_vivo"
                             " WHERE marca IS NULL OR marca = 'NaN' GROUP BY 1 ORDER BY 1")
    assert [m["n"] for m in malas] == [6, 7]
    await corre(conn, Proveedor(salta={B, B + 2 * P5}), AHORA)
    assert await _oi(conn) == {B: ENTERA}


async def test_con_la_fuente_y_la_captura_manda_la_fuente(base) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras())
    await corre(conn, Proveedor(valor=5.0), AHORA)
    assert await _oi(conn) == {B: (5.0,) * 4} and (await fila(conn, gid))["recovered_by"] == "cadence_reconciliation"


async def test_la_fuente_muda_o_con_error_no_es_una_respuesta_se_espera(base) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras())
    r = await corre(conn, Proveedor(mudos={OI}), AHORA)
    assert (await fila(conn, gid))["status"] == "unresolved" and r["pendientes"] == 1
    with pytest.raises(CoinalyzeError):
        await corre(conn, Proveedor(caidos={OI}), AHORA)
    # una respuesta cortada antes del bucket tampoco dice nada de el
    await corre(conn, Proveedor(corta=B), AHORA)
    assert (await fila(conn, gid))["status"] == "unresolved" and await _oi(conn) == {}


@pytest.mark.parametrize("falta,rellena", [(timedelta(0), False), (timedelta(microseconds=1), True)], ids=["6h", "menos"])
@pytest.mark.parametrize("fallo", ["mudos", "caidos"])
async def test_la_retencion_de_la_captura_se_acaba_mientras_se_espera(base, falta, rellena, fallo) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras())
    ahora = B + timedelta(days=1) - APURO_CAPTURA + falta  # captura de 1 dia: a B le quedan 6 h menos `falta`
    p = Proveedor(**{fallo: {OI}})
    if fallo == "caidos":
        with pytest.raises(CoinalyzeError):
            await corre(conn, p, ahora, retencion_captura=timedelta(days=1))
    else:
        await corre(conn, p, ahora, retencion_captura=timedelta(days=1))
    assert (await fila(conn, gid))["status"] == ("recovered" if rellena else "unresolved")
    assert p.pedidas, "la fuente se pregunta antes"


async def test_podada_a_medias_ya_no_llega(base) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras()[7:])  # la poda se llevo 35 s del principio
    await corre(conn, Proveedor(mudos={OI}), B + timedelta(days=1) - S, retencion_captura=timedelta(days=1))
    assert (await fila(conn, gid))["status"] == "unresolved" and await _oi(conn) == {}


async def test_fuera_del_horizonte_se_rellena_sin_pedir_y_bybit_no(base) -> None:
    conn, _ = base
    gid, bybit = await hueco(conn, B), await hueco(conn, B, exchange="bybit")
    eth, sol = await hueco(conn, B, symbol=ETH), await hueco(conn, B, symbol=SOL)
    await _captura(conn, _muestras())
    await _captura(conn, _muestras(), venue="bybit_linear")
    await _captura(conn, [(t, v * 2) for t, v in _muestras()], activo="ETH")
    p = Proveedor()
    await corre(conn, p, B + HORIZONTE_METRICAS, permitidos=(BTC, ETH, SOL))  # el borde: aun la sirve
    assert {x[0] for x in p.pedidas} == {OI} and len(p.pedidas) == 4
    await conn.execute("TRUNCATE data_gap, open_interest, oi_bybit")
    gid, bybit = await hueco(conn, B), await hueco(conn, B, exchange="bybit")
    eth, sol = await hueco(conn, B, symbol=ETH), await hueco(conn, B, symbol=SOL)
    p = Proveedor()
    await corre(conn, p, B + HORIZONTE_METRICAS + P5, permitidos=(BTC, ETH, SOL))
    assert p.pedidas == []
    assert [(await fila(conn, g))["status"] for g in (gid, eth, sol, bybit)] == ["recovered"] * 2 + ["unresolved"] * 2
    assert await conn.fetchval("SELECT count(*) FROM oi_bybit") == 0
    assert await conn.fetchval("SELECT oi_open FROM open_interest WHERE symbol=$1", ETH) == 2 * ENTERA[0]


async def test_una_fila_nula_se_rellena_si_la_fuente_la_repite(base) -> None:
    conn, _ = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras())
    await corre(conn, Proveedor(nulas={B}), AHORA)
    f = await fila(conn, gid)
    assert f["recovered_by"] == CAPTURA_POR and json.loads(f["recovery_metadata"])["previous"]["status"] == "unresolved"


async def test_un_hueco_a_medias_rellena_lo_que_llega_con_su_propia_fila(base) -> None:
    """Tres buckets, el del medio sin muestras: el hueco sigue abierto y los otros dos quedan trazados."""
    conn, _ = base
    gid = await hueco(conn, B, B + 3 * P5)
    antes = await fila(conn, gid)
    await _captura(conn, _muestras(B) + _muestras(B + 2 * P5))
    await corre(conn, Proveedor(mudos={OI}), B + HORIZONTE_METRICAS + 3 * P5)
    assert list(await _oi(conn)) == [B, B + 2 * P5] and await fila(conn, gid) == antes
    propias = await conn.fetch("SELECT start_ts, end_ts, status FROM data_gap WHERE recovered_by=$1 ORDER BY 1", CAPTURA_POR)
    assert [tuple(p) for p in propias] == [(B, B + P5, "recovered"), (B + 2 * P5, B + 3 * P5, "recovered")]
    foto1 = await foto(conn, *TABLAS)
    await corre(conn, Proveedor(mudos={OI}), B + HORIZONTE_METRICAS + 3 * P5)
    assert await foto(conn, *TABLAS) == foto1


async def test_un_hueco_de_mas_de_un_lote(base, monkeypatch) -> None:
    conn, _ = base
    monkeypatch.setattr(G, "CAPTURA_LOTE", 2)
    gid = await hueco(conn, B, B + 5 * P5)
    await _captura(conn, [m for i in range(5) for m in _muestras(B + i * P5)])
    r = await corre(conn, Proveedor(), B + HORIZONTE_METRICAS + 5 * P5)
    assert len(await _oi(conn)) == 5 and r["rellenados_captura"] == 5 and (await fila(conn, gid))["status"] == "recovered"
    suyos = await conn.fetchval("SELECT count(DISTINCT x) FROM data_gap, jsonb_array_elements_text(recovery_metadata->'buckets') x")
    assert suyos == 5


# ------------------------------------------------------------------------------------------ a la vez y a medias


async def test_dos_corridas_a_la_vez(base) -> None:
    conn, esquema = base
    await hueco(conn, B, B + 4 * P5)
    await _captura(conn, [m for i in range(4) for m in _muestras(B + i * P5)])
    a, b = await conecta(esquema), await conecta(esquema)
    try:
        rs = await asyncio.gather(*(corre(c, Proveedor(), B + HORIZONTE_METRICAS + 4 * P5) for c in (a, b)))
    finally:
        await a.close()
        await b.close()
    assert sorted(r.get("rellenados_captura", 0) for r in rs) == [0, 4]
    assert len(await _oi(conn)) == 4 and await conn.fetchval("SELECT count(*) FROM data_gap") == 1
    assert await conn.fetchval("SELECT recovery_attempts FROM data_gap") == 1


async def test_una_corrida_muerta_a_medias_no_deja_nada_y_la_siguiente_lo_hace(base, monkeypatch) -> None:
    conn, esquema = base
    gid = await hueco(conn, B)
    await _captura(conn, _muestras())
    victima = await conecta(esquema)
    real = G.DG.marca_recuperado

    async def muere(c, *a):  # el valor ya esta escrito en su transaccion; la fila, no
        assert await c.fetchval("SELECT count(*) FROM open_interest") == 1
        await conn.fetchval("SELECT pg_terminate_backend($1)", c.get_server_pid())
        return await real(c, *a)

    monkeypatch.setattr(G.DG, "marca_recuperado", muere)
    antes = await foto(conn, *TABLAS)
    with pytest.raises((asyncpg.PostgresError, asyncpg.InterfaceError, OSError)):
        await corre(victima, Proveedor(), B + HORIZONTE_METRICAS + P5)
    assert await foto(conn, *TABLAS) == antes
    monkeypatch.setattr(G.DG, "marca_recuperado", real)
    await corre(conn, Proveedor(), B + HORIZONTE_METRICAS + P5)
    assert (await fila(conn, gid))["status"] == "recovered" and await _oi(conn) == {B: ENTERA}


async def test_la_ingesta_guardando_el_mismo_bucket_a_la_vez_gana(base) -> None:
    """Su transaccion va por delante y aun no confirmo: el relleno la espera, ve el bucket y no lo sustituye."""
    conn, esquema = base
    await hueco(conn, B)
    await _captura(conn, _muestras())
    otra = await conecta(esquema)
    s = int(B.timestamp())
    tx = conn.transaction()
    await tx.start()
    await upsert_ohlc_metric(conn, "open_interest", "oi", {BTC: [{"t": s, "o": 5, "h": 5, "l": 5, "c": 5}]}, {BTC: BTC}, s, s)
    corrida = asyncio.create_task(corre(otra, Proveedor(), B + HORIZONTE_METRICAS + P5))
    await asyncio.sleep(1.0)
    assert not corrida.done()
    await tx.commit()
    r = await corrida
    await otra.close()
    assert await _oi(conn) == {B: (5.0,) * 4} and "rellenados_captura" not in r


# ------------------------------------------------------------------------------------------ la ingesta despues


async def test_la_ingesta_ni_reabre_ni_pisa_lo_relleno_y_la_diferencia_va_al_registro(base, monkeypatch, caplog) -> None:
    conn, _ = base
    await _captura(conn, _muestras())
    sin_b = Proveedor(salta={(OI, B)}, valor=777.0)
    latido = await ciclo(conn, monkeypatch, sin_b, AHORA)
    de_binance = "SELECT status, recovered_by FROM data_gap WHERE feed='open_interest_5min' AND exchange='binance'"
    assert tuple(await conn.fetchrow(de_binance)) == ("unrecoverable", None)
    await corre(conn, sin_b, AHORA)
    assert tuple(await conn.fetchrow(de_binance)) == ("recovered", CAPTURA_POR)
    antes = await foto(conn, *TABLAS)
    for i in range(2):  # la respuesta sigue sin traerlo: ni una fila nueva, ni la reabre, y el latido es el mismo
        assert await ciclo(conn, monkeypatch, sin_b, AHORA) == latido, i
    assert await foto(conn, *TABLAS) == antes
    # y si un dia lo publica con otro valor, se queda el nuestro; se dice una vez por valor
    with caplog.at_level(logging.WARNING, logger="app.data_gaps"):
        for valor in (777.0, 777.0, 778.0):
            assert (await ciclo(conn, monkeypatch, Proveedor(valor=valor), AHORA))["metrics_5m"] == "ok"
            assert (await _oi(conn))[B] == ENTERA and (await _oi(conn))[B - P5] == (valor,) * 4
    lineas = [r.getMessage() for r in caplog.records if "captura_difiere_del_proveedor" in r.getMessage()]
    assert len(lineas) == 2 and B.isoformat() in lineas[0] and "777.0" in lineas[0] and str(ENTERA[3]) in lineas[0]
    assert tuple(await conn.fetchrow(de_binance)) == ("recovered", CAPTURA_POR)


async def test_un_hueco_que_vuelve_a_faltar_al_lado_se_apunta_solo_el(base, monkeypatch) -> None:
    conn, _ = base
    await _captura(conn, _muestras())
    await ciclo(conn, monkeypatch, Proveedor(salta={(OI, B)}), AHORA)
    await corre(conn, Proveedor(salta={B}), AHORA)
    await conn.execute("DELETE FROM oi_bybit")
    # OJO3-07: lo guardado cuenta. Para que el de al lado falte de verdad tampoco puede estar en la tabla.
    await conn.execute("DELETE FROM open_interest WHERE ts=$1", B + P5)
    await ciclo(conn, monkeypatch, Proveedor(salta={(OI, B), (OI, B + P5)}), AHORA)
    filas = await conn.fetch("SELECT start_ts, end_ts, status FROM data_gap WHERE feed='open_interest_5min'"
                             " AND exchange='binance' ORDER BY 1, 2")
    assert [tuple(f) for f in filas] == [(B, B + P5, "recovered"), (B + P5, B + 2 * P5, "unrecoverable")]


async def test_sin_filas_de_la_captura_la_ingesta_escribe_lo_mismo_de_siempre(base, monkeypatch) -> None:
    conn, _ = base
    await ciclo(conn, monkeypatch, Proveedor(valor=5.0), AHORA)
    await ciclo(conn, monkeypatch, Proveedor(valor=6.0, salta={(FUNDING, B)}), AHORA)
    assert set((await _oi(conn)).values()) == {(6.0,) * 4}  # lo que no es nuestro se corrige como antes
