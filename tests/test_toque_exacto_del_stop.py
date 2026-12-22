"""Z3-17: objetivo, stop y comparaciones en decimales EXACTOS. Un toque exacto del stop cuenta; si el stop cae entre dos
precios cotizables, el de antes no lo toca y el de despues si. La unidad minima del mercado solo sirve para escribir la
orden (/calc), y ahi los dos niveles se alejan de la entrada."""
import inspect
import json
import pathlib
import random
import sys
from decimal import Decimal

import numpy as np
import pytest

from app import anatomia as A
from app.bot import calc
from app.bot import sombra as sb
from app.bot.servicio import args_calc

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
import anatomia_comun as C  # noqa: E402
import anatomia_estudio as E  # noqa: E402

T0 = A._ts("2026-10-21")
MIN = 60
UNIDADES = {"BTC": Decimal("0.1"), "ETH": Decimal("0.01"), "SOL": Decimal("0.01")}  # tickSize del perpetuo
PASOS = {"BTC": "0.001", "ETH": "0.01", "SOL": "0.1"}                               # qtyStep de Bybit
TRAMOS = [{"riskLimitValue": "2000000", "maintenanceMargin": "0.005", "mmDeduction": "0"}]
# entradas en unidades: con n multiplo de 500 el stop de -/+0.6 % cae justo en un precio cotizable; con las otras, entre dos
ENTRADAS = {"BTC": (905_000, 873_217), "ETH": (310_500, 298_743), "SOL": (101_000, 13_377)}
CASOS = [(s, lado, n) for s, ns in ENTRADAS.items() for lado in (1, -1) for n in ns]


def lejos(n, mil):
    """n * mil / 1000 en enteros, llevado al entero que se ALEJA de n: el primer precio cotizable que toca ese nivel."""
    return -(-n * mil // 1000) if mil > 1000 else n * mil // 1000


def stop_u(n, lado):
    return lejos(n, 1000 - 6 * lado)


def objetivo_u(n, lado):
    return lejos(n, 1000 + 10 * lado)


def px(n, simbolo):
    """El precio como llega de la base: numeric -> float."""
    return float(n * UNIDADES[simbolo])


def fila(simbolo, lado, entrada):
    return {"minuto": T0, "simbolo": simbolo, "lado_n": lado, "esquema": "E1", "entrada": entrada, "estado": "abierta",
            "exito": None, "neto": None, "salida": None, "motivo": None}


def barras(e, extremos):
    """{minuto: (o, h, l, c)}: quieto en la entrada e salvo {k: extremo en contra o a favor, en precio}."""
    out = {}
    for k in range(1, A.HORIZONTE + 1):
        x = extremos.get(k, e)
        out[T0 + k * MIN] = (e, max(e, x), min(e, x), e)
    return out


def corre_px(simbolo, lado, e, extremos, ultimo=A.HORIZONTE):
    f = fila(simbolo, lado, e)
    sb.avanza(f, barras(e, extremos).get, T0 + ultimo * MIN)
    return f["estado"], f["exito"], f["salida"] and (f["salida"] - T0) // MIN, f["motivo"]


def corre(simbolo, lado, n, extremos, ultimo=A.HORIZONTE):
    return corre_px(simbolo, lado, px(n, simbolo), {k: px(x, simbolo) for k, x in extremos.items()}, ultimo)


def candidata(simbolo, lado, esquema="E1"):
    """La candidata congelada con otro simbolo, lado y esquema (solo para escribir su orden)."""
    c = sb.carga()[0]
    c.simbolo, c.lado, c.esquema = simbolo, lado, esquema
    return c


def test_el_caso_del_hallazgo():
    r = A.recorre(1010.00, 1, "E1", [(1011.00, 1003.94), (1021.00, 1009.00)])
    assert r == (0, -0.006 - 2 * A.COMISION, 0)


PERDIDA, GANANCIA = ("fracaso", 0, 10, "stop"), ("exito", 1, 20, "objetivo")


@pytest.mark.parametrize("simbolo,lado,n", CASOS)
def test_toque_exacto_una_unidad_menos_y_una_mas(simbolo, lado, n):
    s, o = stop_u(n, lado), objetivo_u(n, lado)   # los primeros precios cotizables que tocan
    assert corre(simbolo, lado, n, {10: s, 20: o}) == PERDIDA
    assert corre(simbolo, lado, n, {10: s - lado, 20: o}) == PERDIDA             # una unidad mas alla
    # una unidad antes no toca, TAMBIEN cuando el stop exacto cae entre las dos (antes contaba como perdida)
    assert corre(simbolo, lado, n, {10: s + lado, 20: o}) == GANANCIA
    # el objetivo, igual: el primero que lo cumple cuenta, una unidad antes no
    assert corre(simbolo, lado, n, {20: o - lado}) == ("fracaso", 0, A.HORIZONTE, "vence")
    # a medio camino (tocada) dice lo mismo que con el camino entero
    assert corre(simbolo, lado, n, {10: s, 20: o}, ultimo=15) == ("tocada", 0, 10, "stop")


@pytest.mark.parametrize("lado", (1, -1))
@pytest.mark.parametrize("entrada", ("1010", "133.7", "105.6929", "1003.9411"))
def test_entrada_con_0_1_y_4_decimales_toque_exacto_y_a_un_pelo(entrada, lado):
    e = Decimal(entrada)
    s, o, pelo = e * (1000 - 6 * lado) / 1000, e * (100 + lado) / 100, Decimal("1e-9")
    assert A.niveles(float(e), lado, "E1") == (o, s)

    def r(x10, x20):
        return corre_px("SOL", lado, float(e), {10: float(x10), 20: float(x20)})
    assert r(s, o) == PERDIDA
    assert r(s - lado * pelo, o) == PERDIDA
    assert r(s + lado * pelo, o) == GANANCIA
    assert r(e, o - lado * pelo) == ("fracaso", 0, A.HORIZONTE, "vence")


@pytest.mark.parametrize("simbolo,lado,n", CASOS)
def test_los_dos_en_la_misma_vela_gana_el_stop(simbolo, lado, n):
    a, b = px(stop_u(n, lado), simbolo), px(objetivo_u(n, lado), simbolo)
    assert A.recorre(px(n, simbolo), lado, "E1", [(max(a, b), min(a, b))]) == (0, -0.006 - 2 * A.COMISION, 0)


def test_los_niveles_son_los_exactos():
    rng = random.Random(17)
    for _ in range(3000):
        s, lado, n = rng.choice(list(UNIDADES)), rng.choice((1, -1)), rng.randrange(5_000, 1_500_000)
        for esquema, mil in (("E1", 10), ("E2", 20)):
            assert A.niveles(px(n, s), lado, esquema) == (n * UNIDADES[s] * (1000 + mil * lado) / 1000,
                                                          n * UNIDADES[s] * (1000 - 6 * lado) / 1000)


def test_nadie_juzga_con_la_unidad():
    assert not hasattr(A, "UNIDAD")
    for f in (A.niveles, A.toque, A.recorre, A.etiqueta, A.etiqueta_entera):
        assert "unidad" not in inspect.signature(f).parameters
    assert "UNIDAD" not in inspect.getsource(sb.avanza) + inspect.getsource(sb.paso) + inspect.getsource(sb.Candidata)


def test_ausente_tardio_repetido_y_desordenado():
    s, lado, n = "SOL", 1, 13_377   # el stop exacto (132.96738) cae entre 132.96 y 132.97
    e, st, ob = px(n, s), px(stop_u(n, lado), s), px(objetivo_u(n, lado), s)
    # ausente: sin un minuto de precio no hay ni exito ni fracaso, aunque el stop se tocara despues
    f, bb = fila(s, lado, e), barras(e, {10: st})
    del bb[T0 + 5 * MIN]
    sb.avanza(f, bb.get, T0 + A.HORIZONTE * MIN)
    assert (f["estado"], f["exito"], f["neto"]) == ("sin_dato", None, None)
    # tardio: el minuto del toque aun no ha cerrado; al cerrar, se ve. repetido: mirarlo otra vez no cambia nada
    f, bb = fila(s, lado, e), barras(e, {8: px(stop_u(n, lado) + 1, s), 10: st, 20: ob})
    sb.avanza(f, bb.get, T0 + 9 * MIN)
    assert (f["estado"], f["exito"]) == ("abierta", None)
    for ultimo in (10, 10, 25):
        sb.avanza(f, bb.get, T0 + ultimo * MIN)
        assert (f["estado"], f["exito"], f["salida"]) == ("tocada", 0, T0 + 10 * MIN)
    # desordenado: manda el orden de los minutos
    assert corre(s, lado, n, {20: stop_u(n, lado), 10: objetivo_u(n, lado)}) == ("exito", 1, 10, "objetivo")


def test_un_simbolo_sin_unidad_se_cuenta_igual(tmp_path):
    """Contar no necesita la unidad: solo la orden escrita. Los simbolos del estudio la tienen todos."""
    d = json.loads(sb.CANDIDATAS.read_bytes())
    d["congeladas"][0]["simbolo"] = "XRP"
    p = tmp_path / "c.json"
    p.write_text(json.dumps(d))
    assert sb.carga(p, sha=sb.huella(d))[0].simbolo == "XRP"
    assert corre_px("XRP", 1, 2.5, {10: 2.485, 20: 2.525}) == PERDIDA
    assert sb.UNIDAD == UNIDADES and set(C.SIMBOLOS) == set(sb.UNIDAD)


# ---------------------------------------------------------------- la orden que se escribe
def test_la_orden_se_aleja_de_la_entrada():
    c = sb.carga()[0]
    assert sb.orden_calc(c, {"entrada": 100.0}) == "/calc sol 100 100.6 99 1$ 10x corto"  # como antes: caen en la unidad
    assert sb.orden_calc(c, {"entrada": 133.77}) == "/calc sol 133.77 134.58 132.43 1$ 10x corto"  # 134.57262 y 132.4323
    assert sb.orden_calc(c, {"entrada": 105.6929}) == "/calc sol 105.6929 106.33 104.63 1$ 10x corto"  # 106.3270574, 104.635971
    assert sb.orden_calc(candidata("SOL", 1), {"entrada": 133.77}) == "/calc sol 133.77 132.96 135.11 1$ 10x largo"
    # siete cifras: con seis, el stop 124197.4 se escribia 124197, mas cerca de la entrada que el exacto (124197.3426)
    assert sb.orden_calc(candidata("BTC", -1), {"entrada": 123456.6}) == "/calc btc 123456.6 124197.4 122222 1$ 10x corto"


def test_la_orden_cotiza_no_se_toca_antes_y_arriesga_lo_pedido():
    """El tamano, con las funciones que lo calculan en /calc: servicio.args_calc y calc.calcula / calc.perdida_al_stop."""
    rng = random.Random(21)
    rangos = {"BTC": (200_000, 1_500_000), "ETH": (80_000, 600_000), "SOL": (2_000, 40_000)}
    for i in range(3000):
        s, lado, esquema = rng.choice(list(UNIDADES)), rng.choice((1, -1)), rng.choice(("E1", "E2"))
        u, e = UNIDADES[s], rng.randrange(*rangos[s]) * UNIDADES[s]
        if i % 3 == 0:
            e += Decimal(rng.randrange(1, 1000)) / 10_000   # 4 decimales
        orden = sb.orden_calc(candidata(s, lado, esquema), {"entrada": float(e)})
        entrada, stop, obj = map(Decimal, orden.split()[2:5])
        obj0, stop0 = A.niveles(float(e), lado, esquema)
        assert entrada == e and stop % u == 0 and obj % u == 0, orden
        assert 0 <= lado * (stop0 - stop) < u and 0 <= lado * (obj - obj0) < u, orden
        # la vuelta por /calc: el riesgo es el pedido, sin pasarse, y a menos de un paso de cantidad por debajo
        a = args_calc(orden)
        assert a.pop("activo") == s + "USDT"
        n = a.pop("numeros")
        r = calc.calcula(*n, paso="0.000001", tramos=TRAMOS, **a)
        una = calc.perdida_al_stop(1.0, float(entrada), float(stop), lado)
        assert r["stop"] == float(stop) and r["riesgo_pedido_usd"] == 1.0
        assert 1 - 1e-6 * una - 1e-9 <= r["perdida_stop_usd"] <= 1 + 1e-9, orden
        # con el paso de Bybit, cuando cabe, tampoco se pasa (si no cabe, calc lo dice)
        r = calc.calcula(*n, paso=PASOS[s], tramos=TRAMOS, **a)
        no_cabe = any(x.startswith("NO CABE") for x in r["avisos"])
        assert no_cabe or 1 - float(PASOS[s]) * una - 1e-9 <= r["perdida_stop_usd"] <= 1 + 1e-9, orden


# ---------------------------------------------------------------- contra el estudio
def test_diferencial_con_el_estudio_solo_en_un_toque_exacto():
    """E.etiquetas (numpy, flotantes) contra la sombra, sobre precios cotizables: iguales salvo que un extremo caiga JUSTO en
    un nivel exacto (en las pares el precio rebota ahi). Y la respuesta de referencia, en enteros."""
    rng, iguales, distintos = random.Random(3), 0, 0
    H = A.HORIZONTE
    for i in range(400):
        s, lado = rng.choice(list(UNIDADES)), rng.choice((1, -1))
        p = n = rng.randrange(8_000, 40_000) if i % 2 else rng.randrange(16, 80) * 500
        u = []
        for _k in range(H):
            q = p + rng.randrange(-20, 21)
            b = (p, max(p, q) + rng.randrange(8), min(p, q) - rng.randrange(8), q)
            if i % 2 == 0:   # el stop, cotizable, es el suelo (o el techo)
                b = tuple(max(x, stop_u(n, 1)) if lado > 0 else min(x, stop_u(n, -1)) for x in b)
                q = b[3]
            u.append(b)
            p = q
        o, h, lo, c = ([None] + [px(x[j], s) for x in u] for j in range(4))
        for esquema, mil in (("E1", 10), ("E2", 20)):
            r = A.etiqueta_entera(o, h, lo, c, 0, lado, esquema)
            assert r == A.etiqueta(o, h, lo, c, 0, lado, esquema)
            ex, ne, sa, va = E.etiquetas(*(np.array([np.nan] + x[1:]) for x in (o, h, lo, c)), np.array([0]), lado, esquema)
            assert va[0]
            igual = (r[0], r[2]) == (int(ex[0]), int(sa[0])) and abs(r[1] - ne[0]) < 1e-12
            st, ob = n * (1000 - 6 * lado), n * (1000 + mil * lado)
            justo = any(1000 * x in (st, ob) for b in u for x in b[1:3])
            assert igual or justo, (s, lado, n, esquema)
            ref = next(((0, k) if (1000 * b[2] <= st if lado > 0 else 1000 * b[1] >= st) else (1, k) for k, b in enumerate(u, 1)
                        if (1000 * b[2] <= st or 1000 * b[1] >= ob if lado > 0 else 1000 * b[1] >= st or 1000 * b[2] <= ob)),
                       (0, H))
            assert (r[0], r[2]) == ref
            iguales, distintos = iguales + igual, distintos + (not igual)
    assert iguales > 700 and distintos > 0
