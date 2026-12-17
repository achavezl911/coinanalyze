"""M1 · mide las familias F1-F5 del preregistro. Escribe HIPOTESIS.tsv y tablas.md (agregados) en m1/ y el
detalle por dia en la carpeta privada. Fontaneria estadistica importada: ic95, p_bilateral, holm, mes_de_dia,
tramo_de_dia. El remuestreo por bloques se hace aqui sobre sumas por bloque (equivale a remuestrear bloques enteros)."""
import os
import sys

import numpy as np

AQUI = os.path.dirname(os.path.abspath(__file__))
M1 = os.path.dirname(AQUI)
sys.path.insert(0, os.path.join(os.path.dirname(M1), "scripts"))
from lib_medidas import holm, ic95, mes_de_dia, p_bilateral, tramo_de_dia  # noqa: E402

PRIV = "/datos/investigacion/fable-1216/m1/"
COMUN = "/datos/investigacion/fable-1216/comun/"
SEM, NB = 32052, 10000
SIMS = ("BTC", "ETH", "SOL")
VARS = ("HARln", "HARlnJ", "HARlin", "ayer", "EWMAln", "EWMArv")
TR = {1: "ajuste", 2: "seleccion", 3: "SELLADO"}
FIN_CINTA = int(np.datetime64("2026-11-12", "D").astype(np.int64))
D = lambda s: int(np.datetime64(s, "D").astype(np.int64))  # noqa: E731


# ------------------------------------------------------------------ previsiones
def regresores(x):
    n = len(x)
    cs = np.concatenate([[0.0], np.cumsum(x)])
    X = np.full((n, 4), np.nan)
    i = np.arange(30, n)
    X[30:] = np.column_stack([np.ones(len(i)), x[i - 1], (cs[i] - cs[i - 7]) / 7, (cs[i] - cs[i - 30]) / 30])
    return X


def har(x, y, dias, min_ent=365, suelo=False):
    """HAR expansivo: regresores de x (ayer, media 7, media 30), objetivo y; reentreno al cambiar de mes; >= min_ent
    filas. Devuelve prevision y s2 (media de residuos^2 del entrenamiento). suelo: trunca al minimo de y entrenado."""
    n = len(y)
    X = regresores(x)
    meses = mes_de_dia(dias)
    f = np.full(n, np.nan)
    s2 = np.full(n, np.nan)
    beta = None
    mes = None
    for i in range(30 + min_ent, n):
        if meses[i] != mes:
            A, b = X[30:i], y[30:i]
            beta = np.linalg.lstsq(A, b, rcond=None)[0]
            v = float(np.mean((b - A @ beta) ** 2))
            piso = float(b.min())
            mes = meses[i]
        f[i] = X[i] @ beta
        if suelo and f[i] < piso:
            f[i] = piso
        s2[i] = v
    return f, s2


def ewma(x, lam):
    out = np.empty(len(x))
    e = x[0]
    for i in range(len(x)):
        out[i] = e
        e = lam * e + (1 - lam) * x[i]
    return out


def variantes(rv, dias, xln=None):
    """Las 6 previsiones de VARIANZA del preregistro para la serie rv (dias validos consecutivos de la serie)."""
    L = np.log(rv)
    fl, s2 = har(L if xln is None else xln, L, dias)
    flin, _ = har(rv, rv, dias, suelo=True)
    ok = ~np.isnan(fl)
    P = {"HARln": np.exp(fl), "HARlnJ": np.exp(fl + s2 / 2), "HARlin": flin,
         "ayer": np.concatenate([[np.nan], rv[:-1]]), "EWMAln": np.exp(ewma(L, 0.9)), "EWMArv": ewma(rv, 0.94)}
    for k in P:
        P[k] = np.where(ok, P[k], np.nan)
    return P, s2


def perdidas(rv, f):
    x = rv / f
    return {"q": x - np.log(x) - 1, "ea": np.abs(rv - f), "x": x, "al": np.abs(np.log(x)), "f": f, "rv": rv}


# ------------------------------------------------------------------ remuestreo
def boot(M, bloques, fn, nulo=0.0):
    """M: (n, k) columnas por dia; fn(medias[..., k]) -> escalar por replica. Bloques enteros con reemplazo."""
    M = np.asarray(M, dtype=float)
    if M.ndim == 1:
        M = M[:, None]
    _, inv = np.unique(bloques, return_inverse=True)
    B = inv.max() + 1
    S = np.zeros((B, M.shape[1]))
    np.add.at(S, inv, M)
    c = np.bincount(inv).astype(float)
    idx = np.random.default_rng(SEM).integers(0, B, (NB, B))
    reps = fn(S[idx].sum(axis=1) / c[idx].sum(axis=1)[:, None])
    base = float(fn(M.mean(axis=0)[None, :])[0])
    lo, hi = ic95(reps)
    return base, float(lo), float(hi), float(p_bilateral(reps, nulo)), len(M), B


FILAS = []


def anota(fam, hip, var, muestra, r, estad, esperado, prereg="SI", nota="", decide=True):
    base, lo, hi, p, n, B = r
    FILAS.append(dict(familia=fam, hipotesis=hip, variante=var, muestra=muestra, n_efectivo=f"{n} dias / {B} bloques",
                      estadistico=estad, valor=base, lo=lo, hi=hi, p=p, esperado=esperado, prereg=prereg, nota=nota,
                      decide=decide))


dif = lambda m: m[:, 0] - m[:, 1]  # noqa: E731
med = lambda m: m[:, 0]  # noqa: E731

# ------------------------------------------------------------------ carga
bv, cin, byb = {}, {}, {}
for s in SIMS:
    z = np.load(PRIV + f"bv_{s}.npz")
    bv[s] = {k: z[k] for k in z.files}
    for bolsa, dst in (("binance", cin), ("bybit", byb)):
        p = PRIV + f"cinta_{bolsa}_{s}.npz"
        if os.path.exists(p):
            z = np.load(p)
            dst[s] = {k: z[k] for k in z.files}
            for k in ("rv5A", "rv5B", "rv1A", "rv1B"):
                dst[s][k] = np.where(dst[s][k] > 0, dst[s][k], np.nan)   # RV = 0 (dia entero arrastrado) no es un dato

T = ["# M1 · tablas agregadas (generadas por scripts/02_mide.py)\n"]
out = lambda *a: T.append(" ".join(str(x) for x in a))  # noqa: E731

# ------------------------------------------------------------------ F1-F3: cadena BV (la de #33)
CAD = {}
resumen_sel = {v: [] for v in VARS}
sesgo_sel = {v: [] for v in VARS}
out("## T1 · BV (RV5 de #33): por activo, periodo y variante\n")
out("EAvar en unidades de 1e-4 (varianza diaria). sesgo = media(RV/f); S/S = suma(RV)/suma(f). 2025 mezcla seleccion y sellado; 2026 y SELLADO = ya mirado por #33/#34a.\n")
out("| activo | periodo | N | variante | QLIKE | EAvar | sesgo | S/S | MAE ln |")
out("|---|---|---|---|---|---|---|---|---|")
for s in SIMS:
    ok = ~np.isnan(bv[s]["rv5"])
    dias, rv = bv[s]["dia"][ok], bv[s]["rv5"][ok]
    P, s2 = variantes(rv, dias)
    ev = ~np.isnan(P["HARln"])
    # cotejo con comun/har_*.tsv
    h = np.genfromtxt(COMUN + f"har_{s}USDT.tsv", delimiter="\t", names=True, usecols=(0, 5, 8))
    assert np.array_equal(h["dia"].astype(np.int64), dias)
    c1 = np.nanmax(np.abs(np.log(P["HARln"]) - h["f_har"]))
    c2 = np.nanmax(np.abs(s2 - h["s2_resid"]))
    print(f"cotejo {s}: max|f_har mio - tsv| {c1:.1e}  max|s2 - tsv| {c2:.1e}  dias con prevision {int(ev.sum())}")
    Ls = {v: perdidas(rv, P[v]) for v in VARS}
    tramo, mes = tramo_de_dia(dias), mes_de_dia(dias)
    ano = dias.astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    CAD[s] = dict(dias=dias, rv=rv, P=P, L=Ls, ev=ev, tramo=tramo, mes=mes)
    np.savetxt(PRIV + f"detalle_bv_{s}.tsv", np.column_stack([dias, rv] + [P[v] for v in VARS]), delimiter="\t",
               header="dia\trv5\t" + "\t".join(VARS), comments="", fmt="%.10g")
    periodos = [(TR[k], ev & (tramo == k)) for k in (1, 2, 3)] + [(str(a), ev & (ano == a)) for a in range(2021, 2027)]
    for nom, m in periodos:
        if m.sum() == 0:
            continue
        for v in VARS:
            l = Ls[v]
            out(f"| {s} | {nom} | {int(m.sum())} | {v} | {l['q'][m].mean():.4f} | {1e4 * l['ea'][m].mean():.3f} | "
                f"{l['x'][m].mean():.3f} | {rv[m].sum() / P[v][m].sum():.3f} | {l['al'][m].mean():.4f} |")
        if nom in TR.values():
            print(f"{s} {nom:9s} N={int(m.sum())} QLIKE " + " ".join(f"{v}={Ls[v]['q'][m].mean():.4f}" for v in VARS))
            print(f"{'':14s} sesgo " + " ".join(f"{v}={Ls[v]['x'][m].mean():.3f}" for v in VARS)
                  + " | EAvar1e4 " + " ".join(f"{1e4 * Ls[v]['ea'][m].mean():.2f}" for v in VARS))
    # F1
    for k in (1, 2, 3):
        m = ev & (tramo == k)
        for met, nm in (("q", "QLIKE"), ("ea", "EAvar")):
            for ctl in ("ayer", "EWMAln"):
                r = boot(np.column_stack([Ls["HARln"][met][m], Ls[ctl][met][m]]), mes[m], dif)
                anota("F1", f"HARln gana a {ctl} en {nm}", f"{s} HARln-{ctl}", TR[k], r, f"dif media {nm}", "-",
                      decide=(k != 3), nota="sellado ya mirado por #33/#34a: descriptivo" if k == 3 else "")
    # F2 (seleccion)
    m = ev & (tramo == 2)
    for a, b in (("HARlnJ", "HARln"), ("HARlin", "HARlnJ"), ("EWMArv", "HARlnJ")):
        r = boot(np.column_stack([Ls[a]["q"][m], Ls[b]["q"][m]]), mes[m], dif)
        anota("F2", f"{a} frente a {b} en QLIKE", f"{s} {a}-{b}", "seleccion", r, "dif media QLIKE", "0")
    for v in VARS:
        resumen_sel[v].append(Ls[v]["q"][m].mean())
        sesgo_sel[v].append(abs(Ls[v]["x"][m].mean() - 1))
    # F3 (sellado, una vez)
    m = ev & (tramo == 3)
    r = boot(Ls["HARln"]["x"][m], mes[m], lambda q: q[:, 0] - 1)
    anota("F3", "a: sesgo(HARln)-1 > 0", f"{s} HARln", "SELLADO", r, "media(RV/f)-1", "+")
    r = boot(np.column_stack([Ls["HARln"]["x"][m], Ls["HARlnJ"]["x"][m]]), mes[m],
             lambda q: np.abs(q[:, 0] - 1) - np.abs(q[:, 1] - 1))
    anota("F3", "b: Jensen acerca el sesgo a 1", f"{s} HARln vs HARlnJ", "SELLADO", r, "|sesgo V1-1|-|sesgo V2-1|", "+")
    r = boot(np.column_stack([Ls["HARlnJ"]["q"][m], Ls["HARln"]["q"][m]]), mes[m], dif)
    anota("F3", "c: Jensen mejora QLIKE", f"{s} HARlnJ-HARln", "SELLADO", r, "dif media QLIKE", "-")
    for v in VARS:
        r = boot(Ls[v]["x"][m], mes[m], med, nulo=1.0)
        anota("F3", "descriptivo: sesgo en sellado", f"{s} {v}", "SELLADO", r, "media(RV/f)", "", decide=False)
        m2 = ev & (tramo == 2)
        r = boot(Ls[v]["x"][m2], mes[m2], med, nulo=1.0)
        anota("F2", "descriptivo: sesgo en seleccion", f"{s} {v}", "seleccion", r, "media(RV/f)", "", decide=False)

print("F2 regla: QLIKE medio seleccion (3 activos) " + " ".join(f"{v}={np.mean(resumen_sel[v]):.4f}" for v in VARS))
print("          |sesgo-1| medio seleccion        " + " ".join(f"{v}={np.mean(sesgo_sel[v]):.3f}" for v in VARS))
out("\n## T2 · regla de eleccion (seleccion, media de los 3 activos)\n")
out("| variante | QLIKE medio | media de abs(sesgo-1) |\n|---|---|---|")
for v in VARS:
    out(f"| {v} | {np.mean(resumen_sel[v]):.4f} | {np.mean(sesgo_sel[v]):.3f} |")

# ------------------------------------------------------------------ F4: cinta real
out("\n## T3 · cinta real (v2, Binance perpetuo) frente a BV, por activo y ano (dias comunes hasta 2026-11-12)\n")
out("A = hueco estricto; B = arrastre. ln(.) = media diaria del logaritmo del cociente de RV. Dias A no validos = n<250 retornos de 5 min.\n")
out("| activo | ano | dias cinta | dias A no validos | min sin operaciones/dia (dias A validos) | ln(RV5 A/BV) | max abs | ln(RV5 B/BV) | ln(RV1 A/RV1 BV) | ln(RV1 BV/RV5 BV) |")
out("|---|---|---|---|---|---|---|---|---|---|")
for s in SIMS:
    c, b = cin[s], bv[s]
    ib = {d: i for i, d in enumerate(b["dia"])}
    com = np.array([d in ib for d in c["dia"]])
    j = np.array([ib[d] for d in c["dia"][com]])
    dc = c["dia"][com]
    A, Bq, A1 = c["rv5A"][com], c["rv5B"][com], c["rv1A"][com]
    V5, V1 = b["rv5"][j], b["rv1"][j]
    la, lb, l1, l15 = np.log(A / V5), np.log(Bq / V5), np.log(A1 / V1), np.log(V1 / V5)
    ano = dc.astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
    sinop = c["sinop"][com]
    for a in list(range(2020, 2027)) + ["todo"]:
        m = np.ones(len(dc), bool) if a == "todo" else ano == a
        if m.sum() == 0:
            continue
        va = m & ~np.isnan(la)
        out(f"| {s} | {a} | {int(m.sum())} | {int((m & np.isnan(A) & ~np.isnan(V5)).sum())} | {sinop[va].mean():.2f} | "
            f"{np.nanmean(la[m]):+.5f} | {np.nanmax(np.abs(la[m])):.4f} | {np.nanmean(lb[m]):+.5f} | "
            f"{np.nanmean(l1[m]):+.5f} | {np.nanmean(l15[m]):+.4f} |")
    va = ~np.isnan(la)
    r = boot(la[va], mes_de_dia(dc[va]), med)
    anota("F4", "H4a: media ln(RV5 cinta A/RV5 BV) = 0", f"{s}", "todos los tramos hasta 2026-11-12", r, "media ln cociente", "0",
          nota=f"dias con |ln cociente|>0,01: {int((np.abs(la[va]) > 0.01).sum())}; >0,10: {int((np.abs(la[va]) > 0.10).sum())}; "
               f"dias A no validos: {int((np.isnan(A) & ~np.isnan(V5)).sum())}")
    con_h = va & (sinop > 0)
    print(f"cinta {s}: comunes {len(dc)} A validos {int(va.sum())} media ln A/BV {la[va].mean():+.5f} p50|.| {np.median(np.abs(la[va])):.5f} "
          f"p99|.| {np.percentile(np.abs(la[va]), 99):.4f} max {np.abs(la[va]).max():.3f} | dias con min sin op {int(con_h.sum())}: "
          f"media ln {la[con_h].mean():+.5f} | B/BV {np.nanmean(lb):+.5f} | RV1A/RV1BV {np.nanmean(l1):+.5f} | RV1/RV5 BV {np.nanmean(l15):+.4f}")
    # cadena entera con cinta A
    okc = ~np.isnan(c["rv5A"])
    dA, rA = c["dia"][okc], c["rv5A"][okc]
    PA, _ = variantes(rA, dA)
    LA = {v: perdidas(rA, PA[v]) for v in VARS}
    cb = CAD[s]
    ibv = {d: i for i, d in enumerate(cb["dias"])}
    comun = np.array([(d in ibv) for d in dA]) & ~np.isnan(PA["HARln"])
    jb = np.array([ibv[d] for d in dA[comun]])
    comun_idx = np.flatnonzero(comun)
    keep = cb["ev"][jb]
    comun_idx, jb = comun_idx[keep], jb[keep]
    tA, mA = tramo_de_dia(dA[comun_idx]), mes_de_dia(dA[comun_idx])
    for k in (2, 3):
        m = tA == k
        qa = {v: LA[v]["q"][comun_idx][m].mean() for v in VARS}
        qb = {v: cb["L"][v]["q"][jb][m].mean() for v in VARS}
        oa, ob = sorted(VARS, key=qa.get), sorted(VARS, key=qb.get)
        print(f"  orden QLIKE {s} {TR[k]} N={int(m.sum())} cinta: " + ">".join(f"{v}({qa[v]:.4f})" for v in oa))
        print(f"  {'':24s} BV:    " + ">".join(f"{v}({qb[v]:.4f})" for v in ob))
        out(f"\nOrden por QLIKE, {s}, {TR[k]} (N={int(m.sum())}, mismos dias): cinta A: " + " < ".join(f"{v} {qa[v]:.4f}" for v in oa)
            + " · BV: " + " < ".join(f"{v} {qb[v]:.4f}" for v in ob))
    m = tA == 3
    for ctl in ("ayer", "EWMAln"):
        r = boot(np.column_stack([LA["HARlnJ"]["q"][comun_idx][m], LA[ctl]["q"][comun_idx][m]]), mA[m], dif)
        rb = boot(np.column_stack([cb["L"]["HARlnJ"]["q"][jb][m], cb["L"][ctl]["q"][jb][m]]), mA[m], dif)
        anota("F4", f"H4b: con cinta A, HARlnJ gana a {ctl} en QLIKE", f"{s} HARlnJ-{ctl}", "SELLADO hasta 2026-11-12", r,
              "dif media QLIKE", "-", nota=f"con BV en los mismos dias: {rb[0]:+.4f} [{rb[1]:+.4f},{rb[2]:+.4f}]")
    ls = 0.5 * np.log(PA["HARlnJ"][comun_idx] / cb["P"]["HARlnJ"][jb])
    r = boot(ls[m], mA[m], med)
    anota("F4", "H4c: media ln(sigma cinta/sigma BV) = 0", f"{s} HARlnJ", "SELLADO hasta 2026-11-12", r, "media ln cociente de sigma", "0",
          nota=f"p5 {np.percentile(ls[m], 5):+.4f} p95 {np.percentile(ls[m], 95):+.4f} max abs {np.abs(ls[m]).max():.4f}; "
               f"todos los tramos: media {ls.mean():+.5f} max abs {np.abs(ls).max():.4f}")
    print(f"  sigma cinta/BV {s} sellado: media ln {ls[m].mean():+.5f} p5 {np.percentile(ls[m], 5):+.4f} p95 {np.percentile(ls[m], 95):+.4f} "
          f"max|.| {np.abs(ls[m]).max():.4f} (todos: max|.| {np.abs(ls).max():.4f})")
    np.savetxt(PRIV + f"detalle_cinta_{s}.tsv", np.column_stack([dA, rA] + [PA[v] for v in VARS]), delimiter="\t",
               header="dia\trv5A\t" + "\t".join(VARS), comments="", fmt="%.10g")
    # H4d: regresores RV1 de BV
    okb = ~np.isnan(b["rv5"]) & ~np.isnan(b["rv1"])
    d1, r5, r1 = b["dia"][okb], b["rv5"][okb], b["rv1"][okb]
    P5, _ = variantes(r5, d1)
    P1, _ = variantes(r5, d1, xln=np.log(r1))
    e = ~np.isnan(P5["HARln"])
    q5, q1 = perdidas(r5, P5["HARlnJ"])["q"], perdidas(r5, P1["HARlnJ"])["q"]
    t1, m1 = tramo_de_dia(d1), mes_de_dia(d1)
    for k in (2, 3):
        m = e & (t1 == k)
        r = boot(np.column_stack([q1[m], q5[m]]), m1[m], dif)
        anota("F4", "H4d: regresores RV1 (BV) mejoran QLIKE de HARlnJ sobre RV5", f"{s} HARlnJ(x=RV1)-HARlnJ", TR[k], r,
              "dif media QLIKE", "-", decide=(k == 3), nota="" if k == 3 else "seleccion: al lado, no entra en Holm")

# Bybit (descriptivo)
out("\n## T4 · descriptivo: cadena entera con RV5 de Bybit perpetuo (hueco estricto)\n")
out("| activo | tramo | N | QLIKE HARlnJ | QLIKE ayer | QLIKE EWMAln | MAE ln HARln | MAE ln ayer | MAE ln EWMAln | sesgo HARln | sesgo HARlnJ | corr ln RV con BV | media ln(RV bybit/BV) |")
out("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for s in SIMS:
    if s not in byb:
        continue
    c = byb[s]
    ok = ~np.isnan(c["rv5A"])
    dY, rY = c["dia"][ok], c["rv5A"][ok]
    PY, _ = variantes(rY, dY)
    LY = {v: perdidas(rY, PY[v]) for v in VARS}
    eY, tY = ~np.isnan(PY["HARln"]), tramo_de_dia(dY)
    ibv = {d: i for i, d in enumerate(CAD[s]["dias"])}
    for k in (1, 2, 3):
        m = eY & (tY == k)
        if m.sum() == 0:
            continue
        jj = np.array([ibv.get(d, -1) for d in dY[m]])
        g = jj >= 0
        lr = np.log(rY[m][g] / CAD[s]["rv"][jj[g]])
        cc = np.corrcoef(np.log(rY[m][g]), np.log(CAD[s]["rv"][jj[g]]))[0, 1]
        out(f"| {s} | {TR[k]} | {int(m.sum())} | {LY['HARlnJ']['q'][m].mean():.4f} | {LY['ayer']['q'][m].mean():.4f} | {LY['EWMAln']['q'][m].mean():.4f} | "
            f"{LY['HARln']['al'][m].mean():.4f} | {LY['ayer']['al'][m].mean():.4f} | {LY['EWMAln']['al'][m].mean():.4f} | "
            f"{LY['HARln']['x'][m].mean():.3f} | {LY['HARlnJ']['x'][m].mean():.3f} | {cc:.4f} | {lr.mean():+.4f} |")
        if k >= 2:
            r = boot(np.column_stack([LY["HARlnJ"]["q"][m], LY["ayer"]["q"][m]]), mes_de_dia(dY[m]), dif)
            anota("F4", "descriptivo Bybit: HARlnJ-ayer en QLIKE (cadena Bybit)", f"{s}", TR[k] + " hasta 2026-11-12", r, "dif media QLIKE", "",
                  decide=False, nota=f"corr ln RV con BV {cc:.4f}; media ln(RV bybit/BV) {lr.mean():+.4f}")
            print(f"bybit {s} {TR[k]} N={int(m.sum())} QLIKE J/ayer/EWMA {LY['HARlnJ']['q'][m].mean():.4f}/{LY['ayer']['q'][m].mean():.4f}/"
                  f"{LY['EWMAln']['q'][m].mean():.4f} dif J-ayer {r[0]:+.4f} [{r[1]:+.4f},{r[2]:+.4f}] corr {cc:.4f} lnratio {lr.mean():+.4f}")

# ------------------------------------------------------------------ F5: emulacion de #32 (BTC)
b = bv["BTC"]
assert not np.isnan(b["rv5"]).any() and not np.isnan(b["rv15"]).any()
dias = b["dia"]
E = {}
for nom, rvx in (("15", b["rv15"]), ("5", b["rv5"])):
    L = np.log(rvx)
    X = regresores(L)
    fl, _ = har(L, L, dias)
    n = len(L)
    fc = np.full(n, np.nan)
    win = np.full(n, -1)
    i0 = int(np.flatnonzero(dias == D("2021-02-01"))[0])
    k = 0
    while dias[min(i0 + 50 * (k + 1) - 1, n - 1)] <= D("2025-06-30") and i0 + 50 * (k + 1) <= n:
        o = i0 + 50 * k
        ini = o - 68
        for i in range(o, o + 50):
            A, y = X[ini + 30:i], L[ini + 30:i]
            fc[i] = X[i] @ np.linalg.lstsq(A, y, rcond=None)[0]
            win[i] = k
        k += 1
    # periodo de #32: ultimos 118 dias
    f32 = np.full(n, np.nan)
    ini = n - 118
    for i in range(n - 50, n):
        f32[i] = X[i] @ np.linalg.lstsq(X[ini + 30:i], L[ini + 30:i], rcond=None)[0]
    ay = np.concatenate([[np.nan], L[:-1]])
    E[nom] = dict(L=L, corto=np.abs(L - fc), largo=np.abs(L - fl), ayer=np.abs(L - ay), win=win,
                  c32=np.abs(L - f32), nwin=k)
m = E["15"]["win"] >= 0
w = E["15"]["win"][m]
print(f"F5: ventanas {E['15']['nwin']} dias {int(m.sum())} ({np.datetime64(int(dias[m][0]), 'D')}..{np.datetime64(int(dias[m][-1]), 'D')})")
e15, e5 = E["15"], E["5"]
r = boot(np.column_stack([e15["corto"][m], e15["largo"][m]]), w, dif)
anota("F5", "H5a: efecto muestra, d(corto,RV15)-d(largo,RV15) > 0", "BTC", "2021-02-01..2025-06-20", r, "dif de MAE ln (HAR corto - HAR largo)", "+")
r = boot(np.column_stack([e15["corto"][m] - e15["ayer"][m], e5["corto"][m] - e5["ayer"][m]]), w, dif)
anota("F5", "H5b: efecto RV 15 min, d(corto,RV15)-d(corto,RV5) != 0", "BTC", "2021-02-01..2025-06-20", r, "dif de d", "0")
r = boot(np.column_stack([e15["corto"][m], e15["ayer"][m]]), w, dif)
anota("F5", "H5c: d(corto,RV15) != 0", "BTC", "2021-02-01..2025-06-20", r, "d = MAE ln HAR - MAE ln ayer", "0")
out("\n## T5 · emulacion de #32 (BTC, BV): d = MAE ln(HAR) - MAE ln(ayer) por ventana de 50 dias fuera de muestra\n")
out("| celda | d medio [IC95 por ventanas] | DE entre ventanas | p10 | p50 | p90 | % ventanas con d>0 | percentil del +0,020 de #32 | MAE HAR | MAE ayer | d en el periodo de #32 (ultimos 50 d hasta 2026-12-15) |")
out("|---|---|---|---|---|---|---|---|---|---|---|")
for nom, e, cel in (("corto RV15", e15, "corto"), ("largo RV15", e15, "largo"), ("corto RV5", e5, "corto"), ("largo RV5", e5, "largo")):
    r = boot(np.column_stack([e[cel][m], e["ayer"][m]]), w, dif)
    dv = np.array([(e[cel][m][w == k] - e["ayer"][m][w == k]).mean() for k in range(e["nwin"])])
    u = slice(len(dias) - 50, len(dias))
    c32 = (e["c32"][u] if cel == "corto" else e["largo"][u]).mean() - e["ayer"][u].mean()
    pos = 100 * (dv < 0.020).mean()
    txt = (f"| {nom} | {r[0]:+.4f} [{r[1]:+.4f},{r[2]:+.4f}] | {dv.std(ddof=1):.4f} | {np.percentile(dv, 10):+.4f} | {np.median(dv):+.4f} | "
           f"{np.percentile(dv, 90):+.4f} | {100 * (dv > 0).mean():.0f} | {pos:.0f} | {e[cel][m].mean():.4f} | {e['ayer'][m].mean():.4f} | {c32:+.4f} |")
    out(txt)
    print("F5", txt)
    if nom not in ("corto RV15",):
        anota("F5", f"descriptivo: d({nom})", "BTC", "2021-02-01..2025-06-20", r, "d = MAE ln HAR - MAE ln ayer", "", decide=False,
              nota=f"DE entre ventanas {dv.std(ddof=1):.4f}; % ventanas d>0 {100 * (dv > 0).mean():.0f}; percentil del +0,020: {pos:.0f}")
    else:
        FILAS[-1]["nota"] = f"DE entre ventanas {dv.std(ddof=1):.4f}; % ventanas d>0 {100 * (dv > 0).mean():.0f}; percentil del +0,020: {pos:.0f}; periodo #32 emulado d={c32:+.4f}"
u = slice(len(dias) - 50, len(dias))
print(f"F5 periodo #32 emulado (RV15, ultimos 50 d): MAE HAR corto {e15['c32'][u].mean():.4f} ayer {e15['ayer'][u].mean():.4f} HAR largo {e15['largo'][u].mean():.4f}")
out(f"\nPeriodo de #32 emulado con BV (RV15, 50 dias hasta 2026-12-15; ya mirado): MAE ln HAR corto {e15['c32'][u].mean():.4f}, ayer {e15['ayer'][u].mean():.4f}, HAR largo {e15['largo'][u].mean():.4f} (#32 publico 0,786 / 0,766).")

# ------------------------------------------------------------------ Holm y salida
for fam in sorted({f["familia"] for f in FILAS}):
    g = [f for f in FILAS if f["familia"] == fam and f["decide"]]
    ph = holm([f["p"] for f in g])
    for f, q in zip(g, ph):
        f["ph"] = float(q)
        sig = q < 0.05
        if f["esperado"] == "-":
            f["dec"] = "PASA" if sig and f["valor"] < 0 else ("CONTRARIA" if sig else "NO PASA")
        elif f["esperado"] == "+":
            f["dec"] = "PASA" if sig and f["valor"] > 0 else ("CONTRARIA" if sig else "NO PASA")
        else:
            f["dec"] = "RECHAZA H0" if sig else "NO RECHAZA H0"
    print(f"{fam}: pruebas en Holm {len(g)}; " + ", ".join(f"{k}={sum(1 for f in g if f['dec'] == k)}" for k in sorted({f['dec'] for f in g})))
DESC = [("HAR con saltos / semivarianzas", "no medida"), ("HAR-Q", "no medida"), ("HAR por minimos cuadrados ponderados", "no medida"),
        ("GARCH realizado", "no medida"), ("rejilla de lambdas de EWMA", "no medida: solo 0,9 (ln) y 0,94 (RV)"),
        ("horizontes > 1 dia", "pertenece a M2"), ("kernels realizados / subsampling de RV1", "no medida"),
        ("DVOL como regresor", "EXCLUIDA por R6")]
with open(os.path.join(M1, "HIPOTESIS.tsv"), "w", encoding="utf-8") as fh:
    fh.write("id\tmodulo\tfamilia\thipotesis\tvariante\tmuestra\tn_efectivo\testadistico\tvalor\tic95_inf\tic95_sup\tp_bruta\tp_holm\tdecision\tpreregistrada\tnota\n")
    for i, f in enumerate(FILAS, 1):
        ph = f"{f['ph']:.4g}" if f["decide"] else ""
        dec = f["dec"] if f["decide"] else "DESCRIPTIVO (no decide)"
        fh.write(f"M1-{i:03d}\tm1\t{f['familia']}\t{f['hipotesis']}\t{f['variante']}\t{f['muestra']}\t{f['n_efectivo']}\t{f['estadistico']}\t"
                 f"{f['valor']:.6g}\t{f['lo']:.6g}\t{f['hi']:.6g}\t{f['p']:.4g}\t{ph}\t{dec}\t{f['prereg']}\t{f['nota']}\n")
    for j, (h, nota) in enumerate(DESC, len(FILAS) + 1):
        fh.write(f"M1-{j:03d}\tm1\tdescartadas\t{h}\t-\t-\t0\t-\t\t\t\t\t\tDESCARTADA sin medir\tSI\t{nota}\n")
with open(os.path.join(M1, "tablas.md"), "w", encoding="utf-8") as fh:
    fh.write("\n".join(T) + "\n")
# resumen corto de las pruebas
for f in FILAS:
    if f["decide"] or f["familia"] in ("F1",):
        print(f"{f['familia']} {f['variante']:26s} {f['muestra'][:9]:9s} {f['estadistico'][:22]:22s} {f['valor']:+.5f} [{f['lo']:+.5f},{f['hi']:+.5f}] "
              f"p={f['p']:.4f} ph={f.get('ph', float('nan')):.4f} {f.get('dec', 'desc')} | {f['hipotesis'][:34]}")
