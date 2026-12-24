"""CIN-2 contra Postgres de verdad: lo que falta con la conexion abierta se declara una vez, repone-cinta lo cierra, --deshace lo
devuelve, un proceso nuevo lo sigue contando y K92c lo lee del latido."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from banco_checks import arnes, esquema
from banco_checks import corre as corre_check
from test_lr2_copia import base, copias, corre, deshace, todo  # noqa: F401 -- base es una fixture
from test_orderflow import _Pool
from test_orderflow_repone_pg import DIA, MIN, M, R, V, bd, dsn, fila, un_dia  # noqa: F401 -- dsn y bd son fixtures

from app import orderflow as of
from app import orderflow_cobertura as oc

T0 = int(M.timestamp())
PRIMERA = 7_000_001
OPS = [(PRIMERA + i, (T0 - 70) * 1000 + 200 * i) for i in range(5 * 420)]  # (numero, ms): cinco por segundo
FALTAN = [x for x in OPS if T0 + 84.5 <= x[1] / 1000 < T0 + 87.5]


def mensaje(numero: int, ms: int) -> str:
    return json.dumps({"topic": "publicTrade.BTCUSDT", "type": "snapshot", "ts": ms, "data": [
        {"T": ms, "s": "BTCUSDT", "S": "Buy", "v": "1", "p": "100000", "i": str(numero)}]})


async def vive(bd, llegan: list[tuple[float, int, int]]) -> of.Almacen:  # noqa: F811
    """El servicio con `llegan` = [(cuando se lee, numero, ms)]; escribe cada 5 s. Quedan solo las filas de BTC en ese venue."""
    alm = of.Almacen(dict.fromkeys(of.ACTIVOS, of.Decimal(1)), dict.fromkeys(of.ACTIVOS, of.Decimal(10**7)), T0 - 70)
    alm.abre(V, T0 - 70, T0 - 70)
    escrito = T0 - 60
    for t, numero, ms in sorted(llegan):
        while escrito + 5 <= t:
            escrito += 5
            assert await of.vuelca(_Pool(bd), None, alm, escrito, T0 - 600)
        ops = of.interpreta(V, mensaje(numero, ms))
        alm.anade(V, ops, t, alm.lee(V, ops, t))
    for _ in range(2):  # la misma escritura otra vez no declara otro
        assert await of.vuelca(_Pool(bd), None, alm, escrito + 1, T0 - 600)
    for t in ("data_gap WHERE exchange", "orderflow_cobertura WHERE venue"):
        await bd.execute(f"DELETE FROM {t} <> $1 OR symbol <> 'BTC'", V)
    await bd.execute("DELETE FROM orderflow_cobertura WHERE ts < $1 OR ts >= $2", M - MIN, M + 3 * MIN)
    await bd.execute("DELETE FROM data_gap WHERE end_ts <= $1", M - MIN)
    return alm


async def segundos(bd) -> list[int]:  # noqa: F811
    return [f["segundos"] for f in await bd.fetch("SELECT segundos FROM orderflow_cobertura ORDER BY ts")]


async def test_el_salto_se_declara_una_vez_se_repone_y_se_deshace(base, tmp_path):  # noqa: F811
    alm = await vive(base, [(ms / 1000 + 0.1, n, ms) for n, ms in OPS if (n, ms) not in FALTAN])
    assert len(FALTAN) == 15 and await segundos(base) == [60, 60, 56, 60]
    [h] = await base.fetch("SELECT * FROM data_gap")
    assert (h["start_ts"], h["end_ts"], h["evidence_type"], h["symbol"]) == (M + MIN, M + 2 * MIN, "disconnect", "BTC")
    assert h["detection_reason"].startswith("orderflow: minuto con 56 s de 60") and "con ella abierta faltan 15 operaciones" in h["detection_reason"]
    antes = await todo(base)

    red = un_dia(V, *(fila(V, n, ms, 100000, 1) for n, ms in OPS), antes=None)
    inf, log = await corre(base, red, V, M, M + 3 * MIN, tmp_path)
    assert R.codigo(inf) == 0 and [m["ts"] for m in inf["minutos"]] == [(M + MIN).isoformat()], log
    assert await segundos(base) == [60] * 4
    assert await base.fetchval("SELECT status FROM data_gap") == "recovered"
    assert await base.fetchval("SELECT sum(compras) FROM orderflow_celda WHERE ts = $1", M + MIN) == 300

    # un proceso nuevo lo sigue contando durante 24 h, este repuesto o no
    for despues, cuantos in ((timedelta(hours=24), 0), (timedelta(hours=23, minutes=59), 1)):
        otro = of.Almacen({}, {}, 0)
        await oc.hereda_saltos(_Pool(base), otro, (M + 2 * MIN + despues).timestamp())
        assert sum(len(c.perdidas) for c in otro.numeros.values()) == cuantos
    assert alm.numeros[V, "BTC"].de_un_dia(T0 + 400) == 1 and list(otro.numeros) == [(V, "BTC")]

    (c,) = copias(tmp_path)
    assert (await deshace(base, c))[0] == 1 and await todo(base) == antes


@pytest.mark.parametrize("tarde,debe", [(0.2, [60] * 4), (2, [60] * 4), (70, [60, 60, 60, 60])])
async def test_si_llegan_antes_del_cierre_no_queda_hueco(base, tarde, debe):  # noqa: F811
    await vive(base, [(ms / 1000 + (tarde if (n, ms) in FALTAN else 0.1), n, ms) for n, ms in OPS])
    assert await segundos(base) == debe and await base.fetchval("SELECT count(*) FROM data_gap") == 0
    assert await base.fetchval("SELECT sum(compras) FROM orderflow_celda WHERE ts = $1", M + MIN) == 300


async def test_con_otro_corte_en_el_mismo_minuto_sigue_siendo_una_fila(base):  # noqa: F811
    """Dos tramos en minutos seguidos: una fila de dos minutos, como siempre, con el motivo del primero."""
    otra = [x for x in OPS if T0 + 130 <= x[1] / 1000 < T0 + 131]
    await vive(base, [(ms / 1000 + 0.1, n, ms) for n, ms in OPS if (n, ms) not in FALTAN + otra])
    assert await segundos(base) == [60, 60, 56, 58]
    [h] = await base.fetch("SELECT * FROM data_gap")
    assert (h["start_ts"], h["end_ts"]) == (M + MIN, M + 3 * MIN) and "faltan 15" in h["detection_reason"]


# ------------------------------------------------------------------------------------------------- K92c
CHECK = "K92c-los-saltos-del-order-flow.sh"


@pytest.mark.parametrize("cola,edad,rc,dice", [
    ("saltos_24h=0", 5, 0, "no falta ningun tramo"),
    ("saltos_24h=okx_swap/ETH:3,okx_spot/BTC:1", 5, 0, "ninguno por encima de 3: okx_swap/ETH:3,okx_spot/BTC:1"),
    ("saltos_24h=okx_swap/ETH:4,okx_spot/BTC:1 cinta_sin_archivar=x", 5, 1, "abierta: okx_swap/ETH:4. "),
    ("saltos_24h=okx_swap/ETH:12,okx_spot/BTC:10", 600, 1, "okx_swap/ETH:12 okx_spot/BTC:10"),
    ("saltos_24h=okx_swap/ETH:4", 700, 2, "hace 70"),
    ("mal_formados=0", 5, 2, "no dice saltos_24h"),
    ("saltos_24h=okx_swap", 5, 2, "no se entiende"),
    ("x" * 470 + " saltos_24h=okx_swap/ETH:12", 5, 2, "detalle cortado"),
    (None, 5, 2, "no tiene la fila"),
])
async def test_k92c(tmp_path, cola, edad, rc, dice):
    arnes(tmp_path)
    async with esquema("pipeline_heartbeat") as (con, suyo):
        if cola is not None:
            await con.execute("INSERT INTO pipeline_heartbeat(service, updated_at, status, detail) VALUES ('orderflow', now() - $1::interval, 'ok', $2)",
                              timedelta(seconds=edad - (edad == 600)), f"venues=9/9 {cola}"[:500])
        salida = corre_check(tmp_path, CHECK, dsn=suyo)
        assert salida[0] == rc and dice in salida[1], salida


async def test_k92c_lee_lo_que_escribe_el_servicio_y_con_su_mismo_limite(tmp_path):
    """El latido de `estado`, tal cual: degradado y ROJO van juntos."""
    arnes(tmp_path)
    async with esquema("pipeline_heartbeat") as (con, suyo):
        for n in (0, oc.SALTOS_MAX, oc.SALTOS_MAX + 1):
            alm = of.Almacen({}, {}, T0)
            for c in alm.coberturas.values():
                c.abre(T0)
            alm.numeros["okx_swap", "ETH"] = c = oc.Numeros()
            c.perdidas.extend([(T0 - 5, T0 - 1, 3)] * n)
            status, detalle = of.estado(alm, {"escrito": T0, "caidas": {}, "mal_formados": {}}, T0)
            await con.execute("INSERT INTO pipeline_heartbeat(service, updated_at, status, detail) VALUES ('orderflow', now(), $1, $2) "
                              "ON CONFLICT (service) DO UPDATE SET status = $1, detail = $2", status, detalle)
            assert corre_check(tmp_path, CHECK, dsn=suyo)[0] == (status == "degraded") == (n > oc.SALTOS_MAX)


def test_k92c_sin_base_no_mide(tmp_path):
    arnes(tmp_path, prodsql="#!/bin/sh\necho 'connection refused' >&2; exit 2\n")
    assert corre_check(tmp_path, CHECK) == (2, "NO MEDIDO: la base no contesta: connection refused\n")
