"""LEC-1, auditoria · LEC1-N6: el texto que espera a Telegram no se queda en bot_estado, que lo lee el rol de lectura: va a un fichero del bot,
0600. Y ni un reinicio a medio enviar, ni una carga que falla y se repite, lo pierden o lo repiten sin decirlo. PostgreSQL y el Bot de verdad."""

from __future__ import annotations

import json
import os

import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401
from test_lec1_entregas import Reloj, T, Tele

SECRETO = "SECRETO-77 la entrada fue a 150"


class Muere(BaseException):
    """El proceso muere aqui: nada de lo que viene detras llega a hacerse."""


class Nace:
    """Un bot tras otro sobre la misma base y la misma carpeta, como al reiniciar la unidad."""

    def __init__(self, db, monkeypatch, carpeta, hace):
        self.db, self.mp, self.carpeta, self.hace = db, monkeypatch, carpeta, hace
        self.chat, self.t = [], T / 1000

    async def bot(self, posiciones=(), carga=True):
        mundo = Mundo(list(posiciones))
        tele = Tele(mundo, lambda texto, n: self.hace(texto, n))
        tele.chat = self.chat
        self.mp.setattr(sv.time, "time", lambda: self.t)
        bot = sv.Bot(ENTORNO | ({"STATE_DIRECTORY": str(self.carpeta)} if self.carpeta else {}), self.db, mundo.http())
        if carga:
            await bot.carga()
        reloj = Reloj(self.mp, bot)
        return bot, reloj


async def _guardado(db) -> str:
    return await db.fetchval("SELECT estado::text FROM bot_estado WHERE clave = 'bot'")


@pytest.mark.parametrize("hace", [502, 400, "calla", "cae"])
async def test_el_texto_no_llega_a_bot_estado(base, monkeypatch, tmp_path, hace):  # noqa: F811
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: hace)
    bot, _ = await v.bot()
    for que in ("respuesta", "evaluacion", "escalado", "sombra"):
        await bot.entrega(SECRETO, que)
    await bot.latido()
    dicho = await _guardado(base)
    assert "SECRETO" not in dicho and "150" not in json.dumps(json.loads(dicho)["entregas"])
    espera = json.loads(dicho)["entregas"]["en_espera"]
    assert espera == ({} if hace == "calla" else {"respuesta": 1, "evaluacion": 1, "escalado": 1, "sombra": 1})
    f = tmp_path / "cola-entregas.json"
    assert os.stat(f).st_mode & 0o777 == 0o600 and os.listdir(tmp_path) == [f.name]
    assert (SECRETO in f.read_text()) is (hace != "calla")


@pytest.mark.parametrize("llega", [False, True])
@pytest.mark.parametrize("esperando", [False, True])
async def test_muere_a_medio_mandar(base, monkeypatch, tmp_path, llega, esperando):  # noqa: F811
    """Muere mientras sale «dos». Lo entregado no se repite, lo de detras sale, y de «dos» se dice que no se sabe."""
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: 502)
    bot, reloj = await v.bot()
    if esperando:
        for t in ("uno", "dos", "tres"):
            await bot.entrega(t, "respuesta")

    def muere(texto, _):
        if texto != "dos":
            return "llega"
        if llega:
            v.chat.append(texto)

        async def nada(*_):
            return None
        bot.latido, bot._guarda_cola = nada, lambda: None  # el proceso ya no esta: ni un `finally` escribe
        raise Muere
    v.hace = muere
    with pytest.raises(Muere):
        if esperando:
            reloj.pon(60)
            await reloj.vuelta()
        else:
            await bot.entrega("uno", "respuesta")
            await bot.entrega("dos", "respuesta")
    v.hace, v.t = (lambda t, n: "llega"), reloj.t
    otro, reloj = await v.bot()
    await reloj.pasa(120)
    assert v.chat == ["uno"] + ["dos"] * llega + ["tres"] * esperando
    assert "no se si llego: respuesta de las" in otro.estado["errores"]["TELEGRAM respuesta sin confirmar"]["texto"]
    assert otro.cola == [] and json.loads((tmp_path / "cola-entregas.json").read_text())["cola"] == []


async def test_un_mensaje_largo_sigue_tras_morir(base, monkeypatch, tmp_path):  # noqa: F811
    largo = "a" * 4000 + "b" * 4000 + "c" * 4000 + "d"
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: "llega" if t[0] in "ab" else 502)
    bot, reloj = await v.bot()
    await bot.entrega(largo, "evaluacion")
    assert [t[0] for t in v.chat] == ["a", "b"]
    v.hace, v.t = (lambda t, n: "llega"), reloj.t
    _, reloj = await v.bot()
    await reloj.pasa(30)
    assert "".join(v.chat) == largo


async def test_una_carga_que_falla_y_se_repite_no_dobla_la_cola(base, monkeypatch, tmp_path):  # noqa: F811
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: 502)
    bot, reloj = await v.bot()
    await bot.entrega("hola", "respuesta")
    await bot.latido()
    v.t = reloj.t
    otro, reloj = await v.bot(carga=False)
    fetch, cayo = otro.db.fetch, []

    class Db:
        def __getattr__(self, n):
            return getattr(base, n)

        async def fetch(self, sql, *a, **k):
            if "tipo = 'informe'" in sql and not cayo:
                cayo.append(1)
                raise OSError("se corto")
            return await fetch(sql, *a, **k)
    otro.db, otro.cargado = Db(), False
    assert not await otro.recarga() and await otro.recarga() and cayo
    v.hace = lambda t, n: "llega"
    await reloj.pasa(60)
    assert v.chat == ["hola"]


@pytest.mark.parametrize("roto", ["{", "[]", '{"cola": [{"que": "otra"}]}', None])
async def test_un_fichero_roto_o_que_falta_se_dice_y_se_cuenta(base, monkeypatch, tmp_path, caplog, roto):  # noqa: F811
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: 502)
    bot, reloj = await v.bot()
    for _ in range(2):
        await bot.entrega("hola", "respuesta")
    await bot.latido()  # el del tic: publica cuantos esperan
    f = tmp_path / "cola-entregas.json"
    f.unlink() if roto is None else f.write_text(roto)
    v.hace, v.t = (lambda t, n: "llega"), reloj.t
    otro, reloj = await v.bot()
    await reloj.pasa(60)
    assert v.chat == [] and "2 sin entregar en 24 h, caducados (respuesta 2)" in otro.linea_entregas()
    assert "2 mensajes que esperaban a Telegram se perdieron al reiniciar" in caplog.text
    assert ("no pude leer la cola de entregas" in caplog.text) is (roto is not None)
    await otro.carga()  # y se cuentan una vez, aunque la carga se repita o el bot reinicie
    assert len(otro.caducados) == 2
    v.t = reloj.t
    tercero, _ = await v.bot()
    assert len(tercero.caducados) == 2


async def test_sin_carpeta_va_en_memoria_y_lo_perdido_se_cuenta(base, monkeypatch):  # noqa: F811
    v = Nace(base, monkeypatch, None, lambda t, n: 502)
    bot, reloj = await v.bot()
    await bot.entrega("hola", "sombra")
    await bot.latido()
    assert "SECRETO" not in await _guardado(base) and "hola" not in await _guardado(base)
    v.t = reloj.t
    otro, _ = await v.bot()
    assert otro.cola == [] and "(sombra 1)" in otro.linea_entregas()


async def test_el_primer_arranque_no_dice_nada(base, monkeypatch, tmp_path, caplog):  # noqa: F811
    bot, _ = await Nace(base, monkeypatch, tmp_path, lambda t, n: "llega").bot()
    assert bot.linea_entregas() == "" and "cola de entregas" not in caplog.text


async def test_un_disco_que_no_deja_escribir_no_para_los_mensajes(base, monkeypatch, tmp_path):  # noqa: F811
    v = Nace(base, monkeypatch, tmp_path / "no-existe", lambda t, n: "llega" if n > 1 else 502)
    bot, reloj = await v.bot()
    await bot.entrega("hola", "respuesta")
    await reloj.pasa(30)
    assert v.chat == ["hola"] and "sigue en memoria" in bot.estado["errores"]["ESTADO cola de entregas"]["texto"]


async def test_a_la_vez_sale_uno_detras_de_otro_y_una_vez(base, monkeypatch, tmp_path):  # noqa: F811
    """Dos avisos y el bucle de la cola a la vez, con un Telegram que tarda: nunca dos envios en vuelo, cada uno una vez y en orden."""
    import asyncio
    bot, _ = await Nace(base, monkeypatch, tmp_path, lambda t, n: "llega").bot()
    chat, vuelan = [], []

    async def tarda(texto):
        vuelan.append(texto)
        assert len(vuelan) == 1
        for _ in range(5):
            await asyncio.sleep(0)
        vuelan.pop()
        chat.append(texto)
        return True, None
    monkeypatch.setattr(bot, "_manda_sin_repetir", tarda)

    async def bucle():
        for _ in range(8):
            await bot.di_pendientes()
            await asyncio.sleep(0)
    await asyncio.gather(bot.entrega("uno", "escalado"), bot.entrega("dos", "escalado"), bucle())
    assert chat == ["uno", "dos"] and bot.cola == []


async def test_lo_pedido_en_suspenso_sobrevive_a_un_reinicio(base, monkeypatch, tmp_path):  # noqa: F811
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: "llega")
    bot, _ = await v.bot([pos(150, T - 60_000)])
    await tic(bot, monkeypatch, T)

    def rompe(*_):
        raise RuntimeError("plantada")
    monkeypatch.setattr(bot.libro, "lee", rompe)
    await tic(bot, monkeypatch, T + M)
    assert "en suspenso desde" in await bot.atiende("/evalua")
    await bot.latido()  # el del tic
    assert "plantada" not in json.dumps(json.loads(await _guardado(base))["entregas"])
    v.t = (T + 2 * M) / 1000
    otro, _ = await v.bot([pos(150, T - 60_000)])
    for i in (2, 3, 4):
        await tic(otro, monkeypatch, T + i * M)
    assert len([t for t in v.chat if "EVALUACION SOLUSDT LARGO (a peticion)" in t]) == 1


@pytest.mark.parametrize("hace", ["llega", "calla", 502, 400])
async def test_mandar_no_guarda_el_estado_a_mitad_de_un_tic(base, monkeypatch, tmp_path, hace):  # noqa: F811
    """El latido guarda el libro con la cola: una respuesta en medio de un tic guardaba una posicion a medio juzgar, y un reinicio ahi la
    dejaba ambigua (test_bot_simulador, cobertura y s3_vacias)."""
    v = Nace(base, monkeypatch, tmp_path, lambda t, n: hace)
    bot, reloj = await v.bot()
    latidos = []

    async def cuenta():
        latidos.append(1)
    bot.latido = cuenta
    await bot.entrega("uno", "respuesta")
    await bot.entrega("dos", "evaluacion")
    reloj.t += 90
    await bot.di_pendientes()
    reloj.t += 7200
    await bot.di_pendientes()
    await bot.evalua_a_peticion(None)
    assert latidos == [] and bot.cola == []
