"""LR2-R, N2 · --desde y --hasta por horas enteras. El contraste mira solo minutos de dentro de lo pedido y un tramo no da por
bueno el dia.

El dia de estas pruebas es como el 2026-12-19: a las 09:24 hay un minuto dado por entero al que le falta una operacion (el
servicio lo cierra a 60 s justo antes de un corte), 09:25 quedo a medias y de 19:02 a 20:02 no se oyo nada. Por dias, el
contraste tropieza con las 09:24 y no se repone ninguno."""
from __future__ import annotations

import contextlib
import json
import sys
from datetime import timedelta

import pytest
from test_lr2_copia import base, copias, corre, todo  # noqa: F401 -- base es una fixture
from test_orderflow_repone_pg import (  # noqa: F401 -- fixtures
    DIA,
    MIN,
    R,
    V,
    bd,
    cubre,
    dsn,
    fila,
    foto,
    hueco,
    ms,
    oye,
    un_dia,
)

H = timedelta(hours=1)
FALSO, CORTE, VUELVE = DIA + 9 * H + 24 * MIN, DIA + 19 * H + 2 * MIN, DIA + 20 * H + 3 * MIN


def la_de(t):
    """La operacion de cada minuto; cada diez, una grande."""
    return ("vivo" + f"{t:%H%M}", ms(t, 500), 100000, 11 if t.minute % 10 == 0 else 1, True)


async def dia(bd, *, enteros=5, falso=True):  # noqa: F811
    """`enteros`: cuantos minutos enteros hay justo antes del corte. El fichero trae una operacion por minuto."""
    if falso:
        for i in range(4):
            t = FALSO - (4 - i) * MIN
            await oye(bd, V, t, [la_de(t)], 60)
        await cubre(bd, V, FALSO, 60)                        # dado por entero, y le falta su operacion
        await hueco(bd, V, FALSO + MIN, FALSO + 2 * MIN)
    for i in range(1, enteros + 1):
        await oye(bd, V, CORTE - i * MIN, [la_de(CORTE - i * MIN)], 60)
    await hueco(bd, V, CORTE, VUELVE, tipo="collector_outage")
    for i in range(6):
        await oye(bd, V, VUELVE + i * MIN, [la_de(VUELVE + i * MIN)], 60)
    todas = [DIA + i * MIN for i in range(1440)]
    return un_dia(V, *(fila(V, i, *la_de(t)[1:]) for i, t in enumerate(todas)))


async def horas(bd, red, a, b, carpeta=None, *, n=5, por_horas=True):  # noqa: F811
    lineas: list[str] = []
    inf = await R.repone(bd, red, [V], DIA + a * H, DIA + b * H, contraste_n=n, escribe=True, ahora=DIA + timedelta(days=2),
                         log=lineas.append, copias=carpeta, por_horas=por_horas)
    return inf, "\n".join(lineas)


async def a_60(bd):  # noqa: F811
    return {f["ts"] for f in await bd.fetch("SELECT ts FROM orderflow_cobertura WHERE segundos = 60")}


async def test_n2_por_horas_se_repone_lo_que_por_dias_se_para(base, tmp_path):  # noqa: F811
    red = await dia(base)
    antes, enteros = await todo(base), await a_60(base)
    inf, log = await horas(base, red, 0, 24, tmp_path, por_horas=False)
    assert R.codigo(inf) == 1 and "2026-10-10T09:24" in log and "NO se escribe" in log and await todo(base) == antes
    inf, log = await horas(base, red, 18, 21, tmp_path)
    assert R.codigo(inf) == 0 and inf["contraste"][V]["minutos"] == 5, log
    pedidos = {CORTE + i * MIN for i in range(61)}
    assert {m["ts"] for m in inf["minutos"]} == {t.isoformat() for t in pedidos} and await a_60(base) == enteros | pedidos
    # lo de fuera de esas horas, como estaba: el minuto falso y su hueco, abierto
    estados = await base.fetch("SELECT start_ts, status FROM data_gap ORDER BY 1")
    assert [tuple(f) for f in estados] == [(FALSO + MIN, "unrecoverable"), (CORTE, "recovered")]
    assert (await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None)) == (61, 0)
    assert await todo(base) == antes


@pytest.mark.parametrize(("enteros", "cuadra"), [(0, False), (1, False), (2, False), (5, False), (6, False), (7, False), (8, True)])
async def test_n2_el_contraste_no_sale_de_las_horas_pedidas(base, enteros, cuadra, monkeypatch):  # noqa: F811
    """Desde las 19: dentro solo caben 19:00 y 19:01 antes del corte, y con cinco no basta, haya los que haya antes de las 19.
    Con dos (--contraste 2) si, y nunca se miran las 18:59."""
    red = await dia(base, enteros=enteros, falso=False)
    antes = await todo(base)
    inf, log = await horas(base, red, 19, 21)
    dentro = min(enteros, 2)
    assert R.codigo(inf) == 1 and await todo(base) == antes
    assert (f"BTC: solo {dentro} de 5 minutos enteros entre las 2026-10-10T19 pedidas y el hueco, que empieza a las "
            "2026-10-10T19:02") in log
    # uno que no cuadra a las 18:59 no estorba; a las 19:00, si
    for t, estorba in ((CORTE - 3 * MIN, False), (CORTE - 2 * MIN, True)):
        await base.execute("UPDATE orderflow_celda SET compras = compras + 1 WHERE ts = $1", t)
        inf, log = await horas(base, red, 19, 21, n=2)
        assert (R.codigo(inf) == 0) == (enteros >= 2 and not estorba), log
        await base.execute("UPDATE orderflow_celda SET compras = compras - 1 WHERE ts = $1", t)
        if inf["minutos"]:
            await base.execute("DELETE FROM orderflow_cobertura WHERE ts >= $1 AND ts < $2", CORTE, VUELVE)
            await base.execute("UPDATE data_gap SET status = 'unrecoverable', recovered_at = NULL, recovery_metadata = '{}'")
    # y desde las 18 caben todos
    inf, log = await horas(base, red, 18, 21, n=8)
    assert (R.codigo(inf) == 0) == cuadra, log


async def test_n2_por_dias_el_contraste_sigue_mirando_las_seis_horas_de_antes(base):  # noqa: F811
    """El hueco empieza antes que el tramo: por dias valen los enteros de antes de --desde; con horas, no."""
    red = await dia(base, falso=False)
    inf, log = await horas(base, red, 20, 21)
    assert R.codigo(inf) == 1 and "solo 0 de 5" in log
    inf, log = await horas(base, red, 20, 21, por_horas=False)
    assert R.codigo(inf) == 0 and len(inf["minutos"]) == 3, log


async def test_n2_un_tramo_no_da_por_bueno_el_hueco_ni_el_dia(base, tmp_path):  # noqa: F811
    """El hueco pasa de una hora a otra: se cierra con la ultima hora, no con la primera. Y cada tramo se deshace solo."""
    red = await dia(base)
    antes = await todo(base)

    async def el_corte():
        # HUE-1: a medias son varias filas, las de lo que falta y las de lo repuesto; antes, una con la cuenta
        fs = await base.fetch("SELECT status, recovery_metadata FROM data_gap WHERE start_ts >= $1 AND detection_source <> $2", CORTE, R.FUENTE)
        return (min((f["status"] for f in fs), key=lambda s: s != "unrecoverable"),
                sum((json.loads(f["recovery_metadata"]).get("repone") or {}).get("repuestos", 0) for f in fs))

    inf, _ = await horas(base, red, 18, 20, tmp_path)
    assert len(inf["minutos"]) == 58 and await el_corte() == ("unrecoverable", 58) and inf["cerrados"] == []
    assert max(m["ts"] for m in inf["minutos"]) == (DIA + 20 * H - MIN).isoformat()          # las 20:00 no entran
    inf, _ = await horas(base, red, 18, 20, tmp_path)                                        # otra vez, nada
    assert inf["elegidos"] == {} and len(copias(tmp_path)) == 1
    inf, log = await horas(base, red, 20, 21, tmp_path)                                      # antes del resto no hay enteros
    assert R.codigo(inf) == 1 and "solo 0 de 5" in log and await el_corte() == ("unrecoverable", 58)
    inf, _ = await horas(base, red, 19, 21, tmp_path)
    assert len(inf["minutos"]) == 3 and await el_corte() == ("recovered", 61)
    una, dos = copias(tmp_path)
    assert (await R.deshace(base, una, escribe=True, log=lambda x: None)) == (58, 0) and await el_corte() == ("unrecoverable", 3)
    assert (await R.deshace(base, dos, escribe=True, log=lambda x: None)) == (3, 0) and await el_corte() == ("unrecoverable", 0)
    ahora = await todo(base)
    assert {t: x for t, x in ahora.items() if t != "data_gap"} == {t: x for t, x in antes.items() if t != "data_gap"}


async def test_n2_hasta_igual_a_desde_no_hace_nada(base, tmp_path):  # noqa: F811
    red = await dia(base)
    antes = await todo(base)
    inf, _ = await horas(base, red, 19, 19, tmp_path)
    assert inf["elegidos"] == {} and R.codigo(inf) == 0 and await todo(base) == antes and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("borde", ["la primera hora", "la ultima hora"])
async def test_n2_la_hora_en_que_empieza_o_acaba_la_cinta(base, tmp_path, borde):  # noqa: F811
    """La cinta que queda en la base empieza (o acaba) dentro de la hora pedida: ni una fila de mas ni de menos."""
    red = await dia(base)
    a, b = (CORTE + 28 * MIN, DIA + 24 * H) if borde == "la primera hora" else (DIA, CORTE + 28 * MIN)
    await base.executemany("INSERT INTO orderflow_cinta VALUES ($1,$2,'BTC',100000,1,100000,true,$3)", [
        (t, V, f"{x}{i}") for i, t in enumerate((a, a + timedelta(milliseconds=1), CORTE, CORTE + MIN, DIA + 20 * H - timedelta(
            milliseconds=1), DIA + 20 * H, b - timedelta(milliseconds=1))) if a <= t < b for x in "xy"])
    antes = await todo(base)
    assert len(antes["orderflow_cinta"]) >= 8
    await horas(base, red, 18, 20, tmp_path)
    puesto = await todo(base)
    assert puesto["orderflow_cinta"] == antes["orderflow_cinta"] and puesto["orderflow_celda"] != antes["orderflow_celda"]
    await R.deshace(base, copias(tmp_path)[0], escribe=True, log=lambda x: None)
    assert await todo(base) == antes


async def test_n2_por_tramos_acaba_como_de_una_vez(base):  # noqa: F811
    """Diferencial: 18-20 y 19-21 dejan lo mismo que 18-21, y que pedirlo por dias cuando nada estorba."""
    fotos = []
    for tramos, por_horas in ((((18, 21),), True), (((18, 20), (19, 21)), True), (((0, 24),), False)):
        await base.execute("TRUNCATE orderflow_celda, orderflow_grande, orderflow_cobertura, data_gap RESTART IDENTITY")
        red = await dia(base, falso=False)
        for t in tramos:
            await horas(base, red, *t, por_horas=por_horas)
        fotos.append(await foto(base))
    for f in fotos[1:]:
        assert {k: x for k, x in f.items() if k != "huecos"} == {k: x for k, x in fotos[0].items() if k != "huecos"}
        assert [(h[2], h[6]) for h in f["huecos"]] == [(h[2], h[6]) for h in fotos[0]["huecos"]]


@pytest.mark.parametrize(("desde", "hasta", "por_horas"), [
    ("2026-10-10T18", "2026-10-10T21", True), ("2026-10-10", "2026-10-10T21", True), ("2026-10-10T18", "2026-10-11", True),
    ("2026-10-10", "2026-10-11", False), ("2026-10-10T18:00Z", "2026-10-10T21:00Z", False)])
def test_n2_el_mandato_pasa_las_horas_en_utc(monkeypatch, desde, hasta, por_horas):
    @contextlib.asynccontextmanager
    async def conexion(dsn):  # noqa: F811
        yield None

    visto = {}

    async def repone(conn, red, venues, a, b, **x):
        visto.update(x, a=a, b=b)
        return {"minutos": [], "elegidos": {}, "pendientes": [], "cerrados": [], "abiertos": {}, "invalidos": [], "contraste": {},
                "menos": [], "escribe": False, "cuenta": R.Counter()}

    monkeypatch.setattr(R, "_conexion", conexion)
    monkeypatch.setattr(R, "repone", repone)
    monkeypatch.setattr(sys, "argv", ["x", "--desde", desde, "--hasta", hasta, "--venue", V])
    assert R.main() == 0
    assert visto["por_horas"] is por_horas and visto["copias"] is None
    assert visto["a"] == DIA + (18 * H if "T" in desde else 0 * H) and visto["b"] == DIA + (21 if "T" in hasta else 24) * H
