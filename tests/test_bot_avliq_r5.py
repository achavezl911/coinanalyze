"""AV-LIQ R5: una rafaga de liquidaciones es un aviso. Reloj simulado, sin red; la suma de 5 min se hace aqui con las filas
plantadas (la misma cota que app/scalp_logic.py liquidation_burst) y el bot da un paso cada 15 s, como en produccion."""

import inspect
import json
import logging
import re
from datetime import UTC, datetime

import httpx
import pytest
from test_bot import base  # noqa: F401

from app import scalp_logic
from app.bot import estructura as est
from app.bot import servicio as sv

BTC, ETH = "BTCUSDT_PERP.A", "ETHUSDT_PERP.A"
T0 = datetime(2026, 12, 21, 14, 10, tzinfo=UTC).timestamp()


class Registro:
    """bot_evento en una lista (sin candado de base: la reserva real se prueba con `base`)."""

    def __init__(self):
        self.eventos = []

    async def execute(self, sql, *a):
        assert sql.startswith("INSERT INTO bot_evento"), sql
        self.eventos.append((a[5], a[6]))


class Mercado:
    """El reloj, las filas (segundo desde T0, lado, usd, simbolo, segundo en que llega a la base) y lo que sirve la API."""

    def __init__(self, monkeypatch, *filas, base_5m=250_000.0, ventana="5m"):
        self.s, self.filas, self.base_5m, self.ventana, self.enviados, self.tarda = 0.0, list(filas), base_5m, ventana, [], 0.0
        monkeypatch.setattr(sv.time, "time", lambda: T0 + self.s)

    def fila(self, simbolo):
        suma = {"long": 0.0, "short": 0.0}
        for s, lado, usd, *mas in self.filas:
            de, llega = mas[0] if mas else BTC, mas[1] if len(mas) > 1 else s
            if de == simbolo and llega <= self.s and self.s - 300 <= s <= self.s:
                suma[lado] += usd
        lb = {"long_liq": suma["long"], "short_liq": suma["short"], "total": suma["long"] + suma["short"],
              "baseline_5m": self.base_5m, "window": self.ventana}
        return {"symbol": simbolo, "liq_burst": {k: v for k, v in lb.items() if v is not None}}

    async def api(self, ruta):
        carga = {"generated_at": datetime.fromtimestamp(T0 + self.s, UTC).isoformat(), "symbols": [self.fila(BTC), self.fila(ETH)]}
        self.s += self.tarda  # la suma es de cuando se leyo; la respuesta llega despues
        return carga

    async def manda(self, texto):
        self.enviados += [(self.s, x) for x in texto.split("\n") if "liquidaciones masivas" in x]
        return True

    def bot(self, db=None, **entorno):
        b = sv.Bot({"BOT_ESTRUCTURA": "enviar", **entorno}, db or Registro(), None)
        b.api, b.manda = self.api, self.manda
        return b

    async def corre(self, bot, hasta, desde=0):
        """Un paso cada 15 s; en los multiplos de 300, antes el del contexto entero."""
        for s in range(desde, hasta + 1, 15):
            self.s = float(s)
            if s % 300 == 0:
                await bot.tic_estructura()
                self.s = float(s)
            await bot.tic_liquidaciones()
        return self.enviados


def _hora(h, m, s):
    return datetime(2026, 12, 21, h, m, s, tzinfo=UTC).timestamp() - T0


# ---------------------------------------------------------------- 1. el silencio sale de la ventana de la suma
async def test_el_caso_del_dueno_es_un_solo_aviso_en_el_primer_paso_que_cruza(monkeypatch):
    """Las horas y cifras del encargo: $3.0M a las 14:13:15 y $2.6M a las 14:17:15 con solo 36 657 USD nuevos entre las dos.
    Las filas sueltas no estan en el encargo: estas dan esas sumas en esos pasos."""
    m = Mercado(monkeypatch, (_hora(14, 12, 5), "long", 400_000), (_hora(14, 13, 5), "long", 2_563_343),
                (_hora(14, 14, 10), "long", 20_000), (_hora(14, 16, 40), "long", 16_657))
    m.s = _hora(14, 17, 15)
    assert m.fila(BTC)["liq_burst"]["total"] == 2_600_000
    enviados = await m.corre(m.bot(), 1200)
    assert enviados == [(_hora(14, 13, 15), f"- {BTC} · liquidaciones masivas 5m: $3.0M, sobre todo de largos · 11.9x baseline")]


@pytest.mark.parametrize("separadas", [299, 300, 301, 400])
async def test_dos_rafagas_del_mismo_lado_dos_avisos_sin_liquidaciones_en_comun(monkeypatch, separadas):
    m = Mercado(monkeypatch, (0.4, "long", 3_000_000), (0.4 + separadas, "long", 4_000_000))
    enviados = await m.corre(m.bot(), 1200)
    assert [x.split(": ")[1].split(",")[0] for _, x in enviados] == ["$3.0M", "$4.0M"], enviados
    assert enviados[0][0] == 15 and enviados[1][0] == max(315, -(-(0.4 + separadas) // 15) * 15)


@pytest.mark.parametrize(("pasan", "avisos"), [(239, 1), (240, 1), (299, 1), (300, 2), (301, 2)])
@pytest.mark.parametrize("minimo", ["", "0", "240"])
async def test_borde_del_silencio_aunque_el_entorno_pida_menos(monkeypatch, pasan, avisos, minimo):
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 600, 100)])
    bot = m.bot(MIN_SEND_INTERVAL_SECONDS=minimo)
    await bot.tic_liquidaciones()
    m.s = float(pasan)
    await bot.tic_liquidaciones()
    assert len(m.enviados) == avisos


async def test_el_entorno_si_puede_alargar_el_silencio(monkeypatch):
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 900, 100)])
    bot = m.bot(MIN_SEND_INTERVAL_SECONDS="600")
    for m.s in (0.0, 300.0, 599.0):
        await bot.tic_liquidaciones()
    assert len(m.enviados) == 1
    m.s = 600.0
    await bot.tic_liquidaciones()
    assert len(m.enviados) == 2


@pytest.mark.parametrize(("pide", "avisos"), [(299, 1), (300, 2)])
@pytest.mark.parametrize("tic", ["tic_estructura", "tic_liquidaciones"])
async def test_la_edad_de_la_lectura_alarga_el_silencio(monkeypatch, pide, avisos, tic):
    """El contexto entero puede tardar un minuto: lo que cuenta es cuando se pidio la suma, no cuando llego."""
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 600, 100)])
    bot = m.bot()
    await bot.tic_liquidaciones()
    m.s, m.tarda = float(pide), 7.0
    await getattr(bot, tic)()
    assert len(m.enviados) == avisos


async def test_la_marca_es_de_despues_de_la_lectura(monkeypatch):
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 600, 100)])
    bot, m.tarda = m.bot(), 7.0
    await bot.tic_estructura()
    assert bot.estructura["t"] == {f"liqburst:{BTC}:largos": T0 + 7}


async def test_llegan_tarde_repetidas_y_desordenadas_y_sigue_siendo_un_aviso(monkeypatch):
    m = Mercado(monkeypatch, (20, "long", 1_000_000), (8, "long", 1_500_000), (9, "long", 2_500_000, BTC, 200),
                (10, "long", 500_000, BTC, 299), (8, "short", 100_000, BTC, 150))
    enviados = await m.corre(m.bot(), 900)
    assert [s for s, _ in enviados] == [30]


@pytest.mark.parametrize("tarda", [0.0, 0.02, 0.4])
async def test_lo_que_cae_justo_despues_de_un_aviso_sale_en_el_siguiente(monkeypatch, tarda):
    """El 11-13 a las 05:56 UTC el aviso dijo $3.3M y en los 15 s siguientes cayeron 27.4 M que no salieron en ninguno: con
    unos ms de lectura, la vuelta de los 300 s se quedaba corta y la de 315 s ya no los sumaba."""
    m = Mercado(monkeypatch, (10, "long", 3_000_000), (20, "long", 27_400_000))
    m.tarda = tarda
    enviados = await m.corre(m.bot(), 900)
    assert [(int(s), x.split("5m: ")[1].split(",")[0]) for s, x in enviados] == [(15, "$3.0M"), (315, "$27.4M")]


async def test_lo_que_crece_dentro_del_silencio_calla(monkeypatch):
    m = Mercado(monkeypatch, (5, "long", 2_500_000), (10, "long", 100), (60, "long", 1_900_000), (100, "long", 90_000))
    assert [s for s, _ in await m.corre(m.bot(), 900)] == [15]


async def test_dos_activos_no_se_callan_entre_si(monkeypatch):
    m = Mercado(monkeypatch, (5, "long", 3_000_000), (50, "long", 3_000_000, ETH))
    assert [(s, x.split()[1]) for s, x in await m.corre(m.bot(), 900)] == [(15, BTC), (60, ETH)]


# ---------------------------------------------------------------- 1. por lado
@pytest.mark.parametrize(("segunda", "cuando"), [(5, [15, 15]), (50, [15, 60])])
async def test_una_rafaga_de_cada_lado_son_dos_avisos_con_sus_cifras(monkeypatch, segunda, cuando):
    m = Mercado(monkeypatch, (5, "long", 3_000_000), (segunda, "short", 2_500_000))
    enviados = await m.corre(m.bot(), 900)
    assert [s for s, _ in enviados] == cuando
    assert "$3.0M, " in enviados[0][1] and enviados[0][1].count("largos") == 1
    assert enviados[1][1] == f"- {BTC} · liquidaciones masivas 5m: $2.5M, de cortos · 10.0x baseline"


async def test_un_dolar_menos_en_el_otro_lado_no_es_otra_rafaga(monkeypatch):
    m = Mercado(monkeypatch, (5, "long", 3_000_000), (5, "short", 1_999_999))
    (uno,) = await m.corre(m.bot(), 900)
    assert uno[1] == f"- {BTC} · liquidaciones masivas 5m: $5.0M, sobre todo de largos · 20.0x baseline"


async def test_cambiar_el_lado_mayor_sin_que_ninguno_cruce_solo_no_repite(monkeypatch):
    m = Mercado(monkeypatch, (5, "long", 1_500_000), (6, "short", 1_400_000), (40, "short", 300_000))
    (uno,) = await m.corre(m.bot(), 900)
    assert uno[0] == 15 and "$2.9M, sobre todo de largos" in uno[1]


async def test_el_aviso_de_los_dos_lados_calla_a_los_dos(monkeypatch):
    """Los 1.4 M de cortos ya iban en la cifra del primero: que luego crucen solos es la misma rafaga que crece."""
    m = Mercado(monkeypatch, (5, "long", 1_500_000), (6, "short", 1_400_000), (40, "short", 700_000))
    enviados = await m.corre(m.bot(), 900)
    assert len(enviados) == 1 and "$2.9M" in enviados[0][1]


async def test_la_marca_sin_lado_de_la_version_anterior_calla_a_los_dos(monkeypatch):
    m = Mercado(monkeypatch, (0, "long", 3_000_000), (0, "short", 3_000_000))
    bot = m.bot()
    bot.restaura_estructura({"kv": {}, "t": {f"liqburst:{BTC}": T0 - 100}, "avisos": []})
    assert not await m.corre(bot, 195)


# ---------------------------------------------------------------- 1. la ventana es la que dice la suma
def test_la_ventana_de_reserva_es_la_de_la_consulta():
    """VENTANA solo se usa si la fila no trae la suya, y no puede separarse de la consulta de liquidation_burst."""
    fuente = inspect.getsource(scalp_logic.liquidation_burst)
    (minutos,) = re.findall(r"symbol=\$1 AND ts >= now\(\)-interval '(\d+) minutes'\"", fuente)
    (dicha,) = re.findall(r'"window": "(\w+)"', fuente)
    assert est.segundos(dicha) == int(minutos) * 60 and dicha == est.VENTANA
    assert est.Umbrales().enfriamiento == est.segundos(dicha)
    assert est.segundos("0m") is None


@pytest.mark.parametrize(("ventana", "silencio", "texto"), [
    ("10m", 600, "10m"), ("90s", 300, "90s"), ("1h", 3600, "1h"),
    (None, 300, "5m"), ("", 300, "5m"), ("0m", 300, "5m"), ("m", 300, "5m"), (5, 300, "5m"), ("-5m", 300, "5m")])
async def test_el_silencio_sigue_a_la_ventana_servida(monkeypatch, ventana, silencio, texto):
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 4000, 100)], ventana=ventana)
    bot = m.bot()
    for m.s in (0.0, silencio - 1.0):
        await bot.tic_liquidaciones()
    assert len(m.enviados) == 1 and f"liquidaciones masivas {texto}: " in m.enviados[0][1]
    m.s = float(silencio)
    await bot.tic_liquidaciones()
    assert len(m.enviados) == 2


@pytest.mark.parametrize("pasa", [15, 299])
async def test_reiniciar_dentro_del_silencio_no_repite(base, monkeypatch, pasa):  # noqa: F811
    """Sin el latido (bot_estado): la marca del registro basta. La base no usa el reloj simulado; la marca, si."""
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(0, 600, 10)])
    await m.bot(base).tic_liquidaciones()
    m.s = float(pasa)
    nuevo = m.bot(base)
    await nuevo.tic_liquidaciones()
    await nuevo.tic_estructura()
    assert len(m.enviados) == 1
    m.s = 300.0
    await nuevo.tic_liquidaciones()
    assert len(m.enviados) == 2


# ---------------------------------------------------------------- 2. la lectura ligera que falla
def _cliente(respuesta):
    def atiende(r):
        x = respuesta(r)
        if isinstance(x, Exception):
            raise x
        return x
    return httpx.AsyncClient(transport=httpx.MockTransport(atiende))


SANA = {"generated_at": "2026-12-21T14:10:00+00:00", "symbols": []}


async def _lecturas(monkeypatch, caplog, respuesta, segundos):
    """Una lectura por segundo de la lista; `respuesta(s)` da un httpx.Response o la excepcion. Devuelve (bot, lineas)."""
    reloj = [0.0]
    monkeypatch.setattr(sv.time, "time", lambda: T0 + reloj[0])
    caplog.set_level(logging.INFO, "app.bot")
    async with _cliente(lambda r: respuesta(reloj[0])) as http:
        bot, lineas = sv.Bot({"BOT_ESTRUCTURA": "enviar"}, Registro(), http), []
        for reloj[0] in segundos:
            caplog.clear()
            await bot.tic_liquidaciones()
            lineas += [(reloj[0], r.getMessage()) for r in caplog.records if r.name == "app.bot"]
    return bot, lineas


@pytest.mark.parametrize(("mala", "causa"), [
    (lambda: httpx.ConnectError("x"), "no contesta: ConnectError"), (lambda: httpx.ReadTimeout("x"), "no contesta: ReadTimeout"),
    (lambda: httpx.Response(503), "HTTP 503"), (lambda: httpx.Response(200, content=b"{"), "JSONDecodeError"),
    (lambda: httpx.Response(200, json={}), "respuesta sin symbols"), (lambda: httpx.Response(200, json=[]), "respuesta sin symbols")])
async def test_un_fallo_seguido_se_dice_al_empezar_y_al_recuperarse(monkeypatch, caplog, mala, causa):
    bot, lineas = await _lecturas(monkeypatch, caplog, lambda s: httpx.Response(200, json=SANA) if s in (0, 615, 630) else mala(),
                                  range(0, 631, 15))
    assert len(lineas) == 2, lineas
    empieza, acaba = lineas
    assert empieza[0] == 15 and empieza[1].startswith("CAUSA=API_140 ") and est.RUTA_LIQ in empieza[1] and causa in empieza[1]
    assert acaba == (615, f"API_140 {est.RUTA_LIQ} recuperada: fallo durante 10 min 0 s, 40 lecturas")
    (error,) = bot.estado["errores"].values()
    assert causa in error["texto"] and error["resuelto"]


async def test_un_recordatorio_cada_30_min_con_el_ultimo_fallo(monkeypatch, caplog):
    fallo = lambda s: httpx.Response(503 if s < 1000 else 502)  # noqa: E731
    bot, lineas = await _lecturas(monkeypatch, caplog, fallo, [0, 15, 1799, 1800, 1815, 3599, 3600])
    assert [s for s, _ in lineas] == [0, 1800, 3600]
    assert "HTTP 502" in lineas[1][1] and lineas[1][1].endswith("sigue fallando: 4 lecturas en 30 min 0 s")
    assert lineas[2][1].endswith("sigue fallando: 7 lecturas en 60 min 0 s")
    (error,) = bot.estado["errores"].values()  # /estado lleva el fallo vivo aunque no se escriba en el journal
    assert not error["resuelto"]


async def test_cada_corte_se_dice_y_sin_fallo_no_se_dice_nada(monkeypatch, caplog):
    malos = {15, 45, 60}
    bot, lineas = await _lecturas(monkeypatch, caplog,
                                  lambda s: httpx.Response(503) if s in malos else httpx.Response(200, json=SANA), range(0, 91, 15))
    assert [s for s, _ in lineas] == [15, 30, 45, 75]
    assert lineas[1][1].endswith("fallo durante 0 min 15 s, 1 lecturas") and lineas[3][1].endswith("0 min 30 s, 2 lecturas")


async def test_el_contexto_entero_se_sigue_anotando_en_cada_fallo(monkeypatch, caplog):
    async with _cliente(lambda r: httpx.Response(503)) as http:
        bot = sv.Bot({"BOT_ESTRUCTURA": "enviar"}, Registro(), http)
        for _ in range(3):
            with pytest.raises(LookupError):
                await bot.tic_estructura()
    assert sum("CAUSA=API_140" in r.getMessage() for r in caplog.records) == 3 and bot.fallo_ligera is None


# ---------------------------------------------------------------- 3. el envio que falla
class Tele:
    """Telegram: `guion` dice que pasa en cada envio (el ultimo se repite). «ok N» entrega y contesta a los N s; si el bot
    espera menos, el mensaje HA llegado y el bot ve un ReadTimeout."""

    def __init__(self, m, *guion):
        self.m, self.guion, self.intentos, self.copias = m, list(guion), [], []

    def __call__(self, r):
        assert r.url.path.endswith("/sendMessage")
        self.intentos.append(self.m.s)
        x = self.guion.pop(0) if len(self.guion) > 1 else self.guion[0]
        if isinstance(x, str):
            self.copias.append((self.m.s, json.loads(r.content)["text"]))
            if float(x.split()[1]) > r.extensions["timeout"]["read"]:
                raise httpx.ReadTimeout("sin respuesta")
            return httpx.Response(200, json={"ok": True})
        if isinstance(x, Exception):
            raise x
        return x if isinstance(x, httpx.Response) else httpx.Response(x)


def _con_telegram(m, tele, db=None):
    bot = m.bot(db, TELEGRAM_BOT_TOKEN="1:t", TELEGRAM_CHAT_ID="42")
    del bot.manda  # el de verdad
    bot.tg = sv.Telegram("1:t", "42", httpx.AsyncClient(transport=httpx.MockTransport(tele)))
    return bot


async def _corre_fino(m, bot, hasta, desde=0):
    """Como corre(), con el bucle de reintentos cada segundo."""
    for s in range(desde, hasta + 1):
        m.s = float(s)
        await bot.tic_reintentos()
        if s % 15 == 0:
            await m.corre(bot, s, s)


def _lineas(caplog, texto):
    return [r.getMessage() for r in caplog.records if texto in r.getMessage()]


RAFAGA = (-5, "long", 3_000_000)  # antes de la primera lectura: la marca del aviso siempre es posterior a lo que suma
CAIDO = [httpx.ConnectError("DNS"), httpx.ConnectTimeout("x"), 400, 403, 500, 502]


async def test_entrega_y_contesta_a_los_25_s_una_copia_sin_confirmar(monkeypatch, caplog):
    caplog.set_level(logging.INFO, "app.bot")
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, "ok 25")
    bot = _con_telegram(m, tele)
    await _corre_fino(m, bot, 900)
    assert len(tele.copias) == len(tele.intentos) == 1
    ((enviada, detalle),) = bot.db.eventos
    assert enviada is True and json.loads(detalle)["entrega"] == "sin confirmar"
    assert json.loads(detalle)["liqburst"] == bot.estructura["t"] == {f"liqburst:{BTC}:largos": T0}
    assert len(_lineas(caplog, "enviada=sin confirmar")) == 1 and _lineas(caplog, "CAUSA=TELEGRAM sin confirmar: ReadTimeout")


@pytest.mark.parametrize(("tarda", "nota"), [("ok 19", None), ("ok 20", None), ("ok 21", "sin confirmar")])
async def test_borde_de_la_espera_de_la_respuesta(monkeypatch, tarda, nota):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, tarda)
    bot = _con_telegram(m, tele)
    await m.corre(bot, 60)
    assert len(tele.copias) == 1 and json.loads(bot.db.eventos[0][1]).get("entrega") == nota


@pytest.mark.parametrize("fallo", [httpx.ReadError("x"), httpx.WriteTimeout("x"), httpx.RemoteProtocolError("x")])
async def test_un_corte_a_medias_tampoco_se_repite(monkeypatch, fallo):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, fallo)
    await _corre_fino(m, _con_telegram(m, tele), 600)
    assert tele.intentos == [0]


@pytest.mark.parametrize("fallo", CAIDO)
@pytest.mark.parametrize(("corre", "intentos"), [("fino", [0, 15, 45, 105, 225, 299]), ("de 15 s", [0, 15, 45, 105, 225, 300])])
async def test_rechazado_cinco_veces_y_luego_bien_una_copia(monkeypatch, fallo, corre, intentos):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, *[fallo] * 5, "ok 0")
    bot = _con_telegram(m, tele)
    await (_corre_fino(m, bot, 900) if corre == "fino" else m.corre(bot, 900))
    assert tele.intentos == intentos
    ((cuando, texto),) = tele.copias
    assert cuando == intentos[-1] and "$3.0M, sobre todo de largos" in texto
    assert texto.startswith("ESTRUCTURA / LIQUIDACIONES (2026-12-21T14:10:00+00:00)")  # la hora de la suma, no la del reintento
    assert [e for e, _ in bot.db.eventos] == [False, True] and len(bot.estructura["avisos"]) == 1
    assert "1 en 24 h, 1 enviados" in bot.texto_estructura()


async def test_nunca_llega_se_abandona_al_pasar_la_ventana_con_una_linea(monkeypatch, caplog):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502)
    bot = _con_telegram(m, tele)
    await _corre_fino(m, bot, 300)
    assert bot.aplazados and not _lineas(caplog, "abandonado")
    await _corre_fino(m, bot, 900, 301)
    (linea,) = _lineas(caplog, "abandonado")
    assert f"{BTC}:largos, de hace 5 min 1 s, 6 intentos" in linea
    assert tele.intentos == [0, 15, 45, 105, 225, 299] and not bot.aplazados
    assert [e for e, _ in bot.db.eventos] == [False] and not bot.estructura["t"]


def _429(espera):
    return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": espera}})


@pytest.mark.parametrize(("respuesta", "segundo"), [
    (_429(40), 40), (_429(16), 16), (_429(15), 15), (_429(3), 15), (_429("x"), 15), (_429(-5), 15), (_429(None), 15),
    (httpx.Response(429, content=b"{"), 15), (httpx.Response(429, json=[]), 15)])
async def test_un_429_espera_lo_que_pide_telegram(monkeypatch, respuesta, segundo):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, respuesta, "ok 0")
    await _corre_fino(m, _con_telegram(m, tele), 600)
    assert tele.intentos == [0, segundo] and len(tele.copias) == 1


async def test_un_429_tambien_frena_la_rafaga_de_otro_activo_que_sale_despues(monkeypatch):
    m = Mercado(monkeypatch, RAFAGA, (20, "long", 5_000_000, ETH))
    tele = Tele(m, _429(100), "ok 0")
    await _corre_fino(m, _con_telegram(m, tele), 900)
    assert tele.intentos == [0, 100, 100]
    assert [("$3.0M" in t, "$5.0M" in t) for _, t in tele.copias] == [(True, False), (False, True)]


async def test_un_429_mas_largo_que_la_ventana_se_respeta_y_se_abandona(monkeypatch, caplog):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, _429(400), "ok 0")
    await _corre_fino(m, _con_telegram(m, tele), 900)
    assert tele.intentos == [0] and len(_lineas(caplog, "abandonado")) == 1


async def test_mientras_espera_no_se_calla_a_los_demas(monkeypatch):
    m = Mercado(monkeypatch, RAFAGA, (20, "short", 2_500_000), (20, "long", 4_000_000, ETH))
    tele = Tele(m, 502, 502, "ok 0")
    await _corre_fino(m, _con_telegram(m, tele), 900)
    assert tele.intentos == [0, 15, 30, 45]
    (primero, segundo) = [t for _, t in tele.copias]
    assert "$2.5M, de cortos" in primero and "$4.0M" in primero and "$3.0M" not in primero
    assert "$3.0M, sobre todo de largos" in segundo and "cortos" not in segundo


async def test_el_giro_del_mismo_mensaje_lo_repite_la_lectura_siguiente_como_antes(monkeypatch):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502, "ok 0")
    bot = _con_telegram(m, tele)
    suma, bot.estructura["kv"] = m.fila, {f"struct:{BTC}:1h": "bajista"}
    m.fila = lambda s: suma(s) | ({"structure_horizons": {"1h": {"bias": "alcista", "group": "med"}}} if s == BTC else {})
    await _corre_fino(m, bot, 600)
    assert [(t, "estructura 1h" in x, "masivas" in x) for t, x in tele.copias] == [(15, False, True), (300, True, False)]


async def test_reiniciar_con_un_aviso_en_espera_no_lo_pierde_ni_lo_repite(base, monkeypatch):  # noqa: F811
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502, "ok 0")
    await _con_telegram(m, tele, base).tic_liquidaciones()
    await _corre_fino(m, _con_telegram(m, tele, base), 900, 5)
    assert tele.intentos == [0, 15] and len(tele.copias) == 1


async def test_reiniciar_tras_entregar_un_reintento_no_repite(base, monkeypatch):  # noqa: F811
    m = Mercado(monkeypatch, *[(s, "long", 3_000_000) for s in range(-5, 600, 100)])
    tele = Tele(m, 502, "ok 0")
    await _corre_fino(m, _con_telegram(m, tele, base), 20)
    await _corre_fino(m, _con_telegram(m, tele, base), 299, 21)  # el silencio es el del primer intento (0 s), no el de la entrega
    assert tele.intentos == [0, 15] and len(tele.copias) == 1


@pytest.mark.parametrize(("falla", "entrega"), [(60, 105), (180, 225), (290, 299)])
async def test_la_rafaga_que_cae_mientras_telegram_falla_se_avisa_y_sin_repetir_filas(monkeypatch, falla, entrega):
    """La segunda (3.5 M, a los 100 s) llega sola al umbral: con el silencio contado desde la entrega se perdia."""
    m = Mercado(monkeypatch, RAFAGA, (100, "long", 3_500_000))
    tele = Tele(m, "ok 0")
    bot = _con_telegram(m, tele)
    manda = bot.tg.manda

    async def caido(texto):
        if m.s < falla:
            raise httpx.ConnectError("x")
        return await manda(texto)
    bot.tg.manda = caido
    await _corre_fino(m, bot, 900)
    assert [(s, x.split("5m: ")[1].split(",")[0]) for s, x in tele.copias] == [(entrega, "$3.0M"), (300, "$3.5M")]


async def test_dos_instancias_con_telegram_caido_una_copia(base, monkeypatch):  # noqa: F811
    """La que entrega deja la hora de su primer intento (0 s), anterior al de la otra (5 s): la otra lo reconoce igual."""
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502, 502, "ok 0")
    uno, dos = _con_telegram(m, tele, base), _con_telegram(m, tele, base)
    await uno.tic_liquidaciones()
    m.s = 5.0
    await dos.tic_liquidaciones()
    for m.s in range(6, 299):
        await uno.tic_reintentos()
        await dos.tic_reintentos()
    assert tele.intentos == [0, 5, 15] and len(tele.copias) == 1 and not uno.aplazados and not dos.aplazados


@pytest.mark.parametrize(("guion", "intentos", "eventos"), [
    (["ok 25"], 1, [(True, "sin confirmar")]), ([502, httpx.ConnectError("x"), "ok 0"], 3, [(True, None)])])
async def test_el_parte_sin_confirmar_no_se_repite_y_el_rechazado_si(monkeypatch, caplog, guion, intentos, eventos):
    m = Mercado(monkeypatch)
    tele = Tele(m, *guion)
    bot = _con_telegram(m, tele)

    async def salud():
        return {}

    async def corto(corto=False):
        return "x"
    bot.salud, bot.texto_salud, bot.texto_sombra, bot.texto_sesgo, bot.cabeza_diario = salud, lambda s, t: t, corto, corto, lambda: "x"
    bot.cargado, bot.parte_hoy = True, None
    monkeypatch.setattr(sv, "PARTE_HORA_UTC", 0)
    for _ in range(5):
        await bot.tic_parte()
    assert len(tele.intentos) == intentos and len(tele.copias) == 1
    assert [(e, json.loads(d).get("entrega")) for e, d in bot.db.eventos] == eventos
    assert len(_lineas(caplog, "CAUSA=TELEGRAM sin confirmar")) == (1 if guion == ["ok 25"] else 0)


async def test_no_reintenta_lo_que_ya_entrego_otra_instancia(base, monkeypatch):  # noqa: F811
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502, "ok 0")
    uno, dos = _con_telegram(m, tele, base), _con_telegram(m, tele, base)
    await uno.tic_liquidaciones()
    m.s = 5.0
    await dos.tic_liquidaciones()
    await _corre_fino(m, uno, 299, 6)
    assert tele.intentos == [0, 5] and not uno.aplazados


async def test_la_base_caida_en_el_reintento_no_lo_repite_cada_segundo(monkeypatch):
    m = Mercado(monkeypatch, RAFAGA)
    tele = Tele(m, 502, "ok 0")
    bot, veces = _con_telegram(m, tele), []
    await bot.tic_liquidaciones()
    reserva = bot._reserva_rafagas

    def rota(*a):
        veces.append(m.s)
        if m.s < 30:
            raise OSError("base caida")
        return reserva(*a)
    bot._reserva_rafagas = rota
    for m.s in range(1, 60):
        try:
            await bot.tic_reintentos()
        except OSError:
            assert m.s == 15
    assert veces == [15, 45] and tele.intentos == [0, 45] and len(tele.copias) == 1


async def test_los_demas_envios_siguen_viendo_un_false_y_repiten(monkeypatch):
    """parte, avisos de seguridad, clave de Bybit...: ante la duda repiten, como antes (perder uno es peor que verlo dos veces)."""
    m = Mercado(monkeypatch)
    bot = _con_telegram(m, Tele(m, "ok 25", 502, httpx.ConnectError("x"), "ok 0"))
    visto = [(await bot.manda("x"), bot.sin_confirmar) for _ in range(4)]
    assert visto == [(False, True), (False, False), (False, False), (True, False)]
