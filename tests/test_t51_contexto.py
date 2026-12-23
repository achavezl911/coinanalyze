"""T51, decisiones 1 a 3 · el contexto de la entrada: la tabla solo anade, cada campo lleva {valor, hora, fuente, estado}, los
limites son exactos y nada de despues de abrir lo cambia. Datos inventados; el fallo plantado de cada guarda va a su lado."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta

import asyncpg
import pytest
from t51_apoyo import (
    MIN,
    SEG,
    SIM,
    Bot,
    T,
    c,  # noqa: F401 - la fixture
    cinta,
    ctx,
    derivados,
    flujo,
    ident,
    lectura,
    libro,
    mercado,
    ms,
    velas_1m,
)

from app import orderflow
from app.registro import contexto as cx
from app.registro import escritor

BTC = SIM["BTCUSDT"]
AHORA = T + 100 * SEG


async def _lee(conn, primera=None, ahora=AHORA, i=None):
    datos, fallos = await cx.contexto(conn, i or ident(), primera or lectura(), ahora)
    assert fallos == []
    assert cx.faltas(datos, T) == []
    return datos


async def test_completo_con_su_hora_su_fuente_y_nada_solo(c):  # noqa: F811
    await mercado(c)
    d = await _lee(c)
    assert list(d) == list(cx.CAMPOS)
    ok = {k for k, v in d.items() if v["estado"] == "ok"}
    assert {k for k in d if k not in ok} == set(cx.SIN_FUENTE)
    assert all(d[k]["estado"] == "sin_calcular" and d[k]["valor"] is None and d[k]["motivo"] for k in cx.SIN_FUENTE)
    assert (d["precio"]["valor"], d["precio"]["hora"], d["precio"]["edad_s"]) == (50000.0, "2026-12-15T10:37:00.000Z", 5.0)
    assert d["contado"]["valor"] == {"compra_usd": 70.0, "venta_usd": 30.0}
    assert d["oi_bybit"]["valor"] == {"oi_base": 1000.0}
    assert d["funding_binance"]["valor"] == {"previsto_pct": 0.01, "falta_min": 322.92, "proximo": "2026-12-15T16:00:00.000Z"}
    # 10:37:05: el minuto de las 10:35 cerro a las 10:36:00 y no es definitivo hasta las 10:37:10; vale el de las 10:34
    assert d["flujo"]["hora"] == "2026-12-15T10:35:00.000Z"
    assert d["flujo"]["valor"] == {"neto_contado_usd": 80.0, "neto_futuros_usd": 100.0, "segundos_min": 60}
    assert d["libro"]["hora"] == "2026-12-15T10:36:00.000Z" and d["libro"]["valor"]["diferencial_pb"] == 2.0
    assert d["sigma_d"]["valor"] == pytest.approx(2.0, abs=1e-6)
    assert (d["empuja"]["valor"]["mercado"], d["empuja"]["valor"]["sentido"], d["empuja"]["hora"]) == ("contado", 1, "2026-12-15T10:00:00.000Z")
    assert (d["stop_sigmas"]["valor"], d["objetivo_sigmas"]["valor"]) == (1.0, 2.0)  # 2 % y 4 % con una sigma del 2 %
    assert d["avisos_24h"]["valor"]["rafagas"] == 1 and d["avisos_24h"]["valor"]["ultimas"][0]["lado"] == -1
    assert d["sesion"]["valor"] == "madrugada"
    assert not any("registrada_en" in v for v in d.values())


async def _basura(conn) -> None:
    """Lo que llega DESPUES de abrir: velas, cinta, derivados, order-flow, libro, horas sumadas y avisos, con otras cifras."""
    m = T.replace(second=0)
    await velas_1m(conn, BTC, m, 90, 99999.0)
    for k in range(3):
        await cinta(conn, m + k * MIN, 1e9, 1e9)
        await derivados(conn, T + k * MIN + timedelta(milliseconds=1), oi=7e9, previsto=0.05)
    for k in range(-2, 3):  # de antes de abrir, pero no definitivos o escritos despues; y los de despues
        await flujo(conn, m + k * MIN, escrito=m + k * MIN + 131 * SEG)
    await libro(conn, m)
    await conn.execute("INSERT INTO orderflow_minuto(ts, venue, symbol, compra_usd, venta_usd, compra_base, venta_base, compras, ventas,"
                       " compra_grande_usd, venta_grande_usd, compras_grandes, ventas_grandes) SELECT $1::timestamptz + k * interval '1 minute',"
                       " v, 'BTC', 1e9, 0, 1, 1, 1, 1, 0, 0, 0, 0 FROM generate_series(0, 59) k, unnest(ARRAY['binance_spot','binance_usdm']) v",
                       T.replace(minute=0, second=0))
    await conn.execute("INSERT INTO orderflow_minuto_hecha(ts, symbol, hecha, filas) VALUES ($1, 'BTC', $2, 540)", T.replace(minute=0, second=0), T + 90 * MIN)
    await conn.execute("INSERT INTO bot_evento(ts, tipo, symbol, minuto, lado, enviada) VALUES ($1, 'rafaga', 'BTCUSDT', $2, 1, true)",
                       T + SEG, m)
    # la vela de 5 min en curso al abrir y las de despues
    await conn.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT $1::timestamptz + k *"
                       " interval '5 minutes', $2, '5min', 9, 9, 9, 9, 1, 0, 1, 0 FROM generate_series(0, 9) k", T.replace(minute=35, second=0), BTC)


async def test_nada_de_despues_de_abrir_lo_cambia(c):  # noqa: F811
    await mercado(c)
    antes = await _lee(c)
    await _basura(c)
    assert await _lee(c) == antes


@pytest.mark.parametrize("cambio", [
    ("PRECIO_SQL", ("<= $2::timestamptz - interval '1 minute'", "<= $2::timestamptz")),
    ("CONTADO_SQL", ("<= $2::timestamptz - interval '1 minute'", "<= $2::timestamptz")),
    ("DERIVADOS_SQL", ("AND x.ts <= $3\n                        AND x.recibido <= $3", "AND x.ts <= $3::timestamptz + interval '1 hour'")),
    ("EMPUJE_SQL", ("AND m.ts < $4 AND", "AND m.ts < $4::timestamptz + interval '1 hour' AND"), ("h.ts < $4 AND h.hecha <= $2", "h.ts <= $4 AND $2 = $2")),
    ("SIGMA_SQL", ("<= $2::timestamptz - interval '5 minutes'", "<= $2::timestamptz")),
    ("AVISOS_SQL", ("AND ts <= $2", "AND ts <= $2::timestamptz + interval '1 hour'")),
])
async def test_fallo_plantado_una_consulta_que_mira_despues_se_ve(c, monkeypatch, cambio):  # noqa: F811
    await mercado(c)
    antes = await _lee(c)
    await _basura(c)
    sql = getattr(cx, cambio[0])
    for de, a in cambio[1:]:
        assert de in sql
        sql = sql.replace(de, a)
    monkeypatch.setattr(cx, cambio[0], sql)
    datos, _ = await cx.contexto(c, ident(), lectura(), AHORA)
    assert datos != antes or cx.faltas(datos, T)


@pytest.mark.parametrize("edad, estado", [(120, "ok"), (121, "viejo")])
async def test_limite_exacto_de_precio_y_cinta(c, edad, estado):  # noqa: F811
    abre = T.replace(second=0)  # el cierre de la vela cae a `edad` segundos justos de abrir
    ultima = abre - 3 * MIN
    await velas_1m(c, BTC, ultima - 9 * MIN, 10, 50000.0)
    await cinta(c, ultima)
    d, _ = await cx.contexto(c, ident(abre + (edad - 120) * SEG), None, AHORA)
    for k in ("precio", "contado", "futuros"):
        assert (d[k]["edad_s"], d[k]["limite_s"], d[k]["estado"]) == (float(edad), 120, estado), k
        assert d[k]["valor"] is not None and ("motivo" in d[k]) == (estado == "viejo")


@pytest.mark.parametrize("edad, estado", [(600, "ok"), (601, "viejo")])
async def test_limite_exacto_de_oi_y_funding(c, edad, estado):  # noqa: F811
    await derivados(c, T - edad * SEG)
    d, _ = await cx.contexto(c, ident(), None, AHORA)
    for k in ("oi_binance", "oi_bybit", "funding_binance", "funding_bybit"):
        assert (d[k]["edad_s"], d[k]["estado"]) == (float(edad), estado), k


@pytest.mark.parametrize("segundos, estado", [(30, "ok"), (29, "sin_dato")])
async def test_cada_bolsa_con_30_segundos_o_mas(c, segundos, estado):  # noqa: F811
    await flujo(c, cx.ultimo_minuto(T, cx.MARGEN_FLUJO), salvo={"deribit_perp": segundos})
    await libro(c, cx.ultimo_minuto(T, cx.MARGEN_LIBRO), salvo={"okx_swap": segundos})
    d, _ = await cx.contexto(c, ident(), None, AHORA)
    assert (d["flujo"]["estado"], d["libro"]["estado"]) == (estado, estado)
    if estado == "sin_dato":
        assert "deribit_perp con 29 s" in d["flujo"]["motivo"] and "okx_swap con 29 s" in d["libro"]["motivo"]


@pytest.mark.parametrize("segundo, minuto", [(9, 34), (10, 34), (19, 34), (20, 35)])
async def test_el_minuto_en_curso_y_el_no_definitivo_no_valen(segundo, minuto):
    """Definitivo 70 s despues de cerrar y 10 s para escribirse: el de las 10:35 vale desde las 10:37:20, ni un segundo antes."""
    assert cx.ultimo_minuto(T.replace(second=segundo), cx.MARGEN_FLUJO).minute == minuto
    assert cx.MARGEN_FLUJO.total_seconds() == orderflow.REESCRIBE_S + 10
    assert set(cx.BOLSAS) == set(orderflow.VENUES_CELDA) and set(cx.BOLSAS_CONTADO) == set(orderflow.VENUES_SPOT)


async def test_lo_que_no_vale_sale_sin_dato_con_su_motivo(c):  # noqa: F811
    m = cx.ultimo_minuto(T, cx.MARGEN_FLUJO)
    await flujo(c, m, escrito=T + SEG)  # repuesto despues de abrir: no se sabia
    await derivados(c, T - MIN, oi=0.0, proximo=T)  # 0 contratos es un fallo de la bolsa; y el pago ya habia pasado
    d, _ = await cx.contexto(c, ident(), None, AHORA)
    assert d["flujo"]["estado"] == "sin_dato" and "escrita después de abrir" in d["flujo"]["motivo"]
    assert d["oi_binance"]["estado"] == "sin_dato" and d["oi_binance"]["ultima"] == "2026-12-15T10:36:05.000Z"
    assert d["funding_binance"]["estado"] == "viejo" and "ya había pasado" in d["funding_binance"]["motivo"]
    for k in ("precio", "contado", "futuros", "libro", "empuja", "sigma_d", "plan", "avisos_24h"):
        assert (d[k]["valor"], d[k]["estado"]) == (None, "sin_dato") and d[k]["motivo"], k
    await c.execute("UPDATE orderflow_cobertura SET escrito = $1, definitivo = venue <> 'okx_spot'", T)
    d, _ = await cx.contexto(c, ident(), None, AHORA)
    assert "okx_spot sin cerrar" in d["flujo"]["motivo"]
    await c.execute("UPDATE orderflow_cobertura SET definitivo = true")
    assert (await cx.contexto(c, ident(), None, AHORA))[0]["flujo"]["estado"] == "ok"
    await c.execute("DELETE FROM orderflow_celda")  # la cobertura sigue y las celdas ya se podaron: no es calma
    assert "ya no están guardadas" in (await cx.contexto(c, ident(), None, AHORA))[0]["flujo"]["motivo"]


async def test_moneda_que_la_base_no_sigue(c):  # noqa: F811
    d, fallos = await cx.contexto(c, ident(par="INVENTADAUSDT"), lectura(), AHORA)
    assert fallos == [] and cx.faltas(d, T) == []
    assert d["precio"]["motivo"] == "la base no sigue esta moneda" and d["plan"]["estado"] == "ok"
    assert d["stop_sigmas"]["estado"] == "sin_dato"


def test_quien_empuja_a_mano():
    fin = datetime(2026, 12, 15, 9, tzinfo=UTC)
    fila = lambda k, v, neto, n=60: {"hora": fin - timedelta(hours=k), "venue": v, "minutos": n, "neto": neto}  # noqa: E731
    neto = lambda k, v: (40.0 if v == "binance_usdm" else 10.0) if k < 4 else (1.0 if k // 4 % 2 else -1.0)  # noqa: E731
    filas = [fila(k, v, neto(k, v)) for k in range(400) for v in ("binance_spot", "binance_usdm")]
    d = cx.empuje(filas, T)["empuja"]
    assert (d["valor"]["mercado"], d["valor"]["sentido"], d["hora"], d["estado"]) == ("futuros", 1, "2026-12-15T10:00:00.000Z", "ok")
    assert d["valor"]["z_futuros"] > d["valor"]["z_contado"] > 0
    baja = [f | {"neto": -f["neto"]} for f in filas]
    assert cx.empuje(baja, T)["empuja"]["valor"]["sentido"] == -1
    calma = [f | {"neto": 0.0 if f["hora"] > fin - timedelta(hours=4) else f["neto"]} for f in filas]
    assert cx.empuje(calma, T)["empuja"]["valor"] == {"mercado": "nadie", "sentido": None, "z_contado": 0.0, "z_futuros": 0.0}
    # una hora de las 4 ultimas con 59 minutos: sin dato, no un neto mas pequeno
    corta = [f | {"minutos": 59} if f["hora"] == fin - timedelta(hours=2) and f["venue"] == "binance_spot" else f for f in filas]
    assert cx.empuje(corta, T)["empuja"]["estado"] == "sin_dato"
    assert "359 ventanas" in cx.empuje([f for f in filas if f["hora"] > fin - timedelta(hours=363)], T)["empuja"]["motivo"]
    assert cx.empuje([f for f in filas if f["hora"] > fin - timedelta(hours=364)], T)["empuja"]["estado"] == "ok"
    tope = fin + timedelta(hours=1, seconds=cx.EMPUJE_S)
    assert [cx.empuje(filas, tope + k * SEG)["empuja"]["estado"] for k in (0, 1)] == ["ok", "viejo"]


def test_horario_y_el_dia_en_que_cambia_la_hora():
    s = lambda *a: cx.sesion(datetime(*a, tzinfo=UTC))["valor"]  # noqa: E731
    # Nueva York abre a las 14:30 UTC en invierno y a las 13:30 desde el 2026-03-08 (domingo): lunes 9
    assert [s(2026, 3, 6, 14, 29), s(2026, 3, 6, 14, 30), s(2026, 3, 9, 13, 29), s(2026, 3, 9, 13, 30)] == ["resto", "eeuu", "resto", "eeuu"]
    assert [s(2026, 3, 6, 20, 59), s(2026, 3, 6, 21, 0), s(2026, 3, 9, 19, 59), s(2026, 3, 9, 20, 0)] == ["eeuu", "resto", "eeuu", "resto"]
    assert [s(2026, 12, 18, 23, 59, 59), s(2026, 12, 19, 0, 0), s(2026, 12, 20, 23, 59), s(2026, 12, 21, 0, 0)] == ["resto", "finde", "finde", "resto"]
    assert [s(2026, 12, 15, 5, 59), s(2026, 12, 15, 6, 0), s(2026, 12, 15, 11, 59), s(2026, 12, 15, 12, 0)] == ["resto", "madrugada", "madrugada", "resto"]


@pytest.mark.parametrize("tras, estado", [(120, "ok"), (121, "sin_dato"), (-2, "ok")])
def test_el_plan_es_el_de_la_primera_lectura(tras, estado):
    """El reloj de la bolsa 2 s por delante (la lectura «antes» de abrir) no es un dato de antes ni de despues."""
    sigma = {"estado": "ok", "valor": 2.0}
    p = cx.plan(1, lectura(tras=tras), sigma, T)
    assert {v["estado"] for v in p.values()} == {estado}
    if estado == "ok":
        assert cx.faltas(dict.fromkeys(cx.CAMPOS, cx.sin_calcular("x")) | p, T) == []
        assert p["plan"]["lectura_s"] == max(tras, 0)
    sin_stop = cx.plan(-1, lectura(stop=None, objetivo=51000.0), sigma, T)
    assert sin_stop["stop_sigmas"]["motivo"] == "sin stop puesto en la primera lectura" and sin_stop["objetivo_sigmas"]["valor"] == -1.0
    recortada = {k: v for k, v in lectura().items() if k != "stop"}
    assert cx.plan(1, recortada, sigma, T)["plan"]["estado"] == "sin_dato"  # no trae el stop: no es lo mismo que no tenerlo


async def test_guarda_del_contrato_caza_cada_rotura(c):  # noqa: F811
    await mercado(c)
    bueno = await _lee(c)
    roturas = {"null solo": ("precio", {"valor": None}), "hora de despues": ("precio", {"hora": "2026-12-15T10:37:05.001Z"}),
               "estado raro": ("precio", {"estado": "bien"}), "sin fuente": ("precio", {"fuente": ""}),
               "sin motivo": ("zonas", {"motivo": ""}), "sin_dato con valor": ("zonas", {"valor": 0}),
               "no finito": ("precio", {"valor": float("nan")}), "lectura tarde": ("plan", {"hora": "2026-12-15T10:39:05.001Z"})}
    for que, (k, cambio) in roturas.items():
        malo = copy.deepcopy(bueno)
        malo[k] |= cambio
        assert cx.faltas(malo, T), que
    assert cx.faltas({k: v for k, v in bueno.items() if k != "zonas"}, T) == ["falta zonas"]


# ------------------------------------------------------------------------------------- el escritor y su tabla
async def _pasa(bot, t) -> list:
    await bot.registro.tic()
    return bot.dicho


@pytest.fixture
def reloj(monkeypatch):
    caja = {"t": AHORA}
    monkeypatch.setattr(escritor.time, "time", lambda: caja["t"].timestamp())
    return caja


async def test_se_escribe_una_vez_a_los_90_s_y_solo_se_anade(c, reloj):  # noqa: F811
    await mercado(c)
    bot = Bot(c, {ident(): lectura()})
    reloj["t"] = T + 89 * SEG
    await bot.registro.tic()
    assert await c.fetchval("SELECT count(*) FROM operacion_contexto") == 0
    bot.pos = {}  # se cerro antes de los 90 s: su primera lectura no se pierde
    reloj["t"] = T + 90 * SEG
    await bot.registro.tic()
    f = await c.fetchrow("SELECT * FROM operacion_contexto")
    assert (f["posicion"], f["symbol"], f["lado"], f["abierta"], f["registrada_en"]) == (ident(), "BTCUSDT", 1, T, T + 90 * SEG)
    antes = await ctx(c, ident())
    await c.execute("UPDATE ohlcv SET close = 50001, high = 50001")
    for bot2 in (bot, Bot(c, {ident(): lectura(stop=1.0)})):  # el mismo id otra vez, tambien tras un reinicio: vale la primera
        await bot2.registro.tic()
        assert bot2.dicho == []
    assert await c.fetchval("SELECT count(*) FROM operacion_contexto") == 1 and await ctx(c, ident()) == antes
    assert await c.execute(escritor.CONTEXTO_SQL, ident(), "BTCUSDT", 1, T, T, "otra", "{}", True, "lecturas") == "INSERT 0 0"
    for sql in ("UPDATE operacion_contexto SET version = 'x'", "DELETE FROM operacion_contexto", "TRUNCATE operacion_contexto CASCADE",
                "UPDATE operacion_cierre SET version = 'x'", "TRUNCATE operacion_cierre"):
        if sql == "UPDATE operacion_cierre SET version = 'x'":
            await c.execute("INSERT INTO operacion_cierre(posicion, motivo, registrada_en, version, detalle) VALUES ($1, 'sin_dato', now(), 'x', '{}')", ident())
        with pytest.raises(asyncpg.ObjectNotInPrerequisiteStateError):
            async with c.transaction():
                await c.execute(sql)
    for vista, de in ((True, "bolsa"), (False, "lecturas"), (False, "otra")):  # de donde sale la apertura, sin contradecirse
        with pytest.raises(asyncpg.CheckViolationError):
            async with c.transaction():
                await c.execute(escritor.CONTEXTO_SQL, ident(T + SEG), "BTCUSDT", 1, T, T, "x", "{}", vista, de)
    for mala in ("btcusdt:Buy:1", "BTCUSDT:Long:1", "BTCUSDT:Buy:", "BTCUSDT:Sell:1"):  # y una fila que no cuadra no entra
        with pytest.raises(asyncpg.CheckViolationError):
            async with c.transaction():
                await c.execute(escritor.CONTEXTO_SQL, mala, "BTCUSDT", 1, T, T, "x", "{}", True, "lecturas")


async def test_si_mueve_el_stop_antes_de_apuntarse_vale_el_primero(c, reloj):  # noqa: F811
    await mercado(c)
    bot = Bot(c, {ident(): lectura()})
    reloj["t"] = T + 20 * SEG
    await bot.registro.tic()
    bot.pos = {ident(): lectura(tras=80, stop=48000.0, cantidad=0.02)}
    reloj["t"] = T + 100 * SEG
    await bot.registro.tic()
    d = await ctx(c, ident())
    assert (d["plan"]["valor"]["stop"], d["plan"]["valor"]["cantidad"], d["plan"]["lectura_s"]) == (49000.0, 0.01, 15)


async def test_dos_de_la_misma_moneda_en_un_minuto(c, reloj):  # noqa: F811
    await mercado(c)
    a, b = ident(), ident(T + 40 * SEG)
    bot = Bot(c, {a: lectura(entrada=50000.0)})
    await bot.registro.tic()
    bot.pos = {b: lectura(T + 40 * SEG, entrada=50100.0)}
    reloj["t"] = T + 160 * SEG
    await bot.registro.tic()
    assert bot.dicho == []
    da, db = await ctx(c, a), await ctx(c, b)
    assert (da["plan"]["valor"]["entrada"], db["plan"]["valor"]["entrada"]) == (50000.0, 50100.0)
    assert (da["precio"]["edad_s"], db["precio"]["edad_s"]) == (5.0, 45.0)


async def test_reloj_de_la_bolsa_2_s_por_delante(c, reloj):  # noqa: F811
    """La bolsa dice que abrio a las 10:37:05 y en 140 eran las 10:37:03: la lectura sale «antes» y nada se rompe."""
    await mercado(c)
    bot = Bot(c, {ident(): lectura(tras=-2)})
    for tras, hay in ((-2, 0), (89, 0), (90, 1)):
        reloj["t"] = T + tras * SEG
        await bot.registro.tic()
        assert await c.fetchval("SELECT count(*) FROM operacion_contexto") == hay
    d = await ctx(c, ident())
    assert d["plan"]["estado"] == "ok" and d["plan"]["hora"] == "2026-12-15T10:37:05.000Z" and bot.dicho == []


async def test_el_bot_estaba_caido_al_abrir(c, reloj):  # noqa: F811
    """Cinco horas despues: lo que sigue guardado sale igual que si se hubiera escrito al abrir, marcado con su hora; el stop
    y los avisos de entonces ya no se saben."""
    await mercado(c)
    a_tiempo = await _lee(c)
    await _basura(c)
    reloj["t"] = T + timedelta(hours=5)
    bot = Bot(c, {ident(): lectura(tras=5 * 3600, stop=48000.0)})
    await bot.registro.tic()
    d = await ctx(c, ident())
    marca = {v.pop("registrada_en") for v in d.values()}
    assert marca == {"2026-12-15T15:37:05.000Z"}
    no_se_sabe = {"plan", "stop_sigmas", "objetivo_sigmas", "avisos_24h"}
    assert {k: v for k, v in d.items() if k not in no_se_sabe} == {k: v for k, v in a_tiempo.items() if k not in no_se_sabe}
    assert all(d[k]["estado"] == "sin_dato" and d[k]["valor"] is None for k in no_se_sabe)
    assert "18000 s después de abrir" in d["plan"]["motivo"]


@pytest.mark.parametrize("tras, marcada", [(300, False), (301, True)])
async def test_tarde_es_mas_de_cinco_minutos(c, reloj, tras, marcada):  # noqa: F811
    reloj["t"] = T + tras * SEG
    await Bot(c, {ident(): lectura()}).registro.tic()
    d = await ctx(c, ident())
    assert {"registrada_en" in v for v in d.values()} == {marcada}


async def test_una_fuente_caida_se_reintenta_y_luego_se_dice(c, reloj, monkeypatch):  # noqa: F811
    await mercado(c)
    monkeypatch.setattr(cx, "SIGMA_SQL", "SELECT 1 / 0, $1::text, $2::timestamptz")
    bot, escrito = Bot(c, {ident(): lectura()}), []
    for tras in range(90, 1000, 60):
        reloj["t"] = T + tras * SEG
        await bot.registro.tic()
        escrito.append(await c.fetchval("SELECT count(*) FROM operacion_contexto"))
    assert escrito[: 14] == [0] * 14 and escrito[-1] == 1  # 15 min
    d = await ctx(c, ident())
    assert d["sigma_d"]["motivo"] == "la consulta falló (DivisionByZeroError)" and d["precio"]["estado"] == "ok"
    assert {t for _, t, _ in bot.dicho} == {"1 sin apuntar: FuenteCaida"} and len(bot.dicho) == 4  # 1, 2, 4 y 8 min: no cada pasada


async def test_una_vida_que_falla_no_se_lleva_a_las_demas(c, reloj, monkeypatch):  # noqa: F811
    await mercado(c)
    a, b, raro = ident(), ident(T + 40 * SEG), "no es un identificador"
    bot = Bot(c, {a: lectura(), b: lectura(T + 40 * SEG), raro: lectura()})
    reloj["t"] = T + 200 * SEG
    de_verdad = cx.faltas
    monkeypatch.setattr(cx, "faltas", lambda d, abierta: ["x"] if abierta == T else de_verdad(d, abierta))
    await bot.registro.tic()
    assert [r[0] for r in await c.fetch("SELECT posicion FROM operacion_contexto")] == [b]
    assert bot.dicho == [("REGISTRO", "1 sin apuntar: Contrato", escritor.OP)]


def test_la_apertura_sale_del_identificador():
    assert cx.partes(ident()) == ("BTCUSDT", 1, ms(T)) and cx.partes(ident(lado="Sell"))[1] == -1
    assert cx.utc(ms(T)) == T and cx.utc(1797330625123).microsecond == 123000
    assert [cx.partes(x) for x in ("", "BTCUSDT", "BTCUSDT:Buy", "BTCUSDT:Buy:x", "BTCUSDT:Long:1", "BTCUSDT:Buy:1:2", "B T:Buy:1")] == [None] * 7
