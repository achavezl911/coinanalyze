"""W4 · T46: barreras fijas frente a escaladas (preregistro W4-T46-colas-y-barreras.md).
uso: python w4_t46.py <dir comun con k1m_*.npz> <dir de zips de funding> <dir privado de salida> <tsv agregado> [--sellado]
Sin --sellado solo toca ajuste+seleccion (hasta 2025-06-30). Con --sellado mide SOLO el sellado (una vez)."""
import os
import sys

import numpy as np

import lib_medidas as lm
import t46

ACTIVOS = ("BTCUSDT", "ETHUSDT", "SOLUSDT")
D = lambda s: int(np.datetime64(s, "D").astype(int))  # noqa: E731
TRAMOS = {"ajuste": (D("2022-01-01"), D("2023-12-31")), "seleccion": (D("2024-01-01"), D("2025-06-30")),
          "A+S": (D("2022-01-01"), D("2025-06-30")), "SELLADO": (D("2025-07-01"), D("2026-12-15"))}
N_BOOT = int(os.environ.get("N_BOOT", lm.N_BOOT))


def multiplicadores(sig_btc: dict) -> tuple[float, float, float]:
    s4 = np.sqrt(sig_btc["var"] * 4 / 24.0)
    m = np.isfinite(s4) & (sig_btc["dias"] <= D("2025-06-30"))
    M = float(np.median(s4[m]))
    return 0.01 / M, 0.005 / M, M


def junta(res: dict, lo: int, hi: int, tam: str = "1000") -> dict:
    """Apila los activos (operaciones con neto conocido en fijo y escalado) dentro de [lo, hi]."""
    cols = {c: [] for c in ("act", "mes", "fijo", "esc", "tam", "sl_fijo", "sl_esc", "tercil", "sigma")}
    for a, r in enumerate(res.values()):
        m = (r["dia"] >= lo) & (r["dia"] <= hi) & np.isfinite(r[f"neto{tam}_fijo"]) & np.isfinite(r[f"neto{tam}_esc"])
        cols["act"].append(np.full(int(m.sum()), a))
        cols["mes"].append(r["mes"][m])
        cols["fijo"].append(r[f"neto{tam}_fijo"][m])
        cols["esc"].append(r[f"neto{tam}_esc"][m])
        cols["tam"].append(r[f"neto{tam}_esc_tam"][m])
        cols["sl_fijo"].append(r["cod_fijo"][m] == 2)
        cols["sl_esc"].append(r["cod_esc"][m] == 2)
        cols["tercil"].append(r["tercil"][m])
        cols["sigma"].append(r["sigma"][m] * 1e4)
    return {c: np.concatenate(v) for c, v in cols.items()}


def estadistico(p: dict, n_act: int):
    def f(idx):
        act = p["act"][idx]
        d, de, dt, det, s4, s5 = [], [], [], [], [], []
        for a in range(n_act):
            i = idx[act == a]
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
        return np.array([np.mean(d), np.mean(de), np.mean(dt), np.mean(det), np.mean(s4), np.mean(s5)] + d)
    return f


def main() -> None:
    comun, dir_fund, priv, tsv = sys.argv[1:5]
    sellado = "--sellado" in sys.argv
    os.makedirs(priv, exist_ok=True)
    datos = {a: dict(np.load(f"{comun}/k1m_{a}.npz")) for a in ACTIVOS}
    fund = {a: lm.lee_funding(dir_fund, a) for a in ACTIVOS}
    sig = {a: t46.sigma_diaria(datos[a]) for a in ACTIVOS}
    k_tp, k_sl, M = multiplicadores(sig["BTCUSDT"])
    print(f"multiplicadores: M (mediana sigma 4 h BTC hasta 2025-06-30) = {M * 1e4:.2f} pb -> k_tp = {k_tp:.4f}, k_sl = {k_sl:.4f}")
    for a in ACTIVOS:
        print(f"  funding {a}: {len(fund[a]['t'])} pagos, {np.datetime64(int(fund[a]['t'][0]), 's')}..{np.datetime64(int(fund[a]['t'][-1]), 's')}, "
              f"intervalos h={sorted(set(fund[a]['horas'].tolist()))}")
    configs = (("P", 4, k_tp, k_sl), ("S1", 24, k_tp, k_sl), ("S2", 4, 2.0, 1.0))
    tramos = ("SELLADO",) if sellado else ("ajuste", "seleccion", "A+S")
    lo_g, hi_g = (D("2025-07-01"), D("2026-12-15")) if sellado else (0, D("2025-06-30"))
    filas, pvals = [], {}
    for nombre, horas, ktp, ksl in configs:
        res = {a: t46.simula(datos[a], fund[a], sig[a], horas, ktp, ksl, control=(0.01, 0.005) if horas == 4 else None,
                             desde_dia=lo_g, hasta_dia=hi_g) for a in ACTIVOS}
        np.savez_compressed(f"{priv}/operaciones_{nombre}_{'sellado' if sellado else 'diseno'}.npz",
                            **{f"{a}__{c}": v for a, r in res.items() for c, v in r.items()})
        for tr in tramos:
            lo, hi = TRAMOS[tr]
            print(f"\n=== {nombre} · {horas} h · k_tp={ktp:.3f} k_sl={ksl:.3f} · {tr}")
            for a in ACTIVOS:
                r = res[a]
                m = (r["dia"] >= lo) & (r["dia"] <= hi)
                if not m.any():
                    continue
                esquemas = [e for e in t46.ESQUEMAS if f"neto1000_{e}" in r]
                for e in esquemas:
                    x = t46.tabla_esquema(r, m, e)
                    x200 = t46.tabla_esquema(r, m, e, "200")
                    eb = -lm.es_cola(r[f"neto1000b_{e}"][m][np.isfinite(r[f"neto1000b_{e}"][m])]) if e != "esc_tam" else float("nan")
                    print(f"  {a[:3]} {e:8s} n={x['n_efectivo']:6d}/{x['n_bruto']:6d} TP {100 * x['p_tp']:5.1f} SL {100 * x['p_sl']:5.1f} VEN {100 * x['p_ven']:5.1f} "
                          f"amb {100 * x.get('p_amb', float('nan')):4.2f} | bruto {x['e_bruto']:+6.2f} neto1000 {x['e_neto']:+7.2f} neto200 {x200['e_neto']:+7.2f} "
                          f"estres {x['e_neto'] - t46.ESTRES_PB:+7.2f} | ES5 {x['es5']:7.1f} (empate=TP {eb:7.1f}) ES5_200 {x200['es5']:7.1f}")
                    filas.append((nombre, horas, tr, a, e, x["n_bruto"], x["n_efectivo"], x["p_tp"], x["p_sl"], x["p_ven"], x.get("p_amb", np.nan),
                                  x["e_bruto"], x["e_neto"], x200["e_neto"], x["es5"], eb, x200["es5"]))
                sg = r["sigma"][m]
                for nom, v in (("MAE", -r["mae"][m]), ("MFE", r["mfe"][m])):
                    print(f"  {a[:3]} {nom} P95/P99: {1e4 * np.percentile(v, 95):6.0f}/{1e4 * np.percentile(v, 99):6.0f} pb · en sigmas {np.percentile(v / sg, 95):.2f}/{np.percentile(v / sg, 99):.2f} "
                          f"(gauss 1,96/2,58) · sigma mediana {1e4 * np.median(sg):.0f} pb · dif mediano {np.median(r['dif_pb'][m]):.2f} pb")
                    filas.append((nombre, horas, tr, a, nom, int(m.sum()), int(m.sum()), 1e4 * np.percentile(v, 95), 1e4 * np.percentile(v, 99),
                                  np.percentile(v / sg, 95), np.percentile(v / sg, 99), np.nan, np.nan, np.nan, np.nan, np.nan, np.nan))
            p = junta(res, lo, hi)
            base, reps = lm.bootstrap_bloques(p["mes"], estadistico(p, len(ACTIVOS)), n=N_BOOT)
            ci_lo, ci_hi = lm.ic95(reps)
            pv = lm.p_bilateral(reps)
            etiq = ("D=ln(ES5esc/ES5fijo)", "dE=Eneta esc-fijo (pb)", "D_tam", "dE_tam (pb)", "S4 |dif SL fijo|-|dif SL esc|", "S5 ln(ES5/sigma esc/fijo)")
            print(f"  -- pruebas (n pareado={len(p['mes'])}, meses={len(np.unique(p['mes']))}, replicas={N_BOOT})")
            for j, e in enumerate(etiq):
                print(f"  {e:32s} {base[j]:+8.4f} [{ci_lo[j]:+8.4f},{ci_hi[j]:+8.4f}] p={pv[j]:.4f}")
                filas.append((nombre, horas, tr, "todos", e, len(p["mes"]), len(p["mes"]), base[j], ci_lo[j], ci_hi[j], pv[j],
                              np.nan, np.nan, np.nan, np.nan, np.nan, np.nan))
            print("  D por activo: " + " ".join(f"{a[:3]} {base[6 + i]:+.3f} [{ci_lo[6 + i]:+.3f},{ci_hi[6 + i]:+.3f}]" for i, a in enumerate(ACTIVOS)))
            pvals[(nombre, tr)] = pv[:6]
    fam_tr = "SELLADO" if sellado else "A+S"
    fam = [("P", pvals[("P", fam_tr)][0]), ("S1", pvals[("S1", fam_tr)][0]), ("S2", pvals[("S2", fam_tr)][0]),
           ("S3", pvals[("P", fam_tr)][2]), ("S4", pvals[("P", fam_tr)][4]), ("S5", pvals[("P", fam_tr)][5])]
    aj = lm.holm([p for _, p in fam])
    print(f"\nfamilia T46 en {fam_tr} (Holm): " + " · ".join(f"{h} p={p:.4f} holm={q:.4f}" for (h, p), q in zip(fam, aj)))
    with open(tsv, "w") as f:
        f.write("config\thoras\ttramo\tactivo\tfila\tn_bruto\tn_efectivo\tv1\tv2\tv3\tv4\tv5\tv6\tv7\tv8\tv9\tv10\n")
        f.write("# esquemas: v1 p_tp v2 p_sl v3 p_ven v4 p_amb v5 e_bruto v6 e_neto1000 v7 e_neto200 v8 es5_1000 v9 es5_empate_tp v10 es5_200 · "
                "MAE/MFE: v1 P95 pb v2 P99 pb v3 P95 sigmas v4 P99 sigmas · pruebas: v1 valor v2 ic_inf v3 ic_sup v4 p\n")
        for r in filas:
            f.write("\t".join(str(x) if isinstance(x, (str, int)) else f"{x:.6g}" for x in r) + "\n")
        for (h, p), q in zip(fam, aj):
            f.write(f"holm\t\t{fam_tr}\ttodos\t{h}\t\t\t{p:.6g}\t{q:.6g}\n")


if __name__ == "__main__":
    main()
