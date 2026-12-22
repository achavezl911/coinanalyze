"""AV-LIQ. Reloj simulado y registro real, sin red."""

import asyncio
import json
import os
from contextlib import nullcontext
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import asyncpg
import httpx
import pytest
from fastapi import FastAPI
from test_bot import base  # noqa: F401

from app.bot import estructura as est
from app.bot import servicio as sv
from app.rutas import operacion

BTC = "BTCUSDT_PERP.A"
T0 = datetime(2026, 12, 21, 14, 10, tzinfo=UTC).timestamp()


def _fila(total=3_000_000, base_5m=250_000, simbolo=BTC):
    return {"symbol": simbolo, "liq_burst": {"long_liq": total, "short_liq": 0, "total": total, "baseline_5m": base_5m}}


def _carga(*filas):
    return {"generated_at": datetime.fromtimestamp(sv.time.time(), UTC).isoformat(), "symbols": list(filas)}


async def test_rafaga_justo_despues_del_tic_de_estructura_avisa_en_15_s(base, monkeypatch, tmp_path):  # noqa: F811
    bot = sv.Bot({"BOT_ESTRUCTURA": "enviar", "BOT_INFORMES": str(tmp_path)}, base, None)
    segundo = 0
    monkeypatch.setattr(sv.time, "time", lambda: T0 + segundo)
    rutas, enviados = [], []

    async def api(ruta):
        if ruta == "/api/healthz":
            return {}
        rutas.append((segundo, ruta))
        return _carga(_fila(1_999_999 if segundo < 1 else 3_000_000))

    async def manda(texto):
        if "liquidaciones masivas" in texto:
            enviados.append(segundo)
        return True

    # Las tareas y periodos que registra el servicio, sin dormir ni esperar cinco minutos reales.
    bot.api, bot.manda, bot.cada = api, manda, AsyncMock()
    await bot.corre()
    tareas = [c.args for c in bot.cada.await_args_list if c.args[0] not in ("centinela", "bybit", "telegram", "seguimiento")]
    for segundo in range(301):
        for _, periodo, tic in tareas:
            if segundo % periodo == 0:
                await tic()
        if enviados:
            break
    assert enviados == [15], f"cruce en +1 s, aviso en {enviados} s"
    assert [s for s, ruta in rutas if "/bundle?" in ruta] == [0]
    assert await base.fetchval("SELECT count(*) FROM bot_evento WHERE tipo='estructura' AND enviada") == 1


def _bot(db, modo="enviar", **entorno):
    bot = sv.Bot({"BOT_ESTRUCTURA": modo, **entorno}, db, None)
    bot.api = AsyncMock(return_value=_carga(_fila()))
    bot.manda = AsyncMock(return_value=True)
    return bot


def test_intervalo_independiente_y_acotado():
    assert est.Umbrales.desde({})[0].intervalo_liq == 15
    for valor, esperado in [("0", 5), ("-1", 5), ("30", 30), ("nan", 15), ("inf", 15), ("mal", 15)]:
        u, avisos = est.Umbrales.desde({"LIQ_BURST_INTERVAL_SECONDS": valor})
        assert (u.intervalo, u.intervalo_liq) == (300, esperado)
        assert bool(avisos) == (esperado == 15)


async def test_el_bundle_no_repite_la_rafaga_y_conserva_el_giro_y_el_flujo(base):  # noqa: F811
    bot = _bot(base)
    fila = _fila() | {"structure_horizons": {"1h": {"bias": "alcista", "group": "med"}},
                      "passive_flow": {"horizons": {"1h": {"reading": "reacumulacion_silenciosa", "confidence": "alta"}}}}
    bot.api.return_value = carga = _carga(fila)
    anteriores = {f"struct:{BTC}:1h": "bajista", f"passive:{BTC}:1h": "neutral"}
    bot.estructura["kv"] = anteriores.copy()
    await bot.tic_liquidaciones()
    bot.manda.assert_awaited_once_with(
        f"ESTRUCTURA / LIQUIDACIONES ({carga['generated_at']})\n\n"
        f"- {BTC} · liquidaciones masivas 5m: $3.0M, sobre todo de largos · 12.0x baseline\n\n{est.PIE}")
    assert bot.estructura["kv"] == anteriores
    await bot.tic_estructura()
    assert bot.manda.await_count == 2
    segundo = bot.manda.await_args.args[0]
    assert "estructura 1h" in segundo and "flujo pasivo 1h" in segundo and "liquidaciones masivas" not in segundo
    assert await base.fetchval("SELECT count(*) FROM bot_evento WHERE detalle->>'texto' LIKE '%liquidaciones masivas%'") == 1


async def test_enfriamiento_por_simbolo_compartido_en_ambos_sentidos(base, monkeypatch):  # noqa: F811
    # R5: 120 s pedia repetir la misma suma de 5 min; el silencio no baja de su ventana (antes 119 y 120 s, ahora 299 y 300)
    bot = _bot(base, MIN_SEND_INTERVAL_SECONDS="120")
    ahora = T0
    monkeypatch.setattr(sv.time, "time", lambda: ahora)
    await bot.tic_estructura()
    ahora += 299
    bot.api.return_value = _carga(_fila(5_000_000), _fila(simbolo="ETHUSDT_PERP.A"))
    await bot.tic_liquidaciones()
    assert bot.manda.await_count == 2 and BTC not in bot.manda.await_args.args[0]
    assert "ETHUSDT_PERP.A" in bot.manda.await_args.args[0]
    ahora += 1
    await bot.tic_liquidaciones()
    assert bot.manda.await_count == 3 and "$5.0M" in bot.manda.await_args.args[0]
    assert "ETHUSDT_PERP.A" not in bot.manda.await_args.args[0]
    assert bot.estructura["t"] == {f"liqburst:{BTC}:largos": ahora, "liqburst:ETHUSDT_PERP.A:largos": ahora - 1}


@pytest.mark.parametrize(("umbral", "base_5m"), [(2_000_000, 200_000), (3_000_000, 750_000)])
async def test_igual_al_umbral_si_un_centavo_menos_no(base, umbral, base_5m):  # noqa: F811
    bot = _bot(base, SYMBOLS=BTC)
    bot.api.side_effect = [_carga(_fila(umbral - 0.01, base_5m)), _carga(_fila(umbral, base_5m))]
    await bot.tic_liquidaciones()
    bot.manda.assert_not_awaited()
    await bot.tic_liquidaciones()
    bot.manda.assert_awaited_once()
    assert BTC in bot.manda.await_args.args[0]
    assert bot.api.await_args.args[0] == f"/api/ai/context/liq-burst?symbols={BTC}"


async def test_sin_rafaga_o_incompleta_no_manda_y_sigue_el_tic_largo(base):  # noqa: F811
    bot = _bot(base)
    for carga in ({}, _carga({"symbol": BTC}), _carga({"symbol": BTC, "liq_burst": None}),
                  _carga(_fila(base_5m=None)), _carga(_fila(total="nan")), _carga(_fila(simbolo=""))):
        bot.api.return_value = carga
        await bot.tic_liquidaciones()
    bot.manda.assert_not_awaited()
    assert not bot.estructura["t"]
    bot.api.return_value = _carga(_fila())
    await bot.tic_estructura()
    bot.manda.assert_awaited_once()


@pytest.mark.parametrize("fallo", ["red", "http", "json"])
async def test_fallo_de_lectura_se_anota_una_vez_y_se_recupera(base, caplog, fallo):  # noqa: F811
    ruta = "/api/ai/context/liq-burst"
    peticiones = []

    def atiende(req):
        peticiones.append(req.url.path)
        if len(peticiones) == 1:
            if fallo == "red":
                raise httpx.ReadTimeout("sin respuesta")
            return httpx.Response(503 if fallo == "http" else 200, content=b"{")
        return httpx.Response(200, json=_carga(_fila(1 if "bundle" in req.url.path else 3_000_000)))

    async with httpx.AsyncClient(transport=httpx.MockTransport(atiende)) as http:
        bot = sv.Bot({"BOT_ESTRUCTURA": "enviar"}, base, http)
        bot.manda = AsyncMock(return_value=True)
        await bot.tic_liquidaciones()
        bot.manda.assert_not_awaited()
        assert not bot.estructura["t"]
        avisos = [r.message for r in caplog.records if r.name == "app.bot"]
        assert len(avisos) == 1 and ruta in avisos[0]
        await bot.tic_estructura()
        await bot.tic_liquidaciones()
        assert peticiones == [ruta, "/api/ai/context/bundle", ruta]
        bot.manda.assert_awaited_once()
        assert bot.estado["errores"][f"API_140 {ruta}"]["resuelto"]


async def test_sombra_apunta_y_enfria_sin_mandar(base):  # noqa: F811
    bot = _bot(base, "sombra")
    await bot.tic_liquidaciones()
    await bot.tic_estructura()
    bot.manda.assert_not_awaited()
    assert f"liqburst:{BTC}:largos" in bot.estructura["t"]  # R5: la marca dice el lado
    (ev,) = await base.fetch("SELECT enviada, detalle FROM bot_evento WHERE tipo='estructura'")
    assert not ev["enviada"] and json.loads(ev["detalle"])["modo"] == "sombra"
    assert "1 en 24 h, 0 enviados" in bot.texto_estructura()


async def test_apagado_no_lee_ni_registra(base):  # noqa: F811
    bot = _bot(base, "apagado")
    await bot.tic_liquidaciones()
    await bot.tic_estructura()
    bot.api.assert_not_awaited()
    bot.manda.assert_not_awaited()
    assert not await base.fetchval("SELECT count(*) FROM bot_evento")


async def test_envio_fallido_no_gasta_el_enfriamiento(base, monkeypatch):  # noqa: F811
    bot = _bot(base)
    ahora = T0
    monkeypatch.setattr(sv.time, "time", lambda: ahora)
    bot.manda.side_effect = [False, True]
    await bot.tic_liquidaciones()
    assert not bot.estructura["t"]
    ahora += 15  # R5: el reintento espera su pausa; antes, el tic siguiente volvia a mandar al momento
    await bot.tic_liquidaciones()
    await bot.tic_estructura()
    assert bot.manda.await_count == 2
    assert await base.fetchval("SELECT count(*) FROM bot_evento WHERE enviada") == 1


async def test_un_bundle_en_curso_no_frena_la_lectura_ligera(base):  # noqa: F811
    bot = _bot(base)
    leyendo, entregando, termina = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def api(ruta):
        if "/bundle?" in ruta:
            leyendo.set()
            await entregando.wait()
            termina.set()
        return _carga(_fila())

    async def manda(texto):
        entregando.set()
        await termina.wait()
        return True

    bot.api, bot.manda.side_effect = api, manda
    async with asyncio.timeout(5):
        largo = asyncio.create_task(bot.tic_estructura())
        await leyendo.wait()
        await asyncio.gather(bot.tic_liquidaciones(), largo)
    bot.manda.assert_awaited_once()
    assert await base.fetchval("SELECT count(*) FROM bot_evento WHERE enviada") == 1


async def test_dos_instancias_con_lecturas_solapadas_una_sola_entrega(base):  # noqa: F811
    ajustes = {"search_path": await base.fetchval("SHOW search_path")}
    async with asyncpg.create_pool(os.environ["TEST_DATABASE_URL"], min_size=2, max_size=2, server_settings=ajustes) as pool:
        uno, dos = _bot(pool), _bot(pool)
        en_envio = asyncio.Event()

        async def manda(texto):
            en_envio.set()
            await asyncio.sleep(0.05)
            return True

        uno.manda.side_effect = manda
        primero = asyncio.create_task(uno.tic_liquidaciones())
        await asyncio.wait_for(en_envio.wait(), 5)
        await asyncio.gather(primero, dos.tic_estructura())
        assert uno.manda.await_count == 1 and dos.manda.await_count == 0
        assert await base.fetchval("SELECT count(*) FROM bot_evento WHERE enviada") == 1


@pytest.fixture
async def lectura(base):  # noqa: F811
    await base.execute("CREATE TEMP TABLE liquidations_realtime(ts timestamptz, symbol text, side text, notional_usd float8)")
    # LR3: sin latido de los dos venues no hay ceros; aqui el canal lleva un dia escuchando
    await base.execute("CREATE TEMP TABLE market_feed_health(feed text, exchange text, status text, healthy_since timestamptz,"
                       " updated_at timestamptz)")
    await base.execute("INSERT INTO market_feed_health SELECT 'liquidations', x, 'ok', now() - interval '1 day', now()"
                       " FROM unnest(ARRAY['binance','bybit']) x")
    app = FastAPI()
    app.include_router(operacion.router)
    app.state.pool = SimpleNamespace(acquire=lambda: nullcontext(base))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as cliente:
        yield cliente


async def test_ruta_solo_rafagas_simbolos_validados_y_dato_tardio(base, lectura):  # noqa: F811
    ruta = "/api/ai/context/liq-burst?symbols="
    assert (await lectura.get(ruta + "BTC,desconocido")).status_code == 404
    await base.execute("""
        INSERT INTO liquidations_realtime VALUES
        (now() - interval '1 min', $1, 'short', 2300000),
        (now() - interval '10 min', $1, 'long', 100000),
        (now() - interval '20 min', $1, 'long', 300000),
        (now() - interval '181 min', $1, 'long', 8000000)
    """, BTC)
    carga = (await lectura.get(ruta + "BTC,eth," + BTC)).json()
    assert set(carga) == {"generated_at", "symbols"}
    assert datetime.fromisoformat(carga["generated_at"]).tzinfo == UTC
    btc, eth = carga["symbols"]
    assert btc == {"symbol": BTC, "liq_burst": {"total": 2300000, "long_liq": 0, "short_liq": 2300000,
                                               "window": "5m", "events": 1, "baseline_5m": 200000,
                                               "available": True, "reason": None}}
    assert eth["symbol"] == "ETHUSDT_PERP.A" and eth["liq_burst"]["events"] == 0
    await base.execute("INSERT INTO liquidations_realtime VALUES (now() - interval '3 min', $1, 'long', 400000)", BTC)
    bot = sv.Bot({"BOT_ESTRUCTURA": "enviar", "SYMBOLS": BTC}, base, lectura)
    bot.manda = AsyncMock(return_value=True)
    await bot.tic_liquidaciones()
    assert "$2.7M, sobre todo de cortos · 13.5x baseline" in bot.manda.await_args.args[0]


async def test_ruta_no_adelanta_liquidaciones_futuras(base, lectura):  # noqa: F811
    await base.execute("INSERT INTO liquidations_realtime VALUES (now() + interval '1 min', $1, 'long', 3000000)", BTC)
    carga = (await lectura.get("/api/ai/context/liq-burst?symbols=BTC,ETH")).json()
    btc, eth = carga["symbols"]
    assert btc["liq_burst"] is None and eth["liq_burst"]["events"] == 0
