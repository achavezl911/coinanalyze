"""La base de un minuto rehecha desde la cinta, con el constructor del estudio (../tfluc/scripts/base.py). Nada de la primera vez se reutiliza.

  REP_BRAZO=antes cinta.py   la cinta de antes: por cada mes, el fichero de v2-antes si se cambio y si no el de v2 (enlaces, no copia)
  REP_BRAZO=nuevo cinta.py   la cinta reparada; el funding se lee de la fila del pago aunque ese minuto no tenga operaciones

Escribe tambien base/recuento.json: pagos que caen en minutos sin dato, lecturas de OI que se pierden por lo mismo y minutos por serie.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np
import rep  # antes que los modulos del estudio

# isort: split
import base as B
import comun as C

V2, V2_ANTES = Path("/datos/derivados/v2"), Path("/datos/derivados/v2-antes")


def vista_de_antes(destino: Path) -> dict:
    """Arbol de enlaces con la cinta tal como estaba. En velas_1m el cambio sustituyo 148 ficheros y no anadio ninguno."""
    if destino.exists():
        shutil.rmtree(destino)
    n = {"de v2-antes": 0, "de v2": 0}
    for s in C.ACTIVOS:
        for f in sorted((V2 / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet")):
            r = f.relative_to(V2)
            viejo = V2_ANTES / r
            (destino / r).parent.mkdir(parents=True, exist_ok=True)
            (destino / r).symlink_to(viejo if viejo.exists() else f)
            n["de v2-antes" if viejo.exists() else "de v2"] += 1
    return n


def funding(con, s: str) -> tuple[np.ndarray, dict]:
    """Lo mismo que hace base.flujos con los pagos, pero leyendo TODAS las filas: un pago en un minuto sin dato sigue siendo un pago."""
    ruta = B.V2 / "velas_1m" / "bolsa=binance" / "mercado=perpetuo" / f"simbolo={s}" / "*" / "*.parquet"
    d = con.execute(f"select epoch_ms(funding_ts) pago, funding_tasa r, cobertura c from read_parquet('{ruta}') where funding_tasa is not null").df()
    pagos = {int((t - B.O_MS + 30_000) // 60_000): r for t, r in d[["pago", "r"]].to_numpy()}
    fu = np.zeros(C.N)
    for i, r in pagos.items():
        if 0 <= i < C.N:
            fu[i] = r
    fu[: max(min(pagos), 0)] = np.nan
    fu[max(pagos) + 480:] = np.nan
    en_hueco = [str(C.a_fecha([(t - B.O_MS) // 60_000])[0]) for t in d.loc[d["c"] == 0, "pago"]]
    return fu, {"pagos": len(d), "pagos en minuto sin dato": en_hueco}


def oi_en_hueco(con, s: str) -> int:
    ruta = B.V2 / "velas_1m" / "bolsa=binance" / "mercado=perpetuo" / f"simbolo={s}" / "*" / "*.parquet"
    return int(con.execute(f"select count(*) from read_parquet('{ruta}') where oi_base is not null and cobertura = 0").fetchone()[0])


def main() -> None:
    """Sin argumentos, todo; con BTC, ETH, SOL o prof, solo esa parte (cada una se puede cortar y repetir sola)."""
    B.BASE.mkdir(parents=True, exist_ok=True)
    partes, f = sys.argv[1:] or [*C.ACTIVOS, "prof"], B.BASE / "recuento.json"
    con, cuenta = C.conexion(), json.loads(f.read_text()) if f.exists() else {}
    if rep.CINTA == "antes":
        B.V2 = rep.DATOS / "cinta-antes"
        cuenta["vista"] = vista_de_antes(B.V2)
    ciego = C.a_minuto(rep.CIEGO)
    for s in [x for x in partes if x in C.ACTIVOS]:
        b = B.velas(s) | B.flujos(con, s)
        B.metricas(s, b)
        x = {}
        if rep.CINTA == "nuevo":
            b["fund"], x = funding(con, s)
            x["lecturas de OI en minuto sin dato (se pierden, no valen 0)"] = oi_en_hueco(con, s)
        for k, y in b.items():
            y[ciego:] = np.nan
            np.save(B.BASE / f"{s}_{k}.npy", y if k in "ohlcsc" or k.startswith(("oi", "fund")) else y.astype("float32"))
            x[k] = int(np.isfinite(y).sum())
        cuenta[s] = x
        print(s, "hecho", flush=True)
    if "prof" in partes:
        p, r = B.profundidad()
        p[p["t"] < ciego * 60].to_parquet(B.BASE / "prof_BTC.parquet")
        cuenta["prof"] = {"ausentes": r["ausentes"], "filas": r["filas"]}
    f.write_text(json.dumps(cuenta, indent=1, ensure_ascii=False))
    print("cuenta:", json.dumps(cuenta, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
