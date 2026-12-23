"""LR8-B-R · OKX se repone de sus ficheros diarios tal como los publica: tamanos con exponente y con ruido, sin API, por la misma puerta
que las demas bolsas; y orderflow_bordes compara sus minutos por volumen. Contra Postgres de verdad.

Las filas con exponente y con ruido de aqui son de los ficheros reales de BTC-USDT, ETH-USDT y SOL-USDT del 2026-12-05."""
from __future__ import annotations

import io
import zipfile
from datetime import date
from decimal import Decimal as D

import pytest
from test_lr2_copia import base  # noqa: F401 -- base es una fixture
from test_lr8b_okx import (
    FALTAN,
    INST,
    OKX,
    TODOS,
    celdas,
    corre,
    corte,
    dia_de,
    red_de,
    sueltas,
    un_csv,
    un_zip,
)
from test_orderflow_repone_pg import M, R, bd, dsn  # noqa: F401 -- bd y dsn son fixtures


# ---------------------------------------------------------------------------------------------------- 1. los tamanos
@pytest.mark.parametrize(("texto", "vale"), [
    ("1e-05", "0.00001"), ("0.012069999999999999", "0.01207"), ("2.1e-07", "0.00000021"), ("1.5E+2", "150"), ("0.5", "0.5"), ("7", "7"),
    ("0.00000001", "0.00000001"), ("1e-08", "0.00000001"),
    ("0.010000000001", "0.01"), ("0.009999999999", "0.01"),                                     # a 1e-12 justos: ruido
    ("0.0100000000011", None), ("0.0099999999989", None), ("0.010000004", None), ("4e-09", None), ("9e-13", None),
    ("0", None), ("0.0", None), ("0e-05", None), ("-1", None), ("-1e-05", None), ("", None), ("1e", None), ("1e-", None), ("0.", None),
    (".5", None), ("nan", None), ("inf", None), ("1e25", None), ("1e-400", None), ("1,5", None), ("٣", None), (" 1", None)])
def test_1_el_tamano_de_una_fila(texto, vale):
    if vale is None:
        with pytest.raises(ValueError, match="tamano"):
            R._tamano_okx(texto)
    else:
        assert R._tamano_okx(texto) == D(vale)


def _csv_con(k: int, tamano: str, px: str | None = None) -> zipfile.ZipFile:
    """El fichero de un dia de okx_spot, con ese tamano (y ese precio) en su fila `k`."""
    cab, *f = un_csv(sueltas("okx_spot", TODOS), dia_de(M), INST["okx_spot"]).splitlines()
    c = f[k - 1].split(",")
    c[4], c[3] = tamano, c[3] if px is None else px
    return zipfile.ZipFile(io.BytesIO(un_zip("\n".join([cab, *f[:k - 1], ",".join(c), *f[k:]]) + "\n")))


@pytest.mark.parametrize(("tamano", "px"), [("0", None), ("-0.5", None), ("", None), ("1e-", None), ("0.0100000000011", None),
                                            ("1", "0"), ("1", "1e5"), ("1", "")])
def test_1_una_fila_rara_rechaza_el_fichero_y_dice_cual(tamano, px):
    with pytest.raises(ValueError, match=r"no se entiende .*, fila 9$"):
        R._valida_okx(_csv_con(9, tamano, px), INST["okx_spot"], date.fromisoformat(dia_de(M)))


def _como_okx(sz: str, i: int) -> str:
    """El mismo tamano como lo escribiria OKX: en exponente, o con el ruido de un flotante."""
    return f"{D(sz):.6e}" if i % 2 else f"{D(sz) - D('1e-13') * (i % 5)}"


@pytest.mark.parametrize("venue", OKX)
async def test_1_con_exponente_y_con_ruido_las_celdas_son_las_mismas(base, tmp_path, venue):  # noqa: F811
    await corte(base, venue)
    vivo, filas = await celdas(base, venue, TODOS[0]), sueltas(venue, TODOS)
    for i, x in enumerate(filas):
        x["sz"] = _como_okx(x["sz"], i)
    inf, _ = await corre(base, red_de(venue, filas), venue, tmp_path)
    assert inf["cuenta"]["hechos"] == 4 and R.codigo(inf) == 0
    assert [await celdas(base, venue, t) for t in FALTAN] == [vivo] * 4
