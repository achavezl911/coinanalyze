"""BOT-1 (OJO5-06, 03, 10): la CERRADA y la CORRECCION llegan una vez y en orden aunque Telegram las rechace 1, 2 o 50 veces, y
tambien si el bot se reinicia en medio. PostgreSQL y el Bot de verdad; Telegram y Bybit, de mentira con la forma de los suyos."""

import json
import time
from datetime import UTC, datetime

import httpx
import pytest
from comun import ENTORNO, M, Mundo, base, pos, sv, tic  # noqa: F401

from app.bot import al_dia

L, C = "SOLUSDT:Buy:1792400000000", "SOLUSDT:Sell:1792400000001"
SIN_JSON = {429: lambda: httpx.Response(429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 1}}),
            502: lambda: httpx.Response(502, text="Bad Gateway")}


async def _bot(db, mundo, *vidas):
    bot = sv.Bot(ENTORNO, db, mundo.http())
    await bot.carga()
    for i in vidas:
        bot.evaluadas[i] = {"veredicto": "A FAVOR", "posicion": {"id": i}}
        bot.cierres_pendientes[i] = {"pnl": -6.0, "ordenes": [f"o-{i}"], "nota": None}
    return bot


def _rechaza(mundo, veces, codigo=502, que=b"C"):
    quedan = [veces]

    def tele(ruta, r):
        if ruta.endswith("/sendMessage") and json.loads(r.content)["text"].encode().startswith(que) and quedan[0]:
            quedan[0] -= 1
            return SIN_JSON[codigo]()
    mundo.falla.append(tele)
    return quedan


def _dichas(mundo):
    return [x.split(" · ")[0] for x in mundo.textos if x.startswith(("CERRADA", "CORRECCION"))]


CORRIGE = {"id": L, "pnl": -7.5, "pnl_antes": -6.0, "orden": "o-tarde", "ordenes": [f"o-{L}", "o-tarde"], "nota": "una fila tardia"}
TODAS = ["CERRADA SOLUSDT LARGO: -6.00 USD", "CERRADA SOLUSDT CORTO: -6.00 USD", "CORRECCION SOLUSDT LARGO: -6.00 -> -7.50 USD"]


@pytest.mark.parametrize("codigo", [429, 502])
@pytest.mark.parametrize("veces", [1, 2, 50])
@pytest.mark.parametrize("reinicio", [False, True])
async def test_dos_cerradas_y_una_correccion_una_vez_y_en_orden(base, monkeypatch, veces, codigo, reinicio):  # noqa: F811
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    quedan = _rechaza(mundo, veces, codigo)
    bot = await _bot(base, mundo, L, C)
    bot.correcciones_pendientes["k"] = dict(CORRIGE)
    await bot.latido()
    await bot.cierre(L, bot.cierres_pendientes[L])
    await bot.cierre(C, bot.cierres_pendientes[C])
    await bot.correccion("k", bot.correcciones_pendientes["k"])  # su CERRADA aun no ha llegado: no se le adelanta
    assert _dichas(mundo) == (TODAS if codigo == 502 and veces < 3 else [])
    error = bot.estado["errores"].get("TELEGRAM sendMessage")
    assert error and f"TELEGRAM_{codigo}" in error["texto"]
    if reinicio:  # sin un latido desde la CERRADA: lo recuerda la base
        bot = await _bot(base, mundo)
    for n in range(1, 55):
        await tic(bot, monkeypatch, t + n * M)
        if reinicio and n % 7 == 0:
            bot = await _bot(base, mundo)
    assert quedan == [0] and _dichas(mundo) == TODAS
    assert await base.fetchval("SELECT count(*) FROM bot_evaluacion WHERE tipo = 'cierre'") == 3
    if not reinicio:
        assert bot.estado["errores"]["TELEGRAM sendMessage"]["resuelto"]


async def test_sale_aunque_bybit_no_conteste(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    _rechaza(mundo, 1)
    bot = await _bot(base, mundo, L)
    await bot.cierre(L, bot.cierres_pendientes[L])
    mundo.falla.append(lambda ruta, r: httpx.Response(502) if ruta.startswith("/v5/") else None)
    assert _dichas(mundo) == []
    await tic(bot, monkeypatch, t + M)
    assert _dichas(mundo) == TODAS[:1]


async def test_espera_lo_que_pide_un_429(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M
    mundo, pedidas = Mundo([]), []

    def tele(ruta, r):
        if ruta.endswith("/sendMessage"):
            pedidas.append(sv.time.time())
            if len(pedidas) == 1:
                return httpx.Response(429, json={"parameters": {"retry_after": 150}})
    mundo.falla.append(tele)
    bot = await _bot(base, mundo, L)
    bot.estado["bybit"]["activo"], bot.clave_proxima, bot.clave_juzgada = True, 9e12, True
    monkeypatch.setattr(sv.time, "time", lambda: t / 1000)
    await bot.cierre(L, bot.cierres_pendientes[L])
    for n in range(1, 6):
        await tic(bot, monkeypatch, t + n * M)
    assert [round(x - t / 1000) for x in pedidas] == [0, 180] and _dichas(mundo) == TODAS[:1]


@pytest.mark.parametrize("fallo, veces", [(httpx.ReadTimeout, 1), (httpx.ConnectError, 2)])
async def test_si_no_se_sabe_si_llego_no_se_repite_y_queda_en_estado(base, monkeypatch, fallo, veces):  # noqa: F811
    """La regla de AV-LIQ R5: una espera agotada pudo entregarlo; una conexion que no salio, no."""
    t = int(time.time() * 1000) // M * M
    mundo, intentos = Mundo([]), []

    def tele(ruta, r):
        if ruta.endswith("/sendMessage") and b"CERRADA" in r.content:
            intentos.append(1)
            if len(intentos) == 1:
                raise fallo("x")
    mundo.falla.append(tele)
    bot = await _bot(base, mundo, L)
    await bot.cierre(L, bot.cierres_pendientes[L])
    for n in range(1, 4):
        await tic(bot, monkeypatch, t + n * M)
    assert len(intentos) == veces
    dudoso = bot.estado["errores"].get("TELEGRAM cierre sin confirmar")
    assert (dudoso is not None and TODAS[0] in dudoso["texto"] and not dudoso["resuelto"]) is (veces == 1)


async def test_una_fila_que_entro_sin_que_la_base_lo_dijera_tambien_se_anuncia(base):  # noqa: F811
    """El INSERT entra y la conexion cae antes de contestar: el reintento la encuentra ya puesta. Antes, nunca se decia."""
    mundo = Mundo([])
    bot = await _bot(base, mundo, L)
    res = bot.cierres_pendientes[L]
    otro = await _bot(base, Mundo([]), L)
    otro.di_cierres = bot.gasto  # la instancia que se corta ahi: su fila esta y nada se dijo
    await otro.cierre(L, res)
    assert _dichas(mundo) == []
    await bot.cierre(L, res)
    await bot.cierre(L, res) if L in bot.evaluadas else None
    assert _dichas(mundo) == TODAS[:1]


async def test_primer_arranque_no_anuncia_los_cierres_viejos_ni_los_del_reparador(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    bot = await _bot(base, mundo, L)
    await bot.cierre(L, bot.cierres_pendientes[L])
    await bot.latido()
    await base.execute("UPDATE bot_estado SET estado = estado - 'cierres_dichos'")  # el estado que dejo la version de antes
    mundo.textos.clear()
    bot = await _bot(base, mundo)
    await base.execute("INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, detalle) SELECT tipo, posicion, veredicto, 1,"
                       " detalle || '{\"correccion\": {\"orden\": \"x\", \"pnl_antes\": null, \"origen\": \"bot_crudo\"}}' FROM bot_evaluacion")
    for n in range(1, 4):
        await tic(bot, monkeypatch, t + n * M)
    assert _dichas(mundo) == []


async def test_una_fila_sin_medicion_o_ilegible_no_para_las_lecturas_ni_a_las_de_detras(base, monkeypatch):  # noqa: F811
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    bot = await _bot(base, mundo, L)
    for i, d in (("ETHUSDT:Buy:1", {"ordenes": []}), ("ETHUSDT:Sell:2", {"correccion": {"orden": "x"}}), ("BTCUSDT:Buy:3", [])):
        await base.execute("INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, acierto, detalle)"
                           " VALUES ('cierre', $1, 'A FAVOR', 2.0, true, $2::jsonb)", i, json.dumps(d))
    await tic(bot, monkeypatch, t + M)
    await tic(bot, monkeypatch, t + 2 * M)
    assert _dichas(mundo) == ["CERRADA ETHUSDT LARGO: +2.00 USD", TODAS[0]] and bot.bybit_leida
    assert "BTCUSDT:Buy:3" in bot.estado["errores"]["BASE cierre ilegible"]["texto"]


async def test_sin_telegram_no_se_acumula(base):  # noqa: F811
    bot = sv.Bot({}, base, None)
    await bot.carga()
    bot.evaluadas[L] = {"veredicto": "A FAVOR", "posicion": {"id": L}}
    await bot.cierre(L, {"pnl": 1.0, "ordenes": ["o"], "nota": None})
    assert bot.por_decir is False and await base.fetch(al_dia.CIERRES_SQL, bot.cierres_dichos["desde"], list(bot.cierres_dichos["ids"])) == []


# ------------------------------------------------------------------------------------------------ 03, el informe semanal
@pytest.mark.parametrize("reinicio", [False, True])
async def test_03_un_informe_rechazado_se_reintenta_tambien_tras_reiniciar(base, tmp_path, reinicio):  # noqa: F811
    sem = sv.semana_iso(datetime.now(UTC))
    (tmp_path / f"{sem}.txt").write_text("texto", encoding="utf-8")
    mundo = Mundo([])
    _rechaza(mundo, 2, que=b"INFORME")
    for n in range(5):
        if reinicio or not n:
            bot = sv.Bot(ENTORNO | {"BOT_INFORMES": str(tmp_path)}, base, mundo.http())
            await bot.carga()
        await bot.tic_informe()
        assert ("se envio" in bot.estado_informe()) is (n >= 2)
    assert len([x for x in mundo.textos if x.startswith("INFORME SEMANAL")]) == 1


# ------------------------------------------------------------------------------------------------ 10, una vida de mas de 30 dias
@pytest.mark.parametrize("guardado", [None, "x", {"libro": 3}, {"libro": {"claves": {"a": 1, "b": {"runs": 2}, "c": {"runs": [3, [1] * 6, [0] * 7]}}}}])
def test_10_un_libro_ilegible_no_da_vidas(guardado):
    assert al_dia.vidas_del_libro(guardado) == []


async def test_10_una_vida_vieja_que_ya_no_esta_en_el_libro_no_vuelve(base):  # noqa: F811
    """Sin limite de dias volveria toda evaluacion que nunca tuvo cierre, y saldria una CERRADA «sin puntuar» de hace meses."""
    for i in (L, C):
        await base.execute("INSERT INTO bot_evaluacion (ts, tipo, posicion, veredicto, detalle) VALUES (now() - interval '45 days', 'veredicto',"
                           " $1, 'A FAVOR', $2::jsonb)", i, json.dumps({"motivo": "posicion nueva", "posicion": {
                               "clave": i.rpartition(":")[0], "symbol": "SOLUSDT", "lado": 1, "cantidad": 3.0, "entrada": 150.0, "actualizada": 1792400000000}}))
    runs = [[1792400000000, 1792400060000, 3.0, 150.0, 1792400000000, 1792400000000, L, None, None]]
    await base.execute("INSERT INTO bot_estado (clave, ts, estado) VALUES ('bot', now(), $1::jsonb)",
                       json.dumps({"libro": {"v": 8, "claves": {"SOLUSDT:Buy": {"runs": runs, "vacia": None}}}}))
    bot = await _bot(base, Mundo([]))
    assert set(bot.evaluadas) == {L}


@pytest.mark.parametrize("salto_min", [-10, -600, -3000])
@pytest.mark.parametrize("reinicio", [False, True])
async def test_el_reloj_que_salta_no_se_lleva_ni_repite_una_cerrada(base, monkeypatch, salto_min, reinicio):  # noqa: F811
    """La hora de la fila la pone la maquina: si el reloj vuelve atras, la CERRADA siguiente tiene una hora anterior a la ya dicha.
    El salto se planta en la primera fila (dicha con una hora `-salto_min` min distinta de la de ahora)."""
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    bot = await _bot(base, mundo)

    async def cierra(i, desvio_min=0):
        await base.execute("INSERT INTO bot_evaluacion (ts, tipo, posicion, veredicto, pnl_usd, detalle) VALUES"
                           " (now() + make_interval(mins => $1), 'cierre', $2, 'A FAVOR', 1.0, '{}')", desvio_min, i)
        bot.por_decir = True
        await tic(bot, monkeypatch, t)
    await cierra(L, -salto_min)
    if reinicio:
        bot = await _bot(base, mundo)
    await cierra(C)
    bot = await _bot(base, mundo)
    await cierra("BTCUSDT:Buy:1792400000002")
    dichas = ["CERRADA SOLUSDT LARGO: +1.00 USD", "CERRADA SOLUSDT CORTO: +1.00 USD", "CERRADA BTCUSDT LARGO: +1.00 USD"]
    assert _dichas(mundo) == dichas


async def test_lo_dicho_no_crece_sin_fin_ni_vuelve_a_salir(base, monkeypatch):  # noqa: F811
    monkeypatch.setattr(al_dia, "DICHOS_MAX", 3)
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    bot = await _bot(base, mundo)
    for n in range(7):
        await base.execute("INSERT INTO bot_evaluacion (tipo, posicion, veredicto, pnl_usd, detalle) VALUES ('cierre', $1, 'A FAVOR', $2, '{}')",
                           f"SOLUSDT:Buy:{n}", float(n))
        if n % 2:
            bot = await _bot(base, mundo)
        bot.por_decir = True
        await tic(bot, monkeypatch, t + n * M)
    assert _dichas(mundo) == [f"CERRADA SOLUSDT LARGO: +{n}.00 USD" for n in range(7)] and len(bot.cierres_dichos["ids"]) == 3


async def test_rechazada_guardada_y_reiniciado_sale_sin_esperar_a_otro_cierre(base, monkeypatch):  # noqa: F811
    """El caso corriente: Telegram la rechaza, el latido del minuto guarda el estado (ya sin nada pendiente) y el bot se reinicia."""
    t = int(time.time() * 1000) // M * M
    mundo = Mundo([])
    _rechaza(mundo, 1)
    bot = await _bot(base, mundo, L)
    await bot.cierre(L, bot.cierres_pendientes[L])
    await bot.latido()
    bot = await _bot(base, mundo)
    assert bot.cierres_pendientes == {} and _dichas(mundo) == []
    for n in range(3):
        await tic(bot, monkeypatch, t + n * M)
    assert _dichas(mundo) == TODAS[:1]
