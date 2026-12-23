"""T54-B · qué se dice de un evento y desde cuándo (app/eventos.py, app/eventos_controles.py): sin base, sobre velas inventadas.

La que decide es `test_el_futuro_no_entra`: se corta en CADA minuto desde antes del evento hasta que ya se sabe todo, se cambia lo
posterior al corte por ruido, y la respuesta tiene que ser la misma; y lo que ya se sabía en T no puede cambiar después. Mirar un
solo minuto adelante la hace caer (`test_la_prueba_del_corte_muerde`)."""

from __future__ import annotations

import json
import math
import random
import re
from datetime import UTC, datetime, timedelta

import pytest

from app import eventos as E
from app import eventos_controles as C

MIN = timedelta(minutes=1)
CPI = datetime(2026, 7, 14, 12, 30, tzinfo=UTC)  # 08:30 de Nueva York, en verano
# decisión 7: ni una dirección ni un consejo en ningún texto que se sirva o se mande
PROHIBIDAS = re.compile(r"\b(sube|suben|subir[áa]?|baja|bajan|bajar[áa]?|conviene|mejor|peor|compra|comprar|vende|vender|entra|entrar|sal|salir|cierra|cerrar|mueve|mover|alcista|bajista)\b", re.I)


def ev(tipo: str, hora: datetime, leido: datetime | None = None, clave: str | None = None) -> E.Evento:
    pre = next(k for k, v in E.CLAVES.items() if v == tipo)
    fuente = "Federal Reserve" if tipo == "FOMC" else "BLS calendar"
    return E.Evento(clave or f"{pre}{hora:%Y%m%d%H%M}", hora, tipo, fuente, leido or datetime(2026, 12, 20, tzinfo=UTC))


# lo justo para que cada fuente llegue a los controles: algo de BLS y de la Fed de antes de las ocho semanas
FONDO = [ev("JOLTS", datetime(2026, 3, 3, 15, 0, tzinfo=UTC)), ev("FOMC", datetime(2026, 3, 18, 18, 0, tzinfo=UTC)),
         ev("FOMC", datetime(2026, 9, 16, 18, 0, tzinfo=UTC))]


def paseo(desde: datetime, minutos: int, semilla: int, *, golpe: datetime | None = None, tam: float = 0.004) -> dict[int, tuple]:
    """Velas de 1 min de un paseo al azar; en `golpe`, un salto de `tam` por minuto durante tres."""
    r, p, sale = random.Random(semilla), 100_000.0, {}
    for k in range(minutos):
        m = E.minuto(desde) + k
        salto = tam if golpe and 0 <= m - E.minuto(golpe) < 3 else 0.0
        q = p * math.exp(r.gauss(0, 0.0002) + salto)
        sale[m] = (max(p, q) * 1.0001, min(p, q) * 0.9999, q, 10.0 + r.random() * 5 + 100 * bool(salto))
        p = q
    return sale


def de_cinco(uno: dict[int, tuple]) -> dict[int, tuple]:
    sale = {}
    for m in uno:
        partes = [uno.get(m + k) for k in range(5)]
        if m % 5 == 0 and None not in partes:
            sale[m] = (max(p[0] for p in partes), min(p[1] for p in partes), partes[-1][2], sum(p[3] for p in partes))
    return sale


def mundo(e: E.Evento, eventos: list, semilla: int = 1, dias_de_1: int = 14, **k) -> tuple[dict, dict]:
    """(1 min, 5 min) como en producción: la de 5 toda, la de 1 solo de los últimos `dias_de_1` días hasta después del evento."""
    inicio = e.hora - timedelta(days=58)
    todo = paseo(inicio, 59 * 1440, semilla, golpe=e.hora, **k)
    corte1 = E.minuto(e.hora) + 1440 - dias_de_1 * 1440
    return {m: v for m, v in todo.items() if m >= corte1}, de_cinco(todo)


def lee(uno, cinco, corte, e, eventos):
    return E.lectura_evento(E.Velas(corte, uno, cinco), e, eventos)


def con_ruido(velas: dict[int, tuple], corte: datetime, paso: int, semilla: int) -> dict[int, tuple]:
    """Lo que cierra después del corte, cambiado por otra cosa: precios de otro mundo, por encima y por debajo."""
    r = random.Random(semilla)
    return {m: v if m + paso <= E.minuto(corte) else (9e5, 1.0, r.choice((r.uniform(1, 50_000), r.uniform(2e5, 8e5))), 1e6 * r.random() + 1)
            for m, v in velas.items()}


def sin_futuro(velas: dict[int, tuple], corte: datetime, paso: int) -> dict[int, tuple]:
    return {m: v for m, v in velas.items() if m + paso <= E.minuto(corte)}


def adelantadas(lectura: dict, corte: datetime) -> list[str]:
    """Cifras dadas antes de la hora en que se conocen."""
    r, u = lectura["reaccion"], lectura["ruptura"]
    cosas = (("reaccion", r, ("mov15_pb", "agitacion_x", "volumen_x", "semanas_comparadas")), ("ruptura", u, ("hubo", "lado", "nivel")), ("vuelta", u.get("vuelta") or {}, ("volvio",)))
    return [n for n, x, campos in cosas if any(x.get(c) is not None for c in campos) and not datetime.fromisoformat(x["conocida_en"]) <= corte]


def sabido(lectura: dict, corte: datetime) -> dict:
    """Las cifras que en `corte` ya se decían conocidas, sin los motivos (que hablan de la espera)."""
    r, u = lectura["reaccion"], lectura["ruptura"]
    v = u.get("vuelta") or {}
    sale = {}
    for nombre, x in (("reaccion", r), ("ruptura", u), ("vuelta", v)):
        if x.get("conocida_en") and datetime.fromisoformat(x["conocida_en"]) <= corte:
            sale[nombre] = {k: y for k, y in x.items() if k != "vuelta"}
    return sale


def fuga(modulo=E, casos=((1, 14, {}), (2, 14, {"tam": -0.004}), (3, 1, {}), (4, 0, {}), (5, 14, {"tam": 0.0}))) -> list[str]:
    """En qué minutos la respuesta depende del futuro. Vacía: en ninguno. `dias_de_1` = 0: un evento viejo, solo con velas de 5 min."""
    malas = []
    e = ev("CPI", CPI)
    eventos = [*FONDO, e]
    for semilla, dias, k in casos:
        uno, cinco = mundo(e, eventos, semilla, dias, **k)
        cerca = [E.minuto(e.hora), *(E.minuto(x) for x in E.normales_de(e, eventos))]  # solo las velas que se miran: es lo mismo y tarda menos
        uno, cinco = ({m: v for m, v in d.items() if m > cerca[0] - 1500 or any(abs(m - c) < 40 for c in cerca)} for d in (uno, cinco))
        fin = e.hora + timedelta(minutes=320)
        entero = lee(uno, cinco, fin, e, eventos)
        for m in range(-3, 311):
            t = e.hora + m * MIN
            de_verdad = lee(uno, cinco, t, e, eventos)
            if de_verdad != lee(con_ruido(uno, t, 1, semilla + m), con_ruido(cinco, t, 5, semilla - m), t, e, eventos):
                malas.append(f"{semilla} {m}: cambia con otro futuro")
            if de_verdad != lee(sin_futuro(uno, t, 1), sin_futuro(cinco, t, 5), t, e, eventos):
                malas.append(f"{semilla} {m}: cambia sin futuro")
            malas += [f"{semilla} {m}: {n} antes de su hora" for n in adelantadas(de_verdad, t)]
            if any(entero_v != sabido(de_verdad, t).get(n) for n, entero_v in sabido(entero, t).items()):
                malas.append(f"{semilla} {m}: lo sabido entonces no es lo de después")
    return malas


# ------------------------------------------------------------------------------------------------------- el corte
def test_el_futuro_no_entra():
    assert fuga() == []


@pytest.mark.parametrize("adelante", [1, 10])
def test_la_prueba_del_corte_muerde(monkeypatch, adelante):
    """El mutante que se le escapó a la prueba del estudio: una lectura que mira `adelante` minutos más allá del corte."""
    monkeypatch.setattr(E.Velas, "__post_init__", lambda self: setattr(self, "fin", E.minuto(self.corte) + adelante))
    assert len(fuga(casos=((1, 14, {}),))) > 0


def test_muerde_con_la_reaccion_corrida(monkeypatch):
    """Lo mismo, si lo que se corre es el tramo: los 15 minutos contados 10 más tarde, dichos a las T + 15."""
    bueno = E._cuarto
    monkeypatch.setattr(E, "_cuarto", lambda velas, t: bueno(E.Velas(velas.corte + 10 * MIN, velas.uno, velas.cinco), t + 10 * MIN))
    assert len(fuga(casos=((1, 14, {}),))) > 0


@pytest.mark.parametrize("m, que", [(14, "reaccion"), (15, "reaccion")])
def test_la_reaccion_nace_en_el_minuto_15(m, que):
    e = ev("CPI", CPI)
    uno, cinco = mundo(e, [*FONDO, e])
    r = lee(uno, cinco, e.hora + m * MIN + timedelta(seconds=59 if m == 14 else 0), e, [*FONDO, e])["reaccion"]
    assert r["conocida_en"] == "2026-07-14T12:45:00Z"
    if m == 14:
        assert r["mov15_pb"] is None and "todavía no" in r["motivo"] and "12:45" in r["motivo"]
    else:
        assert r["motivo"] is None and r["mov15_pb"] > 100 and r["agitacion_x"] > 3 and r["volumen_x"] > 1.5 and r["semanas_comparadas"] == 8


# ------------------------------------------------------------------------------------------------------- las horas de control

def test_donde_no_llega_el_calendario_no_hay_control():
    e = ev("CPI", CPI)
    assert len(E.normales_de(e, [*FONDO, e])) == 8
    tarde = ev("FOMC", CPI - timedelta(days=30))
    assert len(E.normales_de(e, [FONDO[0], tarde, e])) == 4  # la Fed solo se conoce desde hace 30 días
    assert E.normales_de(e, [FONDO[0], e]) == []  # de la Fed no hay nada: no se sabe


def test_una_semana_con_evento_se_cae_y_se_dice_cuantas_quedan():
    e = ev("CPI", CPI)
    otros = [ev("PPI", CPI - timedelta(days=7)), ev("JOLTS", CPI - timedelta(days=14) + timedelta(minutes=90))]
    eventos = sorted([*FONDO, *otros, e], key=lambda x: x.hora)
    uno, cinco = mundo(e, eventos)
    for x in otros:  # y su hora venía movida: si entrara, la razón bajaría
        cinco |= {E.minuto(x.hora) + k: (2e5, 1e5, 1e5 * (1 + k / 50), 9e9) for k in range(-90, 30, 5)}
    r = lee(uno, cinco, e.hora + 15 * MIN, e, eventos)["reaccion"]
    assert r["semanas_comparadas"] == 6 and r["agitacion_x"] > 3 and r["volumen_x"] > 1.5


# ------------------------------------------------------------------------------------------------------- lo que falta
def test_sin_los_controles_en_la_base_no_hay_comparacion_pero_si_movimiento():
    e = ev("CPI", CPI)
    uno, cinco = mundo(e, [*FONDO, e])
    normales = E.normales_de(e, [*FONDO, e])
    for quedan, sirve in ((4, True), (3, False)):
        pocas = [{m: v for m, v in d.items() if not any(abs(m - E.minuto(x)) < 60 for x in normales[quedan:])} for d in (uno, cinco)]
        r = lee(*pocas, e.hora + 15 * MIN, e, [*FONDO, e])["reaccion"]
        assert r["mov15_pb"] is not None and r["semanas_comparadas"] == quedan
        assert (r["agitacion_x"] is not None) is sirve and (r["motivo"] is None) is sirve
    assert "hacen falta 4" in r["motivo"] and "referencia" not in r["motivo"]


@pytest.mark.parametrize("falta", [-5, 0, 5, 10])
def test_una_vela_que_falta_es_sin_dato_y_nunca_0(falta):
    e = ev("CPI", CPI)
    uno, cinco = mundo(e, [*FONDO, e])
    m = E.minuto(e.hora) + falta
    cinco.pop(m)
    entera = lee(uno, cinco, e.hora + 15 * MIN, e, [*FONDO, e])["reaccion"]
    assert entera["motivo"] is None and entera["velas"]["evento"] == "1min+5min"  # sale de las cinco de 1 min
    uno.pop(m + 2)
    r = lee(uno, cinco, e.hora + 15 * MIN, e, [*FONDO, e])["reaccion"]
    assert r["mov15_pb"] is None and r["agitacion_x"] is None and "falta" in r["motivo"]


def test_un_cuarto_de_hora_parado_no_divide_por_cero():
    e = ev("CPI", CPI)
    uno, cinco = mundo(e, [*FONDO, e])
    x = E.minuto(E.normales_de(e, [*FONDO, e])[0])
    cinco |= {x + k: (1e5, 1e5, 1e5, 0.0) for k in (-5, 0, 5, 10)}
    r = lee(uno, cinco, e.hora + 15 * MIN, e, [*FONDO, e])["reaccion"]
    assert r["mov15_pb"] is not None and r["agitacion_x"] is None and r["volumen_x"] is None and "a cero" in r["motivo"]


# ------------------------------------------------------------------------------------------------------- la ruptura
def plano(e, cambia: dict[int, float], dias_de_1: int = 14) -> tuple[dict, dict]:
    """Todo a 100 (máximo 101, mínimo 99) salvo el cierre de los minutos de `cambia`, contados desde el evento."""
    m0 = E.minuto(e.hora)
    todo = {m: (101.0, 99.0, 100.0, 1.0) for m in range(m0 - 1500, m0 + 400)}
    for k, c in cambia.items():
        todo[m0 + k] = (max(c, 101.0), min(c, 99.0), c, 1.0)
    return ({m: v for m, v in todo.items()} if dias_de_1 else {}), de_cinco(todo)


@pytest.mark.parametrize("cierre, hubo, lado", [(101.0, False, None), (101.01, True, "por encima"), (99.0, False, None), (98.99, True, "por debajo")])
def test_el_borde_del_rango(cierre, hubo, lado):
    e = ev("CPI", CPI)
    uno, cinco = plano(e, {7: cierre})
    u = lee(uno, cinco, e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]
    assert (u["hubo"], u["lado"], u["velas"]) == (hubo, lado, "1min")
    assert u["conocida_en"] == ("2026-07-14T12:38:00Z" if hubo else "2026-07-14T13:30:00Z")


def test_la_primera_y_no_la_mayor_y_de_que_vela_sale():
    e = ev("CPI", CPI)
    uno, cinco = plano(e, {12: 102.0, 20: 130.0, 30: 50.0})
    u = lee(uno, cinco, e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]
    assert (u["conocida_en"], u["lado"], u["nivel"], u["velas"]) == ("2026-07-14T12:43:00Z", "por encima", 101.0, "1min")
    viejo = lee({}, plano(e, {12: 102.0, 14: 102.0})[1], e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]
    assert (viejo["conocida_en"], viejo["velas"]) == ("2026-07-14T12:45:00Z", "5min")


@pytest.mark.parametrize("m, hubo", [(59, True), (60, False)])
def test_solo_cuenta_la_primera_hora(m, hubo):
    e = ev("CPI", CPI)
    assert lee(*plano(e, {m: 150.0}), e.hora + 120 * MIN, e, [*FONDO, e])["ruptura"]["hubo"] is hubo


@pytest.mark.parametrize("al_final, volvio", [(101.0, True), (101.5, False), (100.0, True), (90.0, True)])
def test_si_volvio_se_sabe_240_minutos_despues(al_final, volvio):
    e = ev("CPI", CPI)
    uno, cinco = plano(e, {10: 103.0, 250: al_final})
    antes = lee(uno, cinco, e.hora + 251 * MIN - timedelta(seconds=1), e, [*FONDO, e])["ruptura"]["vuelta"]
    assert antes["volvio"] is None and antes["conocida_en"] == "2026-07-14T16:41:00Z" and "todavía no" in antes["motivo"]
    ya = lee(uno, cinco, e.hora + 251 * MIN, e, [*FONDO, e])["ruptura"]["vuelta"]
    assert (ya["volvio"], ya["velas"]) == (volvio, "1min")
    uno.pop(E.minuto(e.hora) + 250), cinco.pop(E.minuto(e.hora) + 250, None)
    falta = lee(uno, cinco, e.hora + 251 * MIN, e, [*FONDO, e])["ruptura"]["vuelta"]
    assert falta["volvio"] is None and "falta la vela" in falta["motivo"]


def test_un_hueco_en_el_rango_o_antes_de_romper_deja_sin_dato():
    e = ev("CPI", CPI)
    m0 = E.minuto(e.hora)
    uno, cinco = plano(e, {10: 103.0})
    for m in (m0 - 1440, m0 - 5):
        x, y = {k: v for k, v in uno.items() if k != m}, {k: v for k, v in cinco.items() if k != m}
        u = lee(x, y, e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]
        assert u["hubo"] is None and "faltan 1 de las 288 velas" in u["motivo"]
    x, y = {k: v for k, v in uno.items() if k != m0 + 6}, {k: v for k, v in cinco.items() if k != m0 + 5}
    u = lee(x, y, e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]
    assert u["hubo"] is None and "12:36" in u["motivo"] and "no se sabe" in u["motivo"]
    x = {k: v for k, v in uno.items() if k != m0 + 20}  # el hueco de después de romper no quita lo ya sabido
    assert lee(x, cinco, e.hora + 60 * MIN, e, [*FONDO, e])["ruptura"]["hubo"] is True


# ------------------------------------------------------------------------------------------------------- dos eventos juntos
def test_dos_a_la_misma_hora_ninguno_se_lleva_nada():
    a, b = ev("NFP", CPI), ev("PPI", CPI)
    eventos = [*FONDO, a, b]
    uno, cinco = mundo(a, eventos)
    for e in (a, b):
        x = lee(uno, cinco, e.hora + 300 * MIN, e, eventos)
        for y in (x["reaccion"], x["ruptura"]):
            assert "otro evento" in y["motivo"] and y.get("mov15_pb") is None and y.get("hubo") is None


def test_ipc_y_fed_el_mismo_dia():
    """El 10 de junio de 2026 (miércoles), la Fed cinco horas y media después del IPC: cada uno conserva lo suyo y no ve al otro."""
    ipc = ev("CPI", datetime(2026, 6, 10, 12, 30, tzinfo=UTC))
    fed = ev("FOMC", datetime(2026, 6, 10, 18, 0, tzinfo=UTC))
    eventos = sorted([*FONDO, ipc, fed], key=lambda x: x.hora)
    uno, cinco = mundo(ipc, eventos)  # el salto, solo a la hora del IPC
    a = lee(uno, cinco, fed.hora + 15 * MIN, ipc, eventos)
    b = lee(uno, cinco, fed.hora + 15 * MIN, fed, eventos)
    assert a["reaccion"]["motivo"] is None and a["reaccion"]["mov15_pb"] > 100 and a["reaccion"]["agitacion_x"] > 3
    assert b["reaccion"]["motivo"] is None and abs(b["reaccion"]["mov15_pb"]) < 60 and b["reaccion"]["agitacion_x"] < 3
    r = E.respuesta("BTC", eventos, E.Velas(fed.hora + 15 * MIN, uno, cinco), ipc.hora - timedelta(hours=1), fed.hora + timedelta(days=20))
    assert [[(y["tipo"], y["hora"]) for y in x["mismo_dia"]] for x in r["eventos"]] == [[("FOMC", "2026-06-10T18:00:00Z")], [("CPI", "2026-06-10T12:30:00Z")]]
    assert any("ninguno se lleva el movimiento del otro" in n for n in r["notas"])


@pytest.mark.parametrize("tras, reaccion, vuelta", [(10, False, None), (15, True, None), (120, True, False), (400, True, True)])
def test_otro_evento_poco_despues(tras, reaccion, vuelta):
    a = ev("CPI", CPI)
    b = ev("JOLTS", CPI + tras * MIN)
    eventos = sorted([*FONDO, a, b], key=lambda x: x.hora)
    uno, cinco = plano(a, {3: 103.0})
    cinco |= mundo(a, eventos)[1] | {m: v for m, v in cinco.items() if m >= E.minuto(a.hora) - 1500}
    x = lee(uno, cinco, a.hora + 300 * MIN, a, eventos)
    assert (x["reaccion"]["mov15_pb"] is not None) is reaccion
    if vuelta is not None:
        assert (x["ruptura"]["vuelta"]["volvio"] is not None) is vuelta
    assert x["ruptura"]["hubo"] is True  # rompió en el minuto 3, antes que el otro


@pytest.mark.parametrize("antes, limpio", [(239, False), (240, True)])
def test_otro_evento_poco_antes(antes, limpio):
    a, b = ev("CPI", CPI), ev("JOLTS", CPI - antes * MIN)
    eventos = sorted([*FONDO, a, b], key=lambda x: x.hora)
    assert (C.estorba(a.hora, a.hora + 15 * MIN, [(b.hora, "JOLTS")]) is None) is limpio
    assert (lee(*mundo(a, eventos), a.hora + 15 * MIN, a, eventos)["reaccion"]["mov15_pb"] is not None) is limpio


# ------------------------------------------------------------------------------------------------------- un calendario equivocado
def fila(e: E.Evento) -> dict:
    return {"event_key": e.clave, "event_at": e.hora, "source": e.fuente, "fetched_at": e.leido}


HOY = datetime(2026, 12, 20, tzinfo=UTC)


@pytest.mark.parametrize("malo, frase", [
    (ev("NFP", datetime(2025, 3, 20, 14, 0, tzinfo=UTC)), "se publica a las 08:30"),  # las tres filas falsas que tuvo producción
    (ev("NFP", datetime(2026, 4, 28, 14, 0, tzinfo=UTC)), "se publica a las 08:30"),
    (ev("FOMC", datetime(2025, 8, 22, 18, 0, tzinfo=UTC)), "miércoles o jueves"),
    (ev("FOMC", datetime(2027, 12, 8, 19, 0, tzinfo=UTC), leido=datetime(2026, 11, 12, 16, 55, tzinfo=UTC)), "dejó de traerlo"),
    (E.Evento("otra-cosa-1", datetime(2026, 7, 14, 12, 30, tzinfo=UTC), None, "BLS calendar", HOY), "no se sabe qué"),
])
def test_una_fila_falsa_se_queda_sin_cifras(malo, frase):
    eventos = sorted([*FONDO, ev("CPI", CPI), malo], key=lambda x: x.hora)
    assert frase in "; ".join(E.dudas(malo, eventos))
    x = E.lectura_evento(E.Velas(malo.hora + timedelta(days=1)), malo, eventos)
    assert set(x["reaccion"]) == set(x["ruptura"]) == {"conocida_en", "motivo"} and "calendario dudoso" in x["reaccion"]["motivo"]


def test_dos_fechas_del_mismo_a_15_dias_son_una_duda_y_a_16_no():
    a = ev("CPI", CPI)
    cerca, lejos = ev("CPI", CPI + timedelta(days=15)), ev("CPI", CPI + timedelta(days=16))
    assert "15 días" in E.dudas(a, [a, cerca])[0] and E.dudas(a, [a, lejos]) == []


def test_un_evento_pasado_que_su_fuente_ya_no_publica_no_es_una_duda():
    """BLS solo trae dos años: lo leído a su hora, o después, se da por bueno aunque ya nadie lo relea."""
    a, b = ev("CPI", CPI, leido=CPI + timedelta(hours=2)), ev("CPI", CPI + timedelta(days=30))
    assert E.dudas(a, [a, b]) == []
    retirado = ev("CPI", CPI, leido=CPI - timedelta(hours=24, minutes=1))
    assert "dejó de traerlo" in E.dudas(retirado, [retirado, b])[0]


def test_filas_repetidas_y_en_desorden():
    a = ev("CPI", CPI)
    pagina = E.Evento(a.clave, a.hora, "CPI", "BLS schedule", a.leido + timedelta(hours=1))
    filas = [fila(FONDO[2]), fila(pagina), fila(a), fila(FONDO[0])]
    assert [e.hora for e in E.del_calendario(filas)] == [FONDO[0].hora, CPI, FONDO[2].hora]
    assert E.del_calendario(filas)[1].fuente == "BLS schedule"


# ------------------------------------------------------------------------------------------------------- la respuesta
def test_la_respuesta_no_dice_nunca_hacia_donde():
    e = ev("CPI", CPI)
    fed = ev("FOMC", datetime(2026, 7, 29, 18, 0, tzinfo=UTC))
    eventos = sorted([*FONDO, e, fed, ev("PPI", CPI + timedelta(days=1))], key=lambda x: x.hora)
    uno, cinco = mundo(e, eventos)
    r = E.respuesta("BTC", eventos, E.Velas(e.hora + 20 * MIN, uno, cinco), e.hora - timedelta(days=7), e.hora + timedelta(days=45))
    assert not PROHIBIDAS.search(json.dumps(r, ensure_ascii=False))
    assert [x["tipo"] for x in r["eventos"]] == ["CPI", "PPI", "FOMC"]
    assert [x["referencia"]["tipo"] for x in r["eventos"]] == ["CPI", None, "FOMC"]
    assert "sin efecto medido" in r["eventos"][1]["referencia"]["motivo"]
    assert r["referencia"]["tipos"]["FOMC"]["tramos"]["15"]["clase"] == "SIN CALIBRAR"
    assert (r["referencia"]["desde"], r["referencia"]["hasta"]) == ("2022-01-01", "2025-06-30")


def test_la_referencia_no_se_ensena_antes_de_existir_ni_si_falta_el_fichero(monkeypatch, tmp_path):
    viejo = E._referencia_servida("BTC", datetime(2025, 6, 30, 23, 59, tzinfo=UTC))
    assert viejo["tipos"] is None and "posteriores a este corte" in viejo["motivo"]
    assert E._referencia_servida("BTC", datetime(2025, 7, 1, tzinfo=UTC))["tipos"]
    E.referencia.cache_clear()
    monkeypatch.setattr(E, "REFERENCIA", tmp_path / "eventos-1.json")
    try:
        assert E._referencia_servida("BTC", HOY)["motivo"] == "no se pudo leer el fichero de la referencia"
    finally:
        E.referencia.cache_clear()


def test_el_calendario_que_acaba_antes_lo_dice():
    e = ev("CPI", CPI)
    r = E.respuesta("BTC", [*FONDO, e], E.Velas(CPI), CPI - timedelta(days=7), CPI + timedelta(days=45))
    assert any("BLS" in n and "acaba antes" in n and "FOMC" not in n for n in r["notas"])
    assert r["calendario"]["FOMC"]["ultimo"] == "2026-09-16T18:00:00Z"
