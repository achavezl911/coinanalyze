"""Un OI a 0 es un fallo de la fuente, no un dato: con ceros plantados, ni entra en la rejilla ni cambia ninguna cuenta."""

import os
import subprocess
import sys

import duckdb
import numpy as np
import pyarrow as pa
import pytest
from a_ballena import oi_ventana
from lib import AQUI, minuto
from rango import etiquetas
from test_a import serie


def lecturas(n: int, valor) -> np.ndarray:
    """OI de juguete: una lectura cada 5 minutos, en el ultimo minuto de cada ventana, como en la cinta."""
    oi = np.full(n, np.nan)
    k = np.arange(4, n, 5)
    oi[k] = valor(k)
    return oi


def test_cambio_de_oi_en_la_ventana_con_ceros():
    # ventana 10: del OI del minuto 49 al del 59, pasando por el 54
    oi = lecturas(100, lambda k: 100.0 + k)
    bien = 100 * (159 / 149 - 1)
    assert oi_ventana(oi, 10) == pytest.approx(bien)
    for i in (59, 49):  # al final o al principio: sin dato, no un -100 %
        x = oi.copy()
        x[i] = 0.0
        assert np.isnan(oi_ventana(x, 10)), i
    for i in (54, 44, 64):  # en medio, o justo por fuera de cada borde: no le toca
        x = oi.copy()
        x[i] = 0.0
        assert oi_ventana(x, 10) == pytest.approx(bien), i


def e4(oi: np.ndarray) -> int:
    """La etiqueta E4 de un micro rango de juguete, de la hora 24 a la 48, con el agresor de futuros comprando."""
    s = serie(np.zeros(48 * 60))
    s.v, s.ep = dict(D=np.ones(48 * 12)), []
    return etiquetas(s, s, dict(t=48 * 60, L=24, lo=-0.01, hi=0.01), oi, np.full(48 * 60, np.nan))["E4"]


def con_ceros(oi: np.ndarray, a: int, b: int) -> np.ndarray:
    x = oi.copy()
    x[a:b] = np.where(np.isfinite(x[a:b]), 0.0, np.nan)
    return x


def test_etiqueta_de_oi_con_ceros():
    n, a, t = 48 * 60, 24 * 60, 48 * 60
    sube, baja = lecturas(n, lambda k: 1000.0 + k), lecturas(n, lambda k: 9000.0 - k)
    assert (e4(sube), e4(baja)) == (1, -1)
    assert e4(con_ceros(sube, t - 1, t)) == 1  # la ultima lectura del rango: vale la anterior de esa hora, no «se cerro todo»
    assert e4(con_ceros(baja, a - 1, a)) == -1  # la del borde de entrada: con un 0 pareceria que subio
    assert e4(con_ceros(sube, a + 700, a + 760)) == 1  # en medio: no se mira
    assert e4(con_ceros(sube, t - 60, t)) == 0  # la hora entera a 0: no hay dato, y no se rellena


def test_la_rejilla_no_deja_pasar_un_oi_a_cero_ni_un_hueco_como_cero(tmp_path):
    """rejilla.py de verdad, en otro proceso, sobre tres dias de cinta inventada con los fallos plantados."""
    n, m0 = 3 * 1440, minuto("2021-05-21")
    oi = lecturas(n, lambda k: 28_000.0 + k)
    ceros = [104, 109, 2004, n - 1]  # dos seguidas, una en medio y la ultima de la cinta
    medias = [minuto(f"2021-05-22T05:{m}") - m0 for m in (19, 24, 29, 34, 39)]
    esperado = oi.copy()
    esperado[ceros + medias] = np.nan
    oi[ceros], oi[medias] = 0.0, 2_772.0
    falta, muda = 300, 301  # un minuto que no esta en la cinta y otro que esta sin volumen
    compra = np.full(n, 5.0)
    compra[muda] = np.nan
    k = np.arange(n) != falta
    ts = np.datetime64("2021-05-21T00:00:00", "us") + np.arange(n) * np.timedelta64(60_000_000, "us")
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    con.register("t", pa.table([pa.array(ts[k]), pa.array(oi[k], from_pandas=True), pa.array(compra[k], from_pandas=True)], names=["ts", "oi", "compra"]))
    for mercado in ("perpetuo", "spot"):
        d = tmp_path / f"v2/velas_1m/bolsa=binance/mercado={mercado}/simbolo=BTC/mes=2021-05"
        d.mkdir(parents=True)
        con.execute(f"COPY (SELECT ts::TIMESTAMPTZ AS ts, 1.0 AS apertura, 1.0 AS maximo, 1.0 AS minimo, 1.0 AS cierre, compra AS compra_usd, 0.0 AS venta_usd, "
                    f"oi AS oi_base, NULL::DOUBLE AS funding_tasa FROM t) TO '{d}/datos.parquet' (FORMAT parquet)")
    guion = "\n".join([
        "import runpy, sys",
        f"sys.path.insert(0, {str(AQUI / 'scripts')!r})",
        "import lib",
        f"lib.V2, lib.ACTIVOS, lib.BOLSAS = {str(tmp_path / 'v2')!r}, ('BTC',), ('binance',)",
        f"runpy.run_path({str(AQUI / 'scripts/rejilla.py')!r}, run_name='__main__')"])
    subprocess.run([sys.executable, "-c", guion], check=True, env=os.environ | dict(TBAL_DATOS=str(tmp_path / "g"), TBAL_FIN="2021-05-24"))

    def lee(col: str) -> np.ndarray:
        return np.load(tmp_path / f"g/min/BTC_binance_perpetuo_{col}.npy")[m0:]

    np.testing.assert_array_equal(lee("oi_base"), esperado)
    x, y = lee("compra_usd"), lee("venta_usd")
    assert np.isnan(x[[falta, muda]]).all() and np.isfinite(x).sum() == n - 2
    assert np.isnan(y[falta]) and y[muda] == 0.0  # un 0 de verdad se queda en 0
