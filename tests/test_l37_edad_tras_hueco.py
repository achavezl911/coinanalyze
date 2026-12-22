"""Z3-26 · La edad de la palabra grande no cruza un hueco en el que la propia funcion dijo NO EVALUABLE."""

from datetime import UTC, datetime, timedelta

import pytest

from app import ai_context as A
from app.ai_context import palabra_sostenida

L, S, N, E = A.MESA_PALABRA_LONG, A.MESA_PALABRA_SHORT, A.MESA_PALABRA_SIN_LADO, A.MESA_PALABRA_NO_EVALUABLE
T0 = datetime(2026, 9, 1, 12, tzinfo=UTC)
LIMITE = A.MEMORIA_FRESCURA_S


def _tramo(desde: datetime, palabra: str, cuantas: int, paso: float = 10.0):
    return [(desde + timedelta(seconds=paso * i), palabra) for i in range(cuantas)]


def _lee(serie, *, tras: float = 0.0):
    return palabra_sostenida(serie, instante=L, motivo_instante=None, as_of=serie[-1][0] + timedelta(seconds=tras))


def _con_hueco(hueco: float, despues: int = 4):
    """Treinta LONG, un hueco y otras `despues`: la ventana de 5 min alcanza las de antes."""
    a = _tramo(T0, L, 30)
    return a, a + _tramo(a[-1][0] + timedelta(seconds=hueco), L, despues)


@pytest.mark.parametrize("hueco,corta", [(LIMITE - 1, False), (LIMITE, False), (LIMITE + 1, True)])
def test_el_corte_es_el_limite_de_frescura_de_la_funcion(hueco, corta):
    a, s = _con_hueco(hueco)
    # el mismo limite, leido en la funcion: justo antes de la fila siguiente, dice NO EVALUABLE o no
    durante = palabra_sostenida(a, instante=L, motivo_instante=None, as_of=a[-1][0] + timedelta(seconds=hueco))
    assert (durante["value"] == E) is corta
    m = _lee(s, tras=2)
    assert m["value"] == L
    primera = s[30][0] if corta else s[A.MEMORIA_MINIMO - 1][0]
    assert m["edad"]["desde"] == primera.isoformat()
    assert m["edad"]["s"] == (s[-1][0] + timedelta(seconds=2) - primera).total_seconds()
    assert m["edad"]["al_menos"] is False


def test_tras_el_corte_la_frase_y_lo_de_antes_dicen_lo_que_hay():
    a, s = _con_hueco(90)
    e = _lee(s)["edad"]
    assert e["frase"] == "desde las 12:06:20Z (30 s)" and s[30][0] == T0 + timedelta(seconds=380)
    # la evaluacion de antes, con su instante: se ve que el hueco es mayor que la frescura
    assert e["antes"] == {"ts": a[-1][0].isoformat(), "palabra": L}
    # y la serie servida lleva las filas de los dos lados del corte
    servidas = [t for t, _ in _lee(s)["serie"]]
    assert a[-1][0].isoformat() in servidas and s[30][0].isoformat() in servidas


def test_la_primera_fila_tras_el_hueco_tiene_edad_cero():
    _, s = _con_hueco(90, despues=1)
    assert _lee(s)["edad"]["s"] == 0


def test_con_dos_huecos_manda_el_ultimo_y_con_el_hueco_fuera_de_la_racha_ninguno():
    _, s = _con_hueco(90, despues=8)
    s = s + _tramo(s[-1][0] + timedelta(seconds=70), L, 3)
    assert _lee(s)["edad"]["desde"] == s[38][0].isoformat()
    # el hueco queda antes del cambio de palabra: la racha es la de siempre
    _, s = _con_hueco(90, despues=1)
    s = s + _tramo(s[-1][0] + timedelta(seconds=10), S, 60)
    m = palabra_sostenida(s, instante=S, motivo_instante=None, as_of=s[-1][0])
    assert m["value"] == S and m["edad"]["antes"]["palabra"] != S


def test_una_fila_repetida_no_es_un_hueco_y_la_que_llega_tarde_lo_cierra():
    a, s = _con_hueco(61)
    assert _lee([s[0], *s])["edad"] == _lee(s)["edad"]
    tarde = sorted([*s, (a[-1][0] + timedelta(seconds=30), L)])
    assert _lee(tarde)["edad"]["desde"] == s[A.MEMORIA_MINIMO - 1][0].isoformat()


def test_un_corte_al_principio_de_la_busqueda_se_sabe_y_no_es_al_menos():
    """La fila de antes del corte cae fuera de la busqueda: su palabra no se calculo y no se inventa."""
    ultima = T0 + timedelta(seconds=A.MEMORIA_BUSQUEDA_S)
    dentro = _tramo(T0 + timedelta(seconds=5), N, int(A.MEMORIA_BUSQUEDA_S // 10))
    fuera = _tramo(T0 - timedelta(seconds=220), N, 16)  # acaban en T0-70: hueco de 75 s
    m = palabra_sostenida(fuera + dentro, instante=N, motivo_instante=None, as_of=ultima)
    assert m["value"] == N
    assert m["edad"]["al_menos"] is False and m["edad"]["antes"] is None
    assert m["edad"]["desde"] == dentro[0][0].isoformat()
    # sin hueco, el principio de la busqueda sigue siendo «al menos»
    seguidas = _tramo(T0 - timedelta(seconds=215), N, 22) + dentro
    assert palabra_sostenida(seguidas, instante=N, motivo_instante=None, as_of=ultima)["edad"]["al_menos"] is True
