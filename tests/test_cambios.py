"""T52-A · las cuentas de los cambios de estado (app/cambios.py), sin base: la histeresis, cada linea exacta, el corte y los textos."""

from __future__ import annotations

import json
import math
import random
import re
import statistics
import subprocess
import sys
from itertools import product
from math import inf, nextafter
from pathlib import Path

import pytest

from app import cambios as k
from app.scalp_logic import _classify_passive

RAIZ = Path(__file__).resolve().parents[1]
T0 = 1_790_000_000 // k.DIA * k.DIA  # 2026-09-21 00:00Z
PASO = 300


def clase(veces=1, inicial=None, calla=0, gracia=600):
    """Una clase de juguete: el valor de la marca ES el estado que dice."""
    return k.Clase("juguete", lambda s, a, z: iter(()), lambda v, est: v, lambda v, est: {"n": 1}, "prueba", inicial,
                   {"x": veces, "y": veces, "z": veces}, calla, {"x": 1, "y": -1}, gracia)


def corre(c, valores, est=None, ahora=None, paso=60):
    est = est or k.Estado(c.inicial, vista=0)
    return k.avanza(c, est, iter([(paso * (i + 1), None if v == "-" else v, "g") for i, v in enumerate(valores)]), ahora), est


# ------------------------------------------------------------------------------------------------------------- la histeresis
@pytest.mark.parametrize(("veces", "valores", "salen"), [
    (1, "xxyyx", [(3, "x", "y"), (5, "y", "x")]),
    (1, "x", []),  # el primero no es un cambio
    (2, "xxyxy", []),  # uno suelto no basta
    (2, "xxyyx", [(4, "x", "y")]),
    (2, "xxy-y", []),  # el silencio empieza la cuenta de nuevo
    (2, "xx--xx", []),  # vuelve igual: no dice nada
    (1, "x--x", []),
    (1, "xx--y", [(5, "x", "y")]),
    (1, "", []),
])
def test_histeresis(veces, valores, salen):
    hechos, _ = corre(clase(veces), valores)
    assert [(h.e // 60, h.de, h.a) for h in hechos] == salen


def test_el_silencio_va_en_el_caso_solo_si_lo_hubo_antes_del_cambio():
    hechos, _ = corre(clase(), "x--yy-yx")
    assert [h.caso.get("silencio") for h in hechos] == [{"desde": k.iso(60), "hasta": k.iso(240), "minutos": 2}, None]
    calla = k.Clase("juguete", None, lambda v, est: None if v == "?" else v, lambda v, est: {"n": 1}, "prueba", veces={"y": 2})
    nada_nuevo, _ = corre(calla, "x-?yy")  # entre medias, un valor que no dice nada: sigue siendo «no se vio»
    assert [(h.e, h.caso["silencio"]) for h in nada_nuevo] == [(300, {"desde": k.iso(60), "hasta": k.iso(240), "minutos": 1})]


def test_lo_que_se_rearma_solo_no_se_calla_tras_un_silencio():
    """Un salto antes del silencio y otro al volver: si le dio tiempo a rearmarse (`calla`), son dos; un segundo menos, es el mismo."""
    for calla, salen in ((240, ["x", "x"]), (241, ["x"])):
        hechos, _ = corre(clase(inicial="n", calla=calla), "nx---x")
        assert [h.a for h in hechos] == salen


def test_un_silencio_acabado_queda_apuntado_y_el_estado_va_y_vuelve_de_la_base():
    _, est = corre(clase(), "x--xx-")
    assert est.callados == [(120, 240, "g")] and est.sin == (360, "g")
    vuelto = k.Estado.rehaz(json.loads(json.dumps(est.guarda())))
    est.mudas = set()
    assert vuelto == est
    igual, _ = corre(clase(), "x--xx-")
    otro = corre(clase(), "x--xy-")[1]
    assert k.releido(est, corre(clase(), "x--xx-")[1], 0) == inf == k.releido(None, est, 0) and k.releido(est, otro, 0) == 0
    assert k.releido(est, otro, k.DIA) == inf and igual == []

def test_sin_dato_dice_desde_cuando_y_la_gracia_espera():
    c = clase(gracia=120)
    _, est = corre(c, "x---")
    assert est.a == "x" and est.sin == (120, "g") and est.mudas == {120, 180, 240}
    _, est = corre(c, "x---", ahora=299)  # a la marca de 180 le falta 1 s de gracia: se para ahi
    assert est.vista == 120 and est.sin == (120, "g")
    _, est = corre(c, "x---", ahora=300)
    assert est.vista == 180
    hechos, est = corre(c, "xxxy", est)  # el dato que faltaba llega dentro de su gracia; las marcas ya vistas no se repiten
    assert [h.e for h in hechos] == [240] and est.sin is None


def test_repetida_y_fuera_de_orden():
    c, est = clase(), k.Estado("x", vista=300)
    assert k.avanza(c, est, iter([(300, "y", ""), (240, "y", ""), (360, "y", ""), (360, "x", "")])) != []
    assert (est.a, est.vista) == ("y", 360)


@pytest.mark.parametrize(("segundos", "rearma"), [(k.SALTO_CALLA - 1, False), (k.SALTO_CALLA, True), (k.SALTO_CALLA + 1, True)])
def test_rearme_a_las_cuatro_horas_exactas(segundos, rearma):
    c = k.CLASES["salto_oi"]
    est = k.Estado("normal", vista=0)
    v = (0.01, 9, k.HORA)
    hechos = k.avanza(c, est, iter([(100, (5.0, *v), ""), (100 + segundos, (0.0, *v), ""), (100 + segundos + 1, (5.0, *v), "")]))
    assert [h.a for h in hechos] == ["sube"] * (1 + rearma)


# ------------------------------------------------------------------------------------------------- cada linea, un paso a cada lado
def al_lado(x):
    return nextafter(x, -inf), x, nextafter(x, inf)


def test_las_lineas_exactas():
    e = k.Estado
    oi = k.CLASES["salto_oi"].lee
    assert [oi((z,), e("normal")) for z in al_lado(4.0)] == ["normal", "sube", "sube"]
    assert [oi((-z,), e("normal")) for z in al_lado(4.0)] == ["normal", "baja", "baja"]
    assert [oi((z,), e("sube")) for z in al_lado(2.0)] == ["normal", "sube", "sube"]
    assert oi((-9.0,), e("sube")) == "sube"  # sin rearmar no avisa del contrario
    assert [k.CLASES["ballena"].lee((z,), e("normal")) for z in (4.0, -4.0)] == ["compran", "venden"]
    assert [k.lee_empuja((m, 0.0, 1), e(None)) for m in al_lado(0.5)] == [None, None, "spot"]
    assert [k.lee_empuja((0.0, -m, 1), e(None)) for m in al_lado(0.5)] == [None, None, "futuros"]
    assert [k.lee_signo((f,), e(None)) for f in al_lado(1e-5)] == [None, "positivo", "positivo"]
    assert [k.lee_signo((-f,), e(None)) for f in al_lado(1e-5)] == [None, "negativo", "negativo"]
    q = (0.02, 0.03, 200)
    assert [k.lee_regimen((x, *q), e(None)) for x in al_lado(0.02)] == ["tranquilo", "tranquilo", "medio"]
    assert [k.lee_regimen((x, *q), e("tranquilo")) for x in al_lado(0.02 * 1.05)] == ["tranquilo", "tranquilo", "medio"]
    assert [k.lee_regimen((x, *q), e("medio")) for x in al_lado(0.02 / 1.05)] == ["tranquilo", "medio", "medio"]
    assert k.lee_regimen((0.05, *q), e("tranquilo")) == "movido" and k.lee_regimen((0.001, *q), e("movido")) == "tranquilo"


def test_el_rango_en_su_ancho_su_caja_y_su_tope():
    lee, sigma = k.lee_rango, 0.02
    ancho = math.log(110.0 / 100.0)
    assert [lee((105.0, 110.0, 100.0, ancho / 1.25 * f, 0), k.Estado("fuera")) for f in (1 - 1e-9, 1 + 1e-9)] == ["fuera", "en rango"]
    dentro = k.Estado("en rango", desde=0, caso={"desde": 100.0, "hasta": 110.0})
    assert [lee((c, None, None, None, 60), dentro) for c in al_lado(110.0)] == ["en rango", "en rango", "sale por arriba"]
    assert [lee((c, None, None, None, 60), dentro) for c in al_lado(100.0)] == ["sale por abajo", "en rango", "en rango"]
    assert [lee((105.0, 1, 1, 1, e), dentro) for e in (k.RANGO_TOPE - 1, k.RANGO_TOPE)] == ["en rango", "fuera"]
    assert lee((105.0, None, 100.0, sigma, 0), k.Estado("fuera")) == k.SIN_DATO == lee((105.0, 110.0, 100.0, None, 0), k.Estado("fuera"))


def test_el_extremo_del_funding():
    lineas = (3e-4, -1e-4, 1e-4, 200)
    assert [k.lee_extremo((f, *lineas), k.Estado("normal")) for f in al_lado(3e-4)] == ["normal", "normal", "alto"]
    assert [k.lee_extremo((f, *lineas), k.Estado("normal")) for f in al_lado(-1e-4)] == ["bajo", "normal", "normal"]
    assert k.lee_extremo((9e-5, 5e-5, -1e-4, 1e-5, 200), k.Estado("normal")) == "normal"  # por encima del 95 %, pero dentro de lo neutro
    alto = k.Estado("alto", caso={"mitad": 1e-4})
    assert [k.lee_extremo((f, 9.0, -9.0, 0.0, 200), alto) for f in al_lado(1e-4)] == ["normal", "normal", "alto"]


def test_el_pasivo_es_el_del_bot():
    """La misma respuesta que `_classify_passive` en una rejilla que pisa sus lineas."""
    vistas = set()
    for fut, vol, mueve, con, precio, atr in product((-200.0, -100.0, -99.9, 0.0, 99.9, 100.0, 200.0), (0.0, 1000.0), (-0.3, -0.25, 0.0, 0.25, 0.3),
                                                     (-1.0, 0.0, 1.0), (89.0, 90.0, 100.0, 110.0, 111.0), (None, 0.5)):
        lugar = "bajo_valor" if precio < 90 else "alto_valor" if precio > 110 else "en_valor"
        if precio in (90.0, 110.0):
            continue  # en el borde del area el bot redondea antes de decidir: no es una linea de esta regla
        suya = _classify_passive(fut, vol, mueve, con, lugar, atr)[1]
        mia = k.lee_pasivo((fut, vol, mueve, con, precio, 90.0, 110.0, atr, 12), k.Estado("neutral"))
        assert {"reacumulacion_silenciosa": "acumulacion", "redistribucion_silenciosa": "distribucion"}.get(suya, suya) == mia
        vistas.add(mia)
    assert len(vistas) == 3


def test_el_umbral_de_la_ballena_deja_encima_una_de_cada_mil_y_no_usa_ayer():
    dia = T0
    seis = {dia - n * k.DIA: {40: 998.0, 41: 1.0, 42: 1.0} for n in range(2, 8)}
    assert k.umbral_ballena(seis, dia) == 42  # 41 y 42 son 2 de 1000
    assert k.umbral_ballena({d: {40: 1998.0, 41: 1.0, 42: 1.0} for d in seis}, dia) == 41  # justo 1 de cada mil: vale
    assert k.umbral_ballena(seis | {dia - k.DIA: {40: 1e9}, dia: {40: 1e9}}, dia) == 42
    cinco = dict(list(seis.items())[:5])
    assert k.umbral_ballena(cinco, dia) == 42 and k.umbral_ballena(dict(list(cinco.items())[:4]), dia) is None


# --------------------------------------------------------------------------------------------------- una moneda inventada entera
def moneda(semilla=1, dias=45, fin=T0):
    """Precio con tramos quietos y tramos movidos, flujos con rachas, y todo lo demas que piden las clases."""
    azar = random.Random(semilla)
    s = k.Serie(fin - dias * k.DIA, fin)
    n = dias * 288
    p, oi, sesgo, sesgo_c = 100.0, 1e5, 0.0, 0.0
    for i in range(n):
        if i % 144 == 0:
            vol, sesgo, sesgo_c = azar.choice((2e-4, 6e-4, 2e-3)), azar.uniform(-0.3, 0.3), azar.uniform(-0.3, 0.3)
        r = azar.gauss(0, vol)
        o, p = p, p * math.exp(r)
        v = azar.uniform(50, 150) * (1 + vol * 500)
        oi *= math.exp(azar.gauss(0, 3e-4) + (azar.choice((-1, 1)) * 0.02 if azar.random() < 2e-3 else 0))
        t = fin - dias * k.DIA + i * PASO
        fila = {"h": max(o, p) * (1 + vol / 3), "l": min(o, p) * (1 - vol / 3), "c": p, "v": v, "d": v * (sesgo + azar.gauss(0, 0.2)),
                "ds": 0.3 * v * (sesgo_c + azar.gauss(0, 0.2)), "oi": oi}
        for c, y in fila.items():
            s.pon(c, t, None if azar.random() < 2e-3 else y)
    for d in range(-330 - dias, 0):
        base = 0.004 * (1.6 + math.sin(d / 23) + 0.3 * azar.random())
        for j in range(6):
            s.velas4h[fin + d * k.DIA + j * 14400] = (100.0, 100 * (1 + base), 100 * (1 - base), 100 * (1 + base * azar.uniform(-1, 1)))
    for h in range(-dias * 24, 0):
        s.grandes[fin + h * k.HORA] = {j: azar.gauss(0, 1e6) * (30 if azar.random() < 6e-3 else 1) for j in (40, 41, 42)}
    for d in range(-dias - 10, 0):
        s.tamanos[fin + d * k.DIA] = {40: 9990.0, 41: 7.0, 42: 3.0}
    for j in range(-300, 0):
        s.funding[fin + j * k.PAGO] = 1e-4 * math.sin(j / 9) + azar.gauss(0, 2e-5)
    s.tramos = {v: [(fin - dias * k.DIA, fin - 3 * k.DIA), (fin - 3 * k.DIA + 60 * (5 + i), fin)] for i, v in enumerate(k.VENUES)}
    s.oidas = {v: fin - dias * k.DIA for v in k.VENUES}
    s.giros = {m: [(fin - j * paso, "sube" if j % 2 else "baja", "baja" if j % 2 else "sube") for j in range(20, 0, -1)]
               for m, paso in (("1h", 5 * k.HORA), ("4h", 20 * k.HORA), ("1d", 5 * k.DIA))}
    return s


def cambios_de(s, a, z, activo="BTC"):
    return [h for c in k.CLASES.values() for h in k.avanza(c, k.Estado(c.inicial, vista=a), k.marcas(c, s, activo, a, z))]


@pytest.fixture(scope="module")
def entera():
    return moneda()


def test_la_moneda_inventada_mueve_todas_las_clases(entera):
    """Sin esto, la prueba del corte podria pasar sin mirar nada."""
    vistas = {h.clase for h in cambios_de(entera, T0 - 40 * k.DIA, T0)}
    assert set(k.CLASES) - vistas <= {"pasivo_8h", "funding_intervalo"}  # la inventada paga siempre cada 8 h


def test_200_cortes_lo_de_despues_no_cambia_lo_de_antes(entera):
    """Se corta en T y detras se pone basura: marcas y cambios hasta T, iguales. Con lo de despues en su sitio, tambien."""
    azar, vistos = random.Random(7), 0
    ini = entera.i0 * PASO
    for _ in range(200):
        t = azar.randrange(T0 - 8 * k.DIA, T0 - k.HORA, 60)
        a = t - k.DIA
        s = k.Serie(ini, T0)
        i = t // PASO - entera.i0
        for c, x in entera.col.items():
            s.col[c] = x[:i] + [azar.uniform(1, 1e6) for _ in x[i:]]
        s.velas4h = {d: x if d + 14400 <= t else (1.0, 9.0, 0.5, 2.0) for d, x in entera.velas4h.items()}
        s.grandes = {h: x if h + k.HORA <= t else {42: 1e12} for h, x in entera.grandes.items()}
        s.tamanos = {d: x if d + k.DIA <= t else {99: 1e12} for d, x in entera.tamanos.items()}
        s.funding = {h: x if h + k.SABIDO <= t else 0.9 for h, x in entera.funding.items()}
        s.tramos = {v: [(x, min(y, t)) for x, y in w if x < t] for v, w in entera.tramos.items()}
        s.oidas = entera.oidas
        s.giros = {m: [g if g[0] <= t else (g[0], "x", "x") for g in w] for m, w in entera.giros.items()}
        for c in k.CLASES.values():
            corta, larga = list(k.marcas(c, s, "BTC", a, t)), list(k.marcas(c, entera, "BTC", a, t))
            assert corta == larga, (c.nombre, t)
            mios, suyos = (k.avanza(c, k.Estado(c.inicial, vista=a), iter(m)) for m in (corta, larga))
            assert mios == suyos
            vistos += len(mios)
    assert vistos > 1000


def test_minuto_a_minuto_es_lo_mismo_que_de_una_vez(entera):
    """La memoria entre vueltas no cambia nada: ir de cinco en cinco minutos da los mismos cambios que recorrerlo entero."""
    a = T0 - 3 * k.DIA
    for c in k.CLASES.values():
        de_una = k.avanza(c, k.Estado(c.inicial, vista=a), k.marcas(c, entera, "BTC", a, T0))
        est, poco = k.Estado(c.inicial, vista=a), []
        for z in range(a + 300, T0 + 1, 300):
            poco += k.avanza(c, est, k.marcas(c, entera, "BTC", est.vista, z))
        assert poco == de_una, c.nombre


# ---------------------------------------------------------------------------------------------- silencios en los datos de verdad
def silencio(s, columna, a, z):
    out = k.Serie(s.i0 * PASO, s.hasta)
    for c in ("velas4h", "grandes", "tamanos", "funding", "tramos", "oidas", "giros"):
        setattr(out, c, getattr(s, c))
    for c, x in s.col.items():
        out.col[c] = list(x)
        for i in range(1, len(x)):  # sin los fallos sueltos de la moneda inventada: el unico silencio es el de la prueba
            if out.col[c][i] != out.col[c][i]:
                out.col[c][i] = out.col[c][i - 1]
        if c == columna:
            out.col[c][a // PASO - out.i0:z // PASO - out.i0] = [k.NAN] * ((z - a) // PASO)
    return out


@pytest.mark.parametrize("cambio", [0.0, 0.08, -0.08])
@pytest.mark.parametrize("dura", [300, 1800, k.HORA, 3 * k.HORA, 2 * k.DIA, 4 * k.DIA])
def test_un_silencio_del_oi_se_compara_con_lo_ultimo_bueno(dura, cambio):
    """De cinco minutos a cuatro dias sin contratos: si al volver son los mismos no sale nada; si no, un cambio y uno solo, con el tramo que
    nadie vio. Hasta dos dias se dice si es mucho; con cuatro no se ha medido, y sale sin clasificar."""
    a, fin, c = T0 - 10 * k.DIA, T0, k.CLASES["salto_oi"]
    s = k.Serie(T0 - 40 * k.DIA, fin)
    for i, t in enumerate(range(T0 - 40 * k.DIA, fin, PASO)):
        s.pon("oi", t, None if a <= t < a + dura else 1000.0 * (1.0004 if i % 7 < 3 else 1.0) * (1 + cambio if t >= a + dura else 1))
    vuelve, est = a + dura + PASO, k.Estado("normal", vista=T0 - 20 * k.DIA)
    assert k.avanza(c, est, k.marcas(c, s, "BTC", est.vista, a + dura)) == [] and est.sin == (a + PASO, "l")
    hechos = k.avanza(c, est, k.marcas(c, s, "BTC", est.vista, fin))
    if not cambio:
        assert [h for h in hechos if h.a != k.SIN_CLASE] == [] and all(abs(h.caso["cambio_pct"]) < 0.05 for h in hechos)
        return
    (h,) = hechos
    assert h.e == vuelve and h.de == "normal" and h.a == (k.SIN_CLASE if dura > 2 * k.DIA else "sube" if cambio > 0 else "baja")
    assert h.caso["silencio"] == {"desde": k.iso(a), "hasta": k.iso(vuelve), "minutos": dura // 60}
    assert h.caso["cambio_pct"] == pytest.approx(100 * cambio, abs=0.05)
    assert h.caso.get("en_minutos") == (None if dura < k.HORA else (dura + PASO) // 60)
    assert est.sin is None and est.callados == [(a + PASO, vuelve, "l")]


def test_la_linea_crece_con_la_raiz_del_tiempo():
    """El mismo salto de contratos que se avisa en una hora no se avisa si pudo tardar dos dias: 4 desviaciones de ese plazo, no de una hora."""
    s = k.Serie(0, 30 * k.DIA)
    azar = random.Random(3)
    s.col["oi"] = [1000.0 * math.exp(sum(azar.gauss(0, 2e-4) for _ in range(1))) for _ in range(30 * 288)]
    for lapso in (12, 13, 48, 49 * 12, 49 * 12 + 1):
        x = list(s.col["oi"])
        s.col["oi"][-lapso:-12] = [k.NAN] * (lapso - 12)
        s.memoria.clear()
        z, cambio, n, plazo = next(iter(k.salto_oi(s, 30 * k.DIA - PASO, 30 * k.DIA)))[1]
        antes = s.col["oi"][-1 - lapso]
        d = [math.log(b / a) for a, b in zip(s.col["oi"], s.col["oi"][12:-1], strict=False) if a == a and b == b]
        assert plazo == lapso * PASO and cambio == pytest.approx(s.col["oi"][-1] / antes - 1)
        assert z is None if lapso > 49 * 12 else z == pytest.approx(math.log(s.col["oi"][-1] / antes) / statistics.stdev(d) / math.sqrt(lapso / 12))
        s.col["oi"] = x


# ------------------------------------------------------------------------------------------------ el funding y cada cuanto se paga
def pagos(cada, dias=100, fin=T0, anuncia=(), tasa=lambda p: 1e-4 + 1e-6 * (p // k.HORA % 5)):
    """La serie de la fuente, hora a hora, con los pagos en las horas que dice `cada`: hora -> si se paga."""
    s, ultima = k.Serie(fin - dias * k.DIA, fin), 1e-4
    for h in range(fin - dias * k.DIA, fin, k.HORA):
        if cada(h):
            ultima = tasa(h)
        s.tasas[h] = ultima
    s.proximos = set(anuncia)
    k.pon_pagos(s)
    return s


def test_el_plazo_del_funding_sale_de_los_pagos():
    c, corte = k.CLASES["funding_intervalo"], T0 - 2 * k.DIA
    ocho = pagos(lambda h: h % k.PAGO == 0)
    assert set(ocho.cada.values()) == {k.PAGO} and len(ocho.pagos) == 300 and ocho.funding[T0 - k.PAGO] == ocho.tasas[T0 - k.PAGO]
    assert k.avanza(c, k.Estado(None), k.marcas(c, ocho, "BTC", T0 - 5 * k.DIA, T0)) == []
    cuatro = pagos(lambda h: h % (4 * k.HORA if h > corte else k.PAGO) == 0)
    (h,) = k.avanza(c, k.Estado(None), k.marcas(c, cuatro, "BTC", T0 - 5 * k.DIA, T0))
    assert (h.e, h.de, h.a, h.caso["cada_h"]) == (corte + 4 * k.HORA + k.SABIDO, "cada 8 h", "cada 4 h", 4)
    assert cuatro.funding[corte + 4 * k.HORA] == 2 * cuatro.tasas[corte + 4 * k.HORA] and cuatro.funding[corte] == cuatro.tasas[corte]
    (v,) = [v for e, v, _ in k.funding(cuatro, T0 - k.HORA * 4, T0) if v]
    assert v[0] == 2 * cuatro.tasas[T0 - 4 * k.HORA] and v[4] == 90 * 3 + 5  # 90 dias de pagos: los de 4 h son mas
    # a la misma tasa los pagos no se ven en la serie: lo dice la bolsa, y solo ella dice que el plazo vuelve a ser largo
    igual = pagos(lambda h: h % (4 * k.HORA) == 0, tasa=lambda p: 1e-4)
    assert set(igual.cada.values()) == {k.PAGO}
    dichos = {h for h in range(corte, T0 + 1, 4 * k.HORA) if h <= T0 - k.DIA} | {h for h in range(T0 - k.DIA, T0 + 1, k.PAGO)}
    igual = pagos(lambda h: h % (4 * k.HORA) == 0, tasa=lambda p: 1e-4, anuncia=dichos)
    assert [x.a for x in k.avanza(c, k.Estado(None), k.marcas(c, igual, "BTC", T0 - 5 * k.DIA, T0))] == ["cada 4 h", "cada 8 h"]


def test_el_extremo_pide_la_mitad_de_sus_90_dias():
    """Cada pago lleva delante uno mas que el anterior. Hay linea desde el que lleva 135, que a 8 h son 45 dias, y ni uno antes."""
    s = pagos(lambda h: h % k.PAGO == 0, dias=70)
    linea = {v[4]: v[1] == v[1] and v[2] == v[2] for _, v, _ in k.funding(s, T0 - 70 * k.DIA, T0 + k.SABIDO) if v}
    assert {134, 135} <= set(linea) and linea == {n: n >= 135 for n in linea}


def test_quien_empuja_vuelve_igual_o_distinto():
    """El mismo lider a los dos lados de un silencio de una hora no dice nada; otro, es un cambio y lleva el tramo sin ver."""
    c = k.CLASES["empuja"]
    spot, fut = (2.0, 0.0, 700), (0.0, 2.0, 700)
    for vuelve, salen in ((spot, []), (fut, [("spot", "futuros", {"desde": k.iso(2 * k.HORA), "hasta": k.iso(5 * k.HORA), "minutos": 120})])):
        est = k.Estado(None)
        marcas = [(k.HORA * (i + 1), v, "l") for i, v in enumerate((spot, spot, None, None, vuelve, vuelve))]
        hechos = k.avanza(c, est, iter(marcas))
        assert [(h.de, h.a, h.caso["silencio"]) for h in hechos] == salen


def test_un_oi_de_cero_es_sin_dato(entera):
    """La fuente a 0 es un fallo suyo: ni cae el 100 % ni entra en lo normal."""
    a = T0 - 4 * k.DIA
    s = silencio(entera, "nada", a, a)
    i = a // PASO - s.i0
    s.col["oi"][i:i + 6] = [0.0] * 6
    m = {e: v for e, v, _ in k.salto_oi(s, a, a + 2 * k.HORA)}
    assert all(m[a + PASO * j] is None for j in range(1, 7)) and m[a + PASO * 7] is not None


def test_lo_normal_son_los_anteriores_y_solo_lo_cerrado():
    """La desviacion es la de los `ventana` valores de ANTES, sin el que se juzga; y una vela sin cerrar no entra."""
    x = [3.0, -1.0, math.nan, 4.0, 1.0, -5.0, 9.0]
    for i, (z, n) in enumerate(k.desviaciones(x, 4, 3)):
        antes = [y for y in x[max(i - 4, 0):i] if y == y]
        assert n == len(antes)
        assert z == pytest.approx(x[i] / statistics.stdev(antes)) if n >= 3 else z != z
    s = k.Serie(0, 899)
    for t in (0, 300, 600):
        s.pon("c", t, 1.0)
    assert s.col["c"] == [1.0, 1.0]  # la de 600 cierra en 900


def test_el_estado_de_antes_que_dice_el_registro_no_es_un_cambio():
    """Si el registro retira un giro de en medio, el siguiente dice venir de otro estado: solo hay un cambio, el suyo."""
    s = k.Serie(0, k.DIA)
    s.giros = {"1h": [(7200, "lateral", "baja"), (14400, "sube", "baja"), (18000, "baja", "sube")]}
    c = k.CLASES["tendencia_1h"]
    assert [(h.e, h.de, h.a) for h in k.avanza(c, k.Estado(None), k.marcas(c, s, "BTC", 0, k.DIA))] == [(7200, "lateral", "baja"), (18000, "baja", "sube")]


@pytest.mark.parametrize(("minutos", "sale"), [(4, False), (5, True), (6, True)])
def test_un_hueco_son_cinco_minutos_seguidos(minutos, sale):
    s = k.Serie(0, k.DIA)
    s.tramos, s.oidas = {"deribit_perp": [(600, 6000), (6000 + 60 * minutos, k.DIA)]}, {"deribit_perp": 600}
    assert cortes(s) == ([(6300, "sin datos de 1 de 9", k.iso(6000), ["deribit_perp"], None)] if sale else [])


def cortes(s):
    c = k.CLASES["hueco"]
    hechos = k.avanza(c, k.Estado(c.inicial), k.marcas(c, s, "BTC", 0, s.hasta))
    return [(h.e, h.a, h.caso["inicio"], h.caso["bolsas"], h.caso.get("ya_callaban")) for h in hechos]


def test_un_corte_es_una_linea():
    """Las nueve bolsas callan a la vez, con un minuto de mas o de menos: una linea, no nueve; y volver no es otra."""
    s = k.Serie(0, k.DIA)
    s.oidas = dict.fromkeys(k.VENUES, 600)
    s.tramos = {v: [(600, 6000 + 60 * (i % 3)), (9000 + 60 * i, k.DIA)] for i, v in enumerate(k.VENUES)}
    assert cortes(s) == [(6300, "sin datos de 9 de 9", k.iso(6000), list(k.VENUES), None)]
    # Deribit calla antes: a los cinco minutos justos es el mismo corte; un minuto mas tarde, otro, y dice quien callaba ya
    for antes, salen in ((300, 1), (360, 2)):
        s.tramos = {v: [(600, 6000 - antes * (v == "deribit_perp")), (9000, k.DIA)] for v in k.VENUES}
        vistos = cortes(s)
        assert len(vistos) == salen and vistos[0][3] == ["deribit_perp"], vistos
    assert vistos[1][:3] == (6300, "sin datos de 9 de 9", k.iso(6000)) and vistos[1][4] == ["deribit_perp"]
    # una bolsa vuelve y otra cae: son tantas como antes, y aun asi es otro corte
    s.tramos = dict.fromkeys(k.VENUES, [(600, k.DIA)]) | {"okx_spot": [(600, 6000)], "okx_swap": [(600, 9000)], "bybit_spot": [(600, 6000), (8940, k.DIA)]}
    assert [x[1] for x in cortes(s)] == ["sin datos de 2 de 9", "sin datos de otras: 2 de 9"]


# ---------------------------------------------------------------------------------------------------- lo que le falta a la tabla
def test_compara_solo_anade():
    def cambio(e, de="x", a="y", lado=1):
        return k.Cambio(e, "c", de, a, lado, 1, {})

    def fila(e, de="x", a="y", lado=1, version=1):
        return k.Fila(e, version, de, a, lado, {})

    def dice(hechos, filas, firme=0):
        return [(h.e, h.de, h.a, h.lado, v) for h, v in k.compara("c", hechos, {f.e: f for f in filas}, 100, 200, firme)]

    assert dice([cambio(150)], [fila(150)]) == []
    assert dice([cambio(100), cambio(101), cambio(200), cambio(201)], []) == [(101, "x", "y", 1, 1), (200, "x", "y", 1, 1)]
    assert dice([], [fila(150, version=2)]) == [(150, "x", "x", 0, 3)]  # ya no sale: se queda donde estaba
    assert dice([], [fila(150, a="x", lado=0, version=2)]) == []  # ya estaba retirado
    assert dice([cambio(150)], [fila(150, a="x", lado=0, version=2)]) == [(150, "x", "y", 1, 3)]  # y vuelve a salir
    assert dice([cambio(150, a="z")], [fila(150)]) == [(150, "x", "z", 1, 2)]
    assert dice([cambio(150, a="z"), cambio(160)], [fila(150), fila(155)], firme=156) == [(160, "x", "y", 1, 1)]  # sin historia no corrige


@pytest.mark.parametrize(("clase_", "previa", "espera"), [
    ("empuja", None, (None, 1000)), ("salto_oi", None, ("normal", 1000)),
    ("empuja", 500, ("spot", 1000)), ("salto_oi", 500, ("normal", 1000)),  # viejo: lo que dura sigue, lo que rearma solo ya rearmo
    ("empuja", 1500, ("spot", 1500)), ("salto_oi", 1500, ("spot", 1500)),
])
def test_arranque(clase_, previa, espera):
    est = k.arranque(k.CLASES[clase_], previa and k.Fila(previa, 1, "x", "spot", 0, {"q": 1}), 1000)
    assert (est.a, est.vista) == espera


# --------------------------------------------------------------------------------------------- contradicciones, tope y textos
def f(id_, e, clase_, lado):
    return {"id": id_, "e": e, "clase": clase_, "lado": lado}


def test_contradice_a_60_minutos_justos_y_en_los_dos_sentidos():
    a = f(1, 0, "tendencia_1h", 1)
    assert k.contradicciones([a, f(2, 3600, "pasivo_1h", -1)]) == {1: [2], 2: [1]}
    assert k.contradicciones([a, f(2, 3601, "pasivo_1h", -1)]) == {}
    assert k.contradicciones([a, f(2, 60, "pasivo_1h", 1)]) == {} == k.contradicciones([a, f(2, 60, "tendencia_1h", -1)])
    assert k.contradicciones([a, f(2, 60, "empuja", 0)]) == {}
    assert k.contradicciones([a, f(2, 60, "pasivo_1h", -1), f(3, 60, "ballena", -1)]) == {1: [2, 3], 2: [1], 3: [1]}


def test_el_tope_es_de_lo_que_se_ensena():
    filas = [f(i, 7200 + 60 * i, "empuja", 0) for i in range(1, 6)] + [f(9, 7199, "empuja", 0), f(10, 10800, "empuja", 0)]
    caben, mas = k.reparte(filas)
    assert [x["id"] for x in caben] == [9, 1, 2, 3, 10]
    assert mas == [{"hora": k.iso(7200), "n": 2, "ids": [4, 5], "clases": ["empuja"], "texto": "y 2 cambios más"}]
    assert k.reparte(filas[:3])[1] == [] and k.reparte(filas[:4])[1][0]["texto"] == "y 1 cambio más"
    caben, mas = k.reparte([*filas, f(0, 7230, "hueco", 0)])  # un corte nuestro sale siempre y no le quita sitio a nadie
    assert [x["id"] for x in caben] == [9, 0, 1, 2, 3, 10] and mas[0]["ids"] == [4, 5]
    # uno que llega tarde a la misma hora no quita a los que ya se enseñaban
    assert [x["id"] for x in k.reparte([*filas, f(11, 7201, "empuja", 0)])[0]] == [9, 1, 2, 3, 10]


def todos_los_textos():
    casos = {
        "tendencia": ["sube", "baja"], "ballena": ["compran", "venden"], "pasivo": ["acumulacion", "distribucion"],
        "divergencia": ["alcista", "bajista", "ambas"], "rango": ["en rango", "sale por arriba", "sale por abajo"], "regimen": list(k.NIVELES),
        "salto": ["sube", "baja"], "funding_signo": ["positivo", "negativo"], "funding_extremo": ["alto", "bajo"], "empuja": ["spot", "futuros"],
        "hueco": ["sin datos de 2 de 9"], "funding_intervalo": ["cada 4 h"]}
    caso = {"cambio_pct": -3.456, "desde": 61234.5, "hasta": 62345.0, "tasa_8h_pct": -0.0123, "inicio": "2026-12-22T09:00:00Z", "cada_h": 4,
            "bolsas": ["bybit_spot", "deribit_perp"], "silencio": {"desde": "2026-12-22T09:00:00Z", "hasta": "2026-12-22T11:05:00Z", "minutos": 125}}
    for c in k.CLASES:
        for a in casos.get(c) or casos[c.partition("_")[0]]:
            yield c, a, k.texto("BTC", c, "cada 8 h" if c == "funding_intervalo" else "medio", a, caso)


def test_los_textos_no_aconsejan_y_llevan_su_medida():
    prohibido = re.compile(r"\b(compra|vende|entra ya|cierra|mueve (el|tu) stop|debes?|deberías|conviene|aprovecha|recomend\w*|objetivo|subirá|bajará)\b", re.I)
    vistos = 0
    for c, a, t in todos_los_textos():
        vistos += 1
        limpio = t.replace("menos compra agresiva", "").replace("Órdenes grandes venden", "").replace("Órdenes grandes compran", "")
        assert not prohibido.search(limpio) and "{" not in t and "`" not in t and "**" not in t, t
        assert t.endswith(" No se pudo mirar durante 2 h 5 min: ocurrió en algún momento entre el 2026-12-22 a las 09:00 UTC y el 2026-12-22 a las 11:05 UTC."), t
        assert not re.search(r"\bgente\b|elige por ti|Entrar largo", t), t
        m = k.medido(c, a)
        assert m["clase_medida"] in ("RUIDO", "SIN CALIBRAR", "HECHO") and (m["n"] > 0 or c == "funding_intervalo")
        assert m["clase_medida"] != "SIN CALIBRAR" or m["recorrido_24h_sigmas"] is m["direccion_24h_sigmas"] is None
    assert vistos > 30 and k.medido("pasivo_8h", "acumulacion")["clase_medida"] == "SIN CALIBRAR"


def test_los_textos_del_diseno_palabra_por_palabra():
    dice = {(c, a): t.split(" No se pudo mirar")[0] for c, a, t in todos_los_textos()}
    assert dice["tendencia_1h", "baja"] == ("BTC pasa a máximos y mínimos más bajos en velas de 1 hora. Describe lo que ya pasó: medido, "
                                            "no adelanta hacia dónde va.")
    assert dice["pasivo_1h", "acumulacion"] == ("Ventas agresivas absorbidas y spot comprando, en 1 hora. Medido dentro de un rango: la operación al alza "
                                                "simulada tras este aviso dio de media −0,24 %, con costes y hasta 24 horas (255 casos, enero de 2024 a junio "
                                                "de 2025, los tres marcos juntos).")
    assert dice["divergencia_1h", "bajista"] == ("Divergencia bajista de 1 hora: máximo más alto con menos compra agresiva. Sale a menudo contra la "
                                                 "tendencia de 1 hora. Medido, no adelanta hacia dónde va.")
    assert dice["funding_extremo", "alto"] == ("El funding de Binance (-0,0123 % por 8 horas, cobrado cada 4 horas) está entre el 5 % más alto de los "
                                               "últimos 90 días. Medido, no dice qué hará el precio.")
    assert dice["funding_intervalo", "cada 4 h"] == ("Binance pasa a cobrar el funding de BTC cada 4 horas (antes, cada 8 horas). Aquí la tasa se sigue "
                                                     "dando por 8 horas.")
    assert dice["empuja", "spot"] == "Ahora empuja spot (antes, futuros). Este cambio dura unas 16 horas de mediana."
    assert dice["hueco", "sin datos de 2 de 9"] == ("Sin datos de Bybit (spot) y Deribit desde las 09:00 UTC. Lo que dependa de esas bolsas sale como sin dato, "
                                                    "no como cero.")
    assert dice["rango", "en rango"] == "BTC entra en rango entre 61.234 y 62.345."
    assert dice["salto_oi", "baja"] == ("Los contratos abiertos bajan de golpe un 3,46 % en BTC (contados en monedas). Se cierran contratos, no se sabe de "
                                        "qué lado.")
    assert "Se abren contratos nuevos" in k.texto("BTC", "salto_oi", "normal", "sube", {"cambio_pct": 3.0})
    largo = {"cambio_pct": 8.0, "en_minutos": 185}
    assert k.texto("BTC", "salto_oi", "normal", "sube", largo) == (
        "Hay un 8,00 % más de contratos abiertos en BTC (contados en monedas) que 3 h 5 min antes, en la última lectura con que comparar. "
        "Es más de lo habitual para ese tiempo. Se abren contratos nuevos, no se sabe de qué lado.")
    assert k.texto("BTC", "salto_oi", "normal", k.SIN_CLASE, largo).endswith("No hay con qué decir si es mucho o poco para ese tiempo: sin clasificar.")


def test_el_fichero_de_lo_medido_es_el_de_sus_tablas():
    p = subprocess.run([sys.executable, "tools/genera_cambios_medido.py", "--comprueba"], cwd=RAIZ, capture_output=True, text=True, check=False)
    assert p.returncode == 0, p.stdout + p.stderr
    assert set(json.loads((RAIZ / "app/cambios_medido.json").read_text(encoding="utf-8"))["sigma"]["pesos"]) == {"BTC", "ETH", "SOL"}


def test_numero():
    assert [k.numero(12345.6), k.precio(98765.4), k.precio(123.456), k.numero(-0.5)] == ["12.345,60", "98.765", "123,46", "-0,50"]
