"""T24-A · CONGELA los coeficientes del pronóstico diario de volatilidad: config/volatilidad/har-1.json.

Se corre A MANO en el servidor de investigación, nunca en producción: necesita la cinta pública (duckdb, pandas) y al menos
365 filas válidas; producción solo lee el fichero (app/volatilidad.py). Un reajuste es un fichero NUEVO con su versión
(har-2.json): este no se reescribe con otros datos.

El ajuste es el de investigacion/2026-12-revision/scripts/m1.py (`modelo`), con todas las filas hasta HASTA en vez de
mes a mes: mínimos cuadrados del log de la varianza del día sobre [1, la de ayer, la media de 7 días, la media de 30
días], todas en log, y solo días con sus 288 retornos y 30 días completos detrás. Las cifras fuera de muestra no se
recalculan: se copian de M1.tsv, y se exige que el periodo dé el mismo número de días que allí.

  python scripts/volatilidad_congela.py             escribe el fichero si no existe
  python scripts/volatilidad_congela.py --comprueba lo rehace en memoria y compara byte a byte (rc 1 si difiere)
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

VERSION = "har-1"
ACTIVOS = ("BTC", "ETH", "SOL")
CINTA = Path("/datos/derivados/v2")
HASTA = "2026-11-12"  # último día UTC que entra en el ajuste, el del estudio
FUERA_DE_MUESTRA = "2025-07-01"  # tramo G del estudio: ningún coeficiente de M1 lo había visto al pronosticar
CIFRAS = 12  # cifras significativas de cada peso: el último bit de lstsq depende de la máquina, y el fichero no debe
RAIZ = Path(__file__).resolve().parents[1]
M1 = RAIZ / "investigacion/2026-12-revision/M1.tsv"
SALIDA = RAIZ / f"config/volatilidad/{VERSION}.json"


def cierres(activo: str, cinta: Path = CINTA) -> pd.Series:
    """Cierre de cada bloque de 5 min, por su apertura (r5 de m1.py): el de su último minuto; sin él, NaN."""
    ruta = f"{cinta}/velas_1m/bolsa=binance/mercado=perpetuo/simbolo={activo}/*/*.parquet"
    con = duckdb.connect(config={"threads": 4, "memory_limit": "4GB"})
    con.execute("SET TimeZone='UTC'")
    fin = f"{(pd.Timestamp(HASTA) + pd.Timedelta('1D')).date()} 00:00:00+00"
    filas = con.execute(
        f"SELECT epoch(ts)::bigint AS s, cierre AS c FROM '{ruta}' WHERE cobertura=1"  # noqa: S608 - ruta propia
        f" AND conocido_ts=ts+interval '1 minute' AND ts < '{fin}'::timestamptz ORDER BY ts").df()  # un nulo es NaN
    minuto = pd.Series(filas.c.to_numpy(float), index=pd.to_datetime(filas.s.to_numpy(), unit="s")).asfreq("min")
    c5 = minuto.iloc[4::5].copy()
    c5.index -= pd.Timedelta("4min")
    return c5


def varianza_diaria(c: pd.Series) -> pd.Series:
    """Suma de los 288 retornos al cuadrado de cada día UTC; con uno menos, NaN (r5 + dias de m1.py)."""
    g = (np.log(c / c.shift()) ** 2).resample("D")
    return g.sum(min_count=288).where(g.count() == 288)


def filas_del_ajuste(rv: pd.Series) -> tuple[np.ndarray, np.ndarray, pd.DatetimeIndex]:
    z = np.log(rv.where(rv > 0))
    x = np.stack([np.ones(len(rv)), *[z.shift().rolling(k).mean() for k in (1, 7, 30)]], 1)
    vale = np.isfinite(x).all(1) & z.notna().values
    return x[vale], z.values[vale], rv.index[vale]


def _estudio(activo: str, dias: pd.DatetimeIndex) -> dict[str, object]:
    t = pd.read_csv(M1, sep="\t")
    t = t[(t.activo == activo) & (t.fuente == "cinta") & (t.tramo == "G") & (t.metrica == "QLIKE")].set_index("modelo")
    fuera = dias[dias >= FUERA_DE_MUESTRA]
    n = int(t.N["HAR"])
    if len(fuera) != n:
        raise SystemExit(f"{activo}: {len(fuera)} días fuera de muestra y M1.tsv dice {n}")
    return {"desde": str(fuera[0].date()), "hasta": str(fuera[-1].date()), "n": n, "meses": int(t.meses["HAR"]),
            "qlike": {"har": float(t.valor["HAR"]), "ayer": float(t.valor["ayer"]), "ewma": float(t.valor["EWMA"])}}


def congela(cinta: Path = CINTA) -> bytes:
    activos = {}
    for activo in ACTIVOS:
        x, z, dias = filas_del_ajuste(varianza_diaria(cierres(activo, cinta)))
        w = np.linalg.lstsq(x, z, rcond=None)[0]
        activos[activo] = {
            "pesos": dict(zip(("constante", "ayer", "media_7", "media_30"),
                              (float(f"{v:.{CIFRAS}g}") for v in w), strict=True)),
            "ajuste": {"desde": str(dias[0].date()), "hasta": str(dias[-1].date()), "filas": len(dias)},
            "estudio": _estudio(activo, dias),
        }
    doc = {
        "version": VERSION,
        "metodo": "HAR por mínimos cuadrados sobre el log de la varianza realizada diaria (retornos de 5 min, día UTC)",
        "programa": {"ruta": "scripts/volatilidad_congela.py",
                     "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        "fuente_ajuste": "cinta pública v2, velas de 1 min del perpetuo de Binance",
        "fuente_estudio": {"ruta": "investigacion/2026-12-revision/M1.tsv",
                           "sha256": hashlib.sha256(M1.read_bytes()).hexdigest()},
        "activos": activos,
    }
    return (json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--comprueba", action="store_true")
    p.add_argument("--cinta", type=Path, default=CINTA)
    a = p.parse_args()
    nuevo = congela(a.cinta)
    if a.comprueba:
        igual = SALIDA.read_bytes() == nuevo
        print("igual byte a byte" if igual else "DISTINTO", hashlib.sha256(nuevo).hexdigest())
        return 0 if igual else 1
    if SALIDA.exists() and SALIDA.read_bytes() != nuevo:
        print(f"{SALIDA} ya existe y es otro: un reajuste es un fichero nuevo con su versión", file=sys.stderr)
        return 1
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_bytes(nuevo)
    print(SALIDA, hashlib.sha256(nuevo).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
