"""AV-LIQ R5: una rafaga de liquidaciones es un aviso. Reloj simulado, sin red; la suma de 5 min se hace aqui con las filas
plantadas (la misma cota que app/scalp_logic.py liquidation_burst) y el bot da un paso cada 15 s, como en produccion."""

import inspect
import re
from datetime import UTC, datetime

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
