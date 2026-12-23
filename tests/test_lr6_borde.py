"""LR6 (LR2-N3, L53R-N2) · la captura en vivo no declara entero (60 s) un minuto que no oyo hasta el final.

Con `escucha` y `vuelca` de verdad, un doble de cada venue que entrega con retraso (tests/lr6_bolsa.py) y, donde se dice, Postgres
de verdad. La regla que decide: los segundos escritos nunca pasan de lo que llego.
"""

from __future__ import annotations

import asyncio
import json
import random
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from lr6_bolsa import Mundo, Tarde, flujo
from test_orderflow import _dsn, _Pool, conn  # noqa: F401 -- la fixture con el esquema

from app import orderflow as of
from app import orderflow_cobertura as oc

CASOS = 60                                  # por venue: 540 en total
A_TIEMPO = Tarde()


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    global M
    M = int(datetime.now(UTC).replace(minute=0, second=0, microsecond=0).timestamp()) - 3600


def _juzga(w: Mundo, holgura: float | None = None) -> int:
    """Lo que tiene que cumplir cada minuto cerrado. Devuelve cuantos salieron cortos. Con `holgura`, ademas, que no se declare de
    menos: un minuto oido entero, y sin nada de lo perdido a menos de `holgura`, sale con 60 (SOL no: puede callar 60 s, A3)."""
    cortos, finales = 0, w.finales()
    assert finales
    for (a, m), (seg, n) in finales.items():
        verdad, hubo, clave = w.verdad(a, m), w.hubo(a, m), (w.nombre, a, m)
        assert seg <= verdad + 1e-6, (clave, m - M, seg, verdad)
        assert n <= hubo
        if m >= w.inicio:
            assert seg < 60 or n == hubo, (clave, m - M, n, hubo)      # entero: con todas sus operaciones
        assert (w.base.huecos[clave] > 0) is (seg < 60), clave         # y si no, declarado
        cortos += seg < 60
        if holgura is not None and a != "SOL" and any(x <= m - holgura and y >= m + 60 + holgura for x, y in w.oido(m)):
            assert seg == 60, (clave, m - M, seg, w.oido(m))
    return cortos


# ------------------------------------------------------------------------------- 1 · la causa, con las cifras de produccion
# Las operaciones por segundo de SOL en binance_usdm el 2026-12-04, minutos 22:40Z y 22:41Z, contadas en su fichero diario publico.
# La base tenia 28.660 de las 50.181 de BTC en el de las 22:40, el 57,1 %: en SOL, haber leido hasta el segundo 30,4.
SOL_2240 = [16, 13, 7, 5, 10, 9, 10, 12, 17, 7, 12, 9, 12, 11, 7, 5, 8, 8, 17, 9, 36, 18, 24, 133, 103, 368, 197, 155, 202, 191,
            79, 197, 83, 26, 52, 51, 52, 56, 39, 44, 51, 40, 19, 33, 60, 60, 27, 39, 34, 23, 23, 26, 42, 26, 24, 15, 20, 14, 13, 29]
SOL_2241 = [47, 55, 37, 21, 23, 22, 27, 24, 14, 12, 17, 15, 13, 16, 11, 20, 16, 12, 12, 21, 27, 11, 12, 13, 7, 10, 20, 19, 30, 15,
            12, 21, 11, 8, 9, 10, 16, 17, 12, 24, 20, 11, 18, 26, 29, 18, 18, 14, 19, 13, 8, 11, 20, 16, 8, 13, 13, 13, 11, 12]


def test_1_el_minuto_de_las_2240_se_leia_con_retraso_y_salio_entero(monkeypatch):
    """El 2026-12-04 a las 22:40Z: se lee 60 s por detras, el pong no llega a tiempo y la conexion se corta a las 22:41:30. Los
    tres activos con el reparto de SOL (el de BTC y ETH no se tiene aqui). En la base, 60 s y sin hueco."""
    por_segundo = [5] * 60 + SOL_2240 + SOL_2241 + [2] * 120
    ops = sorted((round(M + s + i / n, 3), a) for a in of.ACTIVOS for s, n in enumerate(por_segundo) for i in range(n))
    corte = M + 60 + 30.4 + 60
    w = Mundo(monkeypatch, "binance_usdm", M - 5, 330, ops, lambda t: Tarde(60, M + 30, 5) if t < M else A_TIEMPO, [corte])
    for a in of.ACTIVOS:
        seg, n = w.finales()[a, M + 60]
        assert w.hubo(a, M + 60) == sum(SOL_2240) == 2928 and n / 2928 == pytest.approx(28_660 / 50_181, abs=0.01)
        assert seg in (29, 30) and w.base.huecos["binance_usdm", a, M + 60] == 1
    _juzga(w)


# ------------------------------------------------------------------------------------- 2 · cualquier venue, retraso y corte
@pytest.mark.parametrize("venue", list(of.MERCADOS))
def test_2_los_segundos_nunca_pasan_de_lo_que_llego(monkeypatch, venue):
    """60 casos por venue con semilla fija: un retraso de 0, 1, 5, 20 o 90 s, y uno o dos cortes en cualquier milisegundo."""
    azar, cortos = random.Random(f"lr6-{venue}"), 0
    for caso in range(CASOS):
        inicio, dura = M + azar.uniform(0, 60), 420
        ops = flujo(azar, inicio - 5, inicio + dura, {"BTC": 2.0, "ETH": 0.7, "SOL": azar.choice((0.08, 0.3))})
        tope = (0, 1, 5, 20, 90)[caso % 5]
        cortes = sorted(azar.uniform(inicio + 3, inicio + 260) for _ in range(azar.choice((1, 1, 2))))
        if azar.random() < 0.3:                                                      # dos en el mismo minuto
            cortes = [cortes[0], cortes[0] + azar.uniform(1, 40)]
        otros = {}

        def retraso(t, tope=tope, inicio=inicio, otros=otros):
            if t not in otros:
                otros[t] = Tarde(tope if not otros or azar.random() < 0.5 else 0, t + azar.uniform(0, 60), azar.choice((0.5, 3)))
            return otros[t]

        w = Mundo(monkeypatch, venue, inicio, dura, ops, retraso, cortes)
        assert w.salud["caidas"][venue] >= 1
        cortos += _juzga(w, 1.5)
    assert cortos > CASOS                                                            # y los cortes se ven


@pytest.mark.parametrize("tope", [0, 1, 3, 20])
@pytest.mark.parametrize("venue", ["okx_spot", "bybit_spot", "deribit_perp"])
def test_2_abrir_con_retraso_y_sin_operaciones_no_quita_segundos(monkeypatch, venue, tope):
    """La suscripcion se confirma en punto y la primera operacion es de 8 s despues: esos 8 s se oyeron, con cualquier retraso."""
    ops = [(M + 8.0 + i, a) for i in range(280) for a in of.ACTIVOS]
    w = Mundo(monkeypatch, venue, M, 290, ops, lambda t: Tarde(tope, M, 1))
    assert {s for (_a, m), (s, _n) in w.finales().items() if m >= M} == {60}
    _juzga(w)


@pytest.mark.parametrize("tope", [0, 1, 3])
@pytest.mark.parametrize("venue", ["coinbase_spot", "binance_usdm", "deribit_perp", "okx_spot"])
def test_2_un_retraso_que_acaba_bien_y_un_activo_quieto_siguen_enteros(monkeypatch, venue, tope):
    """Sin cortes: SOL opera cada 25 a 55 s (Coinbase tiene minutos sin una) y se lee hasta 3 s tarde. Ni un segundo de menos."""
    azar = random.Random(f"{venue}{tope}")
    ops, t = flujo(azar, M - 5, M + 900, {"BTC": 1.0, "ETH": 0.3}), M + 1.0
    while t < M + 900:
        ops.append((round(t, 3), "SOL"))
        t += azar.uniform(25, 55)
    w = Mundo(monkeypatch, venue, M - 5, 900, sorted(ops), lambda t: Tarde(tope, M + 100, 1))
    assert _juzga(w) == 3 and not w.salud["caidas"]                                  # el del arranque, que ya empezo tarde
    assert {m for (_a, m), (s, _n) in w.finales().items() if s < 60} == {M - 60}


# ------------------------------------------------------------------------------------------------------- 3 · los bordes
@pytest.mark.parametrize(("resto", "segundos"), [(-0.001, 59), (0.0, 60), (0.001, 60)])
def test_3_el_corte_justo_en_punto(monkeypatch, resto, segundos):
    """Los tres operan cada segundo en punto. Leido el :00 de los tres, el minuto esta entero; un milisegundo antes, no."""
    ops = [(float(M + s), a) for s in range(400) for a in of.ACTIVOS]
    w = Mundo(monkeypatch, "bybit_linear", M, 400, ops, lambda t: A_TIEMPO, [M + 180 + resto + 0.0005])
    assert [w.finales()[a, M + 120][0] for a in of.ACTIVOS] == [segundos] * 3
    assert all(w.finales()[a, M + 180][0] < 60 for a in of.ACTIVOS)
    _juzga(w)


@pytest.mark.parametrize("venue", ["bybit_linear", "bitget_usdt"])
def test_3_de_otro_activo_solo_prueba_hasta_un_segundo_antes(monkeypatch, venue):
    """ETH no opera desde +125 y la conexion se corta en +180.8 o en +181.2 con BTC al dia: lo cruzado (0,40 s medidos) deja
    en duda el ultimo segundo, asi que el minuto de +120 sale entero solo en el segundo caso."""
    for corte, seg in ((180.8, 59), (181.2, 60)):
        ops = sorted([(M + s / 10, "BTC") for s in range(4000)] + [(float(M + s), "SOL") for s in range(400)] +
                     [(float(M + s), "ETH") for s in (*range(126), *range(190, 400))])
        w = Mundo(monkeypatch, venue, M, 400, ops, lambda t: A_TIEMPO, [M + corte], avisos=False)
        assert w.finales()["ETH", M + 120][0] == seg and w.finales()["BTC", M + 120][0] == 60
        _juzga(w)


def test_3_dos_cortes_en_el_mismo_minuto_con_retraso(monkeypatch):
    ops = [(M + s / 4, a) for s in range(1600) for a in of.ACTIVOS]
    tarde = iter((Tarde(5, M + 60, 1), Tarde(5, M + 60, 9), A_TIEMPO))
    w = Mundo(monkeypatch, "okx_swap", M, 400, ops, lambda t: next(tarde), [M + 140, M + 160])
    # hasta +135; de +141 (1 s en volver) a +155, y de +162 (2 s) en adelante
    assert w.salud["caidas"]["okx_swap"] == 2 and w.oido()[0][1] == M + 135
    assert [w.finales()[a, M + 120][0] for a in of.ACTIVOS] == [pytest.approx(w.verdad("BTC", M + 120), abs=1.3)] * 3
    _juzga(w, 1.5)


# ----------------------------------------------------------------------------------------- 4 · el silencio que esta probado
def test_4_si_la_primera_de_la_conexion_nueva_sigue_a_la_ultima_no_falta_nada(monkeypatch):
    """SOL opera en +100 y en +130; la conexion se corta de +110 a +112. Su id es el siguiente: 60 s. BTC pierde 4: 57."""
    def ops(venue):
        return sorted([(M + s / 2, "BTC") for s in range(800)] + [(float(M + s), "ETH") for s in range(400)] +
                      [(float(M + s), "SOL") for s in range(10, 400, 30)]), venue
    for venue, sol in (("binance_usdm", 60), ("coinbase_spot", 60), ("bybit_spot", 60), ("okx_spot", 60), ("deribit_perp", 60),
                       ("bitget_usdt", 57), ("bybit_linear", 57)):
        w = Mundo(monkeypatch, venue, M, 400, ops(venue)[0], lambda t: A_TIEMPO, [M + 110.2])
        f = w.finales()
        assert f["SOL", M + 60][0] == sol and 57 <= f["BTC", M + 60][0] <= 58 and w.hubo("SOL", M + 60) == 2, venue
        _juzga(w)


@pytest.mark.parametrize(("antes", "nueva", "si"), [
    ("7", "8", True), ("7", "7", True), ("7", "9", False), ("8", "7", False), ("ETH-7", "ETH-8", True), ("ETH-7", "BTC-8", False),
    ("a1b6-b395d60f171a", "a1b6-b395d60f171b", False), ("", "1", False)])
def test_4_los_id_seguidos(antes, nueva, si):
    assert oc._seguidas(antes, nueva) is si


def test_4_una_conexion_que_repite_lo_ultimo_no_deja_hueco():
    """La nueva empieza con una operacion que ya se tenia (Bitget: sus id no son seguidos): las dos se solapan."""
    alm = _almacen()
    for v, primera in (("bitget_usdt", 95), ("bybit_linear", 101)):
        _conexion(alm, v, 0, range(100))
        alm.cierra(v, alm.hasta(v, M + 110))
        _conexion(alm, v, 100, range(primera, 200))
    assert alm.segundos("bitget_usdt", "BTC", M + 60, M + 200) == 60 > alm.segundos("bybit_linear", "BTC", M + 60, M + 200)


def _almacen() -> of.Almacen:
    return of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**12)), M)


def _conexion(alm, venue: str, abre: float, segundos, activos=of.ACTIVOS, tarde: float = 0.0, hora=None) -> None:
    """Lo que hace `escucha` con una conexion que trae una operacion por segundo y activo."""
    alm.abre(venue, M + abre + tarde, M + abre)
    for s in segundos:
        for a in activos:
            op = of.Op(a, int((M + s if hora is None else hora) * 1000), D(100), D(1), D(100), True, f"{a}#{s}")
            alm.anade(venue, [op], M + s + tarde, alm.lee(venue, [op], M + s + tarde))


@pytest.mark.parametrize(("venue", "seg"), [("bybit_linear", 59), ("bitget_usdt", 60)])
def test_4_un_pong_prueba_que_no_habia_nada_mas_que_leer(monkeypatch, venue, seg):
    """Nadie opera desde +99; sus id no son seguidos. El ultimo ping, en +120 (cada 20 s) o en +125 (cada 25), vuelve: mientras la
    conexion siga abierta, hasta un segundo antes de el no habia nada mas que leer, y si vuelven a operar en +140 el minuto queda
    entero. Si se cae en +130 ese pong ya no prueba que el canal sirviera (LR6-R): 39 s, los mismos que sin pongs."""
    ops = [(float(M + s), a) for s in (*range(100), *range(140, 400)) for a in of.ACTIVOS]
    vivos = []

    async def guion(w):
        await asyncio.sleep(129.5)
        vivos.append([w.alm.segundos(venue, a, M + 60, M + 129.5) for a in of.ACTIVOS])

    w = Mundo(monkeypatch, venue, M, 400, ops, lambda t: A_TIEMPO, [], guion)
    assert vivos == [[seg] * 3] and [w.finales()[a, M + 60][0] for a in of.ACTIVOS] == [60] * 3
    w = Mundo(monkeypatch, venue, M, 400, ops, lambda t: A_TIEMPO, [M + 130])
    assert [w.finales()[a, M + 60][0] for a in of.ACTIVOS] == [39] * 3
    _juzga(w)
    monkeypatch.setattr(of, "es_pong", lambda _raw: False)
    w = Mundo(monkeypatch, venue, M, 400, ops, lambda t: A_TIEMPO, [M + 130])
    assert [w.finales()[a, M + 60][0] for a in of.ACTIVOS] == [39] * 3


def test_4_un_pong_que_se_lee_tarde_vale_por_el_ping_y_no_por_la_hora_de_leerlo(monkeypatch):
    """Nadie opera de +80 a +101; en +85 la lectura se atasca 15 s; el pong al ping de +100 se lee en +115 y el corte, medio segundo
    despues, deja en el socket todo lo de +101 en adelante. Con ella abierta lo oido llega a +99, y no a +114; cortada, a +80."""
    ops = [(float(M + s), a) for s in (*range(81), *range(101, 400)) for a in of.ACTIVOS]
    vivos = []

    async def guion(w):
        await asyncio.sleep(115.4)
        vivos.append(w.alm.hasta("bybit_linear", M + 115.4) - M)

    w = Mundo(monkeypatch, "bybit_linear", M, 400, ops, lambda t: Tarde(15, M + 85, 5) if t < M + 60 else A_TIEMPO, [M + 115.5], guion)
    assert vivos == [pytest.approx(99, abs=0.5)]
    assert _juzga(w) == 3 and {w.finales()[a, M + 60][0] for a in of.ACTIVOS} <= {22, 23}


@pytest.mark.parametrize(("primera", "seg"), [(10, 31), (28.999, 31), (29, 31), (29.5, 30), (30, 30)])
def test_4_la_conexion_no_empieza_antes_de_suscribirse(primera, seg):
    """Suscrita en +29 y leida desde +32: lo primero que trae puede ser de antes (hay venues que mandan la ultima operacion), y lo
    que hubo entre ella y la suscripcion no se oyo."""
    alm = _almacen()
    alm.abre("okx_spot", M + 32, M + 29)
    for t in (primera, *range(31, 130)):
        op = of.Op("BTC", int((M + t) * 1000), D(100), D(1), D(100), True, f"x{t}")
        alm.anade("okx_spot", [op], M + max(32, t + 2), alm.lee("okx_spot", [op], M + max(32, t + 2)))
    assert alm.segundos("okx_spot", "BTC", M, M + 131) == seg and alm.segundos("okx_spot", "BTC", M + 60, M + 131) == 60


def test_4_un_pong_tarde_no_prueba_mas_de_lo_que_se_mando_antes_de_el():
    alm = _almacen()
    _conexion(alm, "okx_spot", 0, range(100), tarde=20)              # la de +99 se lee en +119
    alm.pong("okx_spot", -1.0)
    assert alm.hasta("okx_spot", M + 500) == M + 99                  # el ping es de antes de leerla: no dice nada nuevo
    alm.pong("okx_spot", 10.0)
    assert alm.hasta("okx_spot", M + 500) == M + 99 + 10 - oc.CRUCE_S


# ------------------------------------------------------------------------------------ 5 · los otros caminos al mismo mal
@pytest.mark.parametrize("salto", [-300, -90, -2, 90, 300])
@pytest.mark.parametrize("cuando", [100, 170, 185])
def test_5_el_reloj_salta_y_la_conexion_se_corta(monkeypatch, salto, cuando):
    """L53R-N2: el reloj salta en +cuando y la conexion se corta en +170 (vuelve en +171). El corte se declara siempre, en los
    minutos de la bolsa, y ningun minuto dice mas de lo que se oyo."""
    ops = [(M + 300 + s / 2, a) for s in range(1600) for a in of.ACTIVOS]

    async def guion(w):
        await asyncio.sleep(cuando)
        w.reloj.salta(salto)

    w = Mundo(monkeypatch, "binance_usdm", M + 300, 800, ops, lambda t: Tarde(3, M + 400, 1), [M + 470], guion)
    f = {k: v for k, v in w.finales().items() if k[1] >= M + 360}
    for (a, m), (seg, n) in f.items():
        assert seg <= w.verdad(a, m) + 1e-6 and (seg < 60 or n == w.hubo(a, m)), (a, m - M, seg, w.verdad(a, m), n, w.hubo(a, m))
    assert len(f) > 6 and all(f[a, M + 420][0] < 60 and w.base.huecos["binance_usdm", a, M + 420] for a in of.ACTIVOS)


def test_5_una_fecha_loca_no_da_por_oido_lo_que_no_ha_pasado():
    """Una operacion fechada media hora por delante no adelanta la lectura; dos seguidas si: es nuestro reloj el que va detras."""
    alm = _almacen()
    _conexion(alm, "bybit_spot", 0, range(100))
    _conexion(alm, "bybit_spot", 0, [100], ("BTC",), hora=M + 1900)
    assert alm.hasta("bybit_spot", M + 100) == M + 99
    _conexion(alm, "bybit_spot", 0, [101], ("BTC",))
    assert alm.hasta("bybit_spot", M + 101) == M + 101
    for s in (102, 103):
        _conexion(alm, "bybit_spot", 0, [s], ("BTC",), hora=M + 1900 + s)
    assert alm.hasta("bybit_spot", M + 103) == M + 1900 + 102


def test_5_un_retraso_de_mas_de_70_s_con_la_base_atascada(monkeypatch):
    """Se lee 90 s tarde: al vencer el plazo de un minuto (+130) aun faltan operaciones suyas, que ya no se guardan. Si la base
    no contesta hasta mas tarde, la lectura ya va por el minuto siguiente y salia con 60 s."""
    ops = [(M + s / 2, a) for s in range(1400) for a in of.ACTIVOS]
    w = Mundo(monkeypatch, "okx_swap", M, 700, ops, lambda t: Tarde(90, M + 60, 2), atasco=lambda t: M + 240 < t < M + 290)
    f = w.finales()
    assert [f["BTC", M + 60 * k][0] for k in (1, 4, 5)] == [60 if w.verdad("BTC", M + 60) == 60 else f["BTC", M + 60][0], 39, 39]
    _juzga(w)


def test_5_una_parada_con_lecturas_pendientes(monkeypatch):
    """SIGTERM a los 2 s de acabar el minuto leyendo 5 s tarde: el minuto cerrado sale con 57 y declarado, no con 60."""
    ops = [(M + s / 4, a) for s in range(1000) for a in of.ACTIVOS]
    w = Mundo(monkeypatch, "binance_spot", M, 182, ops, lambda t: Tarde(5, M + 60, 1))
    ahora = w.reloj.time()
    w.alm.cierra("binance_spot", w.alm.hasta("binance_spot", ahora))
    asyncio.run(of.vuelca(w.base, None, w.alm, ahora, M, apagando=True))
    assert [w.base.cob["binance_spot", a, M + 120][::2] for a in of.ACTIVOS] == [(56, True)] * 3
    assert w.verdad("BTC", M + 120) == pytest.approx(57, abs=0.1)
    _juzga(w)


# ------------------------------------------------------------------------- 6 · un minuto ya cerrado que resulta mas corto
def test_6_un_activo_que_calla_leyendo_con_retraso_baja_su_minuto_ya_cerrado_una_vez(monkeypatch):
    """ETH deja de llegar en +115 y se lee 40 s tarde: a los SILENCIO_S de callar (+175 de la bolsa, +215 nuestros) su minuto
    se habia cerrado (+190) con 60."""
    ops = sorted([(M + s / 2, a) for s in range(1000) for a in ("BTC", "SOL")] + [(M + s / 2, "ETH") for s in range(231)])
    w = Mundo(monkeypatch, "bybit_linear", M, 480, ops, lambda t: Tarde(40, M + 20, 1))
    assert w.base.rebajas == [("bybit_linear", "ETH", M + 60, 60, 55)]
    assert w.base.cob["bybit_linear", "ETH", M + 60][0] == 55 and w.base.huecos["bybit_linear", "ETH", M + 60] == 1
    assert [w.finales()[a, M + 60 * k][0] for a in ("BTC", "SOL") for k in (1, 2, 3)] == [60] * 6


def test_6_una_conexion_muda_con_pongs_acaba_en_su_ultima_operacion(monkeypatch):
    """Todo calla en +115 leyendo 20 s tarde; los pongs siguen. El minuto se cierra en +190 con 60 y a los SILENCIO_S baja."""
    ops = [(M + s / 2, a) for s in range(231) for a in of.ACTIVOS]
    w = Mundo(monkeypatch, "okx_spot", M, 300, ops, lambda t: Tarde(20, M + 20, 1))
    assert w.salud["caidas"]["okx_spot"] >= 1
    assert w.base.rebajas == [("okx_spot", a, M + 60, 60, 55) for a in of.ACTIVOS]


async def _pg(conn, alm, ahora, inicio):  # noqa: F811
    assert await of.vuelca(_Pool(conn), None, alm, ahora, inicio)


async def _como(conn, venue, activo, minuto):  # noqa: F811
    f = await conn.fetchrow("SELECT segundos, definitivo, operaciones FROM orderflow_cobertura WHERE venue=$1 AND symbol=$2 AND ts=$3",
                            venue, activo, of._ts(minuto))
    g = await conn.fetch("SELECT start_ts, end_ts, evidence_type, detection_reason FROM data_gap WHERE feed='orderflow' AND exchange=$1 "
                         "AND symbol=$2 AND start_ts <= $3 AND end_ts > $3", venue, activo, of._ts(minuto))
    return tuple(f), [(int(x[0].timestamp()), int(x[1].timestamp()), x[2]) for x in g], [x[3] for x in g]


async def test_6_la_rebaja_en_la_base(conn):  # noqa: F811
    """Con Postgres: baja, declara y no repite; un minuto que ya no tiene lo que se le escribio no se toca, ni al alza."""
    alm, v = _almacen(), "bybit_linear"
    _conexion(alm, v, -5, range(-5, 115), tarde=40)
    _conexion(alm, v, 0, range(115, 151), ("BTC", "SOL"), tarde=40)
    await _pg(conn, alm, M + 191, M - 300)
    assert await _como(conn, v, "ETH", M + 60) == ((60, True, 55), [], [])
    _conexion(alm, v, 0, range(151, 176), ("BTC", "SOL"), tarde=40)
    await _pg(conn, alm, M + 215, M - 300)
    fila, hueco, motivo = await _como(conn, v, "ETH", M + 60)
    assert fila == (54, True, 55) and hueco == [(M + 60, M + 120, "disconnect")] and "54 s de 60" in motivo[0]
    assert (await _como(conn, v, "BTC", M + 60))[0] == (60, True, 60)
    escrito = await conn.fetchval("SELECT max(escrito) FROM orderflow_cobertura WHERE symbol='ETH' AND segundos=54")
    await _pg(conn, alm, M + 216, M - 300)
    assert escrito == await conn.fetchval("SELECT max(escrito) FROM orderflow_cobertura WHERE symbol='ETH' AND segundos=54")
    for antes, seg, queda in ((60, 50, 54), (54, 54, 54), (54, 60, 54), (54, 53, 53)):
        hecho = await of.rebaja_minuto(conn, v, "ETH", M + 60, antes, seg, "disconnect", "prueba")
        assert hecho is (queda == 53) and (await _como(conn, v, "ETH", M + 60))[0][0] == queda
    assert await conn.fetchval("SELECT count(*) FROM data_gap WHERE symbol='ETH' AND exchange=$1", v) == 1


async def test_6_un_minuto_declarado_por_cinta_tambien_se_rebaja(conn):  # noqa: F811
    """HAL-2 (LR6-N3): orderflow_tope afirma que el minuto tiene sus 60 s (K04 lo comprueba); al bajarlo, su hueco deja de decirlo."""
    await conn.execute("INSERT INTO orderflow_cobertura(ts,venue,symbol,segundos,operaciones,definitivo) "
                       "VALUES ($1,'okx_swap','BTC',60,9,true)", of._ts(M))
    await of.declara_hueco(conn, "okx_swap", "BTC", M, M + 60, "queue_full",
                           "orderflow: 3 operaciones sin cinta o grande (CINTA_TOPE/GRANDES_TOPE); celdas enteras", of.TOPE)
    assert await of.rebaja_minuto(conn, "okx_swap", "BTC", M, 60, 40, "disconnect", "prueba")
    assert (await _como(conn, "okx_swap", "BTC", M))[0][0] == 40
    assert {f["m"] for f in await conn.fetch("SELECT recovery_metadata->>'method' AS m FROM data_gap WHERE symbol='BTC'")} == {
        "orderflow_sin_cobertura"}


# ----------------------------------------------------------------------------------------- 7 · piezas
def test_7_los_puentes_unen_y_no_suman_dos_veces():
    cob = oc.Cobertura()
    cob.tramos = [[-600.0, 20.0], [25.0, 45.0], [50.0, None]]
    casos = [((), (), 50), ((), [(20, 25)], 55), ((), [(20, 25), (45, 50)], 60), ((), [(15, 30), (19, 50)], 60),
             ([(18, 20)], [(18, 25), (45, 50)], 60), ([(30, 31)], [(20, 25), (45, 50)], 59), ([(18, 20)], [(20, 25)], 53),
             ((), [(200, 300)], 50), ((), [(-90, 0), (60, 90)], 50)]
    for menos, mas, seg in casos:
        assert cob.segundos(0, 600.0, menos, mas) == seg, (menos, mas)


@pytest.mark.parametrize(("raw", "si"), [
    ("pong", True), (b"pong", True), ('{"success":true,"ret_msg":"pong","conn_id":"x","op":"ping"}', True),
    ('{"jsonrpc":"2.0","id":9,"result":{"version":"1.2.26"}}', True), ('{"jsonrpc":"2.0","id":1,"result":[]}', False),
    ('{"success":true,"ret_msg":"subscribe","op":"subscribe"}', False), ("[9]", False)])
def test_7_que_es_un_pong(raw, si):
    assert oc.es_pong(raw) is si


def test_7_la_hora_de_un_ticker():
    raw = json.dumps({"params": {"data": {"timestamp": 1797971095029, "last_price": 1}}})
    assert oc.hora_de_vida(raw) == oc.hora_de_vida(raw.replace(": ", ":")) == 1797971095.029
    assert oc.hora_de_vida('{"params":{}}') is None
