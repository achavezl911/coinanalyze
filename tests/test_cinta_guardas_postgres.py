"""F2 PR 6b · la poda de la cinta no tira nada sin copia salvo con el disco en apuros, y lo dice en voz alta.

Con el manifiesto plantado en el formato real (tabla, hora, filas, bytes, sha256, escrito; con cabecera):
  (a) C1 una linea de la cinta de 2, 3, 5 o 7 columnas, o con un sha256 de 63 hex, no archiva su hora y se dice con su
      numero de linea; la de 6 buena si;
  (b) C2 anteayer archivada con una hora con 1 fila mas en la base que en el manifiesto no se tira (y se dice); con las
      mismas, se tira, y la cuenta por hora se mide;
  (c) C3 vencida sin archivar (72 h 01 min) con 50 GB libres se conserva con LOGGER.error; con 5 GB se tira con error;
  (d) C4 con un dia vencido el latido es degraded con cinta_vencida=1 y K108 ROJO con el dia y sus horas; sin el, ok y
      VERDE.
"""

from __future__ import annotations

import logging
import shutil
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import orderflow as of
from tests import test_cinta_checks_postgres as chk
from tests import test_cinta_drop_postgres as drop
from tests.test_cinta_checks_postgres import AHORA, _k108_estado, _k108_juzga
from tests.test_cinta_drop_postgres import (
    CABECERA,
    DIA,
    POR_DIA,
    _ajustes,
    _filas,
    _hija,
    _reloj,
    _t,
)

conn, base, base_esquema = drop.conn, chk.base, chk.base_esquema  # las fixtures de las pruebas de PR 6

SHA = "0123456789abcdef" * 4


def _linea(dia: date, h: int, filas: int = 1, sha: str = SHA) -> str:
    return f"orderflow_cinta\t{dia.isoformat()}T{h:02d}:00:00Z\t{filas}\t{100 * filas}\t{sha}\t{dia + DIA}T01:13:00Z\n"


def _manifiesto(ruta: Path, dia: date, filas: dict[int, int] | None = None, malas: dict[int, str] | None = None) -> Path:
    """Las 24 horas de la cinta de `dia` (1 fila cada una salvo `filas`), con la linea de las horas de `malas` cambiada."""
    malas = malas or {}
    lineas = [malas[h] if h in malas else _linea(dia, h, (filas or {}).get(h, 1)) for h in range(24)]
    ruta.write_text(CABECERA + "".join(lineas), encoding="utf-8")
    return ruta


def _disco(monkeypatch, gb: float) -> list[str]:
    rutas: list[str] = []

    def uso(ruta):
        rutas.append(str(ruta))
        return shutil._ntuple_diskusage(10**12, 10**12 - int(gb * 1e9), int(gb * 1e9))

    monkeypatch.setattr(shutil, "disk_usage", uso)
    return rutas


# --- (a) C1 ---------------------------------------------------------------------------------------------------------

D = date(2026, 12, 12)
MALAS = {
    "2_columnas": f"orderflow_cinta\t{D}T05:00:00Z\n",
    "3_columnas": f"orderflow_cinta\t{D}T05:00:00Z\t1\n",
    "5_columnas": f"orderflow_cinta\t{D}T05:00:00Z\t1\t100\t{SHA}\n",
    "7_columnas": f"orderflow_cinta\t{D}T05:00:00Z\t1\t100\t{SHA}\t{D + DIA}T01:13:00Z\tx\n",
    "sha_63_hex": _linea(D, 5, sha=SHA[:63]),
    "filas_negativas": _linea(D, 5, filas=-1),
}


@pytest.mark.parametrize("mala", sorted(MALAS))
async def test_a_c1_una_linea_mala_no_archiva_y_se_dice(conn, tmp_path, monkeypatch, caplog, mala) -> None:
    _reloj(monkeypatch, _t(D + 2 * DIA, 6))  # anteayer a las 06:00Z
    await _hija(conn, D)
    m = _manifiesto(tmp_path / "M.tsv", D, malas={5: MALAS[mala]})
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        horas = of.horas_archivadas(str(m))
        await of._poda_vuelta(conn, None, _ajustes(m))
    assert f"{D}T05:00:00Z" not in horas and f"{D}T04:00:00Z" in horas
    assert await _filas(conn, D) == POR_DIA  # 23 horas archivadas: se conserva
    # la linea 7: cabecera + horas 00..04 + la mala
    assert f"orderflow_cinta_manifiesto_linea_mala ruta={m} linea=7 columnas=" in caplog.text
    assert f"orderflow_cinta_sin_archivar dia={D} horas_sin_archivar=1" in caplog.text


async def test_a_c1_la_linea_buena_de_6_columnas_archiva(conn, tmp_path, monkeypatch, caplog) -> None:
    _reloj(monkeypatch, _t(D + 2 * DIA, 6))
    await _hija(conn, D)
    m = _manifiesto(tmp_path / "M.tsv", D)
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        assert of.horas_archivadas(str(m)) == {f"{D}T{h:02d}:00:00Z": 1 for h in range(24)}
        await of._poda_vuelta(conn, None, _ajustes(m))
    assert await _filas(conn, D) is None
    assert "linea_mala" not in caplog.text and "sin_archivar dia" not in caplog.text


# --- (b) C2 ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("tardia", [True, False], ids=["una_fila_mas", "las_mismas"])
async def test_b_c2_filas_tardias_no_se_tiran(conn, tmp_path, monkeypatch, caplog, tardia) -> None:
    _reloj(monkeypatch, _t(D + 2 * DIA, 6))
    await _hija(conn, D)  # una fila a las HH:30 de 00, 04, 08, 12, 16 y 20
    if tardia:  # llega a las 08 despues de archivarse esa hora
        await conn.execute("INSERT INTO orderflow_cinta(ts, venue, symbol, precio, base, usd, compra, id)"
                           " VALUES ($1, 'okx_swap', 'ETH', 3000, 1, 3000, false, 'tarde')", _t(D, 8.9))
    m = _manifiesto(tmp_path / "M.tsv", D)
    with caplog.at_level(logging.INFO, logger=of.LOGGER.name):
        await of._poda_vuelta(conn, None, _ajustes(m))
    assert f"orderflow_cinta_filas_por_hora dia={D} filas={POR_DIA + tardia} s=" in caplog.text
    if tardia:
        assert await _filas(conn, D) == POR_DIA + 1
        assert f"orderflow_cinta_filas_tardias dia={D} hora=08 base=2 manifiesto=1" in caplog.text
        assert f"orderflow_cinta_sin_archivar dia={D} horas_sin_archivar=1" in caplog.text
    else:
        assert await _filas(conn, D) is None
        assert "filas_tardias" not in caplog.text


# --- (c) C3 ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("gb", [50, 5])
async def test_c_c3_vencida_sin_archivar_solo_se_tira_con_el_disco_en_apuros(conn, tmp_path, monkeypatch, caplog,
                                                                             gb) -> None:
    rutas = _disco(monkeypatch, gb)
    _reloj(monkeypatch, _t(D + DIA) + timedelta(hours=72, minutes=1))
    await _hija(conn, D)
    m = _manifiesto(tmp_path / "M.tsv", D, malas={h: "" for h in range(20, 24)})  # 20 horas archivadas
    with caplog.at_level(logging.WARNING, logger=of.LOGGER.name):
        await of._poda_vuelta(conn, None, _ajustes(m))
    errores = [r.getMessage() for r in caplog.records if r.levelno == logging.ERROR]
    assert rutas == ["/var/lib/postgresql"]
    if gb == 50:
        assert await _filas(conn, D) == POR_DIA
        assert errores == [f"orderflow_cinta_vencida dia={D} horas_sin_archivar=4 horas=20,21,22,23 disco_libre_gb=50.0 "
                           "min_gb=20: pasadas 72 h sin copia, se conserva"], errores
    else:
        assert await _filas(conn, D) is None
        assert errores == [f"orderflow_cinta_vencida_tirada dia={D} horas_sin_copia=4 horas=20,21,22,23 "
                           "disco_libre_gb=5.0 min_gb=20: se tira SIN COPIA por el disco"], errores


# --- (d) C4 ---------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("vencido", [True, False], ids=["con_un_dia_vencido", "sin"])
async def test_d_c4_latido_degraded_y_k108_rojo_con_un_dia_vencido(base, tmp_path, monkeypatch, vencido) -> None:
    c, dsn = base
    _disco(monkeypatch, 50)
    _reloj(monkeypatch, AHORA)
    m = await _k108_estado(c, tmp_path, cuatro_dias=vencido)  # 12-10 sin archivar: su dia acabo hace 82 h
    salud = {"caidas": {}, "mal_formados": {}, "escrito": 0.0}
    await of._poda_vuelta(c, None, _ajustes(m), salud=salud)
    alm = of.Almacen({}, {}, 0.0)
    for cob in alm.coberturas.values():  # los nueve mercados conectados: lo unico que degrada es la cinta
        cob.abre(0.0)
    status, detalle = of.estado(alm, salud, 0.0)
    rojos, _ = _k108_juzga(monkeypatch, tmp_path, dsn, m, prod=False)
    if vencido:
        assert (status, "cinta_vencida=1 " in detalle) == ("degraded", True), (status, detalle)
        assert "cinta_sin_archivar=20261210:24h,20261212:24h" in detalle, detalle
        assert rojos == ["(e) orderflow_cinta_p20261210 vencida sin archivar: su dia acabo hace 82 h (> 72 h) y el "
                         f"manifiesto no tiene 24 de sus 24 horas: {','.join(f'{h:02d}' for h in range(24))}"], rojos
    else:
        assert status == "ok" and "cinta_vencida" not in detalle, (status, detalle)
        assert rojos == [], rojos
