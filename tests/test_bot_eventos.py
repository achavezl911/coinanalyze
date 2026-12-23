"""T54-B · los avisos de eventos del bot (app/bot/eventos.py): reloj simulado, sin red. La API es la función pura de verdad
(app/eventos.py respuesta) sobre un calendario y unas velas inventadas; el registro es el bot_evento de Postgres."""

from __future__ import annotations

import asyncio
import contextlib
import json
import urllib.parse
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import pytest
from test_bot import base  # noqa: F401
from test_eventos import CPI, FONDO, MIN, PROHIBIDAS, ev, mundo, plano

from app import eventos as E
from app.bot import eventos as A
from app.bot import servicio as sv

SEG = timedelta(seconds=1)
FED = datetime(2026, 7, 29, 18, 0, tzinfo=UTC)


class Pool:
    """Una conexión que hace de pool; `caida`: la base no contesta."""

    def __init__(self, conn):
        self.conn, self.caida = conn, False

    @contextlib.asynccontextmanager
    async def acquire(self):
        if self.caida:
            raise ConnectionRefusedError("la base no contesta")
        yield self.conn


class Mundo:
    def __init__(self, *eventos, velas=({}, {})):
        self.eventos, self.velas = sorted([*FONDO, *eventos], key=lambda e: e.hora), velas
        self.ahora, self.pedidas, self.enviados, self.telegram, self.api_caida = CPI, [], [], "ok", False

    async def api(self, ruta):
        if self.api_caida:
            raise LookupError("no evaluable: la API del laboratorio no contesta (ConnectError)")
        u = urllib.parse.urlsplit(ruta)
        q = dict(urllib.parse.parse_qsl(u.query))
        assert u.path == "/api/" + "eventos" and set(q) == {"symbol", "desde", "hasta"}
        self.pedidas.append(q["symbol"])
        desde, hasta = (datetime.fromisoformat(q[k]) for k in ("desde", "hasta"))
        return json.loads(json.dumps(E.respuesta(q["symbol"], self.eventos, E.Velas(self.ahora, *self.velas), desde, hasta)))

    async def manda(self, texto):
        if isinstance(self.telegram, BaseException):
            raise self.telegram
        if self.telegram == "ok":
            self.enviados.append(texto)
        return self.telegram == "ok"

    def bot(self, db, modo="enviar"):
        b = sv.Bot({"BOT_EVENTOS": modo} if modo else {}, db, None)
        b.api, b.manda = self.api, self.manda
        return b

    async def en(self, bot, t):
        self.ahora = t
        await bot.eventos.tic(bot, t)
        return len(self.enviados)


async def filas(conn) -> list[tuple[str, str, bool]]:
    return [(x["aviso"], x["fase"], f["enviada"]) for f in await conn.fetch("SELECT enviada, detalle->'evento' AS e FROM bot_evento WHERE tipo = 'estructura' ORDER BY ts, ctid")
            for x in [json.loads(f["e"])]]


@pytest.fixture
def ipc():
    e = ev("CPI", CPI)
    return Mundo(e, velas=mundo(e, [*FONDO, e]))


# ------------------------------------------------------------------------------------------------------- cuándo
@pytest.mark.parametrize("cuando, sale", [(-60 * MIN - SEG, 0), (-60 * MIN, 1), (-50 * MIN, 1), (-50 * MIN + SEG, 0), (0 * MIN, 0),
                                          (15 * MIN - SEG, 0), (15 * MIN, 1), (25 * MIN, 1), (25 * MIN + SEG, 0)])
async def test_a_su_hora_y_como_mucho_diez_minutos_tarde(base, ipc, cuando, sale):  # noqa: F811
    assert await ipc.en(ipc.bot(Pool(base)), CPI + cuando) == sale
    assert ipc.pedidas == ["BTC"] + ["ETH", "SOL"] * sale  # sin nada que decir, una lectura por minuto


async def test_dos_avisos_y_ni_uno_mas_minuto_a_minuto(base, ipc):  # noqa: F811
    bot = ipc.bot(Pool(base))
    for m in range(-70, 40):
        await ipc.en(bot, CPI + m * MIN + 20 * SEG)
        if m % 7 == 0:
            bot = ipc.bot(Pool(base))  # y reiniciando cada pocos minutos
    assert [x.split(".")[0].split(" · ")[1][:12] for x in ipc.enviados] == ["IPC de EE", "IPC de EE"]
    assert "en 60 minutos" in ipc.enviados[0] and "primeros 15 minutos" in ipc.enviados[1]
    assert await filas(base) == [("antes", "reserva", False), ("antes", "entregado", True), ("despues", "reserva", False), ("despues", "entregado", True)]


@pytest.mark.parametrize("tipo, hora", [("PPI", CPI), ("JOLTS", CPI + 90 * MIN), ("CPI", CPI + 90 * MIN)])
async def test_ni_los_que_no_mueven_ni_los_dudosos(base, tipo, hora):  # noqa: F811
    m = Mundo(ev(tipo, hora))
    bot = m.bot(Pool(base))
    assert [await m.en(bot, hora + x * MIN) for x in (-60, 15)] == [0, 0] and await filas(base) == []


# ------------------------------------------------------------------------------------------------------- una sola vez
async def test_un_reinicio_en_el_minuto_del_aviso(base, ipc):  # noqa: F811
    """El bot muere entre la reserva y la respuesta de Telegram: el que arranca no sabe si salió, y no lo repite."""
    ipc.telegram = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await ipc.en(ipc.bot(Pool(base)), CPI - 60 * MIN)
    ipc.telegram = "ok"
    for m in range(-60, -49):
        assert await ipc.en(ipc.bot(Pool(base)), CPI + m * MIN) == 0
    assert await filas(base) == [("antes", "reserva", False)]
    assert await ipc.en(ipc.bot(Pool(base)), CPI + 15 * MIN) == 1  # y el de después sale


async def test_dos_bots_a_la_vez_dan_uno(base, ipc):  # noqa: F811
    esquema = await base.fetchval("SELECT current_schema()")
    donde = base._addr if isinstance(base._addr, str) else base._addr[0]
    async with asyncpg.create_pool(host=donde.rsplit("/", 1)[0], database=await base.fetchval("SELECT current_database()"), min_size=4, max_size=4,
                                   server_settings={"search_path": f"{esquema},public"}) as pool:
        ipc.ahora = CPI - 60 * MIN
        await asyncio.gather(*(ipc.bot(pool).eventos.tic(ipc.bot(pool), ipc.ahora) for _ in range(4)))
    # cada vuelta crea su bot: lo único que comparten es la base
    assert len(ipc.enviados) == 1 and await filas(base) == [("antes", "reserva", False), ("antes", "entregado", True)]


async def test_telegram_dice_que_no_y_se_intenta_otra_vez(base, ipc):  # noqa: F811
    bot, ipc.telegram = ipc.bot(Pool(base)), "no"
    assert await ipc.en(bot, CPI - 60 * MIN) == 0
    ipc.telegram = "ok"
    assert await ipc.en(ipc.bot(Pool(base)), CPI - 59 * MIN) == 1 and await ipc.en(bot, CPI - 58 * MIN) == 1
    assert [f[1] for f in await filas(base)] == ["reserva", "no llegó", "reserva", "entregado"]


async def test_si_no_se_sabe_si_llego_no_se_repite(base, ipc):  # noqa: F811
    class Telegram:
        no_antes, veces = 0.0, 0

        async def manda(self, texto):
            self.veces += 1
            raise httpx.ReadTimeout("x")

    bot = ipc.bot(Pool(base))
    del bot.manda  # el de verdad, con un Telegram que no contesta
    bot.tg = Telegram()
    for m in (-60, -59, -58):
        await ipc.en(bot, CPI + m * MIN)
    assert bot.tg.veces == 1 and [f[1:] for f in await filas(base)] == [("reserva", False), ("sin confirmar", True)]
    bot.tg.no_antes = (CPI + 16 * MIN).timestamp()  # un 429 con espera: ni se reserva hasta que pase
    await ipc.en(bot, CPI + 15 * MIN)
    assert bot.tg.veces == 1 and len(await filas(base)) == 2
    await ipc.en(bot, CPI + 16 * MIN)
    assert bot.tg.veces == 2


# ------------------------------------------------------------------------------------------------------- movido, retirado
async def test_retirado_entre_los_dos_avisos(base, ipc):  # noqa: F811
    bot = ipc.bot(Pool(base))
    assert await ipc.en(bot, CPI - 60 * MIN) == 1
    ipc.eventos = list(FONDO)
    assert [await ipc.en(bot, CPI + m * MIN) for m in range(0, 30)] == [1] * 30


async def test_movido_entre_los_dos_avisos(base, ipc):  # noqa: F811
    """A la hora vieja no se dice nada; a la nueva se avisa, y con eso la publicación ya lleva sus dos."""
    bot, otro = ipc.bot(Pool(base)), CPI + timedelta(days=2)
    assert await ipc.en(bot, CPI - 60 * MIN) == 1
    ipc.eventos = [*FONDO, ev("CPI", otro)]
    assert await ipc.en(bot, CPI + 15 * MIN) == 1
    assert [await ipc.en(bot, otro + m * MIN) for m in (-60, *range(15, 26))] == [2] * 12


async def test_retirado_mientras_se_leen_las_otras_monedas(base, ipc):  # noqa: F811
    bot, todos = ipc.bot(Pool(base)), ipc.eventos

    async def api(ruta):
        r = await ipc.api(ruta)
        ipc.eventos = list(FONDO)
        return r

    bot.api = api
    assert await ipc.en(bot, CPI - 60 * MIN) == 0 and await filas(base) == []
    ipc.eventos, bot.api = todos, ipc.api
    assert await ipc.en(bot, CPI - 59 * MIN) == 1


# ------------------------------------------------------------------------------------------------------- lo que falla
async def test_con_la_base_caida_no_sale_nada_y_se_dice(base, ipc, monkeypatch):  # noqa: F811
    db = Pool(base)
    bot, db.caida = ipc.bot(db), True
    vueltas = []

    async def duerme(s):
        vueltas.append(s)
        raise asyncio.CancelledError

    monkeypatch.setattr(sv.asyncio, "sleep", duerme)
    with contextlib.suppress(asyncio.CancelledError):
        await bot.cada("eventos", 60, lambda: ipc.en(bot, CPI - 60 * MIN))
    assert ipc.enviados == [] and any("bucle eventos" in str(x) for x in bot.estado["errores"].values())
    db.caida = False
    assert await ipc.en(bot, CPI - 55 * MIN) == 1 and "en 55 minutos" in ipc.enviados[0]


@pytest.mark.parametrize("vuelve, sale", [(-50, 1), (-49, 0)])
async def test_con_la_api_caida_se_espera_y_a_los_diez_minutos_se_deja(base, ipc, vuelve, sale):  # noqa: F811
    bot, ipc.api_caida = ipc.bot(Pool(base)), True
    for m in range(-60, vuelve):
        with pytest.raises(LookupError):
            await ipc.en(bot, CPI + m * MIN)
    ipc.api_caida = False
    assert await ipc.en(bot, CPI + vuelve * MIN) == sale


async def test_una_respuesta_que_no_es_la_suya_se_dice_y_no_avisa(base, ipc):  # noqa: F811
    bot = ipc.bot(Pool(base))

    async def api(ruta):
        return {"symbols": []}

    bot.api = api
    assert await ipc.en(bot, CPI - 60 * MIN) == 0 and "respuesta sin eventos" in str(bot.estado["errores"])


@pytest.mark.parametrize("llega, veces", [(16, [0] + [1] * 10), (99, [0] * 9 + [1] * 2)])
async def test_la_vela_que_tarda_se_espera_y_al_final_se_dice_sin_dato(base, ipc, llega, veces):  # noqa: F811
    """Se espera de minuto en minuto; en la última vuelta que cabe (24:20) se dice lo que hay."""
    (uno, cinco), bot, m = ipc.velas, ipc.bot(Pool(base)), E.minuto(CPI) + 14
    visto = []
    for k in range(15, 26):
        ipc.velas = (uno, cinco) if k >= llega else ({x: v for x, v in uno.items() if x != m}, {x: v for x, v in cinco.items() if x != m - 4})
        visto.append(await ipc.en(bot, CPI + k * MIN + 20 * SEG))
    assert visto == veces
    assert ("BTC: sin dato: falta en la base alguna vela de esos 15 minutos." in ipc.enviados[0]) is (llega == 99)


# ------------------------------------------------------------------------------------------------------- los modos
async def test_por_omision_va_en_sombra_apunta_una_vez_y_no_manda(base, ipc, caplog):  # noqa: F811
    with caplog.at_level("INFO", logger="app.bot"):
        for m in (-60, -59, -58, 15, 16):
            assert await ipc.en(ipc.bot(Pool(base), modo=None), CPI + m * MIN) == 0
    assert await filas(base) == [("antes", "simulado", False), ("despues", "simulado", False)]
    dicho = json.loads(await base.fetchval("SELECT detalle FROM bot_evento ORDER BY ts LIMIT 1"))
    assert dicho["modo"] == "sombra" and dicho["texto"].startswith("EVENTO · IPC") and "modo=sombra aviso=antes fase=simulado" in caplog.text
    assert await ipc.en(ipc.bot(Pool(base)), CPI + 17 * MIN) == 1  # lo simulado no gasta el de verdad


async def test_apagado_no_pregunta_y_un_modo_que_no_existe_va_en_sombra(base, ipc):  # noqa: F811
    assert await ipc.en(ipc.bot(Pool(base), modo="apagado"), CPI - 60 * MIN) == 0 and ipc.pedidas == [] and await filas(base) == []
    bot = ipc.bot(Pool(base), modo="Encendido")
    assert bot.eventos.modo == "sombra" and "BOT_EVENTOS='encendido'" in str(bot.estado["errores"])
    assert ipc.bot(Pool(base), modo=" ENVIAR ").eventos.modo == "enviar"


async def test_el_servicio_lo_llama_cada_minuto(monkeypatch, tmp_path):
    bot, bucles = sv.Bot({}, None, None), []
    bot.informes = str(tmp_path)

    async def cada(nombre, periodo, fn):
        bucles.append((nombre, periodo))
        if nombre == "eventos":
            await fn()

    async def nada(*a, **k):
        return None

    visto = []
    monkeypatch.setattr(A.Avisador, "tic", lambda self, b: (visto.append(b), nada())[1])
    bot.cada = cada
    for nombre in ("carga", "evento", "recarga", "manda", "latido"):
        monkeypatch.setattr(bot, nombre, nada)
    await bot.corre()
    assert ("eventos", 60) in bucles and visto == [bot]


# ------------------------------------------------------------------------------------------------------- los textos
async def textos(base, m, hora):  # noqa: F811
    bot = m.bot(Pool(base))
    for x in (-60, 15):
        await m.en(bot, hora + x * MIN)
    assert len(m.enviados) == 2
    for t in m.enviados:
        assert not PROHIBIDAS.search(t) and "stop" not in t.lower() and "UTC" not in t and "None" not in t and len(t) < 1500
    return m.enviados


async def test_el_texto_del_ipc(base, ipc):  # noqa: F811
    antes, despues = await textos(base, ipc, CPI)
    assert antes == """EVENTO · IPC de EE. UU. a las 06:30 (hora de México), en 60 minutos.
Cuánto se movió el precio, hacia cualquier lado, en los primeros 15 minutos de otros:
BTC: 50 de cada 100 pasaron de 0,70 % y 10 de cada 100, de 3,4 %; en una semana normal, 0,16 % (n 42)
ETH: 50 de cada 100 pasaron de 1,2 % y 10 de cada 100, de 3,8 %; en una semana normal, 0,17 % (n 42)
SOL: 50 de cada 100 pasaron de 1,9 % y 10 de cada 100, de 5,5 %; en una semana normal, 0,28 % (n 42)
En la primera hora la mitad pasó de: BTC 1,0 %, ETH 1,5 %, SOL 2,4 %.
En los 15 minutos BTC subió 21 de 42 veces: esto no dice hacia dónde.
Fuente: eventos-1, velas de Binance de 2022-01-01 a 2025-06-30.
Calendario: BLS calendar, leído el 19/12 a las 18:00."""
    btc = """: +1,2 %; agitación 14,6 veces la normal y volumen 2,6 (n 8 semanas); en otros 42, la mitad pasó de """
    rango = ": a las 06:31 cerró por encima del rango de las 24 horas previas al evento.\n"
    assert despues == ("EVENTO · IPC de EE. UU. de las 06:30 (hora de México): sus primeros 15 minutos.\n"
                       f"BTC{btc}3,6 veces.\nBTC{rango}ETH{btc}4,1 veces.\nETH{rango}SOL{btc}4,2 veces.\nSOL{rango}"
                       "Es lo que ha pasado; no dice hacia dónde va el precio.\n"
                       "Fuente: velas de la base a las 06:45; lo normal, la misma hora de las semanas anteriores.")


async def test_la_fed_va_sin_calibrar_y_sin_numeros_de_cada_100(base):  # noqa: F811
    e = ev("FOMC", FED)
    antes, despues = await textos(base, Mundo(e, velas=mundo(e, [*FONDO, e])), FED)
    assert antes.count("SIN CALIBRAR (n 28)") == 3 and "de cada 100" not in antes and "a las 12:00 (hora de México)" in antes
    assert antes.count("(SIN CALIBRAR)") == 3 and despues.count("(SIN CALIBRAR)") == 3 and "en otros 28" in despues


async def test_dos_a_la_vez_no_se_reparten_y_se_lee_en_hora_de_mexico(base):  # noqa: F811
    a, b = ev("NFP", CPI), ev("PPI", CPI)
    m = Mundo(a, b, velas=mundo(a, [*FONDO, a, b]))
    antes, despues = await textos(base, m, CPI)
    assert "El mismo día: precios al productor de EE. UU. a las 06:30." in antes
    assert "BTC: a las 06:30 hay otro evento (precios al productor de EE. UU.): el movimiento no se puede repartir entre los dos." in despues
    assert "veces la normal" not in despues


async def test_la_salida_del_rango_dice_lado_y_hora(base):  # noqa: F811
    e = ev("CPI", CPI)
    uno, cinco = plano(e, {5: 98.5, 9: 97.0})
    _, despues = await textos(base, Mundo(e, velas=(uno, cinco)), CPI)
    assert "BTC: a las 06:36 cerró por debajo del rango de las 24 horas previas al evento." in despues
    assert "sin dato para comparar: de las semanas anteriores solo hay 0" in despues


async def test_sin_la_referencia_lo_dice(base, ipc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(E, "referencia", lambda: None)
    antes, despues = await textos(base, ipc, CPI)
    assert "en otros: sin dato (no se pudo leer el fichero de la referencia)." in antes and "de cada 100" not in antes and "en otros" not in despues
