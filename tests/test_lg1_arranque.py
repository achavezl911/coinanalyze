"""LG1 · punto 3: una parada ordenada deja escrito el minuto en curso del order-flow con sus segundos de verdad, y el
proceso que arranca en ese mismo minuto lo completa sin contar nada dos veces. Con Postgres de verdad."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal as D

import pytest
from test_l32_revision_minuto import V, _Pool, esquema  # noqa: F401 -- la fixture

from app import orderflow as of

SUMA = ("SELECT coalesce(sum(compra_base), 0) AS b, coalesce(sum(compra_usd), 0) AS u, coalesce(sum(compras), 0) AS n, "
        "coalesce(sum(ventas), 0) AS v FROM orderflow_celda WHERE venue=$1 AND symbol=$2 AND ts=$3")
CINTA = ("SELECT coalesce(sum(base) FILTER (WHERE compra), 0) AS b, coalesce(sum(usd) FILTER (WHERE compra), 0) AS u, "
         "count(*) FILTER (WHERE compra) AS n, count(*) FILTER (WHERE NOT compra) AS v FROM orderflow_cinta "
         "WHERE venue=$1 AND symbol=$2 AND ts >= $3 AND ts < $3 + interval '1 minute'")


@pytest.fixture(autouse=True)
def _instante_de_la_prueba() -> None:
    """Al empezar cada prueba y no al importar: entre las dos cosas pueden pasar las 00:00Z (tests/test_reloj_al_importar.py)."""
    global M
    M = int(datetime.now(UTC).timestamp()) // 60 * 60 - 1200


def _op(s: float, activo: str = "BTC", ident: str | None = None) -> of.Op:
    precio = D(100) + D(int(s) % 3)
    return of.Op(activo, int((M + s) * 1000), precio, D("0.5"), precio * D("0.5"), True, ident or f"{activo}-{s}")


class Proceso:
    """Un proceso del colector con su Almacen; una operacion por segundo y activo mientras escucha."""

    def __init__(self, pool, desde: float) -> None:
        self.pool, self.inicio = pool, M + desde
        self.alm = of.Almacen({a: D(1) for a in of.ACTIVOS}, dict.fromkeys(of.ACTIVOS, D(10**9)), self.inicio)

    async def arranca(self) -> tuple[int, int]:
        return (await of.declara_parada_anterior(self.pool, None, self.inicio), await of.hereda_minuto(self.pool, self.alm))

    def oye(self, desde: int, hasta: int, ops=_op) -> None:
        if not self.alm.coberturas[V].abierta():
            self.alm.coberturas[V].abre(M + desde)
        for s in range(desde, hasta):
            self.alm.recibido[V] = M + s
            self.alm.anade(V, [ops(s, a) for a in of.ACTIVOS], M + s)

    async def para(self, en: float) -> None:
        """Lo que hace el finally de _corre con SIGTERM."""
        for venue in self.alm.coberturas:
            self.alm.cierra(venue, self.alm.hasta(venue, M + en))
        assert await of.vuelca(self.pool, None, self.alm, M + en, self.inicio, apagando=True)

    async def vuelca(self, en: float) -> None:
        assert await of.vuelca(self.pool, None, self.alm, M + en, self.inicio)


async def _fila(c, minuto: int = 0, activo: str = "BTC"):
    f = await c.fetchrow("SELECT segundos, operaciones, tardias, reconexiones, definitivo FROM orderflow_cobertura "
                         "WHERE venue=$1 AND symbol=$2 AND ts=$3", V, activo, of._ts(M + minuto))
    return tuple(f) if f else None


async def _cuadra(c, minuto: int = 0) -> int:
    """Las celdas son la agregacion exacta de la cinta y suman las operaciones de la cobertura. Devuelve cuantas."""
    for a in of.ACTIVOS:
        celdas, cinta = [tuple(await c.fetchrow(q, V, a, of._ts(M + minuto))) for q in (SUMA, CINTA)]
        assert celdas == cinta, a
    assert celdas[2] + celdas[3] == (await _fila(c, minuto, a))[1]
    return celdas[2]


async def _huecos(c, activo: str = "BTC") -> list[tuple]:
    return [((f["start_ts"].timestamp() - M) / 60, (f["end_ts"].timestamp() - M) / 60, f["evidence_type"])
            for f in await c.fetch("SELECT start_ts, end_ts, evidence_type FROM data_gap WHERE exchange=$1 AND symbol=$2 "
                                   "ORDER BY start_ts, evidence_type", V, activo)]


@pytest.fixture
async def base(esquema):  # noqa: F811
    nombre, c = esquema
    return _Pool(nombre), c


async def test_el_minuto_de_una_parada_queda_escrito_y_el_que_arranca_lo_completa(base):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 25)
    await a.para(24.4)
    assert await _fila(c) == (24, 25, 0, 0, False) and await _cuadra(c) == 25  # sin cerrar: nadie lo da por definitivo
    assert await _huecos(c) == []  # ni declarado aun: lo declara quien lo cierre
    b = Proceso(pool, 31)
    assert await b.arranca() == (0, 27)
    b.oye(34, 135)
    await b.vuelca(71)
    assert await _fila(c) == (24 + 26, 25 + 26, 0, 0, False) and await _cuadra(c) == 51
    await b.vuelca(131)
    assert await _fila(c) == (24 + 26, 25 + 26, 0, 0, True) and await _cuadra(c) == 51
    assert await _huecos(c) == [(0, 1, "collector_outage")] and not b.alm.heredado
    # y el minuto siguiente, el de siempre
    await b.vuelca(191)
    assert await _fila(c, 60) == (60, 60, 0, 0, True)


async def test_si_arranca_en_otro_minuto_el_de_la_parada_se_cierra_como_esta(base):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 41)
    await a.para(40.5)
    b = Proceso(pool, 185)
    assert (await b.arranca())[1] == 0
    assert await _fila(c) == (40, 41, 0, 0, True) and await _cuadra(c) == 41
    assert await _huecos(c) == [(0, 3, "collector_outage")]  # su minuto y los dos que nadie escucho, en una fila


async def test_una_operacion_que_vuelve_a_llegar_tras_el_arranque_no_se_cuenta_dos_veces(base):
    """Un venue que al suscribirse repite las ultimas (hoy ninguno de los nueve; Bitget lo hace en su foto, que se tira)."""
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 25)
    await a.para(24.4)
    b = Proceso(pool, 31)
    await b.arranca()
    b.alm.coberturas[V].abre(M + 34)
    b.alm.anade(V, [_op(s, a) for s in (22, 23, 24, 34) for a in of.ACTIVOS], M + 34)
    assert b.alm.duplicadas == 9
    b.oye(35, 135)
    await b.vuelca(131)
    assert (await _fila(c))[1] == 25 + 26 and await _cuadra(c) == 51


async def test_tres_procesos_en_el_mismo_minuto(base):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 11)
    await a.para(10.5)
    b = Proceso(pool, 15)
    await b.arranca()
    b.oye(17, 28)
    b.alm.coberturas[V].cierra(M + 27)
    b.oye(29, 31)  # una reconexion dentro de este proceso
    await b.para(30.9)
    assert await _fila(c) == (10 + 11, 11 + 13, 0, 1, False)
    d = Proceso(pool, 38)
    await d.arranca()
    d.oye(40, 135)
    await d.vuelca(131)
    assert await _fila(c) == (10 + 11 + 20, 11 + 13 + 20, 0, 1, True) and await _cuadra(c) == 44
    assert await _huecos(c) == [(0, 1, "collector_outage")]


@pytest.mark.parametrize(("en", "minuto", "segundos"), [(59.9, 0, 59), (60.0, 60, 0), (60.9, 60, 0)])
async def test_la_parada_en_el_borde_del_minuto(base, en, minuto, segundos):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, int(en) + 1)
    await a.para(en)
    assert await _fila(c, minuto) == (segundos, 60 if minuto == 0 else 1, 0, 0, False)
    if minuto:  # el anterior acabo: cerrado y entero
        assert await _fila(c, 0) == (60, 60, 0, 0, True)


async def test_la_parada_durante_un_corte_sin_detectar_cuenta_hasta_el_ultimo_mensaje(base):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 21)  # calla en +20
    await a.para(45)
    assert await _fila(c) == (20, 21, 0, 0, False)


async def test_repetir_la_parada_deja_lo_mismo(base):
    """La respuesta del COMMIT que se pierde: el volcado se repite."""
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 25)
    await a.para(24.4)
    await a.para(24.4)
    assert await _fila(c) == (24, 25, 0, 0, False) and await _cuadra(c) == 25


async def test_si_la_cinta_no_entra_el_minuto_en_curso_tampoco(base, monkeypatch):
    """Nunca celdas sin su cinta: va lo ultimo."""
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 25)
    monkeypatch.setattr(of, "CINTA_SQL", "SELECT 1/0")
    a.alm.cierra(V, M + 24.4)
    assert not await of.vuelca(pool, None, a.alm, M + 24.4, a.inicio, apagando=True)
    assert await _fila(c) is None and await _fila(c, -60) is not None


async def test_lo_que_no_cupo_en_la_cinta_del_minuto_en_curso_se_declara_en_la_parada(base):
    pool, c = base
    a = Proceso(pool, -300)
    a.oye(-300, 25)
    a.alm.rota[V, "BTC", M] = 3
    await a.para(24.4)
    assert await _huecos(c) == [(0, 1, "queue_full")] and await _huecos(c, "ETH") == []


async def test_con_el_reloj_atras_un_minuto_ya_cerrado_no_se_reescribe_al_parar_ni_se_estropea_al_arrancar(base):
    pool, c = base
    a = Proceso(pool, -60)
    a.oye(-60, 135)
    await a.vuelca(131)
    assert await _fila(c) == (60, 60, 0, 0, True)
    await a.para(24.4)  # el reloj retrocedio dos minutos justo antes de la parada
    assert await _fila(c) == (60, 60, 0, 0, True)
    b = Proceso(pool, 31)  # y el que arranca se cree en ese minuto: antes lo dejaba en lo que oia el
    await b.arranca()
    b.oye(34, 135)
    await b.vuelca(131)
    assert await _fila(c) == (60, 60, 0, 0, True) and await _cuadra(c) == 60 and await _huecos(c) == []


async def test_sin_nada_del_proceso_anterior_el_arranque_es_el_de_siempre(base):
    pool, c = base
    b = Proceso(pool, 31)
    assert await b.arranca() == (0, 0) and not b.alm.minutos and not b.alm.heredado
    b.oye(34, 135)
    await b.vuelca(131)
    assert await _fila(c) == (26, 26, 0, 0, True) and await _huecos(c) == [(0, 1, "collector_outage")]
