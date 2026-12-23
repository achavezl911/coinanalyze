"""T24-A · CONGELA los coeficientes del pronóstico diario de volatilidad: config/volatilidad/har-1.json.

Se corre A MANO en el servidor de investigación, nunca en producción: necesita la cinta pública (duckdb, pandas) y al menos
365 filas válidas; producción solo lee el fichero (app/volatilidad.py). Un reajuste es un fichero NUEVO con su versión
(har-2.json): este no se reescribe con otros datos. La única excepción es la del 2026-12-23: se reparó la cinta cuando
ninguna entrega había servido aún har-1, así que conservó el nombre. `cinta` dice de qué ficheros salió.

EL MINUTO SIN DATO: su cierre es el de la vela que publicó Binance (<cinta>/precio_vela/datos.parquet), nunca el de un vecino.
Lo lee `lee_cinta` de toques_tabla.py, así que la σ y la tabla de toques salen de los mismos precios, y m1.py usa esta misma
función. El minuto en que la bolsa no cruzó ninguna operación no está en ese fichero: sigue sin cierre, y su día, corto.

El ajuste es el de investigacion/2026-12-revision/scripts/m1.py (`modelo`), con todas las filas hasta HASTA en vez de
mes a mes: mínimos cuadrados del log de la varianza del día sobre [1, la de ayer, la media de 7 días, la media de 30
días], todas en log, y solo días con sus 288 retornos y 30 días completos detrás. Las cifras fuera de muestra no se
recalculan: se copian de M1_REPARADA.tsv (m1.py sobre esta cinta; M1.tsv es la de la cinta vieja), y se exige que el
periodo dé el mismo número de días que allí y que el pronóstico gane a «ayer» y a la EWMA.

  python scripts/volatilidad_congela.py             escribe el fichero si no existe
  python scripts/volatilidad_congela.py --comprueba lo rehace en memoria y compara byte a byte (rc 1 si difiere)
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import toques_tabla as G

if TYPE_CHECKING:
    import pandas as pd

VERSION = "har-1"
ACTIVOS = ("BTC", "ETH", "SOL")
CINTA = G.CINTA
HASTA = "2026-11-12"  # último día UTC que entra en el ajuste, el del estudio
FUERA_DE_MUESTRA = "2025-07-01"  # tramo G del estudio: ningún coeficiente de M1 lo había visto al pronosticar
CIFRAS = 12  # cifras significativas de cada peso: el último bit de lstsq depende de la máquina, y el fichero no debe
RAIZ = Path(__file__).resolve().parents[1]
M1 = RAIZ / "investigacion/2026-12-revision/M1_REPARADA.tsv"
SALIDA = RAIZ / f"config/volatilidad/{VERSION}.json"


def _minutos(activo: str, cinta: Path, publicados: dict[str, int] | None) -> np.ndarray:
    """El cierre de cada minuto desde G.ORIGEN hasta el fin de HASTA; NaN = sin precio. Sin las velas publicadas no sigue:
    los minutos que faltan se llevarían días enteros, en silencio."""
    if not (Path(cinta) / G.PUBLICADAS).exists():
        raise SystemExit(f"{cinta} no trae {G.PUBLICADAS}: los minutos sin dato se quedarían sin su cierre")
    fin = datetime.combine(date.fromisoformat(HASTA) + timedelta(days=1), time(), UTC)
    return G.lee_cinta(cinta, activo, fin, publicados)["c"]


def cierre_por_minuto(activo: str, cinta: Path = CINTA, publicados: dict[str, int] | None = None) -> pd.Series:
    """El cierre de cada minuto UTC, por su apertura: el de la cinta y, donde no hay dato, el de la vela publicada. Es la
    única lectura, aquí y en m1.py. En `publicados[activo]`, cuántos salen de la vela."""
    import pandas as pd

    c = _minutos(activo, cinta, publicados)
    return pd.Series(c, index=pd.date_range(G.ORIGEN.replace(tzinfo=None), periods=len(c), freq="min"))


def cierres(activo: str, cinta: Path = CINTA, publicados: dict[str, int] | None = None) -> pd.Series:
    """Cierre de cada bloque de 5 min, por su apertura (r5 de m1.py): el de su último minuto; sin él, NaN."""
    import pandas as pd

    c5 = cierre_por_minuto(activo, cinta, publicados).iloc[4::5].copy()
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


def _estudio(activo: str, dias: list[str]) -> dict[str, object]:
    """Lo medido fuera de muestra, copiado de M1. `dias`: los del ajuste, AAAA-MM-DD y en orden."""
    with open(M1, encoding="utf-8") as fh:
        t = {f["modelo"]: f for f in csv.DictReader(fh, delimiter="\t")
             if (f["activo"], f["fuente"], f["tramo"], f["metrica"]) == (activo, "cinta", "G", "QLIKE")}
    fuera = [d for d in dias if d >= FUERA_DE_MUESTRA]
    n = int(t["HAR"]["N"])
    if len(fuera) != n:
        raise SystemExit(f"{activo}: {len(fuera)} días fuera de muestra y {M1.name} dice {n}")
    q = {"har": float(t["HAR"]["valor"]), "ayer": float(t["ayer"]["valor"]), "ewma": float(t["EWMA"]["valor"])}
    if not q["har"] < min(q["ayer"], q["ewma"]):
        raise SystemExit(f"{activo}: el pronóstico no gana a «ayer» y a la EWMA ({q}): no se congela")
    return {"desde": fuera[0], "hasta": fuera[-1], "n": n, "meses": int(t["HAR"]["meses"]), "qlike": q}


def congela(cinta: Path = CINTA) -> bytes:
    activos: dict[str, object] = {}
    publicados: dict[str, int] = {}
    lista = G.ficheros(cinta)
    for activo in ACTIVOS:
        x, z, indice = filas_del_ajuste(varianza_diaria(cierres(activo, cinta, publicados)))
        dias = [str(d.date()) for d in indice]
        w = np.linalg.lstsq(x, z, rcond=None)[0]
        activos[activo] = {
            "pesos": dict(zip(("constante", "ayer", "media_7", "media_30"),
                              (float(f"{v:.{CIFRAS}g}") for v in w), strict=True)),
            "ajuste": {"desde": dias[0], "hasta": dias[-1], "filas": len(dias)},
            "estudio": _estudio(activo, dias),
        }
    if G.ficheros(cinta) != lista:
        raise SystemExit("la cinta ha cambiado mientras se leía: no se congela nada")
    doc = {
        "version": VERSION,
        "metodo": "HAR por mínimos cuadrados sobre el log de la varianza realizada diaria (retornos de 5 min, día UTC)",
        "programa": {"ruta": "scripts/volatilidad_congela.py",
                     "sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()},
        "fuente_ajuste": "cinta pública v2 reparada, velas de 1 min del perpetuo de Binance; el minuto sin dato, con el cierre de la vela publicada",
        # la huella es la de la lista «ruta, bytes, sha256» de G.ficheros: la misma que lleva el sello de la tabla de toques
        "cinta": {"ficheros": {"n": lista.count("\n"), "sha256": hashlib.sha256(lista.encode()).hexdigest()},
                  "minutos_de_la_vela_publicada": publicados},
        "fuente_estudio": {"ruta": M1.relative_to(RAIZ).as_posix(),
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
