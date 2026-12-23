"""T33 · La lambda de futuros y spot (app/impacto_flujo.py): series hechas a mano con la respuesta conocida, y la lectura
sobre minutos, marcas, coberturas, velas y huecos plantados."""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
from collections import Counter
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import asyncpg
import httpx
import numpy as np
import pytest

import app.api as api
from app import impacto_flujo as I
from app.orderflow import DESMARCA_SQL, MARCA_MINUTO_SQL, VENUES_CELDA, VENUES_SPOT

MIN = timedelta(minutes=1)
US = timedelta(microseconds=1)
FIN = datetime(2026, 11, 20, 14, tzinfo=UTC)
AHORA = FIN + timedelta(minutes=20)
RUTA = "/" + "api" + "/impacto-flujo"
PERP = "BTCUSDT_PERP.A"
N = I.BLOQUES_DIA


def serie(futuros, spot, bp, fuera=(), inicio=FIN - I.DIA):
    """Bloques validos con esos flujos (millones) y esos movimientos (pb)."""
    return {i: {"ts": inicio + i * I.BLOQUE, "abre": 100.0, "cierra": 100 * (1 + m / 1e4), "bp": m, "futuros": f, "spot": s}
            for i, (f, s, m) in enumerate(zip(futuros, spot, bp, strict=True)) if i not in fuera}


def ruidosa(semilla, lam=0.5, lam_spot=3.0, ordenada=0.0, n=N, rho=0.4):
    """Movimiento = ordenada + lam·futuros + lam_spot·spot + ruido con memoria entre bloques."""
    a = random.Random(semilla)
    f, s = [a.gauss(0, 20) for _ in range(n)], [a.gauss(0, 2) for _ in range(n)]
    e, bp = 0.0, []
    for x, y in zip(f, s, strict=True):
        e = rho * e + a.gauss(0, 6)
        bp.append(ordenada + lam * x + lam_spot * y + e)
    return f, s, bp


# ---------------------------------------------------------------------------------------------- la regresion
def test_recupera_la_lambda_conocida_y_su_ordenada():
    f, s, bp = ruidosa(1, ordenada=0)
    sin, _ = I.lambdas(serie(f, s, bp))
    con, _ = I.lambdas(serie(f, s, [m + 7 for m in bp]))
    j = sin["conjunta"]
    assert j["futuros"]["ic95"][0] < 0.5 < j["futuros"]["ic95"][1] and j["spot"]["ic95"][0] < 3 < j["spot"]["ic95"][1]
    assert sin["futuros"]["ic95"][0] < 0.5 < sin["futuros"]["ic95"][1]
    assert not sin["futuros"]["contiene_cero"] and sin["futuros"]["n_bloques"] == N
    # una deriva de 7 pb por bloque va a la ordenada y a nada mas
    assert con["futuros"]["bp_por_musd"] == sin["futuros"]["bp_por_musd"] and con["futuros"]["r2"] == sin["futuros"]["r2"]
    assert con["futuros"]["ordenada_bp"] - sin["futuros"]["ordenada_bp"] == pytest.approx(7, abs=2e-4)


def test_el_intervalo_cubre_la_verdad_las_veces_que_dice():
    """200 series con flujo y ruido con memoria: el robusto cubre cerca del 95 %; el clasico se queda corto."""
    robusto = clasico = 0
    for semilla in range(200):
        a = random.Random(semilla)
        f, e, xs, ys = 0.0, 0.0, [], []
        for _ in range(N):
            f, e = 0.7 * f + a.gauss(0, 10), 0.7 * e + a.gauss(0, 5)
            xs.append(f)
            ys.append(0.5 * f + e)
        aj = I.ajusta(ys, {"futuros": xs})
        aparte = abs(aj["pendientes"]["futuros"] - 0.5)
        robusto += aparte <= I.Z95 * I.error_robusto(list(range(N)), aj, "futuros")
        clasico += aparte <= I.Z95 * aj["sigma"] / aj["propia"]["futuros"] ** 0.5
    assert robusto >= 176, robusto  # 88 %: Newey-West cubre algo menos que lo nominal con esta memoria
    assert clasico <= robusto - 15, (clasico, robusto)


@pytest.mark.parametrize("dos", [False, True])
def test_igual_que_la_formula_de_matrices(dos):
    """La pendiente, el error de Newey-West con bloques que faltan y la pendiente sin cada bloque, contra algebra directa."""
    f, s, bp = ruidosa(3)
    v = serie(f, s, bp, fuera={0, 10, 11, 57, 200, 287})
    ind, y = list(v), np.array([b["bp"] for b in v.values()])
    xs = {k: [b[k] for b in v.values()] for k in (("futuros", "spot") if dos else ("spot",))}
    X = np.column_stack([np.ones(len(y)), *xs.values()])
    inv = np.linalg.inv(X.T @ X)
    beta = inv @ X.T @ y
    e = y - X @ beta
    G = np.zeros((N, X.shape[1]))  # los que faltan aportan 0, en su sitio del reloj
    G[ind] = X * e[:, None]
    S = G.T @ G
    ancho = I.retardos(len(y))
    for lag in range(1, ancho + 1):
        C = G[lag:].T @ G[:-lag]
        S += (1 - lag / (ancho + 1)) * (C + C.T)
    V = inv @ S @ inv * len(y) / (len(y) - X.shape[1])
    aj = I.ajusta(list(y), xs)
    assert aj["ordenada"] == pytest.approx(beta[0]) and aj["r2"] == pytest.approx(1 - e @ e / ((y - y.mean()) ** 2).sum())
    servidas, _ = I.lambdas(v)
    for j, k in enumerate(xs, 1):
        assert aj["pendientes"][k] == pytest.approx(beta[j])
        assert I.error_robusto(ind, aj, k) == pytest.approx(V[j, j] ** 0.5)
        sin = [np.linalg.lstsq(np.delete(X, i, 0), np.delete(y, i), rcond=None)[0][j] for i in range(len(y))]
        peor = max(range(len(y)), key=lambda i: abs(sin[i] - beta[j]))  # noqa: B023
        d = (servidas["conjunta"][k] if dos else servidas[k])["bloque_que_mas_pesa"]
        assert d["desde"] == I.iso(list(v.values())[peor]["ts"])
        assert d["bp_por_musd_sin_el"] == pytest.approx(sin[peor], abs=1e-4)


def test_el_intervalo_servido_cuenta_los_retardos_por_el_reloj():
    """Falta un bloque de cada tres y el flujo y el ruido tienen memoria: contar los retardos por orden, y no por reloj, da otro
    error. El que se sirve, solo y en la conjunta, es el del reloj."""
    a, f, e, xs, ys = random.Random(2), 0.0, 0.0, [], []
    for _ in range(N):
        f, e = 0.9 * f + a.gauss(0, 10), 0.9 * e + a.gauss(0, 5)
        xs.append(f)
        ys.append(0.5 * f + e)
    v = serie(xs, [a.gauss(0, 2) for _ in range(N)], ys, fuera=range(1, N - 12, 3))
    y, r = [b["bp"] for b in v.values()], I.lambdas(v)[0]
    for nombres, c in ((("futuros",), r["futuros"]), (I.NOMBRES, r["conjunta"]["futuros"])):
        aj = I.ajusta(y, {k: [b[k] for b in v.values()] for k in nombres})
        reloj, orden = (I.error_robusto(list(i), aj, "futuros") for i in (v, range(len(v))))
        assert abs(reloj - orden) > 0.02 * reloj
        assert c["error_robusto"] == pytest.approx(reloj, abs=5.1e-5)
        pend = aj["pendientes"]["futuros"]
        assert c["ic95"] == pytest.approx([pend - I.Z95 * reloj, pend + I.Z95 * reloj], abs=5.1e-5)


def test_un_bloque_enorme_se_dice_y_no_se_recorta():
    """600 M en un bloque que no movio el precio, contra bloques de 20 M: tumba la pendiente de 0,5 a menos de 0,1. No se recorta;
    la respuesta senala el bloque y lo que valdria sin el."""
    f, s, bp = ruidosa(5, lam_spot=0)
    limpio, _ = I.lambdas(serie(f, s, bp, fuera={100}))
    f[100], bp[100] = 600.0, 0.0
    r, _ = I.lambdas(serie(f, s, bp))
    c = r["futuros"]
    assert limpio["futuros"]["bp_por_musd"] == pytest.approx(0.5, abs=0.06) and 0 < c["bp_por_musd"] < 0.15
    assert c["bloque_que_mas_pesa"] == {"desde": I.iso(FIN - I.DIA + 100 * I.BLOQUE), "neto_musd": 600.0, "movimiento_bp": 0.0,
                                        "bp_por_musd_sin_el": limpio["futuros"]["bp_por_musd"],
                                        "cambio_pct": pytest.approx(100 * (limpio["futuros"]["bp_por_musd"] / c["bp_por_musd"] - 1), abs=0.2),
                                        "aviso": True}
    aviso = (". Aviso: un solo bloque pesa mucho, el de los 5 min desde las 22:20 UTC del 2026-11-19 (600,00 M USD netos de compra y el "
             f"precio 0,0 pb): con el flujo de futuros solo, la pendiente es {I._coma(c['bp_por_musd'], 3, True)} pb por millon; sin ese "
             f"bloque seria {I._coma(limpio['futuros']['bp_por_musd'], 3, True)}")
    assert c["lectura"] == I._lectura("futuros", c) + aviso and "Aviso" not in r["spot"]["lectura"] + limpio["futuros"]["lectura"]
    # en la conjunta va detras de su mercado, con lo que valdria alli
    futuros, dice, spot = r["conjunta"]["lectura"].split(". ")[:3]
    assert futuros.startswith("futuros: no anade") and dice.startswith("Aviso: un solo bloque") and spot.startswith("spot: ")
    assert r["conjunta"]["futuros"]["bloque_que_mas_pesa"]["aviso"] and "Aviso" not in limpio["conjunta"]["lectura"]


@pytest.mark.parametrize("neto, dice", [(-201.905, "201,91 M USD netos de venta y"), (0.004, "0,00 M USD netos y"), (-0.004, "0,00 M USD netos y")])
def test_el_aviso_dice_el_lado_y_a_cero_ninguno(neto, dice):
    b = {"desde": "2026-12-14T08:35:00.000Z", "neto_musd": neto, "movimiento_bp": -33.29, "bp_por_musd_sin_el": 0.4706, "aviso": True}
    assert I._aviso("la cifra", {"bp_por_musd": 0.3794, "bloque_que_mas_pesa": b}) == (
        ". Aviso: un solo bloque pesa mucho, el de los 5 min desde las 08:35 UTC del 2026-12-14 (" + dice
        + " el precio -33,3 pb): la cifra es +0,379 pb por millon; sin ese bloque seria +0,471")
    assert I._aviso("la cifra", {"bp_por_musd": 0.3794, "bloque_que_mas_pesa": {**b, "aviso": False}}) == ""


@pytest.mark.parametrize("signo", [1, -1])
def test_borde_del_25_por_ciento_y_de_los_errores(signo):
    u = 1e-9
    assert not I.pesa_mucho(signo * 0.5, 2.0, 0.001, False) and I.pesa_mucho(signo * (0.5 + u), 2.0, 0.001, False)
    assert not I.pesa_mucho(signo * 0.5, -2.0, 0.001, False) and I.pesa_mucho(signo * (0.5 + u), -2.0, 0.001, False)
    # cerca de 0 el porcentaje no cuenta, sino 1,96 errores
    assert not I.pesa_mucho(signo * I.Z95, 0.01, 1.0, True) and I.pesa_mucho(signo * (I.Z95 + u), 0.01, 1.0, True)
    assert I.pesa_mucho(signo * float("inf"), 1.0, 1.0, False) and not I.pesa_mucho(0.0, 0.0, 0.0, True)


def test_en_la_conjunta_y_con_el_0_dentro_no_avisa_por_el_porcentaje():
    """Una pendiente casi 0 cambia mucho en tanto por ciento con cualquier bloque: eso no es un aviso."""
    f, s, bp = ruidosa(9, lam=0.0, lam_spot=3)
    r, _ = I.lambdas(serie(f, s, bp))
    for c in (r["futuros"], r["conjunta"]["futuros"]):
        b = c["bloque_que_mas_pesa"]
        assert c["contiene_cero"] and b["cambio_pct"] > 25 and not b["aviso"]
    assert "Aviso" not in r["futuros"]["lectura"] + r["conjunta"]["lectura"]
    # ni en la conjunta con el 0 fuera: 33 % de cambio, dentro de lo que ya admite su intervalo
    v = juntos(1, 0.5, 1.8)
    v[50] = {**v[50], "futuros": 0.0, "spot": 4.0, "bp": -30.0}
    c = I.lambdas(v)[0]["conjunta"]["spot"]
    assert not c["contiene_cero"] and c["bloque_que_mas_pesa"]["cambio_pct"] > 30 and not c["bloque_que_mas_pesa"]["aviso"]


def test_si_un_solo_bloque_trae_todo_el_flujo_sin_el_no_hay_pendiente():
    f = [0.0] * N
    f[7] = 50.0
    r, _ = I.lambdas(serie(f, [0.0] * N, [1.0, -1.0] * (N // 2)))
    b = r["futuros"]["bloque_que_mas_pesa"]
    assert b["bp_por_musd_sin_el"] is None and b["cambio_pct"] is None and b["aviso"]
    assert r["futuros"]["lectura"].endswith("50,00 M USD netos de compra y el precio -1,0 pb): con el flujo de futuros solo, la pendiente es "
                                            f"{I._coma(r['futuros']['bp_por_musd'], 3, True)} pb por millon; sin ese bloque no habria pendiente que medir")


@pytest.mark.parametrize("valor", [0.0, 3.7])
def test_flujo_sin_variacion_no_da_pendiente(valor):
    f, s, bp = ruidosa(6)
    v = serie([valor] * N, s, bp)
    r, aj = I.lambdas(v)
    assert r["conjunta"]["correlacion_flujos"] == {"r": None, "n_bloques": N, "motivo": "el flujo neto de futuros no vario en la ventana"}
    assert "de futuros y el de spot no" in I.correlacion(serie([valor] * N, [0.0] * N, bp))["motivo"]
    assert r["futuros"]["bp_por_musd"] is None and "no vario" in r["futuros"]["motivo"]
    assert r["conjunta"]["futuros"] is None and r["conjunta"]["spot"] is None and "futuros" in r["conjunta"]["motivo"]
    assert r["spot"]["bp_por_musd"] is not None
    a = I.absorcion(v, aj, r, FIN)
    assert a["futuros"]["residuo_sigmas"] is None and a["futuros"]["motivo"] == r["futuros"]["motivo"]
    assert a["spot"]["residuo_sigmas"] is not None


def test_dos_flujos_a_la_par_no_se_reparten():
    f, _, bp = ruidosa(7)
    r, _ = I.lambdas(serie(f, [x / 10 for x in f], bp))
    assert "a la par" in r["conjunta"]["motivo"] and r["futuros"]["bp_por_musd"] and r["spot"]["bp_por_musd"]
    assert r["conjunta"]["correlacion_flujos"] == {"r": 1.0, "n_bloques": N, "motivo": None}
    assert I.correlacion(serie(f, [-x for x in f], bp))["r"] == -1


def juntos(semilla, lam, lam_spot, parte=0.1, propio=1.0, fuera=()):
    """El spot es una parte de los futuros mas algo propio: los dos flujos se mueven juntos."""
    a = random.Random(semilla)
    f = [a.gauss(0, 20) for _ in range(N)]
    s = [parte * x + a.gauss(0, propio) for x in f]
    return serie(f, s, [lam * x + lam_spot * y + a.gauss(0, 6) for x, y in zip(f, s, strict=True)], fuera)


def test_la_conjunta_dice_lo_que_anade_cada_uno_y_lo_que_explica_solo():
    """El precio solo sigue a los futuros y el spot va con ellos: solo explica, y a los futuros no les anade nada."""
    v = juntos(3, 0.5, 0.0, fuera={5, 6, 90})
    r, _ = I.lambdas(v)
    j, solo = r["conjunta"], r["spot"]
    assert j["spot"]["contiene_cero"] and not solo["contiene_cero"] and not j["futuros"]["contiene_cero"]
    c = j["correlacion_flujos"]
    x = np.corrcoef([b["futuros"] for b in v.values()], [b["spot"] for b in v.values()])[0, 1]
    assert c == {"r": pytest.approx(x, abs=5.1e-5), "n_bloques": N - 3, "motivo": None} and 0.85 < x < 0.95
    futuros, spot, cola = j["lectura"].split(". ")
    assert futuros == I._lectura("futuros, en la cuenta conjunta", j["futuros"])  # con su nombre: suelta da otra cifra
    assert spot == (f"spot: no anade nada medible a lo que ya cuenta el flujo de futuros ({I._intervalo(j['spot'])}, contiene el 0); por si "
                    f"solo si lo explica: {I._coma(solo['bp_por_musd'], 3, True)} pb por cada millon neto de compra, R2 {I._coma(solo['r2'])}")
    assert cola == (f"Cada una, con el flujo del otro mercado ya descontado; la correlacion entre los dos flujos es {I._coma(x, 2, True)} "
                    f"en {N - 3} bloques")
    assert I.NO_EXPLICA not in j["lectura"]


def test_la_conjunta_al_reves_y_cuando_ninguno_explica():
    v = juntos(4, 0.0, 5.0)  # el precio sigue al spot: los que no anaden son los futuros
    r, _ = I.lambdas(v)
    assert r["conjunta"]["lectura"].startswith("futuros: no anade nada medible a lo que ya cuenta el flujo de spot (")
    assert "por si solo si lo explica: +0," in r["conjunta"]["lectura"].split(". ")[0]
    r, _ = I.lambdas(juntos(4, 0.0, 0.0))
    assert r["conjunta"]["lectura"].count(", y por si solo tampoco explica el movimiento") == 2
    assert "si lo explica" not in r["conjunta"]["lectura"]
    # lo contrario: el efecto del spot lo tapan los futuros, y solo sale con los dos a la vez
    r, _ = I.lambdas(juntos(6, 0.5, -4.0))
    assert r["spot"]["contiene_cero"] and not r["conjunta"]["spot"]["contiene_cero"]
    assert r["conjunta"]["lectura"].split(". ")[1] == (
        I._lectura("spot, en la cuenta conjunta", r["conjunta"]["spot"]) + "; por si solo no explica el movimiento")


# ------------------------------------------------------------------------------ las frases, leidas sin mirar como se hacen
_X = r"([+-]?\d+,\d+)"
_IC = rf"intervalo del 95 %: {_X} a {_X}"
_NADA = r"el flujo no explica el movimiento: el intervalo del 95 % contiene el 0"
_BLOQUE = (rf"Aviso: un solo bloque pesa mucho, el de los 5 min desde las (\d\d:\d\d) UTC del (\d{{4}}-\d\d-\d\d) \({_X} M USD netos"
           rf"(?: de (compra|venta))? y el precio {_X} pb\): ")
_SIN = rf" es {_X} pb por millon; sin ese bloque (?:seria {_X}|no habria pendiente que medir)"
_M = "(futuros|spot)"
# Cada frase entera, y el nombre con el que llama a cada numero suyo ({}: el mercado que dice). «sola» y «junta» son las dos cuentas.
FRASES = [(re.compile(p), nombres) for p, nombres in (
    (rf"{_M}: por cada millon neto de compra el precio se movio {_X} pb en el mismo bloque \({_IC}\)", "sola sola.bajo sola.alto"),
    (rf"{_M}: {_NADA}", ""),
    (rf"{_M}, en la cuenta conjunta: por cada millon neto de compra el precio se movio {_X} pb en el mismo bloque \({_IC}\)"
     rf"(?:; por si solo no explica el movimiento|; por si solo, {_X} pb)?", "junta junta.bajo junta.alto sola"),
    (rf"{_M}: no anade nada medible a lo que ya cuenta el flujo de (?:futuros|spot) \({_IC}, contiene el 0\)(?:, y por si solo tampoco "
     rf"explica el movimiento|; por si solo si lo explica: {_X} pb por cada millon neto de compra, R2 {_X})",
     "junta.bajo junta.alto sola sola.r2"),
    (rf"{_BLOQUE}con el flujo de {_M} solo, la pendiente{_SIN}", "AVISO sola sola.sin"),
    (rf"{_BLOQUE}en la cuenta conjunta la pendiente de {_M}{_SIN}", "AVISO junta junta.sin"),
    (rf"Cada una, con el flujo del otro mercado ya descontado; la correlacion entre los dos flujos es {_X} en (\d+) bloques", "TODOS r n"),
    (rf"El flujo de {_M} sale con un signo por si solo y con el contrario en la cuenta conjunta porque los dos flujos se mueven "
     rf"(?:juntos|en sentidos contrarios) \(correlacion {_X} en (\d+) bloques\): por si solo carga tambien con lo que acompana al de "
     r"(?:futuros|spot)", "GIRO r n"),
)]


def leidas(texto):
    """Lo que dice cada frase: {(mercado, nombre de la cifra): valor escrito}. Una frase que no se sabe leer es un fallo."""
    for frase in texto.split(". "):
        m, nombres = next(((m, n) for p, n in FRASES if (m := p.fullmatch(frase))), (None, ""))
        assert m, f"no se sabe de que cifra habla: {frase}"
        g, nombres = list(m.groups()), nombres.split()
        if nombres[:1] == ["AVISO"]:
            (hora, dia, neto, lado, movido, mercado), g, nombres = g[:6], g[6:], nombres[1:]
            clave = nombres[0]
            yield {(mercado, clave + ".bloque"): f"{dia}T{hora}", (mercado, clave + ".neto"): (neto, lado), (mercado, clave + ".movido"): movido,
                   **{(mercado, k): v if v is not None else "sin pendiente" for k, v in zip(nombres, g, strict=True)}}
        elif nombres[:1] in (["TODOS"], ["GIRO"]):
            yield dict(zip((("los dos", "r"), ("los dos", "n")), g[-2:], strict=True))
        else:
            yield {(g[0], k): v for k, v in zip(nombres, g[1:], strict=True) if v is not None}


def cifras(r):
    """Las mismas cifras, de la parte de la respuesta que no son frases, escritas como las frases."""
    junta = r["conjunta"]
    c = junta["correlacion_flujos"]
    fuera = {("los dos", "n"): str(c["n_bloques"])}
    if c["r"] is not None:
        fuera["los dos", "r"] = I._coma(c["r"], 2, True)
    for k in I.NOMBRES:
        for cual, x in (("sola", r[k]), ("junta", junta[k])):
            if x is None or x["bp_por_musd"] is None:
                continue
            b, neto = x["bloque_que_mas_pesa"], x["bloque_que_mas_pesa"]["neto_musd"]
            sin = b["bp_por_musd_sin_el"]
            fuera |= {(k, cual): I._coma(x["bp_por_musd"], 3, True), (k, cual + ".bajo"): I._coma(x["ic95"][0], 3, True),
                      (k, cual + ".alto"): I._coma(x["ic95"][1], 3, True), (k, cual + ".bloque"): b["desde"][:16],
                      (k, cual + ".neto"): (I._coma(abs(neto)), None if not round(neto, 2) else "compra" if neto > 0 else "venta"),
                      (k, cual + ".movido"): I._coma(b["movimiento_bp"], 1, True),
                      (k, cual + ".sin"): "sin pendiente" if sin is None else I._coma(sin, 3, True)}
        if r[k].get("r2") is not None:
            fuera[k, "sola.r2"] = I._coma(r[k]["r2"])
    return fuera


def revisa(r):
    """Cada numero de cada frase es una cifra de la respuesta; ninguna pareja de frases da dos valores a la misma; y, sin saber
    nada de cifras, ninguna frase se repite cambiando solo un numero de los suyos."""
    if r["conjunta"].get("lectura"):  # con signos contrarios y sin el 0, el porque va delante de las cifras; y si no, no va
        reves = [k for k in I.NOMBRES if all(x["ic95"][0] * x["ic95"][1] > 0 for x in (r[k], r["conjunta"][k]))
                 and r[k]["bp_por_musd"] * r["conjunta"][k]["bp_por_musd"] < 0]
        assert len(reves) <= 1 and [f"El flujo de {k} sale" for k in reves] == re.findall(r"^El flujo de \w+ sale", r["conjunta"]["lectura"])
        assert r["conjunta"]["lectura"].count("con el contrario") == len(reves)
    textos = [x["lectura"] for x in (r["futuros"], r["spot"], r["conjunta"]) if x.get("lectura")]
    de_verdad, dicho, moldes = cifras(r), {}, {}
    for texto in textos:
        for cosas in leidas(texto):
            for k, v in cosas.items():
                assert de_verdad.get(k) == v, (k, v, de_verdad.get(k), texto)
                assert dicho.setdefault(k, v) == v, (k, v, dicho[k])
        for frase in texto.split(". "):
            # sin los numeros ni el bloque: dos avisos con las mismas palabras y otra cifra son los que se contradecian
            molde = re.sub(r"[+-]?\d+(,\d+)?", "#", re.sub(r"\(.*?\)", "()", frase))
            assert moldes.setdefault(molde, frase) == frase, (frase, moldes[molde])
    return " | ".join(textos)


def con_bloque(desde, hora_fin, semilla, sin_sola, sin_junta, con_sola, ruido=3.0, rho=0.5, neto=(300.0, 40.0)):
    """24 h con un bloque enorme a la hora dada y las pendientes del spot pedidas: `sin_sola` y `sin_junta` sin ese bloque (exactas),
    `con_sola` con el. Lo demas de la forma sale de ahi. El bloque tiene que ser asi de grande: en la conjunta solo avisa el que
    carga con cerca de la mitad de la variacion propia del flujo."""
    a = np.random.default_rng(semilla)
    inicio = hora_fin - I.DIA
    k = (desde - inicio) // I.BLOQUE
    f = a.normal(0, 20, N)
    s = rho * f / 10 + a.normal(0, 2 * (1 - rho * rho) ** 0.5, N)
    f[k], s[k] = neto
    otros = np.arange(N) != k
    X = np.column_stack([np.ones(N - 1), f[otros], s[otros]])
    e = a.normal(0, ruido, N - 1)
    e -= X @ np.linalg.lstsq(X, e, rcond=None)[0]
    de_f = np.polyfit(s[otros], f[otros], 1)[0]  # lo que el spot solo recoge de los futuros
    y = np.zeros(N)
    y[otros] = X @ [0.0, (sin_sola - sin_junta) / de_f, sin_junta] + e
    p0 = np.polyfit(s, y, 1)[0]  # la pendiente con el bloque es lineal en lo que se movio el precio en el
    y[k] = 1.0
    p1 = np.polyfit(s, y, 1)[0]
    y[k] = (con_sola - p0) / (p1 - p0)
    return serie(f.tolist(), s.tolist(), y.tolist(), inicio=inicio)


# BTC, 2026-11-20 01Z: el spot solo +2,264, y sin el bloque de las 20:25 +3,237; en la conjunta, sin el, +1,040. Las otras 19 horas
# de esa forma (11-20 y 12-01/02) son la misma ventana corrida y otras semillas: sus cifras no estan en el UCS.
VEINTE = [(datetime(2026, 11, 19, 20, 25, tzinfo=UTC), datetime(2026, 11, 20, 1, tzinfo=UTC) + h * I.HORA, h) for h in range(10)] + [
    (datetime(2026, 12, 1, 14, 35, tzinfo=UTC), datetime(2026, 12, 1, 18, tzinfo=UTC) + h * I.HORA, 10 + h) for h in range(10)]


@pytest.mark.parametrize("desde, fin, semilla", VEINTE)
def test_el_mismo_bloque_en_dos_avisos_dice_de_que_cifra_habla_cada_uno(desde, fin, semilla):
    r, _ = I.lambdas(con_bloque(desde, fin, semilla, 3.237, 1.040, 2.264, neto=((300.0, 40.0), (-500.0, -40.0))[semilla % 2]))
    solo, junta = r["spot"], r["conjunta"]["spot"]
    assert not solo["contiene_cero"] and junta["contiene_cero"]  # la forma de aquellas horas
    for c, con, sin in ((solo, 2.264, 3.237), (junta, junta["bp_por_musd"], 1.040)):
        b = c["bloque_que_mas_pesa"]
        assert b["aviso"] and b["desde"] == I.iso(desde) and (c["bp_por_musd"], b["bp_por_musd_sin_el"]) == pytest.approx((con, sin), abs=1e-4)
    texto = revisa(r)
    assert texto.count("Aviso") >= 2 and "esta cifra" not in texto
    assert ": con el flujo de spot solo, la pendiente es +2,264 pb por millon; sin ese bloque seria +3,237" in solo["lectura"]
    assert (f": en la cuenta conjunta la pendiente de spot es {I._coma(junta['bp_por_musd'], 3, True)} pb por millon; sin ese bloque seria "
            "+1,040") in r["conjunta"]["lectura"]


@pytest.mark.parametrize("h", range(9))
def test_el_aviso_de_la_conjunta_escribe_su_cifra_aunque_no_salga_en_otro_sitio(h):
    """BTC, 2026-12-20: el bloque solo pesa en la conjunta, y su pendiente, con el 0 dentro, no la decia ninguna frase."""
    r, _ = I.lambdas(con_bloque(datetime(2026, 12, 19, 22, 10, tzinfo=UTC), datetime(2026, 12, 20, 3 + h, tzinfo=UTC), 40 + h, 3.1, 1.040, 2.75))
    junta = r["conjunta"]["spot"]
    assert junta["contiene_cero"] and junta["bloque_que_mas_pesa"]["aviso"] and not r["spot"]["bloque_que_mas_pesa"]["aviso"]
    assert f"la pendiente de spot es {I._coma(junta['bp_por_musd'], 3, True)} pb por millon; sin ese bloque seria +1,040" in revisa(r)


def al_azar(semilla):
    """Una ventana cualquiera: flujos mas o menos juntos o a la contra, pendientes de cualquier signo, bloques enormes y bloques que faltan."""
    a = random.Random(semilla)
    n, r = a.choice((N, N, 250, 202)), a.choice((-0.9, -0.5, 0.0, 0.5, 0.8, 0.95))
    lam, lam_spot, ruido = a.choice((-0.6, 0.0, 0.4, 0.6)), a.choice((-5.0, 0.0, 1.0, 3.0)), a.choice((1, 4, 10))
    f = [a.gauss(0, 20) for _ in range(n)]
    s = [r * x / 10 + a.gauss(0, 2 * (1 - r * r) ** 0.5) for x in f]
    bp = [lam * x + lam_spot * y + a.gauss(0, ruido) for x, y in zip(f, s, strict=True)]
    for _ in range(a.choice((0, 0, 1, 2))):
        i = a.randrange(n)
        f[i], s[i], bp[i] = a.choice((-300, 0.001, 200)), a.choice((-25, 0.001, 15)), a.uniform(-60, 60)
    if not a.randrange(50):
        s = [0.0] * n
    return I.lambdas(serie(f, s, bp))[0]


def test_dos_mil_respuestas_al_azar_leidas_frase_a_frase():
    visto = Counter()
    for semilla in range(2000):
        r = al_azar(semilla)
        texto = revisa(r)
        visto["aviso suelto"] += "solo, la pendiente es" in texto
        visto["aviso conjunto"] += "conjunta la pendiente de" in texto
        visto["los dos"] += "solo, la pendiente es" in texto and "conjunta la pendiente de" in texto
        for como in ("juntos", "en sentidos contrarios"):
            visto[como] += f"se mueven {como} (" in texto
        visto["sin conjunta"] += r["conjunta"].get("lectura") is None
    assert visto["aviso suelto"] > 200 and visto["aviso conjunto"] > 100 and visto["los dos"] > 100 and visto["sin conjunta"] > 10, visto
    assert visto["juntos"] > 50 and visto["en sentidos contrarios"] > 50, visto


@pytest.mark.parametrize("al_reves", ["spot", "futuros"])
def test_signos_contrarios_con_su_porque_delante(al_reves):
    """BTC, 2026-11-14 21Z: +1,847 el spot solo y -0,733 en la conjunta, los dos sin el 0 y sin decir por que."""
    v = juntos(6, 0.5, -1.5, parte=0.1, propio=1.0)
    if al_reves == "futuros":  # el mismo caso con los papeles cambiados
        v = {i: {**b, "futuros": b["spot"], "spot": b["futuros"]} for i, b in v.items()}
    r, _ = I.lambdas(v)
    solo, junta, otro = r[al_reves], r["conjunta"][al_reves], next(k for k in I.NOMBRES if k != al_reves)
    assert solo["ic95"][0] > 0 > junta["ic95"][1]
    frases = r["conjunta"]["lectura"].split(". ")
    assert frases[0] == (
        f"El flujo de {al_reves} sale con un signo por si solo y con el contrario en la cuenta conjunta porque los dos flujos se mueven juntos "
        f"(correlacion {I._coma(r['conjunta']['correlacion_flujos']['r'], 2, True)} en 288 bloques): por si solo carga tambien con lo que "
        f"acompana al de {otro}")
    assert f"{al_reves}, en la cuenta conjunta: por cada millon neto de compra el precio se movio {I._coma(junta['bp_por_musd'], 3, True)} pb" in (
        r["conjunta"]["lectura"])
    assert next(f for f in frases if f.startswith(al_reves)).endswith(f"; por si solo, {I._coma(solo['bp_por_musd'], 3, True)} pb")
    revisa(r)


def test_con_el_0_en_el_borde_no_hay_signos_contrarios():
    def c(bajo, alto):
        return {"contiene_cero": bajo <= 0 <= alto, "bp_por_musd": (bajo + alto) / 2}
    u = 1e-4
    assert I._del_reves(c(-1, -u), c(u, 1)) and I._del_reves(c(u, 1), c(-1, -u))
    assert not I._del_reves(c(-1, 0.0), c(u, 1)) and not I._del_reves(c(-1, -u), c(0.0, 1)) and not I._del_reves(c(u, 1), c(u, 2))


def test_precio_quieto_no_es_un_r2():
    f, s, _ = ruidosa(8)
    r, aj = I.lambdas(serie(f, s, [0.0] * N))
    assert r["futuros"]["bp_por_musd"] == 0 and r["futuros"]["r2"] is None and r["futuros"]["contiene_cero"]
    assert "no explica" in r["futuros"]["lectura"]
    a = I.absorcion(serie(f, s, [0.0] * N), aj, r, FIN)["futuros"]
    assert a["residuo_sigmas"] is None and "no hay sigma" in a["motivo"]


def test_un_flujo_que_no_explica_lo_dice():
    f, s, bp = ruidosa(9, lam=0.0, lam_spot=3)
    r, _ = I.lambdas(serie(f, s, bp))
    assert r["futuros"]["contiene_cero"] and r["futuros"]["lectura"] == "futuros: " + I.NO_EXPLICA
    assert not r["spot"]["contiene_cero"] and "por cada millon neto" in r["spot"]["lectura"]


# ------------------------------------------------------------------------------------------- umbrales y comparacion
def test_borde_del_70_por_ciento():
    assert not I.basta(201, N) and I.basta(202, N) and I.basta(7, 10) and not I.basta(0, 0)


@pytest.mark.parametrize("n, estado", [(0, I.SIN_CALIBRAR), (19, I.SIN_CALIBRAR), (20, "calibrado")])
def test_borde_de_los_20_dias(n, estado):
    c = I.comparacion(5.0, [float(i) for i in range(n)])
    assert c["n_dias"] == n and c["estado"] == estado and (c["percentil"] is None) == (n < 20)
    if n == 20:  # 0..5 son iguales o menores: 6 de 20
        assert c["percentil"] == 30.0 and c["mediana"] == 9.5
    else:
        assert str(n) in c["motivo"]
    assert I.comparacion(None, [1.0] * 25)["percentil"] is None


def test_un_dia_con_menos_del_70_no_entra_en_la_comparacion():
    f, s, bp = ruidosa(10, n=2 * N)
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp), 2).values()] == [2] * 4
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp, fuera=range(86)), 2).values()] == [2] * 4
    assert [len(x) for x in I.pendientes_por_dia(serie(f, s, bp, fuera=range(87)), 2).values()] == [1] * 4


# ---------------------------------------------------------------------------------------------------- absorcion
def absorbe(ultima_f, ultima_bp, lam=0.5):
    a = random.Random(4)
    f = [a.gauss(0, 20) for _ in range(N - 12)] + [ultima_f] * 12
    bp = [lam * x + a.gauss(0, 6) for x in f[:-12]] + [ultima_bp] * 12
    v = serie(f, [a.gauss(0, 2) for _ in range(N)], bp)
    r, aj = I.lambdas(v)
    return I.absorcion(v, aj, r, FIN), r, aj, v


def test_absorcion_es_lo_real_menos_lambda_por_flujo_en_sigmas_de_una_hora():
    a, r, aj, v = absorbe(5.0, 0.0)
    x, sigma = a["futuros"], (sum(e * e for e in aj["futuros"]["residuos"]) / (N - 2) * 12) ** 0.5
    pend = aj["futuros"]["pendientes"]["futuros"]
    assert x["neto_musd"] == 60 and a["movimiento_bp"] == 0
    assert x["habitual_bp"] == pytest.approx(pend * 60, abs=0.005) and x["residuo_bp"] == pytest.approx(-pend * 60, abs=0.005)
    assert x["residuo_sigmas"] == pytest.approx(-pend * 60 / sigma, abs=0.005) and x["calibracion"] == "SIN CALIBRAR"
    assert x["n_bloques"] == N
    # la ordenada no entra, y el metodo lo dice con lo que moveria
    assert abs(aj["futuros"]["ordenada"]) * 12 > 0.05 and "ordenada_bp" in r["futuros"]
    assert "ordenada_bp, por bloque) queda fuera" in I.METODO["absorcion"] and "0,09 y 0,20" in I.METODO["absorcion"]
    assert x["frase"] == ("En futuros entraron 60,00 M USD netos de compra y el precio no se movio; lo habitual eran "
                          f"+{pend * 60:.1f} pb".replace(".", ","))


def test_las_frases_dicen_el_signo_de_lo_que_paso():
    assert I._frase("spot", -1.234, -8.06, -3.0, False) == (
        "En spot entraron 1,23 M USD netos de venta y el precio bajo 8,1 pb; lo habitual eran -3,0 pb")
    assert I._frase("spot", 0.001, 4.0, 0.001, True) == (
        "En spot el flujo neto fue de 0,00 M USD y el precio subio 4,0 pb; lo habitual eran 0,0 pb (" + I.NO_EXPLICA + ")")


def test_sin_la_hora_entera_no_hay_absorcion():
    f, s, bp = ruidosa(12)
    for fuera, hay in (({N - 13}, True), ({N - 12}, False), ({N - 1}, False)):
        v = serie(f, s, bp, fuera=fuera)
        r, aj = I.lambdas(v)
        a = I.absorcion(v, aj, r, FIN)
        assert (a["movimiento_bp"] is not None) == hay == (a["futuros"]["residuo_sigmas"] is not None)
        assert hay or "11 de sus 12" in a["spot"]["motivo"]


# ---------------------------------------------------------------------------------------------- la lectura, en Postgres
TABLAS = ("orderflow_minuto", "orderflow_minuto_hecha", "orderflow_hora_hecha", "orderflow_cobertura", "ohlcv", "data_gap")


def memoria_vacia(monkeypatch):
    monkeypatch.setattr(I, "_COMPARA_CACHE", {})
    monkeypatch.setattr(I, "_EN_CURSO", {})
    monkeypatch.setattr(I, "_TURNO_PESADO", asyncio.Lock())
    monkeypatch.setattr(I, "_LECTURAS", set())


def pozo(conn):
    """Un pool de una sola conexion, la de las tablas temporales."""
    return SimpleNamespace(acquire=lambda: nullcontext(conn))


@pytest.fixture
async def base(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    memoria_vacia(monkeypatch)
    try:
        for t in TABLAS:
            await conn.execute(f"CREATE TEMP TABLE {t} (LIKE public.{t} INCLUDING ALL)")
        yield conn
    finally:
        await conn.close()


async def siembra(conn, semilla=21, fin=FIN, lam=0.5, lam_spot=3.0, reves=False):
    """24 h de nueve venues, cobertura, velas y marcas. El flujo de cada bloque va en dos venues y dos minutos."""
    f, s, bp = ruidosa(semilla, lam, lam_spot)
    minutos, oidos, velas, precio = [], [], [], 50_000.0
    for i in range(N * 5):
        ts, b = fin - I.DIA + i * MIN, i // 5
        for v in VENUES_CELDA:
            x = {("binance_usdm", 0): 0.75 * f[b], ("deribit_perp", 4): 0.25 * f[b], ("coinbase_spot", 1): 1.5 * s[b],
                 ("okx_spot", 3): -0.5 * s[b]}.get((v, i % 5), 0.0) * 1e6
            minutos.append((ts, v, "BTC", max(x, 0) + 1000, max(-x, 0) + 1000, 1, 1, 1, 1, 0, 0, 0, 0, None))
            oidos.append((ts, v, "BTC", 60, 2, True))
        abre = precio * (1 + bp[b] / 1e4 * (i % 5) / 5)
        cierra = precio * (1 + bp[b] / 1e4 * (i % 5 + 1) / 5)
        velas.append((ts, PERP, "1min", abre, max(abre, cierra), min(abre, cierra), cierra, 10.0, 5.0, 2, 1))
        if i % 5 == 4:
            precio = cierra
    orden = -1 if reves else 1
    await conn.copy_records_to_table("orderflow_minuto", records=minutos[::orden])
    await conn.copy_records_to_table("orderflow_cobertura", records=oidos[::orden],
                                     columns=["ts", "venue", "symbol", "segundos", "operaciones", "definitivo"])
    await conn.copy_records_to_table("ohlcv", records=velas[::orden], columns=[
        "ts", "symbol", "interval", "open", "high", "low", "close", "volume", "buy_volume", "tx", "btx"])
    await conn.executemany("INSERT INTO orderflow_minuto_hecha(ts, symbol, hecha, filas) VALUES ($1, 'BTC', $2, 540)", [
        (fin - I.DIA + h * I.HORA, fin - I.DIA + h * I.HORA + timedelta(minutes=71)) for h in range(24)][::orden])
    return f, s, bp


async def lee(conn, ahora=AHORA):
    I._COMPARA_CACHE.clear()
    return await I.impacto(pozo(conn), symbol="BTC", ahora=ahora)


async def test_de_las_tablas_a_la_lambda(base):
    f, s, bp = await siembra(base)
    # la ultima hora se marca a los 11 min de cerrarse: hasta entonces no se sabe y la ventana acaba en la anterior
    antes = await lee(base, FIN + timedelta(minutes=11) - US)
    assert antes["hasta"] == I.iso(FIN - I.HORA) and antes["cobertura"]["fuera"]["hora_sin_marca"] == 12
    r = await lee(base, FIN + timedelta(minutes=11))
    assert r["hasta"] == I.iso(FIN) and r["edad_s"] == 11 * 60 and r["cobertura"]["bloques_validos"] == N
    esperado, _ = I.lambdas(serie(f, s, bp))
    for k in ("futuros", "spot"):
        c = r["lambda"][k]
        assert c.pop("comparacion")["estado"] == "SIN CALIBRAR"
        assert c["bp_por_musd"] == pytest.approx(esperado[k]["bp_por_musd"], abs=2e-4)
        assert c["ic95"] == pytest.approx(esperado[k]["ic95"], abs=2e-4) and c["r2"] == pytest.approx(esperado[k]["r2"], abs=2e-4)
        assert r["lambda"]["conjunta"][k]["bp_por_musd"] == pytest.approx(esperado["conjunta"][k]["bp_por_musd"], abs=2e-4)
    assert r["absorcion"]["futuros"]["neto_musd"] == pytest.approx(sum(f[-12:]), abs=1e-3)
    texto = json.dumps(r, ensure_ascii=False)
    assert not re.search(r"alcista|bajista|vende\b|compra ya|\bcierra|\bstop\b|\bsal\b|\bentra\b|subira|bajara|recomend", texto)


TARDE = FIN + timedelta(minutes=80)


async def test_un_minuto_que_falta_en_un_venue_deja_fuera_su_bloque(base):
    await siembra(base)
    t = FIN - timedelta(hours=5)  # inicio de un bloque
    borra_m = "DELETE FROM orderflow_minuto WHERE venue = 'okx_spot' AND ts = $1"
    borra_c = "DELETE FROM orderflow_cobertura WHERE venue = 'okx_spot' AND ts = $1"

    async def fuera():
        c = (await lee(base, TARDE))["cobertura"]
        return c["fuera"]["total"], c["fuera"]["por_venue"]["okx_spot"], sum(c["fuera"]["por_venue"].values())

    assert await fuera() == (0, 0, 0)
    await base.execute(borra_m, t)  # oido 60 s y sin operaciones: es flujo 0 medido
    assert await fuera() == (0, 0, 0)
    await base.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE venue = 'okx_spot' AND ts = $1", t + 4 * MIN)
    assert await fuera() == (1, 1, 1)
    await base.execute(borra_c, t + 5 * MIN)  # con flujo y sin cobertura dentro de su plazo: no se sabe si es entero
    assert await fuera() == (2, 2, 2)
    await base.execute(borra_m, t + 10 * MIN)
    await base.execute(borra_c, t + 10 * MIN)  # nada de nada
    assert await fuera() == (3, 3, 3)
    await base.execute("UPDATE orderflow_cobertura SET definitivo = false WHERE venue = 'okx_spot' AND ts = $1", t + 15 * MIN)
    assert await fuera() == (4, 4, 4)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = 'okx_spot'")
    await base.execute("DELETE FROM orderflow_cobertura WHERE venue = 'okx_spot'")
    r = await lee(base, TARDE)
    assert r["cobertura"]["fuera"]["por_venue"] == {**dict.fromkeys(VENUES_CELDA, 0), "okx_spot": N}
    assert r["lambda"] is None and r["absorcion"] is None and r["motivo"].startswith("sin dato: 0 de 288")


async def test_un_bloque_oido_entero_y_sin_operaciones_es_flujo_cero(base):
    await siembra(base)
    t = FIN - timedelta(hours=5)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = ANY ($1) AND ts >= $2 AND ts < $3", list(VENUES_SPOT), t, t + I.BLOQUE)
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, TARDE)
    assert c["bloques_validos"] == N and v[19 * 12]["spot"] == 0 and v[19 * 12]["futuros"] != 0


async def test_pasada_la_poda_vale_el_minuto_sin_fila_de_cobertura(base):
    """La poda solo borra las filas de 60 s: la que queda, de 59, sigue dejando fuera su bloque."""
    await siembra(base)
    limite = FIN - timedelta(hours=10)
    ahora = limite + timedelta(days=30)
    await base.execute("UPDATE orderflow_cobertura SET segundos = 59 WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=20))
    await base.execute("DELETE FROM orderflow_cobertura WHERE segundos = 60 AND ts < $1", limite)
    await base.execute("DELETE FROM orderflow_minuto WHERE venue = 'okx_spot' AND ts = $1", FIN - timedelta(hours=15))
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == c["fuera"]["total"] == c["fuera"]["por_venue"]["okx_spot"] == 2
    await base.execute("DELETE FROM orderflow_cobertura WHERE ts = $1", limite)  # el primer minuto aun en plazo
    v, c = await I._lee(base, "BTC", FIN - I.DIA, FIN, ahora)
    assert N - len(v) == 3


async def test_minuto_repuesto(base):
    """Quien reescribe un minuto quita la marca de su hora: sus doce bloques salen hasta que N1 la rehace, y entonces manda lo nuevo."""
    await siembra(base)
    antes = await lee(base, TARDE)
    t = FIN - timedelta(hours=5)
    await base.execute(DESMARCA_SQL, ["BTC"], [t], ["binance_usdm"])
    await base.execute("UPDATE orderflow_minuto SET compra_usd = compra_usd + 90e6 WHERE venue = 'binance_usdm' AND ts = $1", t)
    medio = await lee(base, TARDE)
    assert medio["cobertura"]["fuera"] == {**antes["cobertura"]["fuera"], "total": 12, "hora_sin_marca": 12}
    await base.execute(MARCA_MINUTO_SQL, "BTC", t, 540)
    await base.execute("UPDATE orderflow_minuto_hecha SET hecha = $1 WHERE ts = $2", TARDE, t)
    despues = await lee(base, TARDE)
    assert despues["cobertura"]["bloques_validos"] == N
    assert despues["lambda"]["futuros"]["bp_por_musd"] != antes["lambda"]["futuros"]["bp_por_musd"]
    # quien pregunto un instante antes de esa marca no la sabia
    assert (await lee(base, TARDE - US))["cobertura"]["fuera"]["hora_sin_marca"] == 12


async def test_borde_exacto_del_cierre_y_de_la_edad(base):
    await siembra(base)
    await base.execute("UPDATE orderflow_minuto_hecha SET hecha = ts")
    assert (await lee(base, FIN))["hasta"] == I.iso(FIN)  # la hora que acaba justo ahora esta cerrada
    r = await lee(base, FIN - US)  # un microsegundo antes, no: ni su ultimo bloque
    assert r["hasta"] == I.iso(FIN - I.HORA)
    assert (await lee(base, FIN + I.EDAD_MAX))["lambda"] is not None
    r = await lee(base, FIN + I.EDAD_MAX + US)
    assert r["lambda"] is None and "3 h" in r["motivo"] and r["cobertura"] is None and r["edad_s"] == 10800
    await base.execute("DELETE FROM orderflow_minuto_hecha")
    r = await lee(base, FIN)
    assert r["hasta"] is None and "ninguna hora" in r["motivo"] and r["edad_s"] is None


async def test_lo_posterior_no_cambia_nada(base):
    await siembra(base)
    limpia = await lee(base, TARDE)
    for v in VENUES_CELDA:
        await base.execute("INSERT INTO orderflow_minuto SELECT $1::timestamptz + g * interval '1 minute', $2, 'BTC', 9e9, 0, 1, 1, 1, 1,"
                           " 0, 0, 0, 0, NULL FROM generate_series(0, 179) g", FIN, v)
        await base.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo)"
                           " SELECT $1::timestamptz + g * interval '1 minute', $2, 'BTC', g % 60, 1, true FROM generate_series(0, 179) g", FIN, v)
    await base.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx)"
                       " SELECT $1::timestamptz + g * interval '1 minute', $2, '1min', 1, 9, 1, 9, 1, 1, 1, 1 FROM generate_series(0, 179) g", FIN, PERP)
    await base.execute("INSERT INTO orderflow_minuto_hecha SELECT $1::timestamptz + g * interval '1 hour', 'BTC', $1::timestamptz, 540"
                       " FROM generate_series(0, 2) g", FIN + I.HORA)
    await base.execute("INSERT INTO orderflow_minuto_hecha VALUES ($1, 'BTC', $2, 540)", FIN, TARDE + US)
    await hueco(base, FIN, FIN + I.HORA)
    assert await lee(base, TARDE) == limpia


async def hueco(conn, a, b, estado="unrecoverable", feed="ohlcv_1min"):
    await conn.execute(
        "INSERT INTO data_gap(feed, feed_class, exchange, market, symbol, granularity, start_ts, end_ts, expected_cadence, evidence_type, detection_reason,"
        " detection_source, status, resolved_at, resolution_reason, recovered_at, recovered_by)"
        " VALUES ($1, 'cadence', 'binance', 'perpetual', $2, '1min', $3, $4, '1 minute', 'missing_interval', 'prueba', 'prueba', $5,"
        " CASE WHEN $5 <> 'unresolved' THEN $4::timestamptz END, CASE WHEN $5 <> 'unresolved' THEN 'prueba' END,"
        " CASE WHEN $5 = 'recovered' THEN $4::timestamptz END, CASE WHEN $5 = 'recovered' THEN 'prueba' END)",
        feed, PERP, a, b, estado)


async def test_velas_que_faltan_o_en_un_hueco_declarado(base):
    await siembra(base)
    t = FIN - timedelta(hours=4)
    await base.execute("DELETE FROM ohlcv WHERE ts = $1", t + 2 * MIN)
    await hueco(base, t + 9 * MIN, t + 11 * MIN)  # toca el segundo bloque y el tercero
    await hueco(base, t + 20 * MIN, t + 25 * MIN, "unresolved")  # el quinto, exacto: ni el cuarto ni el sexto
    await hueco(base, t - 60 * MIN, t - 30 * MIN, "recovered")
    await hueco(base, t - 60 * MIN, t - 30 * MIN, feed="open_interest_5min")
    fuera = (await lee(base, TARDE))["cobertura"]["fuera"]
    assert (fuera["total"], fuera["sin_vela"], fuera["vela_en_hueco_declarado"], sum(fuera["por_venue"].values())) == (4, 1, 3, 0)


async def test_el_orden_de_llegada_y_marcar_dos_veces_dan_igual(base):
    await siembra(base)
    primera = await lee(base, TARDE)
    for t in ("orderflow_minuto", "orderflow_cobertura", "ohlcv", "orderflow_minuto_hecha"):
        await base.execute(f"TRUNCATE {t}")
    await siembra(base, reves=True)
    await base.execute(MARCA_MINUTO_SQL, "BTC", FIN - 3 * I.HORA, 540)
    await base.execute("UPDATE orderflow_minuto_hecha SET hecha = $1 WHERE ts = $2", FIN, FIN - 3 * I.HORA)
    assert await lee(base, TARDE) == primera


async def test_comparacion_a_la_misma_hora_y_una_vez_por_hora(base, monkeypatch):
    """21 dias previos con el flujo de hoy por 1/k: su lambda es k veces la de hoy. Solo los de k <= 1 son iguales o menores."""
    await siembra(base)
    await base.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT ts - d * interval"
                       " '1 day', symbol, interval, open, high, low, close, volume, buy_volume, tx, btx FROM ohlcv, generate_series(1, 21) d")
    await base.execute("INSERT INTO orderflow_minuto SELECT ts - d * interval '1 day', venue, symbol, compra_usd / (0.55 + d / 10.0),"
                       " venta_usd / (0.55 + d / 10.0), 1, 1, 1, 1, 0, 0, 0, 0, NULL FROM orderflow_minuto, generate_series(1, 21) d")
    await base.execute("INSERT INTO orderflow_cobertura(ts, venue, symbol, segundos, operaciones, definitivo) SELECT ts - d * interval"
                       " '1 day', venue, symbol, 60, 1, true FROM orderflow_cobertura, generate_series(1, 21) d")
    await base.execute("INSERT INTO orderflow_minuto_hecha SELECT ts - d * interval '1 day', symbol, hecha - d * interval '1 day', 540"
                       " FROM orderflow_minuto_hecha, generate_series(1, 21) d")
    await base.execute("ANALYZE orderflow_minuto, orderflow_cobertura, ohlcv")
    vistas, de_verdad, reloj = [], I._lee, [1000.0]
    monkeypatch.setattr(I, "time", SimpleNamespace(monotonic=lambda: reloj[0]))

    async def espia(conn, activo, a, b, ahora):
        vistas.append((b - a) // I.DIA)
        return await de_verdad(conn, activo, a, b, ahora)

    monkeypatch.setattr(I, "_lee", espia)
    r = await lee(base, TARDE)
    for c in (r["lambda"]["futuros"], r["lambda"]["spot"], r["lambda"]["conjunta"]["futuros"], r["lambda"]["conjunta"]["spot"]):
        q = c["comparacion"]
        assert (q["n_dias"], q["estado"], q["percentil"]) == (21, "calibrado", round(100 * 4 / 21, 1))  # d = 1..4: 0,65..0,95
        assert q["minimo"] == pytest.approx(0.65 * c["bp_por_musd"], abs=2e-4) and q["maximo"] == pytest.approx(2.65 * c["bp_por_musd"], abs=3e-4)
    assert vistas == [1, 30]
    reloj[0] += I.COMPARA_TTL_S - 1
    assert await I.impacto(pozo(base), symbol="BTC", ahora=TARDE) == r and vistas == [1, 30, 1]
    reloj[0] += 1
    await I.impacto(pozo(base), symbol="BTC", ahora=TARDE)
    assert vistas == [1, 30, 1, 1, 30] and len(I._COMPARA_CACHE) == 1
    # otra hora de cierre se compara con la suya
    otra = await I.impacto(pozo(base), symbol="BTC", ahora=FIN + timedelta(minutes=10))
    assert vistas[-2:] == [1, 30] and otra["comparacion"]["hasta"] == I.iso(FIN - I.HORA - I.DIA)


async def test_la_ruta(base, monkeypatch):
    fin = datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - 2 * I.HORA
    await siembra(base, fin=fin)
    monkeypatch.setattr(api.app.state, "pool", pozo(base), raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}) as cliente:
        r = await cliente.get(RUTA, params={"symbol": "BTC"})
        assert r.status_code == 200 and r.json()["hasta"] == I.iso(fin) and r.json()["lambda"]["futuros"]["n_bloques"] == N
        assert (await cliente.get(RUTA, params={"symbol": "BTCUSDT_PERP.A"})).json()["symbol"] == "BTC"
        assert (await cliente.get(RUTA, params={"symbol": "NADA"})).status_code == 422
        assert (await cliente.get(RUTA, params={"symbol": "BTC", "hasta": "x"})).status_code == 422
        # sin filas de esa moneda: sin dato, con su motivo
        sol = (await cliente.get(RUTA, params={"symbol": "SOL"})).json()
        assert sol["lambda"] is None and sol["motivo"].startswith("sin dato")


# ------------------------------------------------------------------------------ una cuenta por clave, con un pool de verdad
@pytest.fixture
async def pool4(monkeypatch):
    """Cuatro conexiones, como PG_POOL_MAX, sobre un esquema propio con las tres monedas; la ultima hora marcada acabo hace una."""
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("falta TEST_DATABASE_URL")
    memoria_vacia(monkeypatch)
    esquema = f"t33r_{os.getpid()}"
    conn = await asyncpg.connect(dsn, server_settings={"timezone": "UTC", "search_path": f"{esquema},public"})
    try:
        await conn.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE; CREATE SCHEMA {esquema}")
        for t in TABLAS:
            await conn.execute(f"CREATE TABLE {esquema}.{t} (LIKE public.{t} INCLUDING ALL)")
        await siembra(conn, fin=datetime.now(UTC).replace(minute=0, second=0, microsecond=0) - I.HORA)
        for otra in ("ETH", "SOL"):
            for t, cols in (("orderflow_minuto", "compra_usd, venta_usd"), ("orderflow_cobertura", "segundos, operaciones, definitivo")):
                resto = ", 1, 1, 1, 1, 0, 0, 0, 0, NULL" if t == "orderflow_minuto" else ""
                columnas = "" if resto else f"(ts, venue, symbol, {cols})"
                await conn.execute(f"INSERT INTO {t}{columnas} SELECT ts, venue, $1, {cols}{resto} FROM {t} WHERE symbol = 'BTC'", otra)
            await conn.execute("INSERT INTO ohlcv(ts, symbol, interval, open, high, low, close, volume, buy_volume, tx, btx) SELECT ts, $1,"
                               " interval, open, high, low, close, volume, buy_volume, tx, btx FROM ohlcv WHERE symbol = $2", I.COINALYZE[otra], PERP)
            await conn.execute("INSERT INTO orderflow_minuto_hecha SELECT ts, $1, hecha, filas FROM orderflow_minuto_hecha WHERE symbol = 'BTC'", otra)
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=4, server_settings={"timezone": "UTC", "search_path": f"{esquema},public"})
        try:
            yield pool
        finally:  # sin esperar: si la prueba falla con una lectura parada, close() no acabaria nunca
            pool.terminate()
    finally:
        await conn.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
        await conn.close()


class Puerta:
    """Cuenta las lecturas por moneda y dias, y para las de 30 dias ya con su conexion hasta que se abre. `fallos`: las primeras
    n de 30 dias fallan como una consulta que pasa del tope del servidor."""

    def __init__(self, monkeypatch, fallos=0):
        self.vistas, self.dentro, self.maximo, self.fallos = Counter(), 0, 0, fallos
        self.llega, self.abre = asyncio.Event(), asyncio.Event()
        self.de_verdad = I._lee
        monkeypatch.setattr(I, "_lee", self)

    async def __call__(self, conn, activo, a, b, ahora):
        dias = (b - a) // I.DIA
        self.vistas[activo, dias] += 1
        if dias == 1:
            return await self.de_verdad(conn, activo, a, b, ahora)
        self.dentro += 1
        self.maximo = max(self.maximo, self.dentro)
        self.llega.set()
        try:
            await self.abre.wait()
            if self.fallos:
                self.fallos -= 1
                raise asyncpg.QueryCanceledError("canceling statement due to statement timeout")
            return await self.de_verdad(conn, activo, a, b, ahora)
        finally:
            self.dentro -= 1


async def hasta_que(condicion):
    async with asyncio.timeout(30):
        while not condicion():
            await asyncio.sleep(0.005)


def igual(respuestas):
    """Todas la misma respuesta, quitadas la edad y la hora de cada peticion."""
    limpias = [{k: v for k, v in r.items() if k not in ("edad_s", "as_of")} for r in respuestas]
    assert all(r == limpias[0] for r in limpias) and limpias[0]["lambda"]["futuros"]["n_bloques"] == N
    return limpias[0]


async def test_cincuenta_peticiones_al_cambiar_la_hora(pool4, monkeypatch):
    """Una lectura de cada clase por moneda, las de 30 dias de una en una, y mientras tanto otra ruta tiene conexion."""
    puerta = Puerta(monkeypatch)
    monkeypatch.setattr(api.app.state, "pool", pool4, raising=False)
    monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://localhost",
                                 headers={"X-Internal-Token": "t"}) as cliente:
        monedas = [("BTC", "ETH", "SOL")[i % 3] for i in range(50)]
        piden = [asyncio.create_task(cliente.get(RUTA, params={"symbol": m})) for m in monedas]
        await hasta_que(lambda: puerta.llega.is_set() and sum(puerta.vistas.values()) == 4)
        async with asyncio.timeout(10):  # con una de 30 dias parada y dos esperando, tres de las cuatro conexiones estan libres
            libres = [await pool4.acquire() for _ in range(3)]
        assert pool4.get_idle_size() == 0 and not any(p.done() for p in piden)
        for c in libres:
            assert await c.fetchval("SELECT 1") == 1
            await pool4.release(c)
        puerta.abre.set()
        async with asyncio.timeout(60):
            respuestas = await asyncio.gather(*piden)
    assert [r.status_code for r in respuestas] == [200] * 50
    for m in ("BTC", "ETH", "SOL"):
        assert igual([r.json() for r, x in zip(respuestas, monedas, strict=True) if x == m])["symbol"] == m
    assert puerta.vistas == {(m, d): 1 for m in ("BTC", "ETH", "SOL") for d in (1, 30)} and puerta.maximo == 1
    assert not I._EN_CURSO and len(I._COMPARA_CACHE) == 3


async def test_lo_que_ya_esta_en_memoria_no_espera_el_turno_de_otra(pool4, monkeypatch):
    puerta = Puerta(monkeypatch)
    puerta.abre.set()
    primera = await I.impacto(pool4, symbol="BTC")
    puerta.abre.clear()
    puerta.llega.clear()
    otra = asyncio.create_task(I.impacto(pool4, symbol="ETH"))
    await hasta_que(puerta.llega.is_set)
    async with asyncio.timeout(20):
        igual([primera, await I.impacto(pool4, symbol="BTC")])
    assert not otra.done()
    puerta.abre.set()
    assert (await otra)["symbol"] == "ETH" and puerta.vistas["BTC", 30] == 1


async def seis(pool, puerta):
    """La que arranca la cuenta y cinco que la esperan, un poco despues, con la lectura de 30 dias parada."""
    primera = asyncio.create_task(I.impacto(pool, symbol="BTC"))
    await hasta_que(puerta.llega.is_set)
    resto = [asyncio.create_task(I.impacto(pool, symbol="BTC")) for _ in range(5)]
    await asyncio.sleep(0.02)
    return primera, resto


async def test_si_se_cancela_la_primera_las_demas_tienen_su_respuesta(pool4, monkeypatch):
    puerta = Puerta(monkeypatch)
    primera, resto = await seis(pool4, puerta)
    primera.cancel()
    with pytest.raises(asyncio.CancelledError):
        await primera
    ultima = asyncio.create_task(I.impacto(pool4, symbol="BTC"))  # y quien llega despues se suma a la misma cuenta
    await asyncio.sleep(0.02)
    puerta.abre.set()
    async with asyncio.timeout(30):
        r = await asyncio.gather(*resto, ultima)
    igual(r)
    assert r[-1]["edad_s"] > r[0]["edad_s"]  # la edad es la de cada peticion
    assert puerta.vistas == {("BTC", 1): 1, ("BTC", 30): 1}


async def test_si_se_van_todas_la_cuenta_acaba_y_sirve_a_la_siguiente(pool4, monkeypatch):
    puerta = Puerta(monkeypatch)
    primera, resto = await seis(pool4, puerta)
    for p in (primera, *resto):
        p.cancel()
    assert all(isinstance(x, asyncio.CancelledError) for x in await asyncio.gather(primera, *resto, return_exceptions=True))
    puerta.abre.set()
    await hasta_que(lambda: not I._EN_CURSO)
    assert pool4.get_idle_size() == pool4.get_size()
    igual([await I.impacto(pool4, symbol="BTC")])
    assert puerta.vistas == {("BTC", 1): 2, ("BTC", 30): 1}


@pytest.mark.parametrize("fallos", [1, 2])
async def test_si_la_cuenta_falla_nadie_se_cuelga_ni_recibe_su_error_como_dato(pool4, monkeypatch, fallos):
    """Con un fallo, solo lo ve quien la arranco: las demas la repiten juntas. Con dos seguidos, el error es de todas y no se
    guarda: la siguiente peticion empieza de nuevo."""
    puerta = Puerta(monkeypatch, fallos)
    primera, resto = await seis(pool4, puerta)
    puerta.abre.set()
    async with asyncio.timeout(30):
        r = await asyncio.gather(primera, *resto, return_exceptions=True)
    malas = r[:1] if fallos == 1 else r
    assert all(isinstance(x, asyncpg.QueryCanceledError) for x in malas) and puerta.vistas["BTC", 30] == 2
    if fallos == 1:
        igual(r[1:])
    else:
        assert not I._COMPARA_CACHE
        igual([await I.impacto(pool4, symbol="BTC")])
    assert not I._EN_CURSO and not I._TURNO_PESADO.locked() and pool4.get_idle_size() == pool4.get_size()


async def test_si_se_cancela_la_cuenta_misma_las_que_esperan_la_repiten(pool4, monkeypatch):
    puerta = Puerta(monkeypatch)
    primera, resto = await seis(pool4, puerta)
    next(iter(I._EN_CURSO.values())).cancel()
    puerta.abre.set()
    async with asyncio.timeout(30):
        r = await asyncio.gather(primera, *resto, return_exceptions=True)
    assert isinstance(r[0], RuntimeError) and "se cancelo" in str(r[0])
    igual(r[1:])
    assert puerta.vistas["BTC", 30] == 2


class Muda(Puerta):
    """Un driver que no vuelve: la lectura de esos dias se queda parada y ni cancelarla la suelta, hasta que se abre."""

    def __init__(self, monkeypatch, dias):
        super().__init__(monkeypatch)
        self.mudas = dias

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.abre.set()  # pase lo que pase: si la prueba falla con la lectura presa, el bucle no acabaria nunca

    async def __call__(self, conn, activo, a, b, ahora):
        dias = (b - a) // I.DIA
        self.vistas[activo, dias] += 1
        if dias == self.mudas and not self.abre.is_set():
            self.dentro += 1
            self.llega.set()
            while not self.abre.is_set():
                try:
                    await self.abre.wait()
                except asyncio.CancelledError:
                    pass
            self.dentro -= 1
        return await self.de_verdad(conn, activo, a, b, ahora)


def reloj_adelantable(monkeypatch):
    """El reloj del bucle, con lo que se le sume: los 14 s de verdad, sin esperarlos."""
    bucle, salto = asyncio.get_running_loop(), [0.0]
    de_verdad = bucle.time
    monkeypatch.setattr(bucle, "time", lambda: de_verdad() + salto[0])
    return salto


@pytest.mark.parametrize("dias", [1, 30])
async def test_un_driver_que_no_vuelve_no_deja_la_moneda_muerta(pool4, monkeypatch, dias):
    """La que arranco la cuenta tiene su error al vencer el limite; las que esperaban, a la segunda; y con la lectura todavia
    presa, la moneda y las otras vuelven a contestar."""
    with Muda(monkeypatch, dias) as puerta:
        salto = reloj_adelantable(monkeypatch)
        primera, resto = await seis(pool4, puerta)
        salto[0] += I.LIMITE_S - 5
        await asyncio.sleep(0.02)
        assert not any(p.done() for p in (primera, *resto))
        salto[0] += 5
        async with asyncio.timeout(10):
            with pytest.raises(TimeoutError):
                await primera
            while puerta.dentro < 2:  # las cinco la repiten juntas: una lectura mas, presa tambien
                await asyncio.sleep(0.005)
        assert puerta.vistas["BTC", dias] == 2 and not any(p.done() for p in resto)
        puerta.mudas = None  # la base ha vuelto; las dos lecturas presas, no
        salto[0] += I.LIMITE_S
        async with asyncio.timeout(10):
            assert [type(x) for x in await asyncio.gather(*resto, return_exceptions=True)] == [TimeoutError] * 5
        assert not I._EN_CURSO and not I._COMPARA_CACHE and not I._TURNO_PESADO.locked() and puerta.dentro == 2 == len(I._LECTURAS)
        async with asyncio.timeout(60):
            r = [await I.impacto(pool4, symbol=m) for m in ("BTC", "ETH")]
        assert [x["symbol"] for x in r] == ["BTC", "ETH"] and all(x["lambda"]["futuros"]["n_bloques"] == N for x in r)
    # y cuando el driver vuelve, sus conexiones se devuelven
    await hasta_que(lambda: not I._LECTURAS)
    assert puerta.dentro == 0 and pool4.get_idle_size() == pool4.get_size()


async def test_vencido_el_limite_la_ruta_da_su_error_de_siempre(pool4, monkeypatch):
    with Muda(monkeypatch, 30):
        monkeypatch.setattr(api.app.state, "pool", pool4, raising=False)
        monkeypatch.setattr(api, "SETTINGS", SimpleNamespace(API_INTERNAL_TOKEN="t", API_INTERNAL_ALLOWED_CIDRS=("127.0.0.1/32",)))
        transporte = httpx.ASGITransport(app=api.app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transporte, base_url="http://localhost", headers={"X-Internal-Token": "t"}) as cliente:
            monkeypatch.setattr(I, "LIMITE_S", 1)
            async with asyncio.timeout(20):
                vencida = await cliente.get(RUTA, params={"symbol": "BTC"})
            monkeypatch.setattr(I, "_calcula", lambda *_: _falla(asyncpg.QueryCanceledError("canceling statement due to statement timeout")))
            de_siempre = await cliente.get(RUTA, params={"symbol": "BTC"})
        assert vencida.status_code == 500 == de_siempre.status_code
        assert vencida.content == de_siempre.content and vencida.headers["content-type"] == de_siempre.headers["content-type"]
    await hasta_que(lambda: not I._LECTURAS)


async def _falla(error):
    raise error


async def test_borde_del_limite(monkeypatch):
    """Con el reloj del bucle parado: un milisegundo antes de los 14 s la cuenta sigue; a los 14, vence."""
    memoria_vacia(monkeypatch)
    bucle, ahora = asyncio.get_running_loop(), [1000.0]
    monkeypatch.setattr(bucle, "time", lambda: ahora[0])

    async def parada(*_):
        await asyncio.Event().wait()

    async def vueltas():
        for _ in range(20):
            await asyncio.sleep(0)
    monkeypatch.setattr(I, "_ultimo_dia", parada)
    p = asyncio.create_task(I.impacto(None, symbol="BTC"))
    await vueltas()
    ahora[0] += 13.999
    await vueltas()
    assert not p.done()
    ahora[0] += 0.001
    await vueltas()
    assert p.done() and isinstance(p.exception(), TimeoutError) and not I._LECTURAS  # y la lectura, cancelada
    assert I.LIMITE_S > 3 * 3.2 and 2 * I.LIMITE_S < 30


async def test_dos_instantes_distintos_no_comparten_la_cuenta(pool4):
    """La ultima hora se marca a los 11 min: quien pregunta un microsegundo antes no recibe lo que se supo despues."""
    fin = await pool4.fetchval("SELECT max(ts) + interval '1 hour' FROM orderflow_minuto_hecha")
    marca = fin + timedelta(minutes=11)
    despues, antes = await asyncio.gather(*(I.impacto(pool4, symbol="BTC", ahora=t) for t in (marca, marca - US)))
    assert despues["hasta"] == I.iso(fin) and antes["hasta"] == I.iso(fin - I.HORA)


def test_los_nueve_venues_se_reparten_en_futuros_y_spot():
    assert set(VENUES_CELDA) > VENUES_SPOT and len(set(VENUES_CELDA) - VENUES_SPOT) == 5
