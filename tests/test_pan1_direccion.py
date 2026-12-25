"""PAN-1 · lo que el panel dice de direccion y de salida: barras de sesiones de verdad, un nivel que ya se cruzo no se da
por salida, el funding vota solo por encima de la tasa base y el umbral del sesgo lo dice la ruta.

Las lecturas se piden a las funciones de siempre (structure_detail, trend_matrix, compute_swing_score...), asi que en el
arbol de antes estas pruebas fallan por lo que afirman. Lo que pintan las paginas esta en tests/js/pan1_direccion.test.js.
"""

from __future__ import annotations

import os
import random
import re
from datetime import UTC, date, datetime, time, timedelta

import asyncpg
import pytest

from app import scalp_logic as s
from app.setups import _structure_event

BTC = "BTCUSDT_PERP.A"
FIN = date(2026, 12, 11)  # la ultima sesion de una barra de 3 y de una de 9: sus dias desde 1970 dejan resto 2 y 8


def onda(n: int, deriva: float, sesiones: int, fin: date = FIN) -> list[dict]:
    """Sesiones en diente de sierra de 8 barras de n sesiones, con deriva por barra: maximos y minimos claros."""
    filas = []
    for i in range(sesiones):
        dia = fin - timedelta(days=sesiones - 1 - i)
        x = (dia.toordinal() - 700000) / n
        medio = 1000 + deriva * (x % 1000) + 40 * abs((x % 8) - 4) / 4
        filas.append({"session_date": dia, "price_high": medio + 3, "price_low": medio - 3, "price_close": medio})
    return filas


def al_azar(sesiones: int, semilla: int, fin: date = FIN) -> list[dict]:
    r, precio, filas = random.Random(semilla), 100.0, []
    for i in range(sesiones):
        abre, precio = precio, precio * (1 + r.gauss(0, 0.03))
        filas.append({
            "session_date": fin - timedelta(days=sesiones - 1 - i), "price_close": precio,
            "price_high": max(abre, precio) * (1 + abs(r.gauss(0, 0.02))), "price_low": min(abre, precio) * (1 - abs(r.gauss(0, 0.02))),
        })
    return filas


class Conn:
    """Responde a la lectura de sesiones de structure_detail; las velas van aparte, por el parche de `detalle`."""

    def __init__(self, filas):
        self.filas = filas

    async def fetch(self, sql, _symbol, hasta):
        assert "FROM daily_session_agg" in sql
        return sorted((f for f in self.filas if f["session_date"] <= hasta), key=lambda f: f["session_date"], reverse=True)[:400]


@pytest.fixture
def detalle(monkeypatch):
    async def lee(filas, dia=FIN, velas=()):
        async def _velas(*_a, **_k):
            return list(velas)

        monkeypatch.setattr(s, "_resample_highs_lows", _velas)
        return (await s.structure_detail(Conn(filas), BTC, datetime.combine(dia, time(16), UTC)))["horizons"]

    return lee


def pivotes(h: dict) -> tuple:
    return tuple(h[k] for k in ("state", "last_swing_high", "previous_swing_high", "last_swing_low", "previous_swing_low"))


# ------------------------------------------------------------------------------------------------ 2 · barras de verdad
@pytest.mark.parametrize("n, marco", [(1, "1d"), (3, "3d"), (9, "9d")])
async def test_el_pivote_es_el_maximo_y_el_minimo_de_la_barra_y_no_un_cierre(detalle, n, marco):
    filas = onda(n, 0, 40 * n)
    h = (await detalle(filas))[marco]
    altos, bajos = {round(f["price_high"], 6) for f in filas}, {round(f["price_low"], 6) for f in filas}
    assert h["last_swing_high"]["price"] in altos and h["last_swing_low"]["price"] in bajos
    # y es el mas alto de SU barra: ninguna de las n sesiones que cierran en su fecha lo pasa
    dia = date.fromisoformat(h["last_swing_high"]["timestamp"])
    barra = [f for f in filas if dia - timedelta(days=n) < f["session_date"] <= dia]
    assert len(barra) == n and h["last_swing_high"]["price"] == round(max(f["price_high"] for f in barra), 6)


@pytest.mark.parametrize("n, marco", [(3, "3d"), (9, "9d")])
@pytest.mark.parametrize("semilla", range(4))
async def test_el_nivel_no_se_mueve_porque_pase_un_dia(detalle, n, marco, semilla):
    """Dentro de una barra a medias, los pivotes son los de la ultima acabada: cambian como mucho una vez cada n dias."""
    filas = al_azar(400, semilla, FIN + timedelta(days=n))
    vistos = [pivotes((await detalle(filas, FIN + timedelta(days=i)))[marco]) for i in range(n)]
    assert all(v == vistos[0] for v in vistos), f"{marco} cambia dentro de la misma barra"


async def test_la_barra_a_medias_no_cuenta_y_el_cierre_si_es_el_ultimo(detalle):
    filas = al_azar(400, 7)
    antes = (await detalle(filas))["9d"]
    dentro = [*filas, {"session_date": FIN + timedelta(days=1), "price_high": 1e6, "price_low": 1.0, "price_close": 500.0}]
    ahora = (await detalle(dentro, FIN + timedelta(days=1)))["9d"]
    assert pivotes(ahora) == pivotes(antes), "la barra a medias entra en los pivotes"
    assert ahora["close"] == 500.0


@pytest.mark.parametrize("como", ["falta", "sin maximo"])
async def test_una_sesion_que_falta_rompe_su_barra_y_corta_la_serie(detalle, como):
    filas = onda(1, 0, 60)
    hueco = FIN - timedelta(days=25)
    rotas = [f for f in filas if f["session_date"] != hueco]
    if como == "sin maximo":
        rotas.append(next(f for f in filas if f["session_date"] == hueco) | {"price_high": None})
    h = (await detalle(rotas))["1d"]
    fechas = [h[k]["timestamp"] for k in ("last_swing_high", "previous_swing_high", "last_swing_low", "previous_swing_low")]
    assert min(fechas) > str(hueco)
    assert h["swing_count"]["highs"] < (await detalle(filas))["1d"]["swing_count"]["highs"]
    assert h["state"] == "mixed", "con el hueco lejos, lo reciente se sigue leyendo"


async def test_con_la_ultima_sesion_sin_escribir_vale_la_barra_anterior(detalle):
    """Tarde: entre el cierre y la pasada de daily la fila aun no esta. La serie no se corta por eso."""
    filas = al_azar(400, 3)
    tarde = (await detalle(filas[:-1]))["9d"]
    previa = (await detalle(filas[:-9], FIN - timedelta(days=9)))["9d"]
    assert pivotes(tarde) == pivotes(previa) and tarde["state"] is not None


def test_las_barras_repetidas_desordenadas_y_en_el_borde():
    from app.direccion import barras_de_sesiones as barras

    filas = al_azar(90, 5)
    buenas = barras(filas, 9)
    assert [b["dia"] for b in buenas] == [FIN - timedelta(days=9 * k) for k in range(9, -1, -1)]
    revueltas = filas + filas[:20]
    random.Random(1).shuffle(revueltas)
    assert barras(revueltas, 9) == buenas
    assert (FIN - date(1970, 1, 1)).days % 9 == 8 and (FIN - date(1970, 1, 1)).days % 3 == 2
    # el borde: con 8 de 9 no hay barra, con 9 si, con 10 la decima no cuenta
    assert [len(barras(filas[-9 + k:], 9)) for k in (1, 0)] == [0, 1]
    assert barras([*filas[-9:], filas[-1] | {"session_date": FIN + timedelta(days=1)}], 9) == buenas[-1:]
    assert barras([], 3) == []
    # tres barras de 3 caben justas en una de 9: mismo maximo, minimo y cierre
    de_tres = barras(filas, 3)[-3:]
    assert (max(b["high"] for b in de_tres), min(b["low"] for b in de_tres), de_tres[-1]["close"]) == tuple(
        buenas[-1][k] for k in ("high", "low", "close"))
    # la ultima barra acabada y con un hueco no se salta: la serie empieza de nuevo
    assert barras([f for f in filas if f["session_date"] != FIN - timedelta(days=4)], 9) == []


# --------------------------------------------------------------------------- 1 y 2 · la invalidacion que ya se cruzo
@pytest.mark.parametrize("deriva, estado, fuera", [(6, "HH_HL", -1), (-6, "LH_LL", 1)])
async def test_un_nivel_que_el_cierre_ya_paso_no_se_sirve_como_invalidacion(detalle, deriva, estado, fuera):
    filas = onda(1, deriva, 60)
    sano = (await detalle(filas))["1d"]
    assert sano["state"] == estado and sano["invalidation_level"] == sano["choch_level"]
    nivel = sano["choch_level"]
    for pasos, servido in ((-1, nivel), (0, nivel), (1, None)):  # un centimo antes, justo en el nivel, un centimo despues
        cierre = nivel + fuera * pasos * 0.01
        h = (await detalle([*filas[:-1], filas[-1] | {"price_close": cierre}]))["1d"]
        assert (h["state"], h["choch_level"], h["close"]) == (estado, nivel, cierre)
        assert h["invalidation_level"] == servido, f"cierre {cierre} contra {nivel}"
        assert (h["distance_to_invalidation_pct"] is None) == (servido is None)
        # el evento de los setups sigue saliendo: es el cruce de ese mismo numero
        assert _structure_event(h) == ((None, None) if pasos < 1 else ("CHoCH", "bajista" if estado == "HH_HL" else "alcista"))


async def test_la_misma_regla_en_los_marcos_de_velas(detalle):
    """El grafico dibuja la de 4 h: con el cierre de la ultima vela al otro lado, tampoco se sirve."""
    velas = [{"bucket": datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=i), "high": f["price_high"], "low": f["price_low"],
              "close": f["price_close"], "src_last_ts": None, "src_complete": True} for i, f in enumerate(onda(1, 6, 60))]
    sano = (await detalle([], velas=velas))["4h"]
    assert sano["state"] == "HH_HL" and sano["invalidation_level"] == sano["choch_level"]
    roto = (await detalle([], velas=[*velas[:-1], velas[-1] | {"close": sano["choch_level"] - 0.01}]))["4h"]
    assert (roto["state"], roto["choch_level"], roto["invalidation_level"]) == ("HH_HL", sano["choch_level"], None)


def test_la_mesa_dice_por_que_no_hay_nivel():
    from app.ai_context import campo_mesa
    from app.direccion import con_motivo_del_nivel

    def campo(**det):
        hz = {"9d": {"state": None, "choch_level": None, "close": None, "invalidation_level": None} | det}
        return con_motivo_del_nivel(campo_mesa(hz, "9d.invalidation_level", "k"), "9d", hz)

    rota = campo(state="HH_HL", choch_level=75729.1, close=48000.0)
    assert (rota["value"], rota["status"]) == (None, "nulo")
    assert rota["motivo"] == "la estructura alcista de 9d ya está rota: el último cierre, 48,000.00, está bajo 75,729.10"
    assert "bajista de 9d ya está rota" in campo(state="LH_LL", choch_level=10.0, close=11.0)["motivo"]
    assert campo(state="mixed", choch_level=10.0, close=11.0)["motivo"] == "la estructura de 9d es mixta: no hay lado que invalidar"
    assert campo()["motivo"] == "sin barras de 9d para medir la estructura"
    assert campo(state="HH_HL", choch_level=10.0, close=11.0, invalidation_level=10.0) == {"source_key": "k", "value": 10.0, "status": "ok"}
    assert con_motivo_del_nivel(campo_mesa({}, "9d.invalidation_level", "k"), "9d", {})["status"] == "ausente"


# ------------------------------------------------------------------------------------------------ 4 · el voto del funding
def voto(percentil, tasa):
    r = s.compute_swing_score({"macro_context": {"metrics": [{"key": "fr_avg", "percentile": percentil, "value": tasa}]}})
    c = next(c for c in r["components"] if c["name"].startswith("Funding"))
    return c["contribution"], c["direction"], c["status"], c["why"]


@pytest.mark.parametrize("tasa", [0.0099, 0.0084, 0.0083, 0.009999, 0.01, 0.010000000000000002, 0.0, -0.002])
def test_en_lo_alto_de_su_historia_pero_sin_pasar_de_la_tasa_base_no_vota(tasa):
    aporte, lado, estado, texto = voto(96.0, tasa)
    assert (aporte, lado, estado) == (0.0, "neutral", "neutral"), texto
    assert "no pasa de la tasa base" in texto and "amontonad" not in texto


def test_por_encima_de_la_tasa_base_y_en_lo_alto_vota_short_como_antes():
    for percentil, tasa in ((80, 0.010001), (96, 0.03)):
        aporte, lado, estado, texto = voto(percentil, tasa)
        assert (aporte, lado, estado) == (-15.0, "short", "signal") and "longs amontonados" in texto
    assert voto(79.9, 0.03)[:3] == (0.0, "neutral", "neutral"), "el umbral del percentil no cambia"


def test_negativo_se_dice_solo_de_un_numero_negativo():
    for percentil, tasa in ((20, 0.002), (3, 0.0)):
        aporte, lado, estado, texto = voto(percentil, tasa)
        assert (aporte, lado, estado) == (15.0, "long", "signal"), "peso y umbral del otro lado no cambian"
        assert "sin ser negativo" in texto and "shorts pagan" not in texto
    assert "negativo, los shorts pagan" in voto(3, -0.004)[3] and "-0.004 %" in voto(3, -0.004)[3]
    assert voto(20.1, -0.004)[:3] == (0.0, "neutral", "neutral")


@pytest.mark.parametrize("percentil, tasa", [(None, None), (96.0, None), (None, 0.03), (96.0, float("nan"))])
def test_sin_la_tasa_o_sin_su_percentil_no_hay_voto(percentil, tasa):
    assert voto(percentil, tasa)[:3] == (None, None, "unavailable")


def test_quien_paga_ahora_no_es_un_sesgo_por_debajo_de_la_tasa_base():
    from app.direccion import lectura_funding as lee

    assert lee(0.010001, 0.01) == "longs pagan (sesgo largo apalancado)"
    assert {lee(t, 0.01) for t in (0.01, 0.000001)} == {"longs pagan la tasa base (0.01 %) o menos: sin sesgo"}
    assert (lee(0.0, 0.0), lee(-0.000001, 0.0)) == ("neutro", "shorts pagan (sesgo corto)")
    assert lee(None, 0.01) is None and lee(0.02, None) is None


def test_el_percentil_se_escribe_como_se_compara():
    assert "percentil 79.9 de" in voto(79.9, 0.03)[3], "«percentil 80, en su zona normal» se contradice con el umbral"
    assert "percentil 80 de" in voto(80.0, 0.03)[3]


# ----------------------------------------------------------------------- auditoria · una estructura rota no vota (PAN1-N2)
def marco(estado, nivel=100.0, cierre=100.0):
    return {"state": estado, "choch_level": nivel, "close": cierre, "invalidation_level": None}


def componente(**marcos):
    horizontes = {k.removeprefix("m"): v for k, v in marcos.items()}
    r = s.compute_swing_score({"structure_detail": {"horizons": horizontes}})
    return next(c for c in r["components"] if c["name"] == "Estructura 1d/3d")


@pytest.mark.parametrize("estado, dentro, fuera, lado", [("HH_HL", 100.01, 99.99, 1), ("LH_LL", 99.99, 100.01, -1)])
def test_una_estructura_rota_no_vota_y_el_componente_lo_dice(estado, dentro, fuera, lado):
    otra = marco("LH_LL" if lado > 0 else "HH_HL", 100.0, 90.0 if lado > 0 else 110.0)  # la del otro lado, entera
    for cierre in (dentro, 100.0):  # dentro o justo en el nivel: vota
        c = componente(m1d=marco(estado, cierre=cierre), m3d=otra)
        assert (c["contribution"], c["status"]) == (0.0, "conflict") and "rota" not in c["why"]
    c = componente(m1d=marco(estado, cierre=fuera), m3d=otra)
    assert (c["contribution"], c["status"]) == (-12.5 * lado, "signal"), "vota la otra, con SU mitad del peso y no con todo"
    assert c["why"].startswith("1d rota, no vota: la estructura ") and f"{fuera:,.2f}" in c["why"] and "100.00" in c["why"]
    c = componente(m1d=marco("mixed"), m3d=marco(estado, cierre=fuera))
    assert (c["contribution"], c["status"]) == (0.0, "neutral") and c["why"].startswith("3d rota, no vota: ")
    c = componente(m1d=marco(estado, cierre=fuera), m3d=marco(estado, cierre=fuera))
    assert (c["contribution"], c["status"]) == (0.0, "neutral") and c["why"].startswith("1d y 3d rotas, no votan: ")


def test_sin_nivel_sin_cierre_o_sin_medir_no_se_dice_rota():
    assert componente(m1d={"state": "LH_LL"})["contribution"] == -25.0
    assert componente(m1d=marco("LH_LL", nivel=None, cierre=5.0), m3d=marco("LH_LL", cierre=None))["contribution"] == -25.0
    c = componente(m1d={"state": None}, m3d=None)
    assert (c["contribution"], c["status"]) == (None, "unavailable") and "rota" not in c["why"]


# ------------------------------------------------------------------ auditoria · el ancla es una eleccion y se dice (PAN1-N9)
def test_el_reparto_por_ancla_dice_que_sale_en_cada_uno_y_el_primero_es_el_que_se_sirve():
    from app.direccion import barras_de_sesiones, reparto_por_ancla

    distintos = 0
    for semilla in range(12):
        filas = al_azar(200, semilla)
        dias = {f["session_date"].toordinal(): f for f in filas}
        for n in (3, 9):
            estados = []
            for ancla in range(n):  # las barras, contadas aqui a mano: empiezan en un dia que deja resto `ancla`
                hechas = [[dias[d + i] for i in range(n)] for d in sorted(dias) if d % n == ancla and all(d + i in dias for i in range(n))]
                barras = barras_de_sesiones(filas, n, ancla)
                assert [(b["high"], b["low"], b["close"]) for b in barras] == [
                    (max(f["price_high"] for f in g), min(f["price_low"] for f in g), g[-1]["price_close"]) for g in hechas]
                estados.append(s._estructura_de_barras(barras)["state"] or "sin dato")
            frase = reparto_por_ancla(filas, n, s._estructura_de_barras)
            partes = re.findall(r"(HH_HL|LH_LL|mixed|sin dato) (\d+) de (\d+)", frase)
            assert frase.startswith(f"Reparto de {n}d ") and frase.endswith(".") and frase.count(".") == 1
            assert {e: int(c) for e, c, _ in partes} == {e: estados.count(e) for e in estados}
            assert partes[0][0] == estados[0] and {int(t) for *_, t in partes} == {n}
            distintos += len(partes) > 1
    assert distintos > 5, "sin repartos que discrepen esta prueba no mira nada"
    assert reparto_por_ancla([], 3, s._estructura_de_barras) == "Reparto de 3d segun la sesion en que empiecen sus barras: sin dato 3 de 3."


async def test_la_ruta_dice_el_reparto_de_3d_y_de_9d(monkeypatch):
    async def _velas(*_a, **_k):
        return []

    monkeypatch.setattr(s, "_resample_highs_lows", _velas)
    r = await s.structure_detail(Conn(al_azar(200, 3)), BTC, datetime.combine(FIN, time(16), UTC))
    dicho = dict(re.findall(r"Reparto de (\d)d [^:]*: (.+?) \d+ de ", r["closed_bar_rule"]))
    assert dicho == {"3": r["horizons"]["3d"]["state"], "9": r["horizons"]["9d"]["state"] or "sin dato"}
    assert "Reparto" not in r["state_method"], "el bot distingue la regla por ese texto: no puede cambiar de un dia a otro"


# ------------------------------------------------------------ auditoria · el bot no llama giro a un cambio de regla (PAN1-N8)
def lectura(metodo, **sesgos):
    hz = {h.removeprefix("m"): {"group": "long", "bias": b, "structure": "HH_HL" if b == "alcista" else "LH_LL", "close": 1.0}
          for h, b in sesgos.items()}
    return [{"symbol": BTC, "structure_horizons": hz, "structure_detail": {"state_method": metodo}}]


def test_la_primera_lectura_con_otra_regla_se_apunta_y_no_se_compara():
    from app.bot import estructura as est

    u = est.Umbrales()

    def lee(estado, filas):
        texto = est.construye("t", filas, estado, u, 0.0)
        est.registra(filas, estado)
        return texto

    # lo que hay guardado en produccion: los sesgos de la regla de antes, sin decir cual era
    estado = est.nuevo() | {"kv": {f"struct:{BTC}:{h}": b for h, b in (("1d", "alcista"), ("3d", "alcista"), ("9d", "alcista"))}}
    assert lee(estado, lectura("nueva", m1d="bajista", m3d=None, m9d="alcista")) is None, "cambio la regla, no el mercado"
    assert lee(estado, lectura("nueva", m1d="bajista", m3d="bajista", m9d="alcista")) is None, "el 3d alcista era de la otra regla"
    giro = lee(estado, lectura("nueva", m1d="alcista", m3d="bajista", m9d="alcista"))
    assert giro and "estructura 1d" in giro and giro.count("estructura") == 1, "el giro siguiente es de verdad y se avisa"
    estado = est.restaura(estado)
    assert estado and "estructura 3d" in lee(estado, lectura("nueva", m3d="alcista")), "la regla se guarda con el estado"
    assert lee(estado, lectura("otra", m3d="bajista")) is None


def test_sin_decir_la_regla_se_compara_como_siempre():
    from app.bot import estructura as est

    for metodo in (None, "", 5):
        estado = est.nuevo() | {"kv": {f"struct:{BTC}:1d": "alcista"}}
        filas = lectura(metodo, m1d="bajista")
        assert "estructura 1d" in est.construye("t", filas, estado, est.Umbrales(), 0.0)
        est.registra(filas, estado)
        assert estado["kv"] == {f"struct:{BTC}:1d": "bajista"}


# ------------------------------------------------------------------- auditoria · el texto del funding en las zonas (PAN1-N3)
def test_las_zonas_no_llaman_negativo_ni_amontonado_a_un_percentil():
    from app.zones import _narrative

    for percentil, lado in ((20, "bajo para su propia historia"), (80, "alto para su propia historia")):
        texto = " ".join(_narrative("acumulacion", "firme", {}, None, None, percentil))
        assert lado in texto and f"percentil {percentil}" in texto
        assert not re.search("pagaban|amontonad|rebote", texto), "el percentil no dice ni el signo ni si pasa de la tasa base"
    assert "funding" not in " ".join(_narrative("acumulacion", "firme", {}, None, None, 50))


# ---------------------------------------------------------------------------------------- 1 · el umbral que dice la ruta
def test_la_nota_lleva_el_umbral_que_decide(monkeypatch):
    def corre(estado, funding):
        return s.compute_swing_score({
            "structure_detail": {"horizons": {"1d": {"state": estado}}},
            "macro_context": {"metrics": [{"key": "fr_avg", "percentile": 90, "value": funding}]},
        })

    r = corre("LH_LL", 0.005)
    dicho = re.search(r"SHORT por debajo de -(\d+)", r["note"])
    assert (r["score"], r["bias"]) == (-25.0, "SHORT") and dicho and float(dicho[1]) == 15
    assert corre("mixed", 0.02)["score"] == -15.0 and corre("mixed", 0.02)["bias"] == "NEUTRAL", "justo en el umbral no toma lado"
    monkeypatch.setattr(s, "UMBRAL_SESGO", 30)
    r = corre("LH_LL", 0.005)
    assert r["bias"] == "NEUTRAL" and "SHORT por debajo de -30" in r["note"], "la nota y la decision salen de la misma constante"


# ----------------------------------------------------------- todas las lecturas de sesiones, con la base de verdad
@pytest.fixture
async def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is not configured")
    c = await asyncpg.connect(dsn)
    tx = c.transaction()
    await tx.start()
    try:
        yield c
    finally:
        await tx.rollback()
        await c.close()


async def test_las_cuatro_lecturas_ven_las_mismas_barras(conn, monkeypatch):
    """1d: el cierre baja por escalones mientras maximos y minimos suben. Con cierres la estructura era LH/LL o mixta; con el
    maximo y el minimo de la sesion es HH/HL, y lo dicen igual structure_detail, el panel (trend_matrix), la capa macro
    (market_structure) y el voto del balance de fondo."""
    corte = datetime.combine(FIN, time(16), UTC)
    await conn.execute("DELETE FROM daily_session_agg WHERE symbol=$1", BTC)
    filas = onda(1, 6, 45)
    contra = onda(1, -6, 45)
    centro = filas[-1]["price_close"]
    await conn.executemany(
        "INSERT INTO daily_session_agg (session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close,price_high,price_low)"
        " VALUES ($1,$2,0,0,0,$3,$3,$4,$5)",
        [(f["session_date"], BTC, c["price_close"] - contra[-1]["price_close"] + centro, f["price_high"], f["price_low"])
         for f, c in zip(filas, contra, strict=True)])
    detalle = (await s.structure_detail(conn, BTC, corte))["horizons"]
    assert detalle["1d"]["state"] == "HH_HL"
    assert (await s.trend_matrix(conn, BTC, corte))["timeframes"]["1d"]["structure"] == "HH_HL"
    macro = next(c for c in (await s.market_structure(conn, BTC, corte))["layers"] if c["layer"] == "macro")
    assert macro["price_structure"] == "HH/HL"
    assert (await s.horizon_structure(conn, BTC, corte))["1d"]["bias"] == "alcista"
    voto_1d = next(c for c in (await s.swing_score(conn, BTC, corte))["components"] if c["name"] == "Estructura 1d/3d")
    assert (voto_1d["direction"], voto_1d["contribution"]) == ("long", 25.0)


async def test_trend_matrix_3d_no_cambia_dentro_de_la_barra(conn):
    await conn.execute("DELETE FROM daily_session_agg WHERE symbol=$1", BTC)
    await conn.executemany(
        "INSERT INTO daily_session_agg (session_date,symbol,cvd_spot_usd,cvd_fut_usd,inst_delta_usd,price_open,price_close,price_high,price_low)"
        " VALUES ($1,$2,0,0,0,$3,$3,$4,$5)",
        [(f["session_date"], BTC, f["price_close"], f["price_high"], f["price_low"]) for f in al_azar(150, 11, FIN + timedelta(days=30))])
    for barra in range(8):
        dias = [FIN + timedelta(days=3 * barra + i) for i in range(3)]
        vistos = {(await s.trend_matrix(conn, BTC, datetime.combine(d, time(16), UTC)))["timeframes"]["3d"]["structure"] for d in dias}
        assert len(vistos) == 1, f"barra que cierra el {dias[0]}: {vistos}"


# ------------------------------------------------------------------------------------------------ la version del veredicto
def test_la_regla_nueva_lleva_version_nueva_y_las_viejas_se_siguen_viendo():
    from app import daily_agg as d

    assert d.DAILY_VERDICT_LOGIC_VERSION == "daily-verdict-v6"
    assert d.versiones_de_veredicto() == ["daily-verdict-v6", "daily-verdict-v5", "daily-verdict-v4"]
    assert d.versiones_de_veredicto("daily-verdict-v5") == ["daily-verdict-v5"]
    assert d.DAILY_VERDICT_OUTCOME_LOGIC_VERSIONS == ("daily-verdict-v4", "daily-verdict-v5", "daily-verdict-v6")
