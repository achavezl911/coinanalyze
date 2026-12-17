"""EVALUACION CONGELADA de T46 (CONGELADO.md). La llama evalua.sh UNA vez sobre la muestra intacta.
Lee los zip de Binance Vision tal cual (velas de 1 min y funding), sin Parquet intermedios.
uso: python evalua.py <dir de la muestra> <dir de salida> [SIMBOLO,SIMBOLO,...]   (la lista de simbolos solo para la PRUEBA)"""
import hashlib
import json
import os
import subprocess
import sys

import numpy as np

import lib_medidas as lm
import t46

SIMBOLOS = ("BNBUSDT", "XRPUSDT", "DOGEUSDT", "ADAUSDT", "LINKUSDT", "AVAXUSDT")
K_TP, K_SL = 0.8566, 0.4283          # el control +1 % / -0,5 % en sigmas de 4 h de BTC (mediana hasta 2025-06-30 = 116,74 pb)
HORAS = 4
DESDE, HASTA = "2022-01-01", "2026-12-15"
MARGEN_PB = 2.0                      # no inferioridad de la esperanza neta
TAM = "1000"
ETIQ = ("D", "dE", "D_tam", "dE_tam", "S4", "S5")


def sha256(ruta: str) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def junta(res: dict) -> dict:
    cols = {c: [] for c in ("act", "mes", "fijo", "esc", "tam", "sl_fijo", "sl_esc", "tercil", "sigma")}
    for a, r in enumerate(res.values()):
        m = np.isfinite(r[f"neto{TAM}_fijo"]) & np.isfinite(r[f"neto{TAM}_esc"])
        for c, v in (("act", np.full(int(m.sum()), a)), ("mes", r["mes"][m]), ("fijo", r[f"neto{TAM}_fijo"][m]), ("esc", r[f"neto{TAM}_esc"][m]),
                     ("tam", r[f"neto{TAM}_esc_tam"][m]), ("sl_fijo", r["cod_fijo"][m] == 2), ("sl_esc", r["cod_esc"][m] == 2),
                     ("tercil", r["tercil"][m]), ("sigma", r["sigma"][m] * 1e4)):
            cols[c].append(v)
    return {c: np.concatenate(v) for c, v in cols.items()}


def estadistico(p: dict, n_act: int):
    def f(idx):
        act = p["act"][idx]
        d, de, dt, det, s4, s5 = [], [], [], [], [], []
        with np.errstate(all="ignore"):
            for a in range(n_act):
                i = idx[act == a]
                if len(i) < 100:
                    for v in (d, de, dt, det, s4, s5):
                        v.append(np.nan)
                    continue
                fi, es, ta, sg, te = p["fijo"][i], p["esc"][i], p["tam"][i], p["sigma"][i], p["tercil"][i]
                e_f = -lm.es_cola(fi)
                d.append(np.log(-lm.es_cola(es) / e_f))
                de.append(es.mean() - fi.mean())
                dt.append(np.log(-lm.es_cola(ta) / e_f))
                det.append(ta.mean() - fi.mean())
                df = p["sl_fijo"][i][te == 2].mean() - p["sl_fijo"][i][te == 0].mean()
                dx = p["sl_esc"][i][te == 2].mean() - p["sl_esc"][i][te == 0].mean()
                s4.append(abs(df) - abs(dx))
                s5.append(np.log(lm.es_cola(es / sg) / lm.es_cola(fi / sg)))
            return np.array([np.nanmean(d), np.nanmean(de), np.nanmean(dt), np.nanmean(det), np.nanmean(s4), np.nanmean(s5)] + d)
    return f


def veredicto(ic_d, ic_de, d_act, n_esperados: int) -> tuple[str, str]:
    validos = [x for x in d_act if np.isfinite(x)]
    minimo = 5 if n_esperados == 6 else n_esperados          # 5 de 6 en la validacion; todos en la prueba con otra lista
    if len(validos) < minimo:
        return "INCONCLUSO", f"solo {len(validos)} activos evaluables de {n_esperados} (hacen falta {minimo})"
    neg, pos = sum(x < 0 for x in validos), sum(x > 0 for x in validos)
    if ic_de[1] < -MARGEN_PB:
        return "REFUTA", f"la esperanza neta empeora mas de {MARGEN_PB:g} pb (IC95 de dE entero por debajo de -{MARGEN_PB:g})"
    if ic_d[0] > 0 and pos >= minimo:
        return "REFUTA", f"la perdida media del peor 5 % AUMENTA con el escalado (IC95 de D > 0; {pos} de {len(validos)} activos con D_i > 0)"
    if ic_d[1] < 0 and neg >= minimo and ic_de[0] > -MARGEN_PB:
        return "CONFIRMA", f"la perdida media del peor 5 % baja (IC95 de D < 0; {neg} de {len(validos)} activos) y dE > -{MARGEN_PB:g} pb"
    return "INCONCLUSO", f"los intervalos no deciden (D_i < 0 en {neg} y > 0 en {pos} de {len(validos)} activos)"


def main() -> None:
    origen, salida = sys.argv[1], sys.argv[2]
    simbolos = tuple(sys.argv[3].split(",")) if len(sys.argv) > 3 and sys.argv[3] else SIMBOLOS
    prueba = simbolos != SIMBOLOS
    os.makedirs(salida, exist_ok=True)
    if os.path.exists(f"{salida}/RESULTADO.md"):
        sys.exit(f"YA EVALUADO: existe {salida}/RESULTADO.md. La evaluacion se corre UNA vez; no se repite.")
    D = lambda s: int(np.datetime64(s, "D").astype(int))  # noqa: E731
    res, notas, manifiesto = {}, [], []
    for s in simbolos:
        fk, ff = lm.ficheros(origen, s, "1m"), lm.ficheros(origen, s, "fundingRate")
        manifiesto += [(os.path.relpath(f, origen), os.path.getsize(f), sha256(f)) for f in fk + ff]
        if not fk:
            notas.append(f"{s}: sin velas de 1 min en {origen}: activo NO evaluable")
            continue
        k = lm.lee_klines(origen, s, "1m")
        fund = lm.lee_funding(origen, s)
        hueco = np.diff(k["t"])
        notas.append(f"{s}: {len(fk)} zips de velas ({np.datetime64(int(k['t'][0]), 's')}..{np.datetime64(int(k['t'][-1]), 's')}, {len(k['t'])} minutos, "
                     f"{int((hueco // 60 - 1).sum())} ausentes, {k['duplicados']} duplicados) y {len(ff)} de funding ({len(fund['t'])} pagos)")
        r = t46.simula(k, fund, t46.sigma_diaria(k), HORAS, K_TP, K_SL, control=(0.01, 0.005), desde_dia=D(DESDE), hasta_dia=D(HASTA))
        if np.isfinite(r[f"neto{TAM}_fijo"]).sum() < 1000:
            notas.append(f"{s}: menos de 1.000 operaciones con neto conocido ({int(np.isfinite(r[f'neto{TAM}_fijo']).sum())}): activo NO evaluable")
            continue
        res[s] = r
        np.savez_compressed(f"{salida}/operaciones_{s}.npz", **{c: v for c, v in r.items() if isinstance(v, np.ndarray)})
    with open(f"{salida}/manifiesto_entrada.tsv", "w") as f:
        f.write("fichero\tbytes\tsha256\n" + "".join(f"{a}\t{b}\t{c}\n" for a, b, c in sorted(manifiesto)))
    huella = hashlib.sha256("".join(f"{a} {c}\n" for a, b, c in sorted(manifiesto)).encode()).hexdigest()
    lineas = []
    if not res:
        estado, motivo = "INCONCLUSO", "ningun activo evaluable"
        base = lo = hi = pv = np.full(6, np.nan)
        d_act = []
    else:
        p = junta(res)
        base, reps = lm.bootstrap_bloques(p["mes"], estadistico(p, len(res)))
        lo, hi = lm.ic95(reps)
        pv = lm.p_bilateral(reps)
        d_act = list(base[6:]) + [np.nan] * (len(simbolos) - len(res))
        estado, motivo = veredicto((lo[0], hi[0]), (lo[1], hi[1]), d_act, len(simbolos))
        lineas.append("| activo | esquema | N efectivo / bruto | TP % | SL % | venc. % | ambiguas % | E bruta pb | E neta 1.000 | E neta 200 | E neta estres | ES5 1.000 | ES5 empate=TP | ES5 200 |")
        lineas.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for s, r in res.items():
            m = np.ones(len(r["dia"]), dtype=bool)
            for e in t46.ESQUEMAS:
                x, y = t46.tabla_esquema(r, m, e), t46.tabla_esquema(r, m, e, "200")
                nb = r[f"neto{TAM}b_{e}"] if e != "esc_tam" else np.array([np.nan])
                eb = -lm.es_cola(nb[np.isfinite(nb)]) if np.isfinite(nb).any() else float("nan")
                lineas.append(f"| {s} | {e} | {x['n_efectivo']} / {x['n_bruto']} | {100 * x['p_tp']:.1f} | {100 * x['p_sl']:.1f} | {100 * x['p_ven']:.1f} | "
                              f"{100 * x.get('p_amb', float('nan')):.2f} | {x['e_bruto']:+.2f} | {x['e_neto']:+.2f} | {y['e_neto']:+.2f} | {x['e_neto'] - t46.ESTRES_PB:+.2f} | "
                              f"{x['es5']:.1f} | {eb:.1f} | {y['es5']:.1f} |")
        lineas.append("")
        lineas.append("| activo | D_i = ln(ES5 escalado / ES5 fijo) | IC95 | ventanas brutas / completas / validas | MAE P95 / P99 en sigmas |")
        lineas.append("|---|---|---|---|---|")
        for j, (s, r) in enumerate(res.items()):
            v = -r["mae"] / r["sigma"]
            lineas.append(f"| {s} | {base[6 + j]:+.3f} | [{lo[6 + j]:+.3f}, {hi[6 + j]:+.3f}] | {r['ventanas_brutas']} / {r['ventanas_completas']} / {r['ventanas_validas']} | "
                          f"{np.percentile(v, 95):.2f} / {np.percentile(v, 99):.2f} |")
    try:
        commit = subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    txt = [f"# {'PRUEBA (no es la validacion)' if prueba else 'VALIDACION DE T46 SOBRE LA MUESTRA INTACTA'} · resultado",
           "", f"**VEREDICTO: {estado}** — {motivo}.", "",
           f"Hipotesis principal congelada (CONGELADO.md): con entradas identicas y nominal fijo de {TAM} USD, las barreras ESCALADAS por sigma "
           f"reducen la perdida media del peor 5 % frente a las FIJAS sin empeorar la esperanza neta. Prueba de GENERALIZACION a otros activos, no de BTC.",
           "", f"- Activos: {', '.join(simbolos)} · evaluables: {', '.join(res) or 'ninguno'} · ventanas de {HORAS} h, {DESDE}..{HASTA}, largo y corto.",
           f"- Multiplicadores congelados: k_tp = {K_TP}, k_sl = {K_SL}. Bootstrap pareado por meses: {lm.N_BOOT} replicas, semilla {lm.SEMILLA}.",
           f"- Entrada: {len(manifiesto)} ficheros, huella sha256 del manifiesto = {huella} (detalle en manifiesto_entrada.tsv). Commit del codigo: {commit or 'no disponible'}.",
           "", "| estadistico | valor | IC95 | p bilateral | papel |", "|---|---|---|---|---|"]
    papeles = ("PRINCIPAL: < 0 confirma, > 0 refuta", f"PRINCIPAL: limite inferior > -{MARGEN_PB:g} pb", "secundario S3 (escalado + tamano)", "secundario S3",
               "secundario S4 (calibracion: > 0 = el escalado estabiliza la frecuencia de stop)", "secundario S5 (cola en sigmas: < 0 = menor con escalado)")
    for j, e in enumerate(ETIQ):
        txt.append(f"| {e} | {base[j]:+.4f} | [{lo[j]:+.4f}, {hi[j]:+.4f}] | {pv[j]:.4f} | {papeles[j]} |")
    txt += ["", "Los secundarios no deciden. D = media entre activos de ln(ES5 escalado / ES5 fijo); dE = media entre activos de la diferencia de esperanza neta (pb).",
            ""] + lineas + ["", "## Datos leidos"] + [f"- {n}" for n in notas]
    with open(f"{salida}/RESULTADO.md", "w") as f:
        f.write("\n".join(txt) + "\n")
    with open(f"{salida}/resultado.json", "w") as f:
        json.dump({"veredicto": estado, "motivo": motivo, "prueba": prueba, "simbolos": simbolos, "evaluables": list(res), "huella_entrada": huella,
                   "commit": commit, "estadisticos": {e: {"valor": float(base[j]), "ic95": [float(lo[j]), float(hi[j])], "p": float(pv[j])} for j, e in enumerate(ETIQ)},
                   "D_por_activo": {s: float(x) for s, x in zip(res, d_act)}}, f, indent=1)
    print("\n".join(txt[:14 + len(ETIQ)]))
    print(f"\nEscrito: {salida}/RESULTADO.md, resultado.json, manifiesto_entrada.tsv")


if __name__ == "__main__":
    main()
