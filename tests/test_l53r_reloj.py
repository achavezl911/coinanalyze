"""L32-P · los segundos cubiertos de un minuto cuando el reloj de pared retrocede.

Con el reloj hacia atras, dos silencios apuntados del mismo activo se pisan; restarlos dos veces daba segundos negativos,
que la base rechaza (CHECK 0..60), y con ellos todos los volcados siguientes. Con la clase de verdad y Postgres de verdad.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
import test_l53r_volcado as volcado
from test_l32_revision_minuto import V, _Pool, esquema  # noqa: F401 -- la fixture

from app import orderflow as of

FIN = 1200
_op = volcado._op


@pytest.fixture(autouse=True)
def _inicio_de_la_prueba(monkeypatch) -> None:
    """El mismo instante para las dos partes: `_op` cuenta desde el INICIO de su modulo, que alli lo pone su accesorio."""
    global INICIO
    INICIO = int(datetime.now(UTC).timestamp()) // 60 * 60 - 1200
    monkeypatch.setattr(volcado, "INICIO", INICIO, raising=False)


def _reloj(atras: int, callado: tuple[int, int], suena_al_volver: bool) -> tuple[of.Almacen, set[int]]:
    """BTC opera cada segundo de reloj hasta +FIN; en +460 el reloj retrocede `atras`. ETH calla `callado` = (segundos
    antes del salto, segundos despues), con una operacion justo en el salto o sin ella. Devuelve el almacen y los
    segundos en que ETH estuvo callado (los de antes del salto, en el reloj viejo solo si ya se le daba por mudo)."""
    alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), INICIO)
    alm.coberturas[V].abre(INICIO)
    antes, despues = callado
    vuelve = 460 - atras
    for s in range(460):
        for a in ("BTC", "ETH") if s <= 460 - antes else ("BTC",):
            alm.anade(V, [_op(a, s)], INICIO + s)
    if suena_al_volver:
        alm.anade(V, [_op("ETH", 460)], INICIO + 460)
        alm.anade(V, [_op("ETH", vuelve)], INICIO + vuelve)
    for s in range(vuelve, FIN):
        for a in ("BTC", "ETH") if s >= vuelve + despues else ("BTC",):
            alm.anade(V, [_op(a, s)], INICIO + s)
    mudo = set(range(460 - antes, 460)) if antes > 60 else set()
    return alm, mudo | set(range(vuelve if suena_al_volver else vuelve - antes, vuelve + despues))


async def _cierra(esquema, monkeypatch, alm) -> dict[str, list[int]]:  # noqa: F811
    nombre, c = esquema
    monkeypatch.setattr(of, "MINUTOS_TOPE", 99)     # aqui hay un solo volcado, al final
    m = range(FIN // 60 - 3)
    seg = {a: [alm.segundos(V, a, INICIO + 60 * k, INICIO + FIN) for k in m] for a in of.ACTIVOS}
    assert await of.vuelca(_Pool(nombre), None, alm, INICIO + FIN, INICIO), seg
    guardados = {a: [f["segundos"] for f in await c.fetch(
        "SELECT segundos FROM orderflow_cobertura WHERE venue=$1 AND symbol=$2 AND definitivo ORDER BY ts", V, a)]
        for a in seg}
    assert {a: x[:len(m)] for a, x in guardados.items()} == seg
    assert seg["BTC"] == [60] * len(m) and seg["SOL"] == [0] * len(m)     # la que opera, entera; la que nunca, nada
    return seg


@pytest.mark.parametrize("atras", [0, 1, 30, 300])
async def test_5_un_activo_mudo_a_los_dos_lados_del_salto(esquema, monkeypatch, atras):  # noqa: F811
    """Dos silencios de mas de 60 s con una operacion en medio: en la base, los que se pisan daban segundos negativos."""
    alm, mudo = _reloj(atras, (100, 160), True)
    seg = await _cierra(esquema, monkeypatch, alm)
    assert seg["ETH"] == [60 - len(mudo & set(range(60 * m, 60 * m + 60))) for m in range(len(seg["ETH"]))]


@pytest.mark.parametrize("callado", [(30, 45), (30, 200), (200, 45), (0, 61), (62, 0)])
@pytest.mark.parametrize("atras", [0, 1, 30, 300])
async def test_5_el_silencio_sigue_contando_al_otro_lado_del_salto(esquema, monkeypatch, atras, callado):  # noqa: F811
    """Un solo silencio con el salto dentro: ningun minuto en que callaba se da por oido entero (con la holgura de lo que
    va de una operacion a la siguiente a los dos lados)."""
    alm, mudo = _reloj(atras, callado, False)
    seg = await _cierra(esquema, monkeypatch, alm)
    for m, s in enumerate(seg["ETH"]):
        suyos = len(mudo & set(range(60 * m, 60 * m + 60)))
        assert s >= 0 and 60 - suyos - 1 <= s <= min(60, 60 - suyos + 2), (m, s, suyos, seg["ETH"])


@pytest.mark.parametrize(("callado", "mudo"), [((20, 39), False), ((20, 41), False), ((20, 42), True)])
def test_5_el_borde_de_los_60_s_con_el_salto_dentro(callado, mudo):
    """El silencio se junta a los dos lados: a 60 s justos no es mudo; pasados, si (el salto mismo cuesta 1 s de menos)."""
    alm, _ = _reloj(300, callado, False)
    assert bool(alm.mudos[(V, "ETH")]) is mudo


def test_5_una_conexion_nueva_no_hereda_el_salto():
    alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), INICIO)
    cob = alm.coberturas[V]
    cob.abre(INICIO)
    for s in range(401):
        alm.anade(V, [_op("BTC", s), *([_op("ETH", 400)] if s == 400 else [])], INICIO + s)
    alm.anade(V, [_op("BTC", 100)], INICIO + 100)         # 300 s atras
    alm.cierra(V, INICIO + 110)
    alm.anade("okx_spot", [_op("BTC", 50)], INICIO + 50)  # otro salto, con esta cerrada
    cob.abre(INICIO + 120)
    alm.anade(V, [_op("BTC", 170)], INICIO + 170)
    ahora_mudo = [alm.mudos_de(V, "ETH", INICIO + t)[1:] for t in (180, 181)]    # [0]: callado hasta su primera, en +400
    assert ahora_mudo == [[], [(INICIO + 120, INICIO + 181)]]                    # desde que abrio: a los 60 s, aun no
    assert alm.segundos(V, "BTC", INICIO + 120, INICIO + 181) == 60 > alm.segundos(V, "BTC", INICIO + 60, INICIO + 181)


@pytest.mark.parametrize(("mudos", "queda"), [
    pytest.param([], 60, id="ninguno"),
    pytest.param([(0, 1)], 59, id="un segundo"),
    pytest.param([(0, 59)], 1, id="todo menos uno"),
    pytest.param([(0, 60)], 0, id="entero"),
    pytest.param([(-60, 0), (60, 120)], 60, id="los dos bordes: fuera"),
    pytest.param([(0, 20), (20, 40)], 20, id="seguidos"),
    pytest.param([(0, 20), (19, 40)], 20, id="pisados un segundo"),
    pytest.param([(0, 60), (0, 60)], 0, id="repetido"),
    pytest.param([(-40, 60), (-10, 90)], 0, id="pisados: el salto atras"),
    pytest.param([(30, 90), (-30, 40)], 0, id="desordenados"),
    pytest.param([(0, 40), (10, 20)], 20, id="uno dentro de otro"),
])
def test_5_cada_segundo_mudo_se_resta_una_vez(mudos, queda):
    cob = of.Cobertura()
    cob.abre(-600)
    assert cob.segundos(0, 600, mudos) == queda


def test_5_sin_silencios_pisados_da_lo_de_antes():
    """Diferencial: 20 000 minutos al azar con el reloj hacia delante, contra la cuenta de antes escrita aparte."""
    azar = random.Random(5)

    def antes(tramos, minuto, ahora, menos):
        fin = minuto + 60
        menos = [(a, b) for a, b in menos if b > minuto and a < fin]
        total = 0.0
        for desde, hasta in tramos:
            h = ahora if hasta is None else hasta
            if not menos and desde <= minuto and h >= fin:
                return 60
            a, b = max(desde, minuto), min(h, fin)
            if b > a:
                total += b - a - sum(max(0.0, min(b, y) - max(a, x)) for x, y in menos)
        return min(59, int(total))

    for _ in range(20_000):
        cortes = sorted(azar.uniform(-60, 180) for _ in range(azar.choice((0, 2, 4, 6))))
        bordes = sorted(azar.uniform(-60, 180) for _ in range(azar.choice((2, 4))))
        cob = of.Cobertura()
        cob.tramos = [list(x) for x in zip(bordes[::2], bordes[1::2], strict=True)]
        if azar.random() < .5:
            cob.tramos[-1][1] = None
        menos = list(zip(cortes[::2], cortes[1::2], strict=True))
        assert cob.segundos(0, 200, menos) == antes(cob.tramos, 0, 200, menos)
