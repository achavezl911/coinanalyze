"""LR2 (AUD-L53R, N3) · los cinco sitios que ninguna prueba sujetaba: el codigo estaba bien y se podia estropear sin que nada
cayera. Cada prueba mata el mutante que lleva escrito."""
from __future__ import annotations

import gzip
import json
import sys
from decimal import Decimal as D
from pathlib import Path

import asyncpg
import l53r_vivo
import pytest
from test_l53r_carrera import ANTES, LUEGO, NUEVO, _cerrados_sin_cubrir, _huecos, _planta
from test_l53r_carrera import N as LARGO
from test_orderflow_repone_pg import (  # noqa: F401 -- dsn y bd son fixtures
    CAB,
    DIA,
    MIN,
    Ficheros,
    M,
    R,
    bd,
    como,
    corre,
    cubre,
    dsn,
    fila,
    hueco,
    ms,
)

from app import orderflow as OF

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import anatomia_extrae as X  # noqa: E402

V = "bybit_spot"


# ------------------------------------------------------------------------------------------ 1 · la cuenta en _cierra
@pytest.mark.parametrize("llega", [False, True], ids=["el vivo no llega", "el vivo alarga la fila"])
async def test_n3_1_cierra_cuenta_otra_vez_bajo_el_cerrojo(bd, dsn, monkeypatch, llega):  # noqa: F811
    """Entre la primera cuenta (sin bloquear nada) y el cerrojo, el vivo alarga la fila con un minuto sin oir y confirma.
    Mutantes: cerrar con la primera cuenta (`cerrado = True`) o contar la fila de antes (`_cuenta(db, g)`)."""
    await _planta(bd)
    for i in range(LARGO):
        await cubre(bd, V, M + i * MIN, 60, 1)
    otra = await asyncpg.connect(dsn, server_settings={"timezone": "UTC"})
    cuenta, cuentas = R._cuenta, []

    async def y_llega_el_vivo(db, g):
        r = await cuenta(db, g)
        if not cuentas and llega:
            assert not db.is_in_transaction()
            await l53r_vivo.cierra(otra, int(NUEVO.timestamp()))
        cuentas.append(r[1])
        return r

    monkeypatch.setattr(R, "_cuenta", y_llega_el_vivo)
    try:
        inf, _ = await corre(bd, Ficheros({}), V, M, NUEVO)
    finally:
        await otra.close()
    assert cuentas == [True, not llega]
    assert await _huecos(bd) == (ANTES if llega else LUEGO[:1]) and len(inf["cerrados"]) == (not llega)
    assert await _cerrados_sin_cubrir(bd) == []


# ------------------------------------------------------------------- 2 · un tramo que empieza despues de donde acaba
@pytest.mark.parametrize("v", ["bybit_spot", "bybit_linear"])
@pytest.mark.parametrize("empieza", [0, 1, 5], ids=["en su minuto", "en el siguiente", "mucho despues"])
async def test_n3_2_un_tramo_que_empieza_donde_acaba_el_fichero_no_certifica_nada(bd, v, empieza):  # noqa: F811
    """Lo pedido no trae ni una operacion y el fichero acaba antes: su primer minuto no es un cero.
    Mutante: que por_minuto de el minuto abierto cuando la fuente acaba en Corto."""
    a = M + empieza * MIN
    await cubre(bd, v, M - 2 * MIN, 60)
    await hueco(bd, v, a, a + 3 * MIN)
    red = Ficheros({DIA.date().isoformat(): [CAB[v], fila(v, 1, ms(M - MIN), 100000, 1), fila(v, 2, ms(M, 5), 100000, 1)]})
    inf, _ = await corre(bd, red, v, a, a + 3 * MIN)
    assert R.codigo(inf) == 2 and inf["minutos"] == [] and R.resumen(inf) == "minutos hechos 0, pendientes 3, fallidos 0"
    assert await bd.fetchval("SELECT count(*) FROM orderflow_cobertura") == 1
    assert [x[1:3] for x in await como(bd)] == [("unrecoverable", None)]


# ------------------------------------------------------------------------- 3 y 4 · el reloj del vivo que retrocede
T0 = 1_790_000_040 // 60 * 60


def _op(activo: str, t: float) -> OF.Op:
    return OF.Op(activo, int(t * 1000), D(100), D(1), D(100), True, f"{activo}{t}")


def _almacen() -> OF.Almacen:
    return OF.Almacen({a: D(1) for a in OF.ACTIVOS}, dict.fromkeys(OF.ACTIVOS, D(10**9)), T0)


@pytest.mark.parametrize("atras", [0, 1, 90, 300])
def test_n3_3_la_hora_de_un_venue_cerrado_no_se_queda_en_el_futuro(atras):
    """Con la conexion cerrada, el reloj retrocede; al abrirla otra vez, un activo que ya no suena es mudo desde que se
    abrio, y no desde que el reloj alcance la hora vieja de su ultima operacion.
    Mutante: no traer al reloj nuevo `oido` de los venues cerrados."""
    alm = _almacen()
    cob = alm.coberturas[V]
    cob.abre(T0)
    for s in range(0, 401, 10):
        alm.anade(V, [_op("BTC", T0 + s), _op("ETH", T0 + s)], T0 + s)
    alm.cierra(V, T0 + 400)
    alm.anade("okx_spot", [_op("BTC", T0 + 401)], T0 + 401)
    ya = T0 + 401 - atras
    alm.anade("okx_spot", [_op("BTC", ya)], ya)                    # aqui se nota el salto, con V cerrada
    cob.abre(ya + 1)
    for s in range(2, 200, 10):
        alm.anade(V, [_op("BTC", ya + s)], ya + s)
    assert alm._desde(V, "ETH") == ya + 1
    ahora = ya + 1 + OF.SILENCIO_S
    assert [alm.mudos_de(V, "ETH", t)[-1:] for t in (ahora, ahora + 1)] == [[], [(ya + 1, ahora + 1)]]
    minuto = (ya + 60) // 60 * 60                                  # el primero entero de la conexion nueva
    assert alm.segundos(V, "ETH", minuto, ya + 199) == 0 and alm.segundos(V, "BTC", minuto, ya + 199) == 60


@pytest.mark.parametrize("atras", [0, 1, 90, 300])
def test_n3_4_la_apertura_se_corre_con_el_reloj(atras):
    """Un activo que no ha sonado desde que se abrio la conexion lleva mudo desde entonces tambien cuando el reloj retrocede
    por debajo de la hora de apertura. Mutante: no apuntar en `retro` lo que retrocedio el reloj."""
    alm = _almacen()
    alm.coberturas[V].abre(T0 + 400)
    alm.anade(V, [_op("BTC", T0 + 430)], T0 + 430)                 # ETH: 30 s callado al saltar
    ya = T0 + 430 - atras
    alm.anade(V, [_op("BTC", ya)], ya)
    assert alm._desde(V, "ETH") == ya - 30
    ahora = ya - 30 + OF.SILENCIO_S
    assert [alm.mudos_de(V, "ETH", t) for t in (ahora, ahora + 1)] == [[], [(ya - 30, ahora + 1)]]


# ---------------------------------------------------------------- 5 · el cero de una hora presente no es un dato suyo
@pytest.mark.parametrize("d", ["liquidaciones-realtime", "liquidaciones-5min"])
def test_n3_5_los_ceros_de_las_liquidaciones_no_son_un_activo_con_archivo(tmp_path, monkeypatch, d):
    """El fichero de la hora esta y solo trae a BTC: ETH y SOL quedan con ceros, que no son un dato suyo.
    Mutante: contar "0" como dato en sin_archivo."""
    dia = "2026-10-21"
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {})
    p = X.fichero(tmp_path / "archivo", d, dia, 5)
    p.parent.mkdir(parents=True)
    suya = {"liquidaciones-realtime": (f"{dia} 05:00:00+00", "BTCUSDT", "binance", "long", 10, 100, 1, "e"),
            "liquidaciones-5min": (f"{dia} 05:00:00+00", "BTCUSDT_PERP.A", "5min", 1, 2)}[d]
    with gzip.open(p, "wt") as f:
        f.write("\t".join(map(str, suya)) + "\n")
    X.extrae(tmp_path / "archivo", tmp_path / "salida", desde=dia, hasta=dia, log=lambda *a: None)
    h = json.loads((tmp_path / "salida/huecos.json").read_text())
    assert h["sin_archivo"] == {dia: ["ETH", "SOL"]}
    with gzip.open(tmp_path / f"salida/dias/ETH/{dia}.tsv.gz", "rt") as f:
        filas = [x.rstrip("\n").split("\t") for x in f]
    col = X.COL["liq_l" if d == "liquidaciones-realtime" else "liq5_l"]
    assert [m for m, x in enumerate(filas) if x[col] == "0"] == list(range(300, 360))


def test_n3_5_ni_el_dia_entero_de_ceros(tmp_path, monkeypatch):
    dia = "2026-10-21"
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {})
    for h in range(24):
        p = X.fichero(tmp_path / "archivo", "liquidaciones-realtime", dia, h)
        p.parent.mkdir(parents=True, exist_ok=True)
        gzip.open(p, "wt").close()
    h = X.extrae(tmp_path / "archivo", tmp_path / "salida", desde=dia, hasta=dia, log=lambda *a: None)
    assert h["sin_archivo"] == {dia: ["BTC", "ETH", "SOL"]}
