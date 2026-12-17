"""M2 · resumen corto de las tablas ya escritas (no mide nada nuevo): lo que se cita en RESULTADOS.md."""
import pandas as pd

M2 = "/home/impl/wt-fable-investigacion/investigacion/2026-12/m2"
PRIV = "/datos/investigacion/fable-1216/m2"
pd.set_option("display.width", 250)
H = pd.read_csv(f"{M2}/HIPOTESIS.tsv", sep="\t")
H["rech"] = H.p_holm < 0.05
print("FAMILIAS: pruebas / rechazos Holm (+ / -)")
for fam, g in H.groupby("familia", sort=False):
    r = g[g.rech]
    print(f"  {fam}: {len(g)} / {len(r)} (+{int((r.valor > 0).sum())} / -{int((r.valor < 0).sum())}) p_holm min {g.p_holm.min():.3g}")


def rejilla(fam, fmt="{:+.0f}"):
    g = H[H.familia == fam].copy()
    g[["sim", "h", "mu"]] = g.muestra.str.split(" ", n=2, expand=True)
    for (h, v), x in g.groupby(["h", "variante"], sort=False):
        print(f"  {fam} {h} {v}: " + " ".join(f"{s[:3]} " + fmt.format(a) + ("*" if r else "") + f" [{lo:+.3g},{hi:+.3g}]"
                                               for s, a, r, lo, hi in zip(x.sim, x.valor, x.rech, x.ic95_inf, x.ic95_sup)))


rejilla("M2-QL", "{:+.3f}")
rejilla("M2-CAL")
rejilla("M2-S-QL", "{:+.3f}")
for fam in ("M2-HORA-TASA-A", "M2-HORA-TASA-E", "M2-HORA-CAL-A", "M2-HORA-CAL-E", "M2-S-HORA-TASA-E", "M2-S-HORA-CAL-E", "M2-TASA-A", "M2-TASA-E",
            "M2-S-TASA-E", "M2-BRIER-INC-A", "M2-BRIER-INC-E", "M2-BRIER-COND-A", "M2-BRIER-COND-E", "M2-S-BRIER-INC-A",
            "M2-S-BRIER-INC-E", "M2-S-BRIER-COND-A", "M2-S-BRIER-COND-E", "M2-S-CAL", "M2-S-CAL-VAR"):
    r = H[(H.familia == fam) & H.rech]
    if len(r):
        print(f"  rechazos {fam}: " + "; ".join(f"{m} {v:+.3g}" for m, v in zip(r.muestra, r.valor)))
for fam in ("M2-S-CAL", "M2-S-CAL-VAR"):
    g = H[(H.familia == fam) & H.muestra.str.startswith("media")]
    print(f"  {fam} medias y pareadas: " + "; ".join(f"{m} {v} {a:+.1f} [{lo:+.1f},{hi:+.1f}] pH {p:.3f}" for m, v, a, lo, hi, p in
                                                    zip(g.muestra, g.variante, g.valor, g.ic95_inf, g.ic95_sup, g.p_holm)))
for nombre in ("tasas.tsv", "tasas_sellado.tsv"):
    T = pd.read_csv(f"{M2}/tablas/{nombre}", sep="\t")
    T = T[T.muestra.isin(["AS", "SELLADO"])]
    print(nombre, "ambiguas 1 min / 5 min por sigma:", T.groupby("sigma")[["amb_1min", "amb_5min"]].sum().to_dict())
    for (s, sg), x in T.groupby(["simbolo", "sigma"], sort=False):
        if s != "BTCUSDT" and sg == "A":
            continue
        for h, y in x.groupby("horizonte", sort=False):
            print(f"  {s[:3]} {sg} {h} n={y.n.iloc[0]}: " + " | ".join(f"{e} TP {tp:.1f} [{a:.1f},{b:.1f}] SL {sl:.1f} ven {v:.1f}" for e, tp, a, b, sl, v in
                                                                 zip(y.esquema, y.TP, y.TP_inf, y.TP_sup, y.SL, y.vence)))
R = pd.read_csv(f"{M2}/tablas/replica_34b.tsv", sep="\t")
amb = [c for c in R.columns if "_amb" in c]
print("replica: ambiguas por simbolo (todas las ventanas, A):", R.groupby("simbolo")[amb].sum().to_dict("index"))
print("replica ETH/SOL SELLADO: " + "; ".join(f"{s[:3]} {h} n={n} dif {d:+.0f} [{a:+.0f},{b:+.0f}] toca5 {t5:.0f} toca1 {t1:.0f}" for s, h, n, d, a, b, t5, t1 in
                                              zip(R.simbolo, R.horizonte, R.n, R.dif5, R.dif5_inf, R.dif5_sup, R.toca5, R.toca1) if s != "BTCUSDT" and h != "x")[:1500])
print("replica BTC toca 5 min / 1 min y excursiones:", "; ".join(f"{h} {t} {a:.0f}/{b:.0f} mfe {m5:.2f}/{m9:.2f} mae {e5:.2f}/{e1:.2f}" for h, t, a, b, m5, m9, e5, e1 in
      zip(R.horizonte, R.tramo_por_entrada, R.toca5, R.toca1, R.mfe_p50, R.mfe_p90, R.mae_p50, R.mae_p10) if True)[:1400])
for nombre in ("costes.tsv", "costes_sellado.tsv"):
    C = pd.read_csv(f"{M2}/tablas/{nombre}", sep="\t")
    C = C[C.simbolo == "BTCUSDT"]
    print(nombre, "BTC bruto pb [IC] (sigma mediana pb):")
    for (sg, h), y in C.groupby(["sigma", "horizonte"], sort=False):
        print(f"  {sg} {h} n={y.n.iloc[0]} sigma {y.sigma_mediana_pb.iloc[0]:.0f}: " + " | ".join(f"{e} {b:+.1f} [{a:+.1f},{c:+.1f}]" for e, b, a, c in zip(y.esquema, y.bruto_pb, y.inf, y.sup)))
    C2 = pd.read_csv(f"{M2}/tablas/{nombre}", sep="\t")
    print("  celdas con IC del bruto por encima de 11 pb:", int((C2.inf > 11).sum()), "de", len(C2), "| por encima de 0:", int((C2.inf > 0).sum()),
          "| por debajo de 0:", int((C2.sup < 0).sum()))
for nombre in ("ambiguas_1min.tsv", "ambiguas_1min_sellado.tsv"):
    print(nombre)
    print(open(f"{PRIV}/{nombre}").read())
S = pd.read_csv(f"{M2}/tablas/sesgo_tercil.tsv", sep="\t")
S = S[S.muestra == "AS"]
print("sesgo media RV / media sigma2 por tercil (bajo/medio/alto), AS:")
for (h, v), x in S.groupby(["horizonte", "variante"], sort=False):
    print(f"  {h} {v}: " + " ".join(f"{s[:3]} " + "/".join(f"{r:.2f}" for r in y.mediaRV_entre_media_sigma2) for s, y in x.groupby("simbolo", sort=False)))
S = pd.read_csv(f"{M2}/tablas/sesgo_tercil_sellado.tsv", sep="\t")
print("sesgo SELLADO:")
for (h, v), x in S.groupby(["horizonte", "variante"], sort=False):
    print(f"  {h} {v}: " + " ".join(f"{s[:3]} " + "/".join(f"{r:.2f}" for r in y.mediaRV_entre_media_sigma2) for s, y in x.groupby("simbolo", sort=False)))
Hh = pd.read_csv(f"{M2}/tablas/horas.tsv", sep="\t")
print("horas AS, P(tocar) por hora de inicio (00,04,..,20), 8 h:")
for (s, sg), x in Hh[Hh.horizonte == "8h"].groupby(["simbolo", "sigma"], sort=False):
    print(f"  {s[:3]} {sg}: " + " ".join(f"{t:.0f}" for t in x.toca))
