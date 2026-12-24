"""PROV-1 · con el proveedor callado, las velas y los largos y cortos se rellenan con lo que publica Binance.

El proveedor va primero; lo nuestro entra en una fila abierta a la que le queda menos de un cuarto de su plazo (24 h las velas de 1
minuto, 192 h las de 5, 200 h los largos y cortos) o a la que se le acabo sin archivarla. La fila dice de donde sale, nada guardado se
sustituye y a la bolsa se le pide de una en una, cada 2 s, con presupuesto, y nada mas tras un 403, 418 o 429.
"""

from __future__ import annotations

import asyncio
import json
import socket
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
from l62_apoyo import BTC, ETH, SOL, conecta, corre, dsn, esquema_nuevo, fila, foto, hueco
from prov1_apoyo import (
    M1,
    M5,
    TODOS_MUDOS,
    Bolsa,
    H,
    ProveedorReal,
    Reloj,
    bolsa_en_marcha,
    cinco,
    cuentas,
    fichero_metrics,
    fichero_ops,
    inicio,
    lc,
    mudo,
    ops,
    publico,
    siembra_cinta,
    siembra_testigo,
    tramo,
    vela,
    velas,
)

import app.data_gaps as G
import scripts.recupera_huecos as R
from app import coinalyze
from app.coinalyze import CoinalyzeClient, CoinalyzeError
from app.ingest import upsert_long_short, upsert_ohlcv

AHORA = datetime(2026, 12, 20, 12, 30, tzinfo=UTC)
CINTA, AGG = "captura.orderflow_cinta@binance_usdm", "publico.aggTrades@data.binance.vision"
METRICS, API = "publico.metrics@data.binance.vision", "publico.globalLongShortAccountRatio@fapi.binance.com"


@pytest.fixture
async def conn():
    """La base del proceso, dentro de una transaccion que se deshace: un esquema por prueba costaba diez veces mas."""
    c = await asyncpg.connect(dsn(), server_settings={"timezone": "UTC"})
    tx = c.transaction()
    await tx.start()
    await c.execute("CREATE TABLE prov1_cinta PARTITION OF orderflow_cinta DEFAULT")
    for s in (BTC, ETH, SOL):
        await c.execute("INSERT INTO market_assets(base_asset) VALUES($1) ON CONFLICT DO NOTHING", s[:3])
        await c.execute("INSERT INTO symbols(symbol,base_asset) VALUES($1,$2) ON CONFLICT DO NOTHING", s, s[:3])
    await c.execute("DELETE FROM data_gap")
    G._DIFERENCIAS.clear()
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


@pytest.fixture
def bolsa(monkeypatch, tmp_path):
    with bolsa_en_marcha(monkeypatch, tmp_path) as b:
        yield b


async def falta(conn, ini, n=3, *, feed="ohlcv_1min", symbol=BTC, **k) -> int:
    paso = M1 if feed == "ohlcv_1min" else M5
    return await hueco(conn, ini, ini + n * paso, feed=feed, granularity="1min" if paso == M1 else "5min", cadencia=paso, symbol=symbol, **k)


# --------------------------------------------------------------------------------------------- cuando entra lo nuestro


@pytest.mark.parametrize("feed,edad,entra", [
    ("ohlcv_1min", 5 * H, False), ("ohlcv_1min", 18 * H - M1, False), ("ohlcv_1min", 18 * H, False), ("ohlcv_1min", 18 * H + M1, True),
    ("ohlcv_1min", 19 * H, True), ("ohlcv_1min", 30 * H, True), ("ohlcv_1min", timedelta(days=9), True),
    ("long_short_ratio", 30 * H, False), ("long_short_ratio", 150 * H, False), ("long_short_ratio", 150 * H + M5, True),
    ("long_short_ratio", timedelta(days=9), True),
    ("ohlcv_5min", 30 * H, False), ("ohlcv_5min", 144 * H, False), ("ohlcv_5min", 144 * H + M5, True),
])
async def test_el_cuarto_del_plazo_en_su_borde(conn, bolsa, feed, edad, entra) -> None:
    """Con el proveedor contestando vacio y todo publicado. La cinta tiene hoy y ayer."""
    t = AHORA - edad
    await siembra_cinta(conn, max(t, inicio(AHORA.date()) - 24 * H) - M5, t + 2 * M5)
    bolsa.pon(fichero_ops("BTCUSDT", t.date()))
    bolsa.pon(fichero_metrics("BTCUSDT", t.date()))
    await siembra_testigo(conn, t.date())
    gid = await falta(conn, t, 1, feed=feed)
    r = await corre(conn, mudo(), AHORA, publico=publico())
    f = await fila(conn, gid)
    if not entra:
        assert f["status"] == "unresolved" and not any(k.startswith("rellenados") for k in r)
        assert not await velas(conn) and not await velas(conn, "5min") and not await cuentas(conn)
        assert bolsa.pedidas == []  # ni se le pregunta
        return
    if feed == "long_short_ratio":
        assert await cuentas(conn) == {t: lc(t)} and f["recovered_by"] == METRICS
    elif feed == "ohlcv_5min":
        assert await velas(conn, "5min") == {t: cinco(t)} and f["recovered_by"] == AGG
    else:
        assert await velas(conn) == {t: vela(t)} and f["recovered_by"] == (AGG if edad > 48 * H else CINTA)
    assert f["status"] == "recovered" and json.loads(f["recovery_metadata"])["buckets"] == [t.isoformat()]
    assert len(bolsa.pedidas) == (0 if f["recovered_by"] == CINTA else 2)  # lo que ya esta puesto no se pide a la fuente siguiente


async def test_sin_publico_no_cambia_nada(conn, bolsa) -> None:
    """El interruptor: sin el, la corrida es la de antes."""
    t = AHORA - 20 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    gid = await falta(conn, t)
    r = await corre(conn, mudo(), AHORA)
    assert (await fila(conn, gid))["status"] == "unresolved" and not await velas(conn) and "contraste_publico" not in r


@pytest.mark.parametrize("dicho,puesto", [(None, True), ("1", True), ("0", False), (" No ", False), ("off", False)])
def test_interruptor(monkeypatch, dicho, puesto) -> None:
    monkeypatch.delenv("RECUPERA_PUBLICO", raising=False)
    if dicho is not None:
        monkeypatch.setenv("RECUPERA_PUBLICO", dicho)
    assert R.publico_activado() is puesto


async def test_lo_archivado_no_se_toca(conn, bolsa) -> None:
    t = AHORA - 30 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    gid = await falta(conn, t)
    await conn.execute("UPDATE data_gap SET status='unrecoverable', resolved_at=now(), resolution_reason='x',"
                       " recovery_metadata='{\"method\":\"source_response_absence\"}' WHERE id=$1", gid)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert (await fila(conn, gid))["status"] == "unrecoverable" and not await velas(conn)


# --------------------------------------------------------------------------------------------- el proveedor va primero


async def test_vuelve_a_mitad_lo_suyo_entra_lo_nuestro_se_queda_y_la_diferencia_se_cuenta(conn, bolsa) -> None:
    ini = AHORA - 18 * H - 2 * M1  # a dos minutos les queda menos de un cuarto; a los otros dos, no
    t = [ini + i * M1 for i in range(4)]
    await siembra_cinta(conn, ini - M5, ini + 2 * M5)
    gid = await falta(conn, ini, 4)
    r = await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {x: vela(x) for x in t[:2]} and r[f"rellenados:ohlcv_1min:{CINTA}"] == 2
    assert (await fila(conn, gid))["status"] == "unresolved"  # le faltan dos: lo nuestro lleva su propia fila
    propia = await conn.fetchrow("SELECT * FROM data_gap WHERE recovered_by=$1", CINTA)
    assert (propia["start_ts"], propia["end_ts"], propia["status"], propia["detection_source"]) == (t[0], t[2], "recovered", CINTA)

    vuelve = ProveedorReal()
    vuelve.suma = 5.0
    r = await corre(conn, vuelve, AHORA + M1, publico=publico())
    otra = {x: (*vela(x)[:4], round(vela(x)[4] + 5, 9), *vela(x)[5:]) for x in t[2:]}
    assert await velas(conn) == {**{x: vela(x) for x in t[:2]}, **otra}
    c = r["contraste_publico"]
    assert (c["iguales"], c["difieren"], len(c["vistos"])) == (0, 2, 1)
    # una vez: la corrida siguiente no lo vuelve a pedir ni a contar
    vuelve.pedidas.clear()
    r = await corre(conn, vuelve, AHORA + 2 * M1, publico=publico(contraste=c))
    assert r["contraste_publico"] == c and vuelve.pedidas == []
    # y la ingesta, que relee 24 h, ni lo pisa ni reabre la fila
    carga = {BTC: [vuelve._fila("ohlcv-history", x) for x in t]}
    await upsert_ohlcv(conn, carga, {BTC: BTC}, int(t[0].timestamp()), int(t[3].timestamp()))
    assert await velas(conn) == {**{x: vela(x) for x in t[:2]}, **otra}


async def test_la_misma_cifra_con_cola_de_flotante_es_igual(conn, bolsa) -> None:
    t = AHORA - 19 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    await falta(conn, t, 1)
    await corre(conn, mudo(), AHORA, publico=publico())
    p = ProveedorReal()
    p.suma = 1e-13
    r = await corre(conn, p, AHORA, publico=publico())
    assert (r["contraste_publico"]["iguales"], r["contraste_publico"]["difieren"]) == (1, 0)


async def test_el_contraste_no_gasta_mas_del_cupo_y_un_error_suyo_no_tira_la_corrida(conn, bolsa) -> None:
    t = AHORA - 19 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    await falta(conn, t, 1)
    await corre(conn, mudo(), AHORA, publico=publico())
    p = ProveedorReal()
    r = await corre(conn, p, AHORA, publico=publico(), limite=0)
    assert p.pedidas == [] and "contraste_publico" not in r
    previo = {"iguales": 7, "difieren": 1, "vistos": []}
    r = await corre(conn, ProveedorReal(caidos=TODOS_MUDOS), AHORA, publico=publico(contraste=previo))
    assert r["contraste_publico"] == previo


async def test_lo_que_el_proveedor_da_en_la_corrida_no_es_nuestro(conn, bolsa) -> None:
    t = AHORA - 20 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    gid = await falta(conn, t)
    r = await corre(conn, ProveedorReal(), AHORA, publico=publico())
    assert (await fila(conn, gid))["recovered_by"] != CINTA and not any(k.startswith("rellenados") for k in r)


@pytest.mark.parametrize("como", ["caido", "nulas"])
async def test_caido_o_con_nulas_se_rellena_igual(conn, bolsa, como) -> None:
    t = AHORA - 20 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    gid = await falta(conn, t)
    if como == "caido":  # como siempre que el proveedor falla: la corrida acaba en error y sin latido, pero lo hecho queda
        with pytest.raises(CoinalyzeError):
            await corre(conn, ProveedorReal(caidos=TODOS_MUDOS), AHORA, publico=publico())
    else:
        await corre(conn, ProveedorReal(nulas={t + i * M1 for i in range(3)}), AHORA, publico=publico())
    assert await velas(conn) == {t + i * M1: vela(t + i * M1) for i in range(3)}
    assert (await fila(conn, gid))["recovered_by"] == CINTA


async def test_lo_guardado_no_se_sustituye(conn, bolsa) -> None:
    t = AHORA - 20 * H
    await siembra_cinta(conn, t - M5, t + 2 * M5)
    await conn.execute("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                       " VALUES($1,$2,'1min',1,1,1,1,1,1,1,1)", t + M1, BTC)
    gid = await falta(conn, t)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t: vela(t), t + M1: (1.0,) * 6 + (1, 1), t + 2 * M1: vela(t + 2 * M1)}
    meta = json.loads((await fila(conn, gid))["recovery_metadata"])
    assert meta["buckets"] == [(t + 2 * M1).isoformat()] and meta["previous"]["status"] == "unresolved"
    assert await G.buckets_de_captura(conn, G.SERIES_PUBLICAS["ohlcv", "1min"], [BTC], t, t + H) == {BTC: {t, t + 2 * M1}}


# --------------------------------------------------------------------------------------------- la cinta


@pytest.mark.parametrize("cual", ["una_de_dentro", "la_ultima_del_de_antes", "la_primera_del_siguiente", "repetida"])
async def test_un_minuto_que_la_cinta_no_prueba_no_sale_de_ella(conn, bolsa, cual) -> None:
    """Falta (o se repite) una operacion: los numeros no son seguidos. El minuto sale del fichero, si esta."""
    t = AHORA - 20 * H
    quita = {"una_de_dentro": ops(t)[1][0], "la_ultima_del_de_antes": ops(t - M1)[2][0], "la_primera_del_siguiente": ops(t + M1)[0][0]}
    await siembra_cinta(conn, t - M5, t + 2 * M5, quita={quita[cual]} if cual in quita else ())
    if cual == "repetida":
        await conn.execute("INSERT INTO orderflow_cinta SELECT * FROM orderflow_cinta WHERE id=$1", str(ops(t)[1][0]))
    gid = await falta(conn, t, 1)
    r = await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {} and (await fila(conn, gid))["status"] == "unresolved"
    assert r["publico_avisos"] == [f"{BTC} aggTrades 2026-12-19: fichero diario del 2026-12-19: sin publicar"]
    bolsa.pon(fichero_ops("BTCUSDT", t.date()))
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t: vela(t)} and (await fila(conn, gid))["recovered_by"] == AGG


async def test_la_cinta_salta_minutos_y_sus_numeros_siguen(conn, bolsa) -> None:
    """Como el 2026-10-27 de 00:03 a 00:29: el numero sube de uno en uno y faltan 27 minutos. El de antes y el de despues estan a medias."""
    t = AHORA - 20 * H
    await siembra_cinta(conn, t - M5, t + M1)
    await siembra_cinta(conn, t + 10 * M1, t + 15 * M1)
    await conn.execute("UPDATE orderflow_cinta SET id = (id::bigint - 27)::text WHERE ts >= $1", t + 10 * M1)
    gid = await falta(conn, t, 12)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t + 11 * M1: vela(t + 11 * M1)} and (await fila(conn, gid))["status"] == "unresolved"


async def test_la_de_5_sale_de_sus_minutos_en_cuanto_uno_es_nuestro(conn, bolsa) -> None:
    t = AHORA.replace(minute=0) - 19 * H
    await siembra_cinta(conn, t - M5, t + 3 * M5)
    g1 = await falta(conn, t + M1, 2)
    g5 = await falta(conn, t, 1, feed="ohlcv_5min")
    de_uno = ProveedorReal()
    for i in (0, 3, 4):  # los otros tres los dio el proveedor
        await upsert_ohlcv(conn, {BTC: [de_uno._fila("ohlcv-history", t + i * M1)]}, {BTC: BTC}, int(t.timestamp()), int((t + M5).timestamp()))
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn, "5min") == {t: cinco(t)}
    assert [(await fila(conn, g))["recovered_by"] for g in (g1, g5)] == [CINTA, "captura.ohlcv_1min"]


# --------------------------------------------------------------------------------------------- los ficheros


@pytest.mark.parametrize("mal", ["sha256", "cortado", "partido", "otro_dia", "otra_moneda"])
@pytest.mark.parametrize("feed", ["ohlcv_1min", "long_short_ratio"])
async def test_un_fichero_que_no_vale_no_escribe_nada_y_no_se_baja_cada_media_hora(conn, bolsa, feed, mal) -> None:
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    hace = fichero_ops if feed == "ohlcv_1min" else fichero_metrics
    await siembra_testigo(conn, t.date())
    bolsa.codigos["/cuentas"] = 500
    ruta, datos = hace("BTCUSDT", t.date())
    if mal == "partido":
        datos = datos[:len(datos) // 2]
    elif mal == "otro_dia":
        datos = _renombra(hace("BTCUSDT", t.date() + timedelta(days=1))[1], ruta)
    elif mal == "otra_moneda":
        datos = hace("ETHUSDT", t.date())[1]
    bolsa.pon((ruta, datos))
    if mal == "sha256":
        bolsa.sumas[ruta] = "0" * 64
    if mal == "cortado":
        bolsa.cortados.add(ruta)
    gid = await falta(conn, t, 1, feed=feed)
    p = publico()
    r = await corre(conn, mudo(), AHORA, publico=p)
    assert not await velas(conn) and not await cuentas(conn) and (await fila(conn, gid))["status"] == "unresolved"
    assert len(r["publico_avisos"]) >= 1
    n = len([x for x in bolsa.pedidas if "/cuentas" not in x])
    assert n == 2
    await corre(conn, mudo(), AHORA + H, publico=publico(malos=p.malos))
    # cortado es la red y no el fichero: se vuelve a pedir; lo demas espera seis horas
    assert len([x for x in bolsa.pedidas if "/cuentas" not in x]) == (4 if mal == "cortado" else 2)
    await corre(conn, mudo(), AHORA + 6 * H, publico=publico(malos=p.malos))
    assert len([x for x in bolsa.pedidas if "/cuentas" not in x]) == (6 if mal == "cortado" else 4)


def _renombra(datos: bytes, ruta: str) -> bytes:
    import io
    import zipfile

    from prov1_apoyo import zip_de
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        return zip_de(ruta.rsplit("/", 1)[1].replace(".zip", ".csv"), z.read(z.namelist()[0]).decode())


async def test_al_fichero_le_falta_una_operacion_solo_calla_ese_minuto(conn, bolsa) -> None:
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    bolsa.pon(fichero_ops("BTCUSDT", t.date(), quita={ops(t + M1)[1][0]}))
    await falta(conn, t, 3)
    p = publico()
    await corre(conn, mudo(), AHORA, publico=p)
    assert await velas(conn) == {t: vela(t), t + 2 * M1: vela(t + 2 * M1)}
    assert list(p.malos) == [f"{BTC} aggTrades 2026-12-11"]


async def test_la_de_5_no_sale_de_cuatro_minutos(conn, bolsa) -> None:
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    bolsa.pon(fichero_ops("BTCUSDT", t.date(), quita={ops(t + 2 * M1)[1][0]}))
    gid = await falta(conn, t, 2, feed="ohlcv_5min")
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn, "5min") == {t + M5: cinco(t + M5)} and (await fila(conn, gid))["status"] == "unresolved"


async def test_un_fichero_que_acaba_antes_de_tiempo(conn, bolsa) -> None:
    """La ultima es la de 20:00:20 y el del dia siguiente empieza en el numero que toca: solo lo dice la hora."""
    t = datetime(2026, 12, 11, 20, tzinfo=UTC)
    manana = t.date() + timedelta(days=1)
    corte = ops(t)[2][0]
    fuera = range(corte, ops(inicio(manana))[0][0])
    bolsa.pon(fichero_ops("BTCUSDT", t.date(), quita=fuera))
    bolsa.pon(fichero_ops("BTCUSDT", manana, orden=lambda a: a - len(fuera), suelta=lambda a: a - len(fuera)))
    gid = await falta(conn, t - 2 * M1, 5)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t - i * M1: vela(t - i * M1) for i in (1, 2)} and (await fila(conn, gid))["status"] == "unresolved"


@pytest.mark.parametrize("de_mas", [0, 1])
@pytest.mark.parametrize("donde,callan", [("dentro", {1}), ("entre_dos", {0, 1}), ("la_vispera", {0}), ("el_dia_siguiente", {2})])
async def test_agujero_de_la_bolsa_con_los_numeros_seguidos(conn, bolsa, donde, callan, de_mas) -> None:
    """agg_trade_id sigue y las operaciones sueltas saltan SALTO (lo normal, nunca tantas) o una mas: callan los minutos que lo tocan."""
    dia = datetime(2026, 12, 11, tzinfo=UTC)
    t = {"la_vispera": dia, "el_dia_siguiente": dia + 24 * H - 3 * M1}.get(donde, dia + 3 * H)
    corte = {"dentro": ops(t + M1)[1][0], "entre_dos": ops(t + M1)[0][0], "la_vispera": ops(dia)[0][0],
             "el_dia_siguiente": ops(dia + 24 * H)[0][0]}[donde]
    for d in (-1, 0, 1):
        bolsa.pon(fichero_ops("BTCUSDT", (dia + d * 24 * H).date(), suelta=lambda a: a + (R.OR.SALTO + de_mas) * (a >= corte)))
    gid = await falta(conn, t, 3)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t + i * M1: vela(t + i * M1) for i in range(3) if not de_mas or i not in callan}
    assert (await fila(conn, gid))["status"] == ("unresolved" if de_mas else "recovered")


async def test_una_orden_de_mil_operaciones_no_es_un_agujero(conn, bolsa) -> None:
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    gorda = ops(t)[1][0]
    bolsa.pon(fichero_ops("BTCUSDT", t.date(), suelta=lambda a: a + 999 * (a > gorda), hasta=lambda a: a + 999 * (a >= gorda)))
    await falta(conn, t, 1)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await velas(conn) == {t: vela(t)}


async def test_el_fichero_del_dia_en_curso_no_se_pide(conn, bolsa) -> None:
    ahora = datetime(2026, 12, 20, 23, 30, tzinfo=UTC)
    await falta(conn, ahora - 20 * H, 1)
    await corre(conn, mudo(), ahora, publico=publico())
    assert bolsa.pedidas == []


def test_la_cuenta_de_largos_y_cortos() -> None:
    """El largo se redondea antes de dividir: 2,1 publicado son 67,74 y 32,26, y la razon del proveedor 2,0998."""
    assert R.cuenta_lc(Decimal("2.10000000")) == (Decimal("67.74"), Decimal("32.26"), Decimal("2.0998"))
    assert R.cuenta_lc(Decimal("3.00000000")) == (75, 25, 3)
    for nada in ("0", "-1", "NaN", "Infinity", "99999999"):
        assert R.cuenta_lc(Decimal(nada)) is None


async def test_una_lectura_vacia_no_es_un_cero(conn, bolsa) -> None:
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    bolsa.pon(fichero_metrics("BTCUSDT", t.date(), nulas={t + M5}))
    bolsa.codigos["/cuentas"] = 500
    await siembra_testigo(conn, t.date())
    await falta(conn, t, 3, feed="long_short_ratio")
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await cuentas(conn) == {t: lc(t), t + 2 * M5: lc(t + 2 * M5)}


@pytest.mark.parametrize("cuantas,malas,corre_,vale", [
    (288, 0, timedelta(0), True), (288, 0, M5, False), (144, 0, timedelta(0), True), (143, 0, timedelta(0), False),
    (200, 2, timedelta(0), True), (200, 3, timedelta(0), False),
])
async def test_la_hora_del_fichero_se_prueba_con_lo_que_ya_capturamos(conn, bolsa, cuantas, malas, corre_, vale) -> None:
    """Binance ha publicado dias con la etiqueta corrida 5 min. Medio dia de testigo, y que case el 99 %."""
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    bolsa.pon(fichero_metrics("BTCUSDT", t.date(), corre=corre_))
    bolsa.codigos["/cuentas"] = 500
    await siembra_testigo(conn, t.date(), cuantas=cuantas, malas=malas)
    await falta(conn, t, 1, feed="long_short_ratio")
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await cuentas(conn) == ({t: lc(t)} if vale else {})


# --------------------------------------------------------------------------------------------- la API, lo ultimo


async def _vecinas(conn, t, n, *, mal: int = 0) -> None:
    for i in range(1, n + 1):
        largo, corto, razon = lc(t - i * M5)
        await conn.execute("INSERT INTO long_short_ratio VALUES($1,$2,'5min',$3,$4,$5)", t - i * M5, BTC, largo, corto, razon + (i <= mal))


@pytest.mark.parametrize("vecinas,mal,vale", [(12, 0, True), (11, 0, False), (20, 1, False), (0, 0, False)])
async def test_la_api_solo_si_repite_lo_que_dio_el_proveedor(conn, bolsa, vecinas, mal, vale) -> None:
    t = AHORA.replace(minute=0) - 160 * H
    await _vecinas(conn, t, vecinas, mal=mal)
    gid = await falta(conn, t, 2, feed="long_short_ratio")
    antes = await cuentas(conn)
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await cuentas(conn) == ({**antes, t: lc(t), t + M5: lc(t + M5)} if vale else antes)
    assert (await fila(conn, gid))["recovered_by"] == (API if vale else None)
    assert [x.partition("?")[0] for x in bolsa.pedidas] == ["/metrics/BTCUSDT-metrics-2026-12-13.zip.CHECKSUM", "/cuentas"]


@pytest.mark.parametrize("contesta", [
    lambda q: {"code": -1003, "msg": "x"}, lambda q: [], lambda q: [None], lambda q: [{**Bolsa.fila_api(t), "symbol": "ETHUSDT"} for t in tramo(q)],
    lambda q: [{**Bolsa.fila_api(t), "longAccount": None} for t in tramo(q)], lambda q: [Bolsa.fila_api(t + 600 * M5) for t in tramo(q)],
])
async def test_la_api_contesta_otra_cosa(conn, bolsa, contesta) -> None:
    t = AHORA.replace(minute=0) - 160 * H
    await _vecinas(conn, t, 20)
    antes = await cuentas(conn)
    await falta(conn, t, 2, feed="long_short_ratio")
    bolsa.api = contesta
    await corre(conn, mudo(), AHORA, publico=publico())
    assert await cuentas(conn) == antes


# --------------------------------------------------------------------------------------------- la red


@pytest.mark.parametrize("codigo", [403, 418, 429])
async def test_al_primer_freno_no_se_pide_mas_en_esa_corrida(conn, bolsa, codigo) -> None:
    for s in (BTC, ETH, SOL):
        await falta(conn, datetime(2026, 12, 11, 3, tzinfo=UTC), 1, symbol=s)
        await falta(conn, datetime(2026, 12, 11, 3, tzinfo=UTC), 1, feed="long_short_ratio", symbol=s)
    bolsa.codigos["/"] = codigo
    r = await corre(conn, mudo(), AHORA, publico=publico(), permitidos=(BTC, ETH, SOL))
    assert len(bolsa.pedidas) == 1 and r["publico_frenado"] is True
    await corre(conn, mudo(), AHORA, publico=publico(), permitidos=(BTC, ETH, SOL))
    assert len(bolsa.pedidas) == 2  # la siguiente vuelve a probar, una vez


@pytest.mark.parametrize("codigo", [403, 418, 429])
@pytest.mark.parametrize("minuto,vecino,pedidas", [(0, "2026-12-10", 1), (1439, "2026-12-12", 3), (None, "metrics-2026-12-13", 1)])
async def test_el_freno_a_mitad_de_un_dia_es_lo_ultimo_que_se_pide(conn, bolsa, minuto, vecino, pedidas, codigo) -> None:
    """El fichero del dia es bueno y el freno llega con el de al lado: el de la vispera se pide ANTES que el suyo, y su fallo solo cuenta como
    que no se pudo leer. O llega con el primero de `metrics`, que tiene detras la API. Despues no sale nada, ni de esa moneda ni de otra."""
    dia = datetime(2026, 12, 11, tzinfo=UTC)
    cuenta = datetime(2026, 12, 13, 20, tzinfo=UTC)
    for s, par in ((BTC, "BTCUSDT"), (ETH, "ETHUSDT"), (SOL, "SOLUSDT")):
        for d in (-1, 0, 1):
            bolsa.pon(fichero_ops(par, (dia + d * 24 * H).date()))
        bolsa.pon(fichero_metrics(par, cuenta.date()))
        await siembra_testigo(conn, cuenta.date(), symbol=s)
        await falta(conn, cuenta, 1, feed="long_short_ratio", symbol=s)
        if minuto is not None:
            await falta(conn, dia + minuto * M1, 1, symbol=s)
    bolsa.codigos[vecino] = codigo
    r = await corre(conn, mudo(), AHORA, publico=publico(), permitidos=(BTC, ETH, SOL))
    assert len(bolsa.pedidas) == pedidas and r["publico_frenado"] is True, bolsa.pedidas
    assert not await conn.fetchval("SELECT (SELECT count(*) FROM ohlcv) + (SELECT count(*) FROM long_short_ratio)")


async def test_un_500_no_se_insiste_y_no_frena_a_las_demas(conn, bolsa) -> None:
    for s in (BTC, ETH, SOL):
        await falta(conn, datetime(2026, 12, 11, 3, tzinfo=UTC), 1, symbol=s)
    bolsa.codigos["/"] = 500
    r = await corre(conn, mudo(), AHORA, publico=publico(), permitidos=(BTC, ETH, SOL))
    assert len(bolsa.pedidas) == 3 and "publico_frenado" not in r


async def test_una_cada_dos_segundos_y_el_presupuesto(conn, bolsa) -> None:
    for d in range(1, 12):
        bolsa.pon(fichero_metrics("BTCUSDT", date(2026, 12, d)))
        await siembra_testigo(conn, date(2026, 12, d))
        await falta(conn, datetime(2026, 12, d, 3, tzinfo=UTC), 1, feed="long_short_ratio")
    p = publico(peticiones=7)
    await corre(conn, mudo(), AHORA, publico=p)
    assert p.red.duerme.__self__.siestas == [2.0] * 6 and len(bolsa.pedidas) == 7 and p.red.agotado
    assert sorted(await cuentas(conn)) == [datetime(2026, 12, d, 3, tzinfo=UTC) for d in (1, 2, 3)]
    p = publico(tope_s=5.0)  # 0, 2 y 4 s; a los 6 ya no
    bolsa.pedidas.clear()
    await corre(conn, mudo(), AHORA, publico=p)
    assert len(bolsa.pedidas) in (3, 4) and p.red.agotado
    p = publico(octetos=100)
    bolsa.pedidas.clear()
    await corre(conn, mudo(), AHORA, publico=p)
    assert p.red.agotado and len(bolsa.pedidas) <= 2
    red = R.RedPublica()
    assert (red.pausa_s, red.tope, red.octetos, red.tope_s, red.intentos) == (2.0, 30, 419_430_400, 240.0, 1)


async def test_el_proveedor_acepta_y_no_contesta_y_el_fichero_se_baja_en_esa_corrida(conn, bolsa, monkeypatch) -> None:
    """Con el cliente de verdad contra un puerto que coge la llamada y calla: son 280 s, mas que los 240 de lo publico, que cuentan desde
    su primera peticion. Los segundos los lleva el reloj de mentira: 25 por intento, y las esperas entre dos."""
    p = publico()
    reloj = p.red.reloj

    async def intento(_n) -> None:
        reloj.t += 25

    async def espera(s: float) -> None:
        reloj.t += s

    monkeypatch.setattr(coinalyze, "asyncio", SimpleNamespace(sleep=espera))
    t = AHORA - 20 * H
    bolsa.pon(fichero_ops("BTCUSDT", t.date()))
    gid = await falta(conn, t)
    await falta(conn, t, 1, feed="long_short_ratio")
    with socket.create_server(("127.0.0.1", 0)) as calla:
        async with CoinalyzeClient(f"http://127.0.0.1:{calla.getsockname()[1]}", "x", SimpleNamespace(acquire=intento)) as cliente:
            cliente._client.timeout = httpx.Timeout(0.05)
            with pytest.raises(CoinalyzeError, match="Network failure"):
                await corre(conn, cliente, AHORA, publico=p)
    assert reloj.t >= 280 > p.red.tope_s and not p.red.agotado
    assert await velas(conn) == {t + i * M1: vela(t + i * M1) for i in range(3)} and (await fila(conn, gid))["recovered_by"] == AGG


async def test_un_proveedor_lento_no_se_lleva_la_corrida(conn, bolsa, monkeypatch) -> None:
    """Contesta, a 25 s cada una: pasados TOPE_PROVEEDOR_S no se le empieza otra, tampoco el contraste, y lo que falte va en la siguiente."""
    viejo = AHORA - 19 * H
    await siembra_cinta(conn, viejo - M5, viejo + 2 * M5)
    await falta(conn, viejo, 1)
    await corre(conn, mudo(), AHORA, publico=publico())
    reloj = Reloj()
    monkeypatch.setattr(R, "time", SimpleNamespace(monotonic=reloj, sleep=reloj.duerme))

    class Lento(ProveedorReal):
        async def _sirve(self, ruta: str, params: dict):
            reloj.t += 25
            return await super()._sirve(ruta, params)

    for i in range(16):
        await falta(conn, AHORA - 17 * H + i * H, 1)
    pedidas, contrastes = [], []
    for _ in range(2):
        p = Lento()
        r = await corre(conn, p, AHORA, publico=publico())
        pedidas.append((r["pedidas"], len(p.pedidas), r["cortado_por_tope"]))
        contrastes.append("contraste_publico" in r)
    assert pedidas == [(12, 12, True), (4, 5, False)] and contrastes == [False, True]
    assert await conn.fetchval("SELECT count(*) FROM data_gap WHERE status='recovered'") == 17


# --------------------------------------------------------------------------------------------- dos a la vez, y repetida


async def test_dos_corridas_a_la_vez(bolsa) -> None:
    t = AHORA - 20 * H
    async with esquema_nuevo() as (conn, nombre):
        await conn.execute("CREATE TABLE prov1_cinta PARTITION OF orderflow_cinta DEFAULT")
        await siembra_cinta(conn, t - M5, t + 2 * M5)
        gid = await falta(conn, t)
        otra = await conecta(nombre)
        try:
            clave = "hashtextextended(current_schema() || ':recupera:publico', 0)"
            await otra.execute(f"SELECT pg_advisory_lock({clave})")
            r = await corre(conn, mudo(), AHORA, publico=publico())
            assert r["publico_ocupado"] is True and not await velas(conn)
            await otra.execute(f"SELECT pg_advisory_unlock({clave})")
            rs = await asyncio.gather(*(corre(c, mudo(), AHORA, publico=publico()) for c in (conn, otra)))
            assert sum(r.get(f"rellenados:ohlcv_1min:{CINTA}", 0) for r in rs) == 3
            assert await velas(conn) == {t + i * M1: vela(t + i * M1) for i in range(3)}
            assert (await fila(conn, gid))["recovered_by"] == CINTA
            antes = await foto(conn, "ohlcv", "data_gap")
            await corre(otra, mudo(), AHORA, publico=publico())
            assert await foto(conn, "ohlcv", "data_gap") == antes
        finally:
            await otra.close()


# --------------------------------------------------------------------------------------------- quien las lee


@pytest.mark.parametrize("anterior", [False, True])
async def test_la_sesion_calculada_con_el_agujero_se_rehace(conn, bolsa, anterior) -> None:
    """Con 1.437 de 1.440 minutos la sesion ya no le falta ningun campo de velas y su resumen no se volvia a mirar. La fila `anterior` a la
    cuenta de cobertura se queda como esta: lo suyo puede venir de minutos que ya no se guardan."""
    from app import daily_agg as DA
    dia = date(2026, 12, 11)
    ini, fin = DA.session_bounds(dia)
    t = datetime(2026, 12, 11, 3, tzinfo=UTC)
    huecos = {t + i * M1 for i in range(3)}
    todas = [ini + i * M1 for i in range(int((fin - ini) / M1))]
    await conn.executemany("INSERT INTO ohlcv(ts,symbol,interval,open,high,low,close,volume,buy_volume,tx,btx)"
                           " VALUES($1,$2,'1min',$3,$4,$5,$6,$7,$8,$9,$10)", [(x, BTC, *vela(x)) for x in todas if x not in huecos])
    assert await DA.compute_session(conn, BTC, "BTC", dia)
    leer = "SELECT volume_usd FROM daily_session_agg WHERE symbol=$1 AND session_date=$2"
    con_agujero = await conn.fetchval(leer, BTC, dia)
    assert con_agujero is not None
    if anterior:
        await conn.execute("UPDATE daily_session_agg SET session_coverage_version = NULL")
    antes = await foto(conn, "daily_session_agg")
    bolsa.pon(fichero_ops("BTCUSDT", dia))
    await falta(conn, t)
    r = await corre(conn, mudo(), AHORA, publico=publico())
    assert len(await velas(conn)) == 1440
    if anterior:
        assert not r.get("sesiones_rehechas") and await foto(conn, "daily_session_agg") == antes
        return
    assert r["sesiones_rehechas"] == 1
    rehecha = await conn.fetchval(leer, BTC, dia)
    await conn.execute("DELETE FROM daily_session_agg")
    await DA.compute_session(conn, BTC, "BTC", dia)
    assert rehecha == await conn.fetchval(leer, BTC, dia) and rehecha > con_agujero


async def test_la_ingesta_no_pisa_los_largos_y_cortos_ni_reabre_la_fila(conn, bolsa) -> None:
    t = AHORA.replace(minute=0) - 160 * H
    bolsa.pon(fichero_metrics("BTCUSDT", t.date()))
    await siembra_testigo(conn, t.date())
    gid = await falta(conn, t, 1, feed="long_short_ratio")
    await corre(conn, mudo(), AHORA, publico=publico())
    s = int(t.timestamp())
    assert await upsert_long_short(conn, {BTC: [{"t": s, "l": 10, "s": 90, "r": 0.1111}]}, {BTC: BTC}, s, s) == 1
    assert await cuentas(conn) == {t: lc(t)}
    await G.reconcile_cadence_coverage(  # la respuesta del proveedor que sigue sin traer ese bucket
        conn, observations=[t - M5, t + M5], feed="long_short_ratio", exchange="binance", market="perpetual", symbol=BTC,
        granularity="5min", start=t - M5, end=t + 2 * M5, cadence=M5, detection_source="historical_ingest_response_cadence_v2")
    assert [(f["id"], f["status"]) for f in await conn.fetch("SELECT id, status FROM data_gap")] == [(gid, "recovered")]


def test_lo_que_no_es_la_misma_cifra_no_se_rellena() -> None:
    assert sorted((s.feed, s.granularity) for s in G.SERIES_PUBLICAS.values()) == [
        ("long_short_ratio", "5min"), ("ohlcv_1min", "1min"), ("ohlcv_5min", "5min")]
