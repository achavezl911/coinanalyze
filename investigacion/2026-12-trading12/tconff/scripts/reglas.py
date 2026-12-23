"""Que cambiaria cada regla de la enmienda 1 con los datos hasta el 2026-11-12. No da ni quita ninguna clase.

  reglas.py mes    E1 (las 18 celdas, tambien las dos que salieron) y E4 BTC 5m en ajuste y seleccion, sin la regla y con ella. Del tramo ya usado, solo meses y semanas.
  reglas.py oi     lecturas de OI (y pagos) en minutos sin operaciones: cuantas, donde y cuantas horas de las que miran las zonas cambian
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

DATOS = Path(os.environ.get("TCONFF_DATOS", "/datos/investigacion/trading12/tconff"))
os.environ["TFLU_SALIDA"] = str(DATOS / "estudio")
AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI.parent / "tfluc/scripts"))
QUE, sys.argv = sys.argv[1], ["e.py"]  # e.py lee sus tramos de la consola

import comun as C  # noqa: E402
import e as EE  # noqa: E402
import empuje as E  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import vara as V  # noqa: E402

CORTE = C.a_minuto("2026-11-13")
O_MS = V.ORIGEN.value // 1_000_000


def cifra(x: np.ndarray, tipo: str) -> dict:
    semanas = int((x[:, 0] > 0).sum())
    out = {"n": int(x[:, 0].sum()), "semanas": semanas}
    if not semanas:
        return out
    if tipo == "E1":
        x = x[x[:, 0] > 0]
        uno, bs = E.reparto(x.sum(0))["parte"] - 50, E.reparto(V.pesos(len(x)) @ x)["parte"] - 50
    else:
        with np.errstate(all="ignore"):
            q, b = E.reparto(x.sum(0)), E.reparto(V.pesos(len(x)) @ x)
            uno, bs = np.log(q["ls"] / q["lf"]), np.log(b["ls"] / b["lf"])
    return out | EE._ic(uno, bs)


def regla_del_mes() -> None:
    q = C.congelado()
    ids = {(f, c): i for i, f, c in q[["id", "familia", "celda"]].itertuples(index=False)}
    filas = []
    for s in C.ACTIVOS:
        z = E.series(s, CORTE)
        for tipo, nom, m in [("E1", k, m) for k, m in EE.MARCOS.items()] + [("E4", "5m", 5)] * (s == "BTC"):
            v = E.velas(z, m)
            celda = f"{s} {nom} precio=medio" if tipo == "E1" else f"{s} {nom}"
            for t in ("ajuste", "seleccion", "usado"):
                C.TRAMOS["futuro"] = C.TRAMOS[t] if t != "usado" else (C.TRAMOS[t][0], "2026-11-13")
                fuera = E.meses_sin_dato(v, m, *EE.limites("futuro"))
                f = {"id": ids.get((tipo, celda), "-"), "celda": f"{tipo} {celda}", "tramo": t, "meses_que_salen": ", ".join(f"{x // 12}-{x % 12 + 1:02d}" for x in fuera)}
                con = EE.por_semana(v, m, "futuro", tip=tipo == "E1")
                if t == "usado":  # ya se leyo una vez: aqui no se calcula ninguna cifra suya
                    filas.append(f | {"n_con": int(con[:, 0].sum()), "semanas_con": int((con[:, 0] > 0).sum())})
                    continue
                sin = cifra(EE.por_semana(v, m, t, tip=tipo == "E1"), tipo)
                filas.append(f | {f"{k}_sin": y for k, y in sin.items()} | {f"{k}_con": y for k, y in (cifra(con, tipo) if fuera else sin).items()})
                filas[-1]["se_lee_con"] = filas[-1]["semanas_con"] >= EE.SEMANAS_MINIMAS
        print(s, "hecho", flush=True)
    d = pd.DataFrame(filas)
    d.to_csv(AQUI / "tablas/REGLA_MES.tsv", sep="\t", index=False, float_format="%.6g")
    print(d[d["meses_que_salen"] != ""].drop(columns=["se_lee_con"]).to_string(float_format=lambda x: f"{x:.4g}", max_colwidth=30))
    print("sin ningun mes que salga:", d[d["meses_que_salen"] == ""].groupby("tramo").size().to_dict())


def regla_del_oi() -> None:
    con, filas = C.conexion(), []
    for s in C.ACTIVOS:
        for bolsa in ("binance", "bybit"):
            ruta = C.V2 / "velas_1m" / f"bolsa={bolsa}" / "mercado=perpetuo" / f"simbolo={s}" / "*" / "*.parquet"
            pago = "funding_tasa is not null" if bolsa == "binance" else "false"
            d = con.execute(f"select (epoch_ms(ts) - {O_MS}) // 60000 i, oi_base, {pago} pago from read_parquet('{ruta}') where cobertura <> 1 and (oi_base is not null or {pago})").df()
            d = d[d["i"] < CORTE]
            tr = np.where(d["i"] < C.a_minuto("2024-01-01"), "ajuste", np.where(d["i"] < C.a_minuto("2025-07-01"), "seleccion", "usado"))
            for t in ("ajuste", "seleccion", "usado"):
                x = d[tr == t]
                oi = x[x["oi_base"].notna()]
                en = np.load(C.SALIDA / "base" / f"{s}_{'oi' if bolsa == 'binance' else 'oi_bybit'}.npy", mmap_mode="r")[oi["i"].to_numpy(int)]
                filas.append({"moneda": s, "bolsa": bolsa, "tramo": t, "lecturas_de_OI": len(oi), "de_ellas_cero_o_menos": int((oi["oi_base"] <= 0).sum()), "ya_en_la_base_nueva": int(np.isfinite(en).sum()),
                              "pagos": int(x["pago"].sum()), "dias": oi["i"].floordiv(1440).nunique(), "primero": str(C.a_fecha(oi["i"].min()))[:16] if len(oi) else "", "ultimo": str(C.a_fecha(oi["i"].max()))[:16] if len(oi) else ""})
    d = pd.DataFrame(filas)
    d.to_csv(AQUI / "tablas/REGLA_OI.tsv", sep="\t", index=False)
    print(d.to_string())


if __name__ == "__main__":
    (AQUI / "tablas").mkdir(exist_ok=True)
    {"mes": regla_del_mes, "oi": regla_del_oi}[QUE]()
