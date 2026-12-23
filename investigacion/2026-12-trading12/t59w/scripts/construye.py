"""Tablas privadas de alertas, rupturas, toques y controles con sus desenlaces, por moneda y marco.

El tramo ya usado (2025-07..2026-12) NO se escribe salvo que se pida con --usado, que solo lanza `usado.py` despues de congelar.
Uso: construye.py [--usado]
"""
from __future__ import annotations

import sys
from multiprocessing import get_context

import lib as L
import numpy as np
import pandas as pd
from base import ACTIVOS, ORIGEN, SALIDA, carga

COPIAS = 100
RATIO = "/datos/externo/oficiales/bybit_ratio_cuentas_1h_{}USDT.csv"


def semilla(s: str, marco: str, definicion: str) -> int:
    return L.SEMILLA + 100 * ACTIVOS.index(s) + 10 * list(L.MARCOS).index(marco) + L.DEFINICIONES.index(definicion)


def desenlace(v: dict, u: pd.DataFrame, ev: pd.DataFrame, m: int) -> pd.DataFrame:
    """Une a cada alerta (columnas a, lado, S, R, ext) su desenlace, su tramo, su bloque y su estrato."""
    ev = ev.reset_index(drop=True)
    a, lado = ev["a"].to_numpy(), ev["lado"].to_numpy()
    e = (a + 1) * m
    y = L.con_lado(u, a, lado)
    p0 = u["p0"].to_numpy()[a]
    otro = np.where(lado > 0, ev["R"], ev["S"])
    x = L.carrera(v, a, p0, otro, ev["ext"].to_numpy(), lado).add_prefix("o_")
    t = pd.DataFrame({"e": e, "m": m, "s": v["s"][a], "terc": v["terc"][a], "tramo": L.tramo_de(e, L.PLAZO * m), "tramo_o": L.tramo_de(e, L.OTRO * m),
                      "bloque": L.bloque_de(e, m), "mes": L.bloque_de(e, 1)})
    # funding pagado hasta que se resuelve la carrera, y su neto
    fin = np.clip(a + np.where(np.isfinite(x["o_t"]), x["o_t"], L.OTRO), 0, len(v["c"]) - 1).astype(int)
    x["o_fund"] = lado * (v["ac_f"][fin] - v["ac_f"][a])
    x["o_neto"] = x["o_pb"] - x["o_fund"] - L.COSTE
    d = pd.concat([ev, t, y, x], axis=1)
    return d[(d["terc"] > 0) & (d["tramo"] != "")]


def rasgos(v: dict, r: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    """Lo que ya se sabia al cierre de la alerta: volumen de la ruptura, OI, quien golpeaba, contado, tendencia previa y profundidad."""
    j, a, lado = (ev[k].to_numpy() for k in ("j", "a", "lado"))
    s = v["s"][j - 1]
    out = pd.DataFrame({"vrel": v["vrel"][j], "fondo": np.abs(np.log(ev["ext"].to_numpy() / np.where(lado > 0, ev["S"], ev["R"]))) / s, "tarda": a - j})
    with np.errstate(all="ignore"):
        if "oi" in v:
            out["doi"] = v["oi"][a] / v["oi"][j - 1] - 1
        if "d" in v:
            ac, vo = np.r_[0, np.cumsum(np.nan_to_num(v["d"]))], np.r_[0, np.cumsum(np.nan_to_num(v["v"]))]
            out["golpea"] = (ac[a + 1] - ac[j]) / (vo[a + 1] - vo[j])
        if r is not None:
            g = r.iloc[ev["rango"]]
            ini = g["ini"].to_numpy()
            out["previo"] = np.where(ini >= L.DURA, np.log(v["c"][ini] / v["c"][np.maximum(ini - L.DURA, 0)]), np.nan)
            out["edad"] = j - g["j0"].to_numpy()
            if "sl" in v:  # ¿rompio tambien el contado su propio borde, en las mismas velas?
                borde = np.where(lado > 0, v["sl"][g["iS"]], v["sh"][g["iR"]])
                peor = np.array([np.min(v["sl"][x: z + 1]) if q > 0 else np.max(v["sh"][x: z + 1]) for x, z, q in zip(j, a, lado, strict=True)], float)
                pasa = lado * np.log(peor / borde) < -L.FONDO * s
                out["contado"] = np.where(np.isfinite(peor) & np.isfinite(borde), pasa, np.nan)
    return pd.concat([ev.reset_index(drop=True), out], axis=1)


def toques(v: dict, u: pd.DataFrame, d: pd.DataFrame, fin: np.ndarray, m: int) -> pd.DataFrame:
    """Q6: primer toque de un borde con cierre dentro, tras confirmarse el rango; objetivo el otro borde y salida 1 sigma detras del tocado."""
    S, R = d["S"].to_numpy(), d["R"].to_numpy()
    a, lado = L.primer_toque(v, d["j0"].to_numpy(), fin, S, R)
    i = np.flatnonzero(a >= 0)
    a, lado = a[i], lado[i]
    s = v["s"][a]
    contra = np.where(lado > 0, S[i] * np.exp(-s), R[i] * np.exp(s))
    return desenlace(v, u, pd.DataFrame({"rango": i, "lado": lado, "j": a, "a": a, "ext": contra, "S": S[i], "R": R[i]}), m)


def construye(s: str, marco: str) -> dict[str, pd.DataFrame]:
    m = L.MARCOS[marco]
    b = carga(s)
    return tablas(b, L.velas(b, m), m, lambda d: semilla(s, marco, d))


def tablas(b: dict, v: dict, m: int, semillas, copias: int = COPIAS) -> dict[str, pd.DataFrame]:
    """Todo lo de una serie: alertas (con su orden), rupturas, toques, sus controles trasplantados, los rangos y la tasa base."""
    u = L.universo(b, v, m)
    # funding acumulado en pb al cierre de cada vela; desde donde falta el dato, NaN (nunca 0). Antes del primer pago conocido no hay ninguno que contar
    f = b["fund"]
    ini = int(np.argmax(np.isfinite(f)))
    ac = np.cumsum(np.where(np.arange(len(f)) < ini, 0.0, f)) * 1e4
    v["ac_f"] = ac[(np.arange(len(v["c"])) + 1) * m - 1]
    out: dict[str, list] = {k: [] for k in ("alertas", "rupturas", "toques", "alertas_c", "toques_c", "rangos")}
    for d in L.DEFINICIONES:
        r, x = L.rangos(v, d)
        if not len(r):
            continue
        for orden in range(1, L.MAX_ORDEN + 1):
            ev = rasgos(v, r, L.eventos(r, x, orden))
            out["alertas"].append(desenlace(v, u, ev, m).assign(definicion=d, orden=orden))
        for lado, q in ((1, 0), (-1, 1)):
            i = np.flatnonzero(x["rupt"][:, q] >= 0)
            j = x["rupt"][i, q]
            ev = pd.DataFrame({"rango": i, "lado": lado, "j": j, "a": j, "ext": np.where(lado > 0, v["l"][j], v["h"][j]), "S": r["S"].to_numpy()[i], "R": r["R"].to_numpy()[i]})
            volvio = np.isin(j, x["br"][i, q][x["br"][i, q] >= 0])
            out["rupturas"].append(desenlace(v, u, ev.assign(volvio=volvio), m).assign(definicion=d))
        out["toques"].append(toques(v, u, r, x["fin"], m).assign(definicion=d))
        t = L.trasplanta(v, r, m, copias, semillas(d))
        y = L.vida(v, t["j0"], t["S"], t["R"])
        ec = L.eventos(t, y)
        out["alertas_c"].append(desenlace(v, u, rasgos(v, None, ec), m).assign(definicion=d))
        out["toques_c"].append(toques(v, u, t, y["fin"], m).assign(definicion=d))
        e = (r["j0"].to_numpy() + 1) * m
        out["rangos"].append(r.assign(definicion=d, e=e, tramo=L.tramo_de(e, 0), rompe_abajo=x["rupt"][:, 0] >= 0, rompe_arriba=x["rupt"][:, 1] >= 0,
                                      spring=x["al"][:, 0, 0] >= 0, upthrust=x["al"][:, 1, 0] >= 0))
        rc = pd.DataFrame({"tramo": L.tramo_de((t["j0"].to_numpy() + 1) * m, 0), "lado_fin": y["lado_fin"], "motivo": y["motivo"], "rompe_abajo": y["rupt"][:, 0] >= 0,
                           "rompe_arriba": y["rupt"][:, 1] >= 0, "spring": y["al"][:, 0, 0] >= 0, "upthrust": y["al"][:, 1, 0] >= 0, "vida": y["fin"] - t["j0"].to_numpy()})
        out.setdefault("rangos_c", []).append(rc.assign(definicion=d))
    res = {k: pd.concat(x, ignore_index=True) for k, x in out.items() if x}
    n = np.arange(len(v["c"]))
    e = (n + 1) * m
    res["base"] = pd.concat([u, pd.DataFrame({"a": n, "e": e, "s": v["s"], "terc": v["terc"], "tramo": L.tramo_de(e, L.PLAZO * m), "bloque": L.bloque_de(e, m), "celda": L.celda_de(e)})], axis=1)
    return res


def largos_de_mas(s: str) -> np.ndarray:
    """Por hora desde el origen: proporcion de cuentas largas en Bybit menos su mediana de 30 dias; NaN si no hay dato (un 0 publicado es una averia)."""
    t = pd.read_csv(RATIO.format(s))
    hora = ((t["ts_ms"].to_numpy(dtype=float) - ORIGEN.value / 1e6) // 3_600_000).astype(int)
    h = np.full(hora.max() + 1, np.nan)
    ok = hora >= 0
    h[hora[ok]] = t["buy_ratio"].where(t["buy_ratio"].between(0.01, 0.99)).to_numpy(dtype=float)[ok]
    return h - pd.Series(h).rolling(720, min_periods=360).median().to_numpy()


def trabajo(x: tuple[str, str, bool]) -> str:
    s, marco, usado = x
    t = construye(s, marco)
    carpeta = SALIDA / ("tablas_usado" if usado else "tablas")
    carpeta.mkdir(exist_ok=True)
    for k, d in t.items():
        # sin permiso, el tramo ya usado no llega ni al disco; con permiso, se escribe solo ese
        d = d[(d["tramo"] == "usado") if usado else d["tramo"].isin(["ajuste", "seleccion"])]
        d.assign(moneda=s, marco=marco).to_parquet(carpeta / f"{k}_{s}_{marco}.parquet", index=False)
    return f"{s} {marco}: " + ", ".join(f"{k} {len(d)}" for k, d in t.items())


def main() -> None:
    usado = "--usado" in sys.argv[1:]
    with get_context("fork").Pool(5) as p:
        for x in p.imap_unordered(trabajo, [(s, k, usado) for k in L.MARCOS for s in ACTIVOS]):
            print(x, flush=True)


if __name__ == "__main__":
    main()
