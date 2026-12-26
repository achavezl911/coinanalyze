"""LEC-1 · BOT1-N17: lo que Telegram rechaza espera en la cola, en orden y con su caducidad, y no se repite lo que llego. BOT1-N16: con la
vida en suspenso, /evalua lo dice y cumple al volver. PostgreSQL y el Bot de verdad; un Telegram que rechaza, acepta tarde o acepta y no
contesta."""

from __future__ import annotations

import json

import httpx
import pytest
from comun import ENTORNO, M, Mundo, _espera, base, pos, sv, tic  # noqa: F401

T = 1_797_000_000_000 // M * M


class Tele:
    """Telegram: `hace(texto, n)` dice que pasa con cada envio (n, el de ese texto): "llega", "calla" (llega y no contesta), "cae" (no sale) o
    un codigo. `chat`: lo que el dueno ve, en su orden."""

    def __init__(self, mundo, hace):
        self.chat, self.veces, self.hace = [], {}, hace
        mundo.falla.append(self.responde)

    def responde(self, ruta, r):
        if not ruta.endswith("/sendMessage"):
            return None
        texto = json.loads(r.content)["text"]
        self.veces[texto] = n = self.veces.get(texto, 0) + 1
        x = self.hace(texto, n)
        if x == "cae":
            raise httpx.ConnectError("x")
        if x in ("llega", "calla"):
            self.chat.append(texto)
            if x == "calla":
                raise httpx.ReadTimeout("x")
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(x, json={"ok": False, "parameters": {"retry_after": 20}} if x == 429 else {"ok": False})


class Reloj:
    def __init__(self, monkeypatch, bot):
        self.t, self.bot, self.mp = T / 1000, bot, monkeypatch
        self.pon(0)

    def pon(self, s):
        self.t += s
        self.mp.setattr(sv.time, "time", lambda: self.t)

    async def pasa(self, s, paso=1):
        for _ in range(int(s / paso)):
            self.pon(paso)
            await self.vuelta()

    async def vuelta(self):
        if hasattr(self.bot, "di_pendientes"):  # en la base no hay cola que vaciar: se ve lo que llega al chat
            await self.bot.di_pendientes()
        await self.bot.tic_reintentos()


async def _nace(db, monkeypatch, hace, posiciones=(), entorno=ENTORNO):
    mundo = Mundo(list(posiciones))
    tele = Tele(mundo, hace)
    bot = sv.Bot(entorno, db, mundo.http())
    await bot.carga()
    return bot, mundo, tele, Reloj(monkeypatch, bot)


@pytest.fixture
def atiende(monkeypatch):
    async def f(self, texto):
        return texto
    monkeypatch.setattr(sv.Bot, "atiende", f)


@pytest.mark.parametrize("fallo", [429, 500, 502, "cae"])
@pytest.mark.parametrize("veces", [1, 3])
async def test_la_respuesta_rechazada_llega_una_vez(base, monkeypatch, atiende, fallo, veces):  # noqa: F811
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: fallo if n <= veces else "llega")
    await bot.responde("hola")
    assert tele.chat == []
    await reloj.pasa(120)
    assert tele.chat == ["hola"] and tele.veces["hola"] == veces + 1


async def test_en_su_orden_y_detras_de_lo_que_espera(base, monkeypatch, atiende):  # noqa: F811
    bien = []
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: "llega" if bien else 502)
    await bot.responde("uno")
    await bot.responde("dos")
    bien.append(1)
    await bot.responde("tres")  # Telegram ya esta bien: sale todo, y por su orden
    assert tele.chat == ["uno", "dos", "tres"]
    await reloj.pasa(200)
    assert tele.chat == ["uno", "dos", "tres"]


async def test_si_llego_y_no_contesto_no_sale_dos_veces(base, monkeypatch, atiende):  # noqa: F811
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: "calla")
    await bot.responde("hola")
    await reloj.pasa(700)
    assert tele.chat == ["hola"] and "hola" not in json.dumps(bot.estado["errores"])
    assert "no se si llego: respuesta de las" in bot.estado["errores"]["TELEGRAM respuesta sin confirmar"]["texto"]  # sin su texto (LEC1-N6)


@pytest.mark.parametrize(("que", "vale"), [("respuesta", 600), ("evaluacion", 3600), ("escalado", 3600), ("sombra", 3600)])
@pytest.mark.parametrize("sobra", [0, 1])
async def test_el_borde_de_la_caducidad(base, monkeypatch, que, vale, sobra):  # noqa: F811
    from app.bot import entregas
    bien = []
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: "llega" if bien else 502)
    await bot.entrega("tarde", que)
    reloj.pon(vale + sobra)
    bien.append(1)
    await reloj.vuelta()
    assert tele.chat == ([] if sobra else ["tarde"]) and bot.cola == []
    assert ("caducados" in bot.linea_entregas()) is bool(sobra) and entregas.VALE_S[que] == vale
    assert (f"1 sin entregar en 24 h, caducados ({que} 1)" in await bot.atiende("/estado")) is bool(sobra)
    reloj.pon(86400)
    assert bot.linea_entregas() == ""


async def test_estado_dice_lo_que_espera_y_sano_no_dice_nada(base, monkeypatch):  # noqa: F811
    bien = [1]
    bot, _, _, reloj = await _nace(base, monkeypatch, lambda t, n: "llega" if bien else 502)
    await bot.entrega("a", "respuesta")
    assert "mensajes:" not in await bot.atiende("/estado")
    bien.clear()
    await bot.entrega("b", "respuesta")
    await bot.entrega("c", "escalado")
    assert "mensajes: 2 en espera de entregarse (respuesta 1, escalado 1)" in await bot.atiende("/estado")


@pytest.mark.parametrize("rechaza", [502, 429])
async def test_un_reinicio_ni_pierde_ni_repite(base, monkeypatch, tmp_path, rechaza):  # noqa: F811
    largo = "a" * 4000 + "b" * 4000 + "c"
    bien = []
    hace = lambda t, n: "llega" if bien or t[0] == "a" else rechaza  # noqa: E731 - el primer trozo entra y el segundo no
    entorno = ENTORNO | {"STATE_DIRECTORY": str(tmp_path)}  # la carpeta de la unidad: la cola espera ahi (LEC1-N6)
    bot, mundo, tele, _ = await _nace(base, monkeypatch, hace, entorno=entorno)
    await bot.entrega(largo, "evaluacion")
    assert [t[0] for t in tele.chat] == ["a"]
    otro = sv.Bot(entorno, base, mundo.http())  # sin mas latido que el de la cola
    await otro.carga()
    bien.append(1)
    await Reloj(monkeypatch, otro).pasa(60)
    assert "".join(tele.chat) == largo
    tercero = sv.Bot(entorno, base, mundo.http())
    await tercero.carga()
    await Reloj(monkeypatch, tercero).pasa(60)
    assert "".join(tele.chat) == largo


@pytest.mark.parametrize("codigo", [400, 413])
async def test_uno_que_no_vale_no_para_a_los_demas(base, monkeypatch, atiende, codigo):  # noqa: F811
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: codigo if t == "malo" else "llega")
    await bot.responde("malo")
    await bot.responde("bueno")
    assert tele.chat == ["bueno"]
    await reloj.pasa(620, 5)
    assert tele.chat == ["bueno"] and bot.cola == [] and len(bot.caducados) == 1


async def test_un_429_espera_lo_que_pide(base, monkeypatch, atiende):  # noqa: F811
    intentos = []
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: (intentos.append(reloj.t), 429 if n == 1 else "llega")[1])
    await bot.responde("hola")
    await reloj.pasa(40)
    assert tele.chat == ["hola"] and intentos[1] - intentos[0] >= 20


async def test_lo_guardado_que_no_se_entiende_se_tira(base, monkeypatch):  # noqa: F811
    bot, *_ = await _nace(base, monkeypatch, lambda t, n: "llega")
    for x in (None, [], {"en_espera": 3}, {"en_espera": {"respuesta": "x", "otra": 2}, "caducados": ["x", [1]], "en_suspenso": {"k": None, "j": {}}}):
        bot.sin_cola = True  # como si el fichero faltara: es cuando se miran las cuentas
        bot.restaura_entregas({"entregas": x})
    assert (bot.cola, bot.caducados, bot.en_suspenso) == ([], [], {})


async def test_la_evaluacion_y_el_escalado_tambien_esperan(base, monkeypatch):  # noqa: F811
    bien = []
    bot, _, tele, reloj = await _nace(base, monkeypatch, lambda t, n: "llega" if bien else 502, [pos(150, T - 60_000)])
    await tic(bot, monkeypatch, T)
    (p,) = bot.pos.values()
    await bot.escala(p, "rafaga")
    assert tele.chat == []
    bien.append(1)
    await reloj.pasa(90)
    dichos = [t.split("\n")[0] for t in tele.chat]
    assert sum("EVALUACION SOLUSDT LARGO" in t for t in tele.chat) == 1 and sum(t.startswith("ESCALADO SOLUSDT") for t in dichos) == 1


# ---------------------------------------------------------------- BOT1-N16
def _rompe(*_):
    raise RuntimeError("plantada")


async def test_en_suspenso_evalua_lo_dice_y_cumple_al_volver(base, monkeypatch):  # noqa: F811
    bot, mundo, tele, _ = await _nace(base, monkeypatch, lambda t, n: "llega", [pos(150, T - 60_000)])
    await tic(bot, monkeypatch, T)
    antes = len([t for t in tele.chat if "EVALUACION" in t])
    lee = bot.libro.lee
    monkeypatch.setattr(bot.libro, "lee", _rompe)
    for i in (1, 2, 3):
        await tic(bot, monkeypatch, T + i * M)
    dicho = await bot.atiende("/evalua SOL")
    assert "no hay posicion abierta" not in dicho
    assert "SOLUSDT LARGO: abierta, pero ahora no se puede evaluar" in dicho and "RuntimeError" in dicho
    desde = sv.datetime.fromtimestamp((T + M) / 1000, sv.UTC)
    assert f"en suspenso desde {desde:%Y-%m-%d %H:%M}Z" in dicho  # desde el primer tic, no desde el ultimo
    assert "Se evaluara en cuanto vuelvan sus datos" in dicho and "150" not in dicho  # ninguna cifra
    assert await bot.atiende("/evalua") == dicho and "no hay posicion abierta" in await bot.atiende("/evalua ETH")
    monkeypatch.setattr(bot.libro, "lee", lee)
    for i in (4, 5):
        await tic(bot, monkeypatch, T + i * M)
    assert len([t for t in tele.chat if "EVALUACION SOLUSDT LARGO (a peticion)" in t]) == 1
    assert len([t for t in tele.chat if "EVALUACION" in t]) == antes + 1


async def test_sin_pedirla_no_se_paga_otra_al_volver(base, monkeypatch):  # noqa: F811
    bot, _, tele, _ = await _nace(base, monkeypatch, lambda t, n: "llega", [pos(150, T - 60_000)])
    await tic(bot, monkeypatch, T)
    antes, lee = len(tele.chat), bot.libro.lee
    monkeypatch.setattr(bot.libro, "lee", _rompe)
    await tic(bot, monkeypatch, T + M)
    monkeypatch.setattr(bot.libro, "lee", lee)
    await tic(bot, monkeypatch, T + 2 * M)
    assert len(tele.chat) == antes and bot.en_suspenso == {}


async def test_una_sana_y_otra_en_suspenso(base, monkeypatch):  # noqa: F811
    dos = [pos(150, T - 60_000), pos(3000, T - 50_000, simbolo="ETHUSDT")]
    bot, _, tele, _ = await _nace(base, monkeypatch, lambda t, n: "llega", dos)
    await tic(bot, monkeypatch, T)
    valida = bot.valida

    async def cae(p):
        if p["symbol"] == "ETHUSDT":
            raise ValueError("x")
        return await valida(p)
    monkeypatch.setattr(bot, "valida", cae)
    bot.validadas.clear()
    await tic(bot, monkeypatch, T + M)
    antes = len(tele.chat)
    dicho = await bot.atiende("/evalua")
    assert "ETHUSDT LARGO: abierta, pero ahora no se puede evaluar" in dicho and "SOLUSDT" not in dicho
    assert ["SOLUSDT LARGO (a peticion)" in t for t in tele.chat[antes:] if "EVALUACION" in t] == [True]


async def test_cerrada_en_suspenso_deja_de_decirse(base, monkeypatch):  # noqa: F811
    bot, mundo, _, _ = await _nace(base, monkeypatch, lambda t, n: "llega", [pos(150, T - 60_000)])
    await tic(bot, monkeypatch, T)
    monkeypatch.setattr(bot.libro, "lee", _rompe)
    await tic(bot, monkeypatch, T + M)
    mundo.posiciones = []
    await tic(bot, monkeypatch, T + 2 * M)
    assert await bot.atiende("/evalua") == "no hay posicion abierta que evaluar"
