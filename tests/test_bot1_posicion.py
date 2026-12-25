"""BOT-1 (OJO5-09): /api/posicion con el tamano y la entrada de cada momento, leidos del libro del bot, o null y su motivo."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from test_posicion import planta, ruta, tasas, velas  # noqa: F401
from test_posicion import pos as publicada

from app import posicion as ps

AB = datetime(2026, 12, 9, 22, 0, 10, tzinfo=UTC)
T0 = datetime(2026, 12, 10, 0, 0, tzinfo=UTC)
M, S = timedelta(minutes=1), timedelta(seconds=1)
CLAVE = "BTCUSDT:Buy"


def ms(t):
    return int(t.timestamp() * 1000)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def run(primera, ultima, q, e, movida=None, vida=AB):
    u = ms(movida or primera)
    return [ms(primera), ms(ultima), q, e, u, u, f"{CLAVE}:{ms(vida)}" if vida else None, None, None]


async def _sirve(conn, runs, ahora, q, e, **kw):
    estado = {"posiciones": {"leida": iso(ahora), "lista": [publicada(cantidad=q, entrada=e, abierta=iso(AB), **kw)]}}
    await planta(conn, estado | ({"libro": {"v": 8, "claves": {CLAVE: {"runs": runs}}}} if runs is not None else {"libro": None}))
    p, = (await ps.posicion(conn, ahora))["posiciones"]
    return p


FIN = T0 + 2 * timedelta(hours=1)


@pytest.mark.parametrize("cambio, ultima_antes, primera_despues, pagado", [
    (T0 + 30 * M, T0 + 29 * M, T0 + 31 * M, 0.10),  # la liquidacion, con las 10 de antes
    (T0 - 30 * M, T0 - 31 * M, T0 - 29 * M, 0.01),  # con la que quedaba
    (T0, T0 - 40 * S, T0 + 20 * S, 0.01),  # borde: movida en T justo, ya es la de despues
    (T0 + S, T0, T0 + 20 * S, 0.10),  # borde: leida en T justo, aun la de antes
    (T0 + S, T0 - S, T0 + 20 * S, None),  # cambio entre T - 1 s y T + 1 s
])
async def test_funding_a_cada_lado_del_cambio(ruta, cambio, ultima_antes, primera_despues, pagado):  # noqa: F811
    conn, _ = ruta
    await tasas(conn, [(T0 + 15 * M, 0.01)])
    p = await _sirve(conn, [run(AB, ultima_antes, 10.0, 100.0), run(primera_despues, FIN, 1.0, 100.0, cambio)], FIN, 1.0, 100.0)
    if pagado is None:
        assert p["funding_pagado"] is None and p["funding"]["motivo"] == "no se sabe el tamano en 2026-12-10T00:00:00Z: cambio alrededor"
    else:
        assert p["funding_pagado"] == pytest.approx(pagado) and p["funding"]["motivo"] is None
    assert p["excursion"]["motivo"] == "sin velas de 1 min desde abierta_ts"


async def _con_velas(conn):
    altos = {AB.replace(second=0) + 60 * M: 104.0, T0: 103.0}
    t = AB.replace(second=0)
    await velas(conn, [(t + i * M, altos.get(t + i * M, 100.5), 99.5) for i in range(241)])


async def test_un_cierre_parcial_no_mueve_el_maximo_ni_la_cobertura(ruta):  # noqa: F811
    conn, _ = ruta
    await _con_velas(conn)
    p = await _sirve(conn, [run(AB, T0 - M, 10.0, 100.0), run(T0 + 30 * S, FIN, 1.0, 100.0, T0)], FIN, 1.0, 100.0)
    assert (p["max_favor"], p["max_contra"]) == ({"precio": 4.0, "pct": 4.0}, {"precio": 0.5, "pct": 0.5})
    assert p["excursion"]["cobertura"] == 1.0


@pytest.mark.parametrize("lado, favor, contra", [("largo", 4.0, 10.45), ("corto", 10.4505, 4.0)])
async def test_un_anadido_mide_cada_vela_contra_su_entrada(ruta, lado, favor, contra):  # noqa: F811
    conn, _ = ruta
    await _con_velas(conn)
    clave = "BTCUSDT:Buy" if lado == "largo" else "BTCUSDT:Sell"
    runs = [run(AB, T0 - 40 * S, 1.0, 100.0), run(T0 + 20 * S, FIN, 10.0, 111.0, T0 - 20 * S)]
    for r in runs:
        r[6] = r[6].replace(CLAVE, clave)
    await planta(conn, {"posiciones": {"leida": iso(FIN), "lista": [publicada(cantidad=10.0, entrada=111.0, abierta=iso(AB), lado=lado)]},
                        "libro": {"claves": {clave: {"runs": runs}}}})
    p, = (await ps.posicion(conn, FIN))["posiciones"]
    # el tramo de 111 empieza en la vela de las 00:00 (movida a las 23:59:40); la de 23:59, partida, no cuenta
    assert (p["max_favor"]["pct"], p["max_contra"]["pct"]) == (pytest.approx(favor, abs=0.1), pytest.approx(contra, abs=0.1))
    assert (p["excursion"]["velas"], p["excursion"]["esperadas"]) == (238, 239)


@pytest.mark.parametrize("hueco, sabe", [(90, True), (91, False)])
async def test_borde_del_rato_sin_leer_alrededor_de_un_anadido(ruta, hueco, sabe):  # noqa: F811
    conn, _ = ruta
    await _con_velas(conn)
    p = await _sirve(conn, [run(AB, T0, 1.0, 100.0), run(T0 + hueco * S, FIN, 10.0, 111.0)], FIN, 10.0, 111.0)
    assert (p["max_favor"] is not None) is sabe
    if not sabe:
        assert p["excursion"] == {"motivo": "no se sabe la entrada entre 2026-12-10T00:00:00Z y 2026-12-10T00:01:31Z: el bot no leyo la posicion"}


@pytest.mark.parametrize("runs, motivo", [
    (None, "el bot no guarda"), ([], "el bot no guarda"), ("x", "el bot no guarda"),
    ([run(AB, FIN, 9.0, 100.0)], "acaba de cambiar"),  # leida con otro tamano y aun sin apuntar
    ([run(AB, FIN, 1.0, 100.0, vida=AB - M)], "acaba de cambiar"),  # la vida del libro es otra
    ([run(AB, T0, 10.0, 100.0), run(T0 + M, FIN, 1.0, 100.0, vida=None)], "acaba de cambiar"),  # sin asignar aun
    ([[1, 2, 3]], "acaba de cambiar"), ([[None] * 9], "acaba de cambiar")])
async def test_sin_saber_el_tamano_de_antes_null_y_su_motivo(ruta, runs, motivo):  # noqa: F811
    conn, _ = ruta
    await _con_velas(conn)
    await tasas(conn, [(T0 + 15 * M, 0.01)])
    p = await _sirve(conn, runs, FIN, 1.0, 100.0)
    assert (p["funding_pagado"], p["max_favor"], p["max_contra"]) == (None, None, None)
    assert motivo in p["funding"]["motivo"] and motivo in p["excursion"]["motivo"]
    assert p["cantidad"] == 1.0 and p["entrada"] == 100.0  # lo de ahora si se sabe


async def test_sin_liquidacion_desde_que_abrio_el_funding_es_cero_se_sepa_o_no(ruta):  # noqa: F811
    conn, _ = ruta
    p = await _sirve(conn, None, T0 - M, 1.0, 100.0)
    assert (p["funding_pagado"], p["funding"]["motivo"]) == (0, None)


async def test_lecturas_repetidas_del_mismo_tamano_son_un_tramo(ruta):  # noqa: F811
    """Una lista vacia falsa abre otra lectura igual en el libro: ni un cambio ni una duda, aunque caiga sobre la liquidacion."""
    conn, _ = ruta
    await _con_velas(conn)
    await tasas(conn, [(T0 + 15 * M, 0.01)])
    p = await _sirve(conn, [run(AB, T0 - 10 * M, 1.0, 100.0), run(T0 + 10 * M, FIN, 1.0, 100.0)], FIN, 1.0, 100.0)
    assert p["funding_pagado"] == pytest.approx(0.01) and p["max_favor"]["pct"] == 4.0 and p["excursion"]["cobertura"] == 1.0


async def test_nada_del_libro_sale_en_la_respuesta(ruta):  # noqa: F811
    conn, cliente = ruta
    r = [run(AB, FIN, 1.0, 100.0)]
    await planta(conn, {"posiciones": {"leida": iso(datetime.now(UTC)), "lista": [publicada(cantidad=1.0, abierta=iso(AB))]},
                        "libro": {"claves": {CLAVE: {"runs": r, "pasadas": [[1, 2, [3], "VIDA-VIEJA", ["ORDEN"], 77.7, [], 1, 2]]}}}})
    texto = (await cliente.get("/api/posicion")).text
    assert json.loads(texto)["posiciones"][0]["max_favor"] is None
    assert not [x for x in ("VIDA-VIEJA", "ORDEN", "77.7", "runs", "libro", "claves") if x in texto]
