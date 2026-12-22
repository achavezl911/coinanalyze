"""L35 (Z4-24) · un catalogo en el que dos filas distintas responden al mismo nombre (simbolo o activo, en mayusculas) no
se carga, y el mensaje nombra las dos. El catalogo de produccion se carga como antes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from app import config
from app.config import DEFAULT_MARKET_CATALOG, load_market_catalog

RAIZ = Path(__file__).resolve().parents[1]
BTC, ETH, SOL = DEFAULT_MARKET_CATALOG


def fila(symbol: str, base: str, n: int = 1) -> dict:
    """Una fila cuyos demas identificadores no chocan con ninguna otra."""
    return asdict(replace(BTC, symbol=symbol, base_asset=base, futures_pair=f"F{n}", bybit_oi_symbol=f"B{n}",
                          spot_pair=f"S{n}", spot_history_symbol=f"H{n}"))


def catalogo(tmp_path: Path, *filas: dict, mode: str = "extend") -> Path:
    ruta = tmp_path / "catalogo.json"
    ruta.write_text(json.dumps({"version": 1, "mode": mode, "symbols": list(filas)}), encoding="utf-8")
    return ruta


CHOQUES = {  # caso: (filas, modo, las dos que nombra, el nombre que comparten)
    "simbolo_como_activo": ([fila("BTC", "OTRO")], "extend", ("BTCUSDT_PERP.A", "OTRO"), "BTC"),
    "activo_como_simbolo": ([fila("X_PERP.A", "ethusdt_perp.a")], "extend", ("ETHUSDT_PERP.A", "X_PERP.A"),
                            "ETHUSDT_PERP.A"),
    "simbolo_en_minusculas": ([fila("btcusdt_perp.a", "OTRO")], "extend", ("BTCUSDT_PERP.A", "btcusdt_perp.a"),
                              "BTCUSDT_PERP.A"),
    "activo_en_minusculas": ([fila("X_PERP.A", "sol")], "extend", ("SOLUSDT_PERP.A", "X_PERP.A"), "SOL"),
    "activo_repetido": ([fila("X_PERP.A", "SOL")], "extend", ("SOLUSDT_PERP.A", "X_PERP.A"), "SOL"),
    "dos_del_fichero": ([fila("A.A", "a1"), fila("B.A", "A1", 2)], "replace", ("A.A", "B.A"), "A1"),
    "en_el_otro_orden": ([fila("B.A", "A1", 2), fila("A.A", "a1")], "replace", ("A.A", "B.A"), "A1"),
    "una_pisa_a_otra_del_fichero": ([fila("A.A", "UNO"), fila("A.A", "DOS", 2)], "replace", ("UNO", "DOS"), "A.A"),
}


@pytest.mark.parametrize("caso", CHOQUES)
def test_dos_filas_distintas_con_un_nombre_comun_no_se_cargan(caso, tmp_path):
    filas, modo, nombradas, comun = CHOQUES[caso]
    with pytest.raises(ValueError) as exc:
        load_market_catalog(catalogo(tmp_path, *filas, mode=modo))
    texto = str(exc.value)
    assert all(n in texto for n in nombradas) and texto.endswith(f"responden los dos al nombre {comun}"), texto


VALIDOS = {
    "fila_nueva": ([fila("X_PERP.A", "X")], "extend", 4),
    "a_una_letra": ([fila("BTC1", "BTC2")], "extend", 4),
    "simbolo_igual_a_su_activo": ([fila("ORO", "oro")], "replace", 1),
    "la_misma_fila_dos_veces": ([fila("A.A", "A"), fila("A.A", "A")], "replace", 1),
    "reemplaza_la_de_serie": ([{**asdict(BTC), "whale_threshold_usd": 1.0}], "extend", 3),
    "fichero_sin_filas": ([], "extend", 3),
}


@pytest.mark.parametrize("caso", VALIDOS)
def test_lo_que_no_choca_se_sigue_cargando(caso, tmp_path):
    filas, modo, n = VALIDOS[caso]
    assert len(load_market_catalog(catalogo(tmp_path, *filas, mode=modo))) == n


def test_el_catalogo_de_produccion_y_el_de_ejemplo_se_cargan(tmp_path):
    """Produccion no lleva config/market_symbols.json: es el catalogo de serie, el mismo que lee este arbol."""
    assert load_market_catalog() == DEFAULT_MARKET_CATALOG
    assert not (RAIZ / "config" / "market_symbols.json").exists()
    ejemplo = load_market_catalog(RAIZ / "config" / "market_symbols.example.json")
    assert [i.base_asset for i in ejemplo] == ["BTC", "ETH", "SOL", "XRP"]
    for item in DEFAULT_MARKET_CATALOG:
        for nombre in (item.symbol, item.base_asset, item.base_asset.lower()):
            assert config.SIMBOLO_POR_NOMBRE[nombre.upper()] == item.symbol
            assert config.activo_pedido(nombre) == item.base_asset


def test_un_proceso_con_el_catalogo_ambiguo_no_arranca(tmp_path):
    ruta = catalogo(tmp_path, fila("BTC", "OTRO"))
    r = subprocess.run([sys.executable, "-c", "import app.config"], cwd=RAIZ, capture_output=True, text=True, timeout=120,
                       env={**os.environ, "MARKET_SYMBOL_CATALOG_FILE": str(ruta)})
    assert r.returncode != 0 and "catalogo de simbolos ambiguo: BTCUSDT_PERP.A (activo BTC) y BTC (activo OTRO)" in r.stderr
