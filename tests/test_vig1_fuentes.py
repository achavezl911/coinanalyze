"""VIG-1: una fuente informativa (orderflow, libro, derivados*) que lleva 30 o 60 min sin una lectura buena (entera; una
parte, 180: tests/test_vig1r_umbrales.py) se le dice al dueno, una vez, y otra al volver; /estado y el parte dicen desde cuando, no la edad del latido.

Los dias simulados pasan por el nucleo entero (leer las filas -> estado -> avisos) con las filas en memoria; el SQL de
verdad, contra Postgres, mas abajo."""

from __future__ import annotations

import json
import os
import pathlib
import subprocess
from datetime import UTC, datetime, timedelta

import asyncpg
import httpx
import pytest

from app.bot import informativas as inf
from app.bot import servicio as sv
from app.bot import vigia

T0 = datetime(2026, 12, 22, 6, 0, tzinfo=UTC)  # 00:00 en CDMX
MIN = timedelta(minutes=1)
ACTIVOS = ("BTC", "ETH", "SOL")
CINTA = [f"orderflow {v} {a}" for v in ("binance_usdm", "bybit_linear", "deribit_perp") for a in ACTIVOS]
LIBRO = [f"libro {v} {a}" for v in ("binance_usdm", "bybit_linear", "deribit_perp") for a in ACTIVOS]
PERP = [f"derivados {v} {a}" for v in ("binance_usdm", "bybit_linear") for a in ACTIVOS]
TRIM = ["derivados:trimestrales binance_usdm BTCUSDT_270326", "derivados:trimestrales bybit_inverse BTCUSDH27"]
TODAS = CINTA + LIBRO + PERP + TRIM
FUNDING = "derivados:funding"
POR_FUENTE = {"orderflow": CINTA[3:6], "libro": LIBRO[3:6], "derivados": PERP[3:], "derivados:trimestrales": TRIM[1:],
              FUNDING: [FUNDING]}


def leyenda(cortes: dict, s: str, t: datetime) -> bool:
    return any(a <= t < b for a, b in cortes.get(s, ()))


class Mundo:
    """Las fuentes de mentira: cada serie da una lectura buena por minuto menos en sus cortes [a, b). El latido, siempre vivo."""

    def __init__(self, cortes: dict | None = None, series=TODAS, inicio: datetime = T0 - timedelta(hours=3)) -> None:
        self.cortes, self.retraso, self.existen, self.inicio = cortes or {}, 2 * MIN, series, inicio
        self.sin_leer: dict = {}
        self.latido_ok = datetime.min.replace(tzinfo=UTC)

    def lee(self, ahora: datetime, desde: dict) -> dict:
        series = {}
        for s in self.existen:
            servicio = s.split(" ")[0]
            if servicio in self.sin_leer:
                continue
            minuto = servicio in ("orderflow", "libro")
            t = max(desde[servicio], self.inicio).replace(second=0, microsecond=0)
            tope = ahora - (self.retraso if minuto else timedelta(0))
            buenos = []
            while t <= tope:
                if not leyenda(self.cortes, s, t):
                    buenos.append(t)
                t += MIN
            if not buenos:
                continue
            ancho = MIN if minuto else timedelta(0)
            huecos = [(a + ancho, b) for a, b in zip(buenos, buenos[1:], strict=False) if b - a - ancho >= inf.SIN_LECTURA]
            series[s] = {"primera": buenos[0], "ultima": min(buenos[-1] + ancho, ahora), "huecos": huecos}
        latidos = {"orderflow": (True, ahora), "libro": (True, ahora), "derivados": (True, ahora),
                   FUNDING: (not leyenda(self.cortes, FUNDING, ahora), ahora)}
        return {"series": series, "latidos": latidos, "filas": [s for s in inf.FUENTES_SQL if s not in self.sin_leer],
                "sin_leer": dict(self.sin_leer)}


class Vigia:
    """El nucleo pasada a pasada, con su estado por JSON (como estado.json) y un Telegram que puede fallar."""

    def __init__(self, mundo: Mundo, desfase: int = 0) -> None:
        self.mundo, self.desfase, self.previo, self.enviados = mundo, desfase, {}, []
        self.llega = True

    def pasada(self, ahora: datetime, tapados=(), despliegue=None, apagon=None, base=True) -> None:
        m = vigia._memoria(json.loads(json.dumps(self.previo)))
        lectura = self.mundo.lee(ahora, vigia.desde_fuentes(ahora, m)) if base else None
        m = vigia.sigue_fuentes(ahora, m, lectura, set(tapados), despliegue, apagon)
        for texto, si_llega in vigia.avisos_fuentes(ahora, m):
            if not self.llega:
                break
            self.enviados.append((ahora, texto))
            m = si_llega
        self.previo = vigia._guarda(m)

    def corre(self, horas: float, desde: datetime = T0, **kw) -> list[str]:
        t = desde + timedelta(minutes=self.desfase, seconds=30)
        while t <= desde + timedelta(hours=horas):
            self.pasada(t, **{k: v(t) if callable(v) else v for k, v in kw.items()})
            t += vigia.PASADA
        return [x for _, x in self.enviados]


def corte(series, minutos: float, a: datetime = T0 + timedelta(hours=8)) -> dict:
    return {s: [(a, a + timedelta(minutes=minutos))] for s in series}


# ---------------------------------------------------------------------------------------------- el dia simulado
@pytest.mark.parametrize("desfase", range(5))
@pytest.mark.parametrize("fuente", list(POR_FUENTE))
def test_un_dia_por_fuente_con_sus_cortes(fuente, desfase):
    """La fuente ENTERA: 5, 29, 31, 59, 61 min y 26 h, en las cinco fases del timer: justo los que pasan de 30 (cinta y libro) o de 60."""
    for minutos in (5, 29, 30, 31, 59, 60, 61, 26 * 60):
        if fuente == FUNDING and minutos in (59, 60, 61):
            continue  # por su latido la resolucion es la de la pasada: su prueba, abajo
        if minutos == 26 * 60 and desfase:
            continue  # un dia entero, en una fase
        existen = [x for x in (*POR_FUENTE[fuente], *(y for y in (CINTA[0], PERP[0]) if y.split(' ')[0] != fuente)) if x != FUNDING]
        desde = 0 if minutos == 26 * 60 else 7
        e = Vigia(Mundo(corte(POR_FUENTE[fuente], minutos), existen), desfase).corre(
            8 - desde + minutos / 60 + 1.5, desde=T0 + timedelta(hours=desde))
        toca = minutos >= (30 if fuente in ("orderflow", "libro") else 60)
        if fuente == "derivados" and minutos == 60:
            toca = True  # la ultima muestra, un minuto antes del corte: 61 min entre lecturas
        if fuente.startswith("derivados") and minutos == 59:
            toca = True  # idem: 60 justos
        alertas = [x for x in e if "ALERTA" in x or "cayeron y ya han vuelto" in x]
        vueltas = [x for x in e if "de vuelta" in x or "cayeron y ya han vuelto" in x]
        assert (len(alertas), len(vueltas)) == ((1, 1) if toca else (0, 0)), (fuente, minutos, desfase, e)
        assert len(e) <= 2
        if toca:
            assert fuente in alertas[0] and "(CDMX)" in alertas[0]


def test_el_aviso_sale_en_la_primera_pasada_y_dice_cuanto_duro():
    v = Vigia(Mundo(corte(POR_FUENTE["libro"], 26 * 60)))
    v.corre(36)
    (cuando, alerta), (vuelta, texto) = v.enviados
    assert cuando == T0 + timedelta(hours=11, minutes=5, seconds=30)
    assert "- libro bybit_linear: sin lectura buena desde las 08:00 (CDMX), hace 3 h 5 min" in alerta
    assert vuelta - (T0 + timedelta(hours=34)) <= timedelta(minutes=8)
    assert "- libro bybit_linear: 26 h 0 min sin lectura buena, de las 08:00 (CDMX) del 2026-12-22 a las 10:00 (CDMX)" in texto


def test_borde_exacto_de_cada_umbral():
    """Lo que sigue callado, entero: la cinta y el libro, 30 min y los 3 que tarda en escribirse un minuto."""
    for s, n in ((LIBRO[0], 33), (CINTA[0], 33), (PERP[0], 60), (TRIM[0], 60), (FUNDING, 60)):
        t = T0 + timedelta(hours=1)
        for falta, sale in ((timedelta(microseconds=1), False), (timedelta(0), True)):
            m = vigia._memoria({"ultimas": {s: t.isoformat()}, "leidos": {"latidos": t.isoformat()}})
            lectura = {"series": {}, "latidos": {FUNDING: (False, t)}, "filas": list(inf.FUENTES_SQL), "sin_leer": {}}
            m = vigia.sigue_fuentes(t + timedelta(minutes=n) - falta, m, lectura, set())
            assert bool(m["caidas"]) is sale, (s, falta)


@pytest.mark.parametrize("desfase", range(5))
def test_tres_fuentes_a_la_vez_son_un_aviso(desfase):
    """Una bolsa en tres fuentes: pasan sus 180 min en pasadas distintas, pero cayeron juntas: un aviso y una vuelta."""
    e = Vigia(Mundo(corte(CINTA[3:6] + LIBRO[3:6] + PERP[3:], 200)), desfase).corre(14)
    assert len(e) == 2 and "ALERTA" in e[0] and "de vuelta" in e[1], e
    for s in ("orderflow bybit_linear", "libro bybit_linear", "derivados bybit_linear"):
        assert s in e[0] and s in e[1]
    e = Vigia(Mundo(corte(CINTA[3:6] + LIBRO[3:6] + PERP[3:], 181)), desfase).corre(14)
    assert len([x for x in e if "ALERTA" in x or "ya han vuelto" in x]) == 1


def test_dos_caidas_separadas_son_dos():
    a = T0 + timedelta(hours=8)
    e = Vigia(Mundo(corte(LIBRO[3:6], 300, a) | corte(CINTA[6:9], 300, a + timedelta(hours=1)))).corre(16)
    assert [x.split(" · ")[1].split("\n")[0] for x in e] == ["ALERTA", "ALERTA", "de vuelta", "de vuelta"]


def test_vuelve_una_parte_y_se_dice_lo_que_sigue():
    a = T0 + timedelta(hours=8)
    e = Vigia(Mundo(corte(LIBRO[3:5], 240, a) | corte(LIBRO[5:6], 600, a))).corre(20)
    assert len(e) == 3 and "libro bybit_linear (BTC, ETH): 1" not in e[0]
    assert "libro bybit_linear (BTC, ETH): 4 h 0 min" in e[1] and "siguen sin lectura: libro bybit_linear (SOL)" in e[1]
    assert "libro bybit_linear (SOL): 10 h 0 min" in e[2]


def test_repetida_cada_caida_su_aviso():
    a = T0 + timedelta(hours=2)
    cortes = {s: [(a + timedelta(hours=3 * i), a + timedelta(hours=3 * i, minutes=40)) for i in range(4)] for s in LIBRO}
    e = Vigia(Mundo(cortes)).corre(14)
    assert sum("ALERTA" in x for x in e) == 4 and sum("de vuelta" in x for x in e) == 4


def test_noche_tranquila_cero_avisos():
    assert Vigia(Mundo()).corre(24) == []


# ---------------------------------------------------------------------------------------------- reinicios y fallos
def test_cinco_reinicios_en_mitad_de_la_caida():
    """Cada pasada ya es un proceso nuevo; ademas se para 5 veces unos minutos, y una de ellas cruza la vuelta."""
    v = Vigia(Mundo(corte(LIBRO, 180)))
    paradas = [(T0 + timedelta(hours=8, minutes=m), 14) for m in (20, 60, 100, 140, 172)]
    t = T0 + timedelta(seconds=30)
    while t < T0 + timedelta(hours=14):
        if not any(a <= t < a + timedelta(minutes=n) for a, n in paradas):
            v.pasada(t)
        t += vigia.PASADA
    assert ["ALERTA" in x for _, x in v.enviados] == [True, False] and "3 h" not in v.enviados[0][1]
    assert "180 min" in v.enviados[1][1] or "3 h 0 min" in v.enviados[1][1]


def test_la_caida_entera_con_el_vigia_parado_se_dice_al_volver():
    v = Vigia(Mundo(corte(LIBRO, 45)))
    v.corre(8)
    v.corre(2, desde=T0 + timedelta(hours=9))
    assert len(v.enviados) == 1 and "ya han vuelto" in v.enviados[0][1] and "45 min" in v.enviados[0][1]


def test_telegram_caido_ni_pierde_ni_repite():
    v = Vigia(Mundo(corte(LIBRO, 60)))
    v.llega = False
    v.corre(14)  # la caida y la vuelta enteras, sin canal, y seis horas mas
    assert not v.enviados and len(v.previo["caidas"]) == 1
    v.llega = True
    v.corre(1, desde=T0 + timedelta(hours=14))
    assert len(v.enviados) == 1 and "60 min sin lectura buena" in v.enviados[0][1]


def test_estado_corrupto_no_tumba():
    for basura in (None, [], {"ultimas": 3, "caidas": [1, {"series": 2}]}, {"ultimas": {"libro x BTC": "ayer"}}):
        m = vigia._memoria(basura)
        assert m["ultimas"] == {} and m["caidas"] == []
        vigia.sigue_fuentes(T0, m, Mundo().lee(T0, vigia.desde_fuentes(T0, m)), set())


# ---------------------------------------------------------------------------------------------- lo que ya cuenta otro aviso
@pytest.mark.parametrize("antes,sale", [(-10, True), (-9, False), (0, False), (9, False), (10, True)])
def test_la_caida_de_un_despliegue_es_el_aviso_conocido(antes, sale):
    d = T0 + timedelta(hours=8)
    v = Vigia(Mundo(corte(LIBRO[:3], 26 * 60, d + timedelta(minutes=antes))))
    e = v.corre(12, despliegue=lambda t: d if t >= d else None)
    assert bool(e) is sale
    if not sale:  # ni al volver: y la siguiente caida, lejos del despliegue, si
        v.mundo.cortes = {s: [*v.mundo.cortes[s], (T0 + timedelta(hours=40), T0 + timedelta(hours=44))] for s in LIBRO[:3]}
        assert len(v.corre(33, desde=T0 + timedelta(hours=12), despliegue=d)) == 2


class Filas:
    """lee_fuentes sin base: lo que se plante en series, y nada en bot_estado."""

    async def fetchval(self, *_a):
        return None


@pytest.mark.parametrize(("resultado", "vuelve", "avisos"), [("ok", None, 1), ("ok", 5, 0), ("revertido", None, 0), ("critico", None, 0)])
@pytest.mark.parametrize(("rota", "plazo"), [(LIBRO, 30), (LIBRO[3:6], 180)])
async def test_solo_calla_el_despliegue_que_ya_tiene_su_aviso(monkeypatch, rota, plazo, resultado, vuelve, avisos):
    """El que acaba «ok» no da otro aviso: la fuente que rompe se dice a su plazo; la que vuelve a los 5 min, no."""
    fin = T0 + timedelta(hours=8)
    mundo = Mundo(corte(rota, vuelve or 600, a=fin - 2 * MIN))
    previo, enviados = {}, []

    async def lee(_db, ahora, desde):
        return mundo.lee(ahora, desde)

    monkeypatch.setattr(vigia, "lee_fuentes", lee)
    for n in range(0, 300, 5):
        t = fin + timedelta(minutes=n - 30, seconds=30)
        despliegue = {"ts": fin.isoformat(), "resultado": resultado} if t >= fin else None
        m = await vigia.mira_fuentes(Filas(), t, previo, set(), despliegue, None)
        for texto, si_llega in vigia.avisos_fuentes(t, m):
            enviados.append((t, texto))
            m = si_llega
        previo = json.loads(json.dumps({"ts": t.isoformat(), "fuentes": vigia._guarda(m)}))
    assert len(enviados) == avisos, enviados
    if avisos:
        assert timedelta(minutes=plazo) <= enviados[0][0] - (fin - 2 * MIN) <= timedelta(minutes=plazo + 8) and "libro bybit_linear" in enviados[0][1]


def test_con_la_maquina_apagada_es_el_aviso_conocido():
    a, arranque = T0 + timedelta(hours=8), T0 + timedelta(hours=11)
    cortes = corte(TODAS, 180, a) | corte(LIBRO[:3], 600, a)  # un venue no vuelve tras el arranque
    v = Vigia(Mundo(cortes))
    v.corre(8)
    ultima = T0 + timedelta(hours=8, seconds=-270)
    v.pasada(arranque + MIN, apagon=(ultima, arranque))
    v.corre(5, desde=arranque + timedelta(minutes=5))
    assert v.enviados == []


@pytest.mark.parametrize("clave", ["orderflow", "unidad:coinalyze-orderflow", "base"])
def test_lo_que_tapa_otro_aviso_no_se_repite_y_lo_que_sigue_si(clave):
    a = T0 + timedelta(hours=8)
    v = Vigia(Mundo(corte(CINTA, 120, a) | corte(CINTA[6:9], 600, a)))
    en_pie = lambda t: a + 5 * MIN <= t < a + timedelta(minutes=122)  # noqa: E731
    tapa = lambda t: vigia.tapados_por({clave: "x"}, {}) if en_pie(t) else set()  # noqa: E731
    e = v.corre(10, tapados=tapa, base=lambda t: clave != "base" or not en_pie(t))
    assert e == []
    e = v.corre(4, desde=T0 + timedelta(hours=10), tapados=tapa)
    assert len(e) == 1 and "deribit_perp" in e[0] and "bybit" not in e[0] and "desde las 08:00" in e[0]
    assert v.enviados[0][0] >= a + timedelta(minutes=300)  # una parte: 180 desde que el otro aviso se fue


def test_que_tapa_cada_clave():
    assert vigia.tapados_por({"orderflow": ""}, {}) == {"orderflow"}
    assert vigia.tapados_por({}, {"unidad:coinalyze-libro": ""}) == {"libro"}
    assert vigia.tapados_por({}, {"unidad:coinalyze-derivados": ""}) == {"derivados", "derivados:trimestrales"}
    assert vigia.tapados_por({"base": ""}, {}) == set(inf.FUENTES_SQL)
    assert vigia.tapados_por({"healthz": "", "parte:x": ""}, {"bybit": ""}) == set()


def test_una_tabla_que_no_se_lee_no_se_juzga():
    v = Vigia(Mundo(corte(LIBRO[:3], 300)))
    v.corre(8.5)
    assert len(v.enviados) == 0
    v.mundo.sin_leer = {"libro": "TimeoutError"}
    v.corre(2, desde=T0 + timedelta(hours=8, minutes=30))
    assert v.enviados == []  # ni alarma...
    v.mundo.sin_leer = {}
    assert len(v.corre(5, desde=T0 + timedelta(hours=10, minutes=30))) == 2  # ...ni se pierde


def test_sin_permiso_se_juzga_por_su_latido():
    v = Vigia(Mundo())
    v.mundo.sin_leer = {"libro": "InsufficientPrivilegeError"}
    lee = v.mundo.lee
    malo = (T0 + timedelta(hours=3), T0 + timedelta(hours=7))  # vivo y «degraded»: no se sabe si es una bolsa o todas
    v.mundo.lee = lambda t, d: (x := lee(t, d)) | {"latidos": x["latidos"] | {"libro": (not malo[0] <= t < malo[1], t)}}
    e = v.corre(10)
    assert len(e) == 2 and "- libro: sin lectura buena desde las" in e[0]
    assert timedelta(hours=3) <= v.enviados[0][0] - malo[0] <= timedelta(hours=3, minutes=8)


def test_el_latido_vivo_no_dice_nada_de_la_fuente():
    """El vigia parado 3 h: el latido de despues no prueba que la fuente callara, y no se inventa una caida."""
    v = Vigia(Mundo())
    v.corre(4)
    v.corre(2, desde=T0 + timedelta(hours=7))
    assert v.enviados == []


def test_el_contrato_vencido_y_lo_retirado_dejan_de_esperarse():
    assert vigia.vence("derivados:trimestrales binance_usdm BTCUSDT_261225") == datetime(2026, 12, 25, 8, tzinfo=UTC)
    assert vigia.vence("derivados:trimestrales bybit_linear BTCUSDT-25DEC26") == datetime(2026, 12, 25, 8, tzinfo=UTC)
    assert vigia.vence("derivados:trimestrales bybit_inverse BTCUSDZ26") == datetime(2026, 12, 25, 8, tzinfo=UTC)
    assert vigia.vence("derivados:trimestrales bybit_inverse BTCUSDH27") == datetime(2027, 3, 26, 8, tzinfo=UTC)
    for s in ("derivados binance_usdm BTC", "libro x BTC", "derivados:trimestrales x BTCRARO", "derivados:trimestrales x BTC-99FOO26"):
        assert vigia.vence(s) is None
    v = datetime(2026, 12, 25, 8, tzinfo=UTC)
    s = "derivados:trimestrales binance_usdm BTCUSDT_261225"
    lectura = {"series": {}, "latidos": {}, "filas": list(inf.FUENTES_SQL), "sin_leer": {}}
    m = vigia._memoria({"ultimas": {s: v.isoformat()}})
    assert vigia.sigue_fuentes(v + timedelta(hours=3), m, lectura, set())["ultimas"] == {}
    s = LIBRO[0]
    for falta, queda in ((MIN, True), (timedelta(0), False)):
        m = vigia._memoria({"ultimas": {s: T0.isoformat()}})
        assert (s in vigia.sigue_fuentes(T0 + vigia.OLVIDO - falta, m, lectura, set())["ultimas"]) is queda


def test_las_filas_tarde_no_mueven_la_caida_hacia_atras():
    ult = T0 + timedelta(hours=1)
    m = vigia._memoria({"ultimas": {LIBRO[0]: ult.isoformat()}, "leidos": {"libro": ult.isoformat()}})
    viejo = {"series": {LIBRO[0]: {"primera": T0, "ultima": ult - 20 * MIN, "huecos": [(T0, T0 + 35 * MIN)]}},
             "latidos": {}, "filas": ["libro"], "sin_leer": {}}
    m = vigia.sigue_fuentes(ult + MIN, m, viejo, set())
    assert m["ultimas"][LIBRO[0]] == ult and m["caidas"] == []


# ---------------------------------------------------------------------------------------------- /estado y el parte
def _salud(mal: dict) -> str:
    s = {"bybit": {"activo": False, "error": "x"}, "validacion": None, "fuentes": {"libro": 5.0, "orderflow": 3.0, FUNDING: 0.0, "vigia": 90.0},
         "datos": "sin dato", "alertas_24h": {}, "errores": {}, "arranque": "2026-12-22T00:00:00Z", "latido": "2026-12-22T00:00:00Z",
         "gasto_hoy": 0.0, "gasto_ayer": 0.0, "tope": 3.0, "ultima_alerta": "ninguna", "telegram": "x", "informe": "x"}
    b = sv.Bot.__new__(sv.Bot)
    b.esfuerzo, b.cargado = "x", True
    b.texto_estructura = b.texto_seguimiento = lambda: ""
    return b.texto_salud(s | ({"fuentes_mal": mal} if mal is not None else {}), "ESTADO")


def test_estado_dice_desde_cuando_y_las_sanas_igual():
    ahora = T0 + timedelta(hours=10)
    sana = _salud(None)
    assert "libro 5 s, orderflow 3 s, derivados:funding 0 s, vigia 90 s" in sana and _salud({}) == sana
    m = Mundo(corte(LIBRO[3:6], 600) | corte(PERP, 600))
    memoria = {FUNDING: T0 + timedelta(hours=9, minutes=5)}
    lectura = m.lee(ahora, dict.fromkeys(inf.FUENTES_SQL, ahora - timedelta(hours=3)))
    lectura["latidos"][FUNDING] = (False, ahora)
    mal = inf.fuentes_mal(ahora, lectura, memoria, set())
    assert mal == {"libro": "6 de 9 series al dia (bybit_linear sin lectura buena desde las 08:00 (CDMX))",
                   "derivados": "sin lectura buena desde las 07:59 (CDMX)", FUNDING: "sin lectura buena desde las 09:05 (CDMX)"}
    t = _salud(mal)
    assert "derivados:funding sin lectura buena desde las 09:05 (CDMX), vigia 90 s" in t and "orderflow 3 s" in t


def test_estado_bordes_y_ausentes():
    ahora = T0 + timedelta(hours=10)
    vacia = {"series": {}, "latidos": {"libro": (True, ahora), FUNDING: (False, ahora)}, "filas": ["libro"], "sin_leer": {}}
    mal = inf.fuentes_mal(ahora, vacia, {}, set())
    assert mal == {"libro": "sin lectura buena en los ultimos 3 dias", FUNDING: "sin lectura buena (no se sabe desde cuando)"}
    for falta, dice in ((timedelta(microseconds=1), False), (timedelta(0), True)):
        assert ("libro" in inf.fuentes_mal(ahora, vacia, {LIBRO[0]: ahora - inf.SIN_LECTURA + falta}, set())) is dice
    ciega = {"series": {}, "latidos": {}, "filas": [], "sin_leer": {"libro": "TimeoutError"}}
    assert inf.fuentes_mal(ahora, ciega, {}, set()) == {}
    assert "no pude leer" in inf.fuentes_mal(ahora, ciega, {}, {"libro"})["libro"]
    ayer = inf.fuentes_mal(ahora, vacia, {LIBRO[0]: T0 - timedelta(hours=1)}, set())["libro"]
    assert ayer == "sin lectura buena desde las 23:00 (CDMX) del 2026-12-21"


async def test_estado_sin_base_no_calla():
    class Rota:
        async def fetchrow(self, *_a):
            raise asyncpg.InterfaceError("cerrada")

    mal = await inf.para_estado(Rota(), {"libro", "vigia"})
    assert list(mal) == ["libro"] and "no pude leer" in mal["libro"]


def test_las_informativas_son_las_de_healthz():
    from app.rutas import operacion

    assert operacion.HEALTHZ_INFORMATIVOS == inf.INFORMATIVAS


# ---------------------------------------------------------------------------------------------- Postgres: el SQL y la pasada entera
DSN = os.environ.get("TEST_DATABASE_URL")
con_base = pytest.mark.skipif(not DSN, reason="sin TEST_DATABASE_URL")


@pytest.fixture
async def db():
    conn = await asyncpg.connect(DSN)
    tr = conn.transaction()
    await tr.start()
    try:
        yield conn
    finally:
        await tr.rollback()
        await conn.close()


async def _planta(db, ahora: datetime, muerta: timedelta) -> None:
    """Cinco horas de filas por minuto; bybit_linear callado desde hace `muerta` en la cinta (conectada y sin operaciones), el
    libro (sin fotos) y los derivados (sin filas); los latidos, vivos y ok."""
    base = ahora.replace(second=0, microsecond=0)
    for tabla, cuenta in (("orderflow_cobertura", "operaciones"), ("libro_cobertura", "fotos")):
        await db.execute(f"INSERT INTO {tabla} (ts, venue, symbol, segundos, {cuenta})"
                         " SELECT t, v, s, 60, CASE WHEN v = 'bybit_linear' AND t >= $2 THEN 0 ELSE 9 END"
                         " FROM generate_series($1::timestamptz - interval '5 hours', $1::timestamptz - interval '2 minutes', '1 minute') t,"
                         " unnest(ARRAY['binance_usdm', 'bybit_linear']) v, unnest(ARRAY['BTC', 'ETH', 'SOL']) s", base, base - muerta)
    await db.execute("INSERT INTO derivados_vivo (ts, recibido, venue, symbol, oi_base, oi_usd, marca, indice, funding_previsto, funding_proximo)"
                     " SELECT t, t, v, s, 1, 1, 1, 1, CASE WHEN length(s) = 3 THEN 0 END, CASE WHEN length(s) = 3 THEN t END"
                     " FROM generate_series($1::timestamptz - interval '5 hours', $1::timestamptz, '1 minute') t,"
                     " (VALUES ('binance_usdm', 'BTC'), ('bybit_linear', 'BTC'), ('binance_usdm', 'BTCUSDT_991225'), ('bybit_inverse', 'ETHUSDH99'),"
                     " ('bybit_linear', 'SOLUSDT-26MAR99')) x (v, s) WHERE v <> 'bybit_linear' OR t < $2", base, base - muerta)
    await db.execute("DELETE FROM pipeline_heartbeat")
    await db.execute("INSERT INTO pipeline_heartbeat (service, updated_at, status) SELECT unnest(ARRAY['libro', 'orderflow', 'derivados',"
                     " 'derivados:trimestrales', 'ws']), $1, 'ok'", ahora)


async def _ahora(db) -> datetime:
    """El mediodia de la particion de hoy de derivados_vivo: las filas plantadas no cruzan de dia."""
    hoy = await db.fetchval("SELECT now()")
    return hoy.astimezone(UTC).replace(hour=12, minute=0, second=30, microsecond=0)


@con_base
async def test_el_sql_lee_la_ultima_buena_y_los_huecos(db):
    ahora = await _ahora(db)
    await _planta(db, ahora, timedelta(minutes=45))
    r = await inf.lee_fuentes(db, ahora, dict.fromkeys(inf.FUENTES_SQL, ahora - timedelta(hours=2)))
    base = ahora.replace(second=0)
    assert r["filas"] == list(inf.FUENTES_SQL) and r["sin_leer"] == {} and "ws" not in r["latidos"]
    assert r["series"]["libro bybit_linear BTC"]["ultima"] == base - timedelta(minutes=45)
    assert r["series"]["orderflow bybit_linear SOL"]["ultima"] == base - timedelta(minutes=45)
    assert r["series"]["orderflow binance_usdm SOL"]["ultima"] == base - timedelta(minutes=1)
    assert r["series"]["derivados bybit_linear BTC"]["ultima"] == base - timedelta(minutes=46)
    assert r["series"]["derivados binance_usdm BTC"]["ultima"] == base
    assert {s for s in r["series"] if s.startswith("derivados:")} == {
        "derivados:trimestrales binance_usdm BTCUSDT_991225", "derivados:trimestrales bybit_inverse ETHUSDH99",
        "derivados:trimestrales bybit_linear SOLUSDT-26MAR99"}
    assert all(x["huecos"] == [] for x in r["series"].values())
    # vuelve el libro: el hueco, exacto; uno de 9 min no sale
    await db.execute("UPDATE libro_cobertura SET fotos = 9 WHERE ts >= $1", base - timedelta(minutes=10))
    await db.execute("UPDATE libro_cobertura SET segundos = 0 WHERE venue = 'binance_usdm' AND ts >= $1 AND ts < $1 + interval '9 minutes'",
                     base - timedelta(minutes=60))
    r = await inf.lee_fuentes(db, ahora, dict.fromkeys(inf.FUENTES_SQL, ahora - timedelta(hours=2)))
    assert r["series"]["libro bybit_linear BTC"]["huecos"] == [(base - timedelta(minutes=45), base - timedelta(minutes=10))]
    assert r["series"]["libro binance_usdm BTC"]["huecos"] == []


class Prestada:
    """La conexion de la prueba, que la pasada no cierra (sus filas se deshacen al final)."""

    def __init__(self, conn) -> None:
        self.conn = conn

    def __getattr__(self, nombre):
        return getattr(self.conn, nombre)

    async def close(self) -> None:
        return None


@con_base
async def test_la_pasada_entera_y_el_estado(db, tmp_path: pathlib.Path, monkeypatch):
    """La pasada de verdad: un aviso por las tres fuentes, nada en la siguiente, ni con estado.json perdido; /estado lo dice."""
    monkeypatch.setattr(vigia, "_systemctl_show", lambda *_a: None)
    monkeypatch.setattr(vigia, "DESPLIEGUE", tmp_path / "no")
    ahora, enviados, canal = await _ahora(db), [], {"vivo": False}
    await _planta(db, ahora, timedelta(minutes=200))
    await db.execute("DELETE FROM bot_estado")

    def responde(r):
        if not canal["vivo"]:
            raise httpx.ConnectError("sin red")
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})

    async def conecta():
        return Prestada(db)

    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}
    f = tmp_path / "estado.json"

    async def pasada(t):
        async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as http:
            p = await vigia.pasada(e, http, {"ActiveState": "active"}, conecta, f, t, disco_libre=10**12, fuentes=True)
        return p, [x for x in enviados if "FUENTES" in x]

    p, avisos = await pasada(ahora - timedelta(seconds=20))
    assert avisos == [] and [c["avisada"] for c in p["fuentes"]["caidas"]] == [None] and p["envio"]["ok"] is False
    canal["vivo"] = True
    p, avisos = await pasada(ahora)
    assert len(avisos) == 1 and all(s in avisos[0] for s in ("libro bybit_linear", "orderflow bybit_linear", "derivados bybit_linear"))
    assert "binance" not in avisos[0] and "fuentes sin lectura buena: derivados bybit_linear" in vigia.linea_diario(p)
    assert not any(k.startswith(("libro", "derivados", "fuentes")) for k in p["problemas"])
    f.unlink()  # se pierde el fichero: lo recuerda bot_estado
    p, avisos = await pasada(ahora + timedelta(seconds=30))
    assert len(avisos) == 1 and p["fuentes"]["caidas"]
    monkeypatch.setattr(inf, "datetime", type("Reloj", (datetime,), {"now": classmethod(lambda _c, _tz=None: ahora)}))
    mal = await inf.para_estado(db, set())
    assert set(mal) == {"libro", "orderflow", "derivados", "derivados:trimestrales"}
    assert mal["libro"].startswith("3 de 6 series al dia (bybit_linear sin lectura buena desde las ")


class Matada(BaseException):
    """La pasada muere aqui, como con un SIGKILL: nada de lo que viene detras corre."""


@con_base
async def test_matada_justo_despues_de_enviar_no_repite(db, tmp_path: pathlib.Path, monkeypatch):
    """Lo enviado se guarda ANTES de tocar la base: una pasada muerta tras Telegram (y sin publicar su estado) no lo repite."""
    monkeypatch.setattr(vigia, "_systemctl_show", lambda *_a: None)
    monkeypatch.setattr(vigia, "DESPLIEGUE", tmp_path / "no")
    ahora, enviados = await _ahora(db), []
    await _planta(db, ahora, timedelta(minutes=200))
    await db.execute("DELETE FROM bot_estado")

    def responde(r):
        enviados.append(json.loads(r.content)["text"])
        return httpx.Response(200, json={"ok": True})

    async def conecta():
        return Prestada(db)

    async def muere(_db, escritura):
        escritura.close()
        raise Matada

    e = {"TELEGRAM_BOT_TOKEN": "1:p", "TELEGRAM_CHAT_ID": "-1", "BOT_INFORMES": str(tmp_path)}

    async def pasada(t):
        async with httpx.AsyncClient(transport=httpx.MockTransport(responde)) as http:
            return await vigia.pasada(e, http, {"ActiveState": "active"}, conecta, tmp_path / "estado.json", t, disco_libre=10**12, fuentes=True)

    # los avisos de siempre (el parte, el informe), antes: aqui muere el de las fuentes
    monkeypatch.setattr(vigia, "lee_fuentes", _nada_que_leer)
    await pasada(ahora - timedelta(minutes=5))
    monkeypatch.setattr(vigia, "lee_fuentes", inf.lee_fuentes)
    escribe = vigia.en_la_base
    monkeypatch.setattr(vigia, "en_la_base", muere)
    enviados.clear()
    with pytest.raises(Matada):
        await pasada(ahora)
    assert len(enviados) == 1 and "bybit_linear" in enviados[0], enviados
    monkeypatch.setattr(vigia, "en_la_base", escribe)
    for n in range(1, 7):
        await pasada(ahora + timedelta(seconds=n))
    assert len(enviados) == 1, enviados


async def _nada_que_leer(*_a):
    return {"series": {}, "latidos": {}, "filas": [], "sin_leer": {}}


def test_ni_healthz_ni_despliegue_cambian():
    """La decision 5: la API, la base y el despliegue no saben nada de esto."""
    raiz = pathlib.Path(__file__).parents[1]
    r = subprocess.run(["grep", "-rlE", "fuentes_mal|lee_fuentes|sigue_fuentes", "app", "deploy", "harness/bin", "sql"], cwd=raiz,
                       capture_output=True, text=True, check=False)
    assert sorted(x for x in r.stdout.split() if x.endswith(".py")) == ["app/bot/informativas.py", "app/bot/servicio.py", "app/bot/vigia.py"]
    assert not [x for x in r.stdout.split() if not x.endswith((".py", ".pyc"))]
