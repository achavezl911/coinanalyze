"""Z3-17: objetivo, stop y comparaciones en la unidad minima de precio del mercado. Un toque exacto del stop cuenta; si el
stop calculado cae entre dos precios cotizables, vale el del lado de la entrada (se toca antes, nunca mas tarde)."""
import json
import random
from decimal import Decimal

import pytest

from app import anatomia as A
from app.bot import sombra as sb

T0 = A._ts("2026-10-21")
MIN = 60
UNIDADES = {"BTC": Decimal("0.1"), "ETH": Decimal("0.01"), "SOL": Decimal("0.01")}  # tickSize del perpetuo
# entradas en unidades: con n multiplo de 500 el stop de -/+0.6 % cae justo en un precio cotizable; con las otras, entre dos
ENTRADAS = {"BTC": (905_000, 873_217), "ETH": (310_500, 298_743), "SOL": (101_000, 13_377)}
CASOS = [(s, lado, n) for s, ns in ENTRADAS.items() for lado in (1, -1) for n in ns]


def stop_u(n, lado):
    return -(-n * 994 // 1000) if lado > 0 else n * 1006 // 1000


def objetivo_u(n, lado):
    return -(-n * 101 // 100) if lado > 0 else n * 99 // 100


def px(n, simbolo):
    """El precio como llega de la base: numeric -> float."""
    return float(n * UNIDADES[simbolo])


def fila(simbolo, lado, n):
    return {"minuto": T0, "simbolo": simbolo, "lado_n": lado, "esquema": "E1", "entrada": px(n, simbolo), "estado": "abierta",
            "exito": None, "neto": None, "salida": None, "motivo": None}


def barras(simbolo, n, extremos, lado):
    """{minuto: (o, h, l, c)}: quieto en la entrada salvo {k: extremo en contra o a favor, en unidades}."""
    e, out = px(n, simbolo), {}
    for k in range(1, A.HORIZONTE + 1):
        x = px(extremos.get(k, n), simbolo)
        out[T0 + k * MIN] = (e, max(e, x), min(e, x), e)
    return out


def corre(simbolo, lado, n, extremos, ultimo=A.HORIZONTE):
    f = fila(simbolo, lado, n)
    sb.avanza(f, barras(simbolo, n, extremos, lado).get, T0 + ultimo * MIN)
    return f["estado"], f["exito"], f["salida"] and (f["salida"] - T0) // MIN, f["motivo"]


def test_el_caso_del_hallazgo():
    r = A.recorre(1010.00, 1, "E1", [(1011.00, 1003.94), (1021.00, 1009.00)])
    assert r == (0, -0.006 - 2 * A.COMISION, 0)


@pytest.mark.parametrize("simbolo,lado,n", CASOS)
def test_toque_exacto_una_unidad_menos_y_una_mas(simbolo, lado, n):
    s, o = stop_u(n, lado), objetivo_u(n, lado)
    perdida, ganancia = ("fracaso", 0, 10, "stop"), ("exito", 1, 20, "objetivo")
    assert corre(simbolo, lado, n, {10: s, 20: o}) == perdida                    # exacto
    assert corre(simbolo, lado, n, {10: s - lado, 20: o}) == perdida             # una unidad mas alla
    assert corre(simbolo, lado, n, {10: s + lado, 20: o}) == ganancia            # una unidad antes: no toca
    # el objetivo, igual: exacto cuenta, una unidad antes no
    assert corre(simbolo, lado, n, {20: o - lado}) == ("fracaso", 0, A.HORIZONTE, "vence")
    # a medio camino (tocada) dice lo mismo que con el camino entero
    assert corre(simbolo, lado, n, {10: s, 20: o}, ultimo=15) == ("tocada", 0, 10, "stop")


@pytest.mark.parametrize("simbolo,lado,n", CASOS)
def test_los_dos_en_la_misma_vela_gana_el_stop(simbolo, lado, n):
    a, b = px(stop_u(n, lado), simbolo), px(objetivo_u(n, lado), simbolo)
    assert A.recorre(px(n, simbolo), lado, "E1", [(max(a, b), min(a, b))], A.UNIDAD[simbolo]) == (0, -0.006 - 2 * A.COMISION, 0)


def test_los_niveles_son_multiplos_de_la_unidad_y_nunca_mas_tarde():
    assert A.UNIDAD == UNIDADES
    rng = random.Random(17)
    for _ in range(3000):
        s, lado, n = rng.choice(list(UNIDADES)), rng.choice((1, -1)), rng.randrange(5_000, 1_500_000)
        u, e = UNIDADES[s], px(n, s)
        obj, stop = A.niveles(e, lado, "E1", u)
        assert (obj, stop) == (objetivo_u(n, lado) * u, stop_u(n, lado) * u)
        obj0, stop0 = A.niveles(e, lado, "E1")
        assert 0 <= lado * (stop - stop0) < u and 0 <= lado * (obj - obj0) < u


def test_ausente_tardio_repetido_y_desordenado():
    s, lado, n = "SOL", 1, 101_000
    # ausente: sin un minuto de precio no hay ni exito ni fracaso, aunque el stop se tocara despues
    f, bb = fila(s, lado, n), barras(s, n, {10: stop_u(n, lado)}, lado)
    del bb[T0 + 5 * MIN]
    sb.avanza(f, bb.get, T0 + A.HORIZONTE * MIN)
    assert (f["estado"], f["exito"], f["neto"]) == ("sin_dato", None, None)
    # tardio: el minuto del toque aun no ha cerrado; al cerrar, se ve. repetido: mirarlo otra vez no cambia nada
    f, bb = fila(s, lado, n), barras(s, n, {10: stop_u(n, lado), 20: objetivo_u(n, lado)}, lado)
    sb.avanza(f, bb.get, T0 + 9 * MIN)
    assert (f["estado"], f["exito"]) == ("abierta", None)
    for ultimo in (10, 10, 25):
        sb.avanza(f, bb.get, T0 + ultimo * MIN)
        assert (f["estado"], f["exito"], f["salida"]) == ("tocada", 0, T0 + 10 * MIN)
    # desordenado: manda el orden de los minutos
    assert corre(s, lado, n, {20: stop_u(n, lado), 10: objetivo_u(n, lado)}) == ("exito", 1, 10, "objetivo")


def test_un_simbolo_sin_unidad_no_se_cuenta(tmp_path):
    d = json.loads(sb.CANDIDATAS.read_bytes())
    d["congeladas"][0]["simbolo"] = "XRP"
    p = tmp_path / "c.json"
    p.write_text(json.dumps(d))
    with pytest.raises(ValueError, match="XRP sin unidad minima de precio"):
        sb.carga(p, sha=sb.huella(d))


def test_la_orden_lleva_los_niveles_que_se_cuentan():
    c = sb.carga()[0]
    assert sb.orden_calc(c, {"entrada": 100.0}) == "/calc sol 100 100.6 99 1$ 10x corto"  # como antes: caen en la unidad
    assert sb.orden_calc(c, {"entrada": 133.77}) == "/calc sol 133.77 134.57 132.43 1$ 10x corto"  # 134.57262 y 132.4323


def _antes(e, lado, bb):
    """`recorre` de antes, con flotantes (el esquema E1)."""
    obj, stop = (e * 1.01, e * (1 - 0.006)) if lado > 0 else (e * (1 - 0.01), e * (1 + 0.006))
    for k, (h, lo) in enumerate(bb):
        if lo <= stop if lado > 0 else h >= stop:
            return (0, -0.006 - 2 * A.COMISION, k)
        if h >= obj if lado > 0 else lo <= obj:
            return (1, 0.01 - 2 * A.COMISION, k)
    return None


def test_diferencial_solo_cambia_un_extremo_justo_en_un_nivel():
    rng, iguales, distintos = random.Random(3), 0, 0
    for _ in range(1500):
        s, lado = rng.choice(list(UNIDADES)), rng.choice((1, -1))
        n = rng.randrange(8_000, 40_000)
        p, u = n, []
        for _k in range(120):
            q = p + rng.randrange(-20, 21)
            u.append((max(p, q) + rng.randrange(8), min(p, q) - rng.randrange(8)))
            p = q
        e, bb = px(n, s), [(px(h, s), px(lo, s)) for h, lo in u]
        r, r0 = A.recorre(e, lado, "E1", bb, A.UNIDAD[s]), _antes(e, lado, bb)
        nivel = {stop_u(n, lado), objetivo_u(n, lado)}
        justo = any(h in nivel or lo in nivel for h, lo in u)
        assert justo or r == r0, (s, lado, n)
        # con enteros, la respuesta de referencia
        st, ob = stop_u(n, lado), objetivo_u(n, lado)
        ref = next(((0, k) if (lo <= st if lado > 0 else h >= st) else (1, k) for k, (h, lo) in enumerate(u)
                    if (lo <= st if lado > 0 else h >= st) or (h >= ob if lado > 0 else lo <= ob)), None)
        assert (r and (r[0], r[2])) == ref
        iguales, distintos = iguales + (r == r0), distintos + (r != r0)
        if r != r0 and r0 is not None:
            assert r[2] <= r0[2]   # nunca mas tarde
    assert iguales > 1000 and distintos > 0
