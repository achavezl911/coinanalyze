"""Familias C (estacionalidad de calendario) y D (regimen T32) sobre las velas oficiales de 1 min del perpetuo
de Binance. Preregistro: ../preregistro.md
uso: mide_cd.py --fase desarrollo|sellado
desarrollo: datos cortados en 2025-07-01. sellado: evalua SOLO ventanas que empiezan >= 2025-07-01 (una corrida);
lee de la fase de desarrollo las horas h_max/h_min y los perfiles (tablas/CD_estado_desarrollo.json)."""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib_mt32 import (PUB, SIMBOLOS, T0, T_SEL, T_SELLADO, TRAMO_NOMBRE, Pruebas, boot, cierre_cubo, escribe_tsv,
                      mes_de_t, sumas_por_bloque, tramo_de_t)

fase = sys.argv[sys.argv.index("--fase") + 1]
assert fase in ("desarrollo", "sellado")
TRAMOS = [1, 2, 12] if fase == "desarrollo" else [3]
PRINCIPAL = 12 if fase == "desarrollo" else 3
sal = f"{PUB}/tablas"
P = Pruebas()
desc_c, desc_d, trans, resumen = [], [], [], []
estado = {}
estado_dev = json.load(open(f"{sal}/CD_estado_desarrollo.json")) if fase == "sellado" else None
DIAS = ["lun", "mar", "mie", "jue", "vie", "sab", "dom"]


def en_tramo(tr, k):
    return (tr == 1) | (tr == 2) if k == 12 else tr == k


def suma_adelante(cs, i, H):
    """suma de los H elementos i..i+H-1 dada la acumulada cs (cs[0]=0); NaN si se sale."""
    out = np.full(len(i), np.nan)
    ok = i + H <= len(cs) - 1
    out[ok] = cs[i[ok] + H] - cs[i[ok]]
    return out


def suma_atras(cs, i, H):
    out = np.full(len(i), np.nan)
    ok = i - H >= 0
    out[ok] = cs[i[ok]] - cs[i[ok] - H]
    return out


def qlike(y, f):
    x = y / f
    return x - np.log(x) - 1.0


for sim in SIMBOLOS:
    z = np.load(f"/datos/investigacion/fable-1216/comun/k1m_{sim}USDT.npz")
    t, o, c = z["t"].astype(np.int64), z["o"].astype(float), z["c"].astype(float)
    fin = T_SELLADO if fase == "desarrollo" else int(t[-1]) + 60
    fin -= (fin - T0) % 3600
    m = (t >= T0) & (t < fin)
    t, o, c = t[m], o[m], c[m]
    nm = (fin - T0) // 60
    O, C = np.full(nm, np.nan), np.full(nm, np.nan)
    O[(t - T0) // 60], C[(t - T0) // 60] = o, c
    nh = nm // 60
    th = T0 + 3600 * np.arange(nh, dtype=np.int64)
    c5 = cierre_cubo(C, 5)
    r5 = np.concatenate([[np.nan], np.diff(np.log(c5))])
    okr = np.isfinite(r5)
    q1 = np.where(okr, r5 * r5, 0).reshape(nh, 12).sum(1)      # suma de r^2 por hora
    m1 = okr.reshape(nh, 12).sum(1)                              # retornos presentes por hora
    cq, cm = np.concatenate([[0], np.cumsum(q1)]), np.concatenate([[0], np.cumsum(m1)])
    Ph = O[::60]                                                 # precio en la hora t = apertura del minuto t
    ih = np.arange(nh)
    hora, dow, tr, mes = ih % 24, ((ih // 24) + 2) % 7, tramo_de_t(th), mes_de_t(th)

    def rv_adelante(H):
        q, n = suma_adelante(cq, ih, H), suma_adelante(cm, ih, H)
        with np.errstate(all="ignore"):
            return np.where(n >= 0.9 * 12 * H, q * 12 * H / n, np.nan)

    def rv_atras(H):
        q, n = suma_atras(cq, ih, H), suma_atras(cm, ih, H)
        with np.errstate(all="ignore"):
            return np.where(n >= 0.9 * 12 * H, q * 12 * H / n, np.nan)

    def ret_adelante(H):
        out = np.full(nh, np.nan)
        out[: nh - H] = np.log(Ph[H:] / Ph[:-H])
        return out

    RVF = {H: rv_adelante(H) for H in (1, 4, 12, 24)}
    RET = {H: ret_adelante(H) for H in (4, 12, 24)}
    RV24, RV72 = rv_atras(24), rv_atras(72)
    for H in RVF:
        RVF[H][RVF[H] <= 0] = np.nan
    RV24[RV24 <= 0] = np.nan

    # ---------------- regimen (D): percentil de RV24 frente a las 2.160 horas previas, y tendencia
    PCT = np.full(nh, np.nan)
    W = 2160
    from numpy.lib.stride_tricks import sliding_window_view
    vent = sliding_window_view(RV24, W)                          # vent[j] = RV24[j..j+W-1]; para t = j+W
    for a in range(0, nh - W, 4000):
        b = min(a + 4000, nh - W)
        v = vent[a:b]
        act = RV24[a + W:b + W]
        pres = np.isfinite(v).sum(1)
        with np.errstate(invalid="ignore"):
            men = (v <= act[:, None]).sum(1)
        PCT[a + W:b + W] = np.where((pres >= 0.8 * W) & np.isfinite(act), men / np.maximum(pres, 1), np.nan)
    VOL = np.where(np.isfinite(PCT), np.where(PCT < 1 / 3, 0, np.where(PCT >= 2 / 3, 2, 1)), -1).astype(int)
    TEN = {}
    for N, rvn in ((24, RV24), (72, RV72)):
        zN = np.full(nh, np.nan)
        with np.errstate(all="ignore"):
            zN[N:] = np.log(Ph[N:] / Ph[:-N]) / np.sqrt(rvn[N:])
        TEN[N] = np.where(np.isfinite(zN), np.where(zN < -1, 0, np.where(zN > 1, 2, 1)), -1).astype(int)

    # ---------------- C1 y C2
    for tipo, celda, nc in (("hora", hora, 24), ("dia", dow, 7)):
        for H in (1, 4, 12, 24):
            if tipo == "dia" and H == 1:
                continue
            base_ok = np.ones(nh, dtype=bool) if tipo == "hora" else (hora % H == 0)
            for var, X, fam in (("ret", RET.get(H), "C1"), ("rv", RVF[H], "C2")):
                if X is None:
                    continue
                ok0 = base_ok & np.isfinite(X)
                for k in TRAMOS:
                    ok = ok0 & en_tramo(tr, k)
                    if ok.sum() < 200:
                        continue
                    x, ce = X[ok], celda[ok]
                    cols = np.zeros((len(x), 2 * nc + 2))
                    cols[np.arange(len(x)), ce] = x
                    cols[np.arange(len(x)), nc + ce] = 1
                    cols[:, 2 * nc], cols[:, 2 * nc + 1] = x, 1
                    _, S = sumas_por_bloque(mes[ok], cols)
                    if var == "ret":
                        f = lambda T, nc=nc: 1e4 * (T[..., :nc] / T[..., nc:2 * nc] - (T[..., 2 * nc] / T[..., 2 * nc + 1])[..., None])
                    else:
                        f = lambda T, nc=nc: np.log((T[..., :nc] / T[..., nc:2 * nc]) / (T[..., 2 * nc] / T[..., 2 * nc + 1])[..., None])
                    r = boot(S, f)
                    nce = np.bincount(ce, minlength=nc)
                    absm = None
                    if var == "ret":
                        absm = 1e4 * np.bincount(ce, weights=np.abs(x), minlength=nc) / nce
                    for j in range(nc):
                        et = f"{j:02d}h" if tipo == "hora" else DIAS[j]
                        desc_c.append({"simbolo": sim, "celda": tipo, "valor_celda": et, "H": H, "variable": var, "muestra": TRAMO_NOMBRE[k],
                                       "n": int(nce[j]), "valor": r["valor"][j], "inf": r["inf"][j], "sup": r["sup"][j], "p": r["p"][j],
                                       "media_abs_ret_pb": absm[j] if absm is not None else float("nan")})
                        if k == PRINCIPAL:
                            P.pon(f"{fam}-{sim}-{tipo}-{et}-H{H}", fam,
                                  "direccion: media de ret de la celda = media global" if fam == "C1" else "magnitud: RV media de la celda = RV media global",
                                  f"{sim} {tipo}={et} H={H}h", TRAMO_NOMBRE[k], nce[j], r["B"],
                                  "dif de medias (pb)" if fam == "C1" else "ln(RV celda/RV global)", r, j)
                    if var == "rv" and tipo == "hora":
                        estado[f"perfil-{sim}-H{H}-{TRAMO_NOMBRE[k]}"] = [float(v) for v in r["valor"]]
                        if H in (1, 4):
                            # cociente max/min: en muestra, y fuera de muestra con horas fijadas antes
                            hmax, hmin = int(np.argmax(r["valor"])), int(np.argmin(r["valor"]))
                            estado[f"horas-{sim}-H{H}-{TRAMO_NOMBRE[k]}"] = [hmax, hmin]
                            fc = lambda T, a, b, nc=nc: (T[..., a] / T[..., nc + a]) / (T[..., b] / T[..., nc + b])
                            rr = boot(S, lambda T: fc(T, hmax, hmin))
                            resumen.append({"simbolo": sim, "H": H, "muestra": TRAMO_NOMBRE[k], "horas_de": "la misma muestra (sesgo al alza)",
                                            "h_max": hmax, "h_min": hmin, "cociente_rv": rr["valor"][0], "inf": rr["inf"][0], "sup": rr["sup"][0]})
                            previo = None
                            if k == 2:
                                previo = ("ajuste", estado[f"horas-{sim}-H{H}-ajuste"])
                            if k == 3:
                                previo = ("DESARROLLO", estado_dev[f"horas-{sim}-H{H}-DESARROLLO"])
                            if previo:
                                a, b = previo[1]
                                rr = boot(S, lambda T: fc(T, a, b))
                                resumen.append({"simbolo": sim, "H": H, "muestra": TRAMO_NOMBRE[k], "horas_de": previo[0] + " (fuera de muestra)",
                                                "h_max": a, "h_min": b, "cociente_rv": rr["valor"][0], "inf": rr["inf"][0], "sup": rr["sup"][0]})

    # ---------------- C3: calibracion de la sigma base por hora / tercil de volatilidad
    if fase == "desarrollo":
        ent_tr, pru_tr, t_pru, nom = (tr == 1), (tr == 2), T_SEL, "seleccion (entrena en ajuste)"
    else:
        ent_tr, pru_tr, t_pru, nom = (tr <= 2), (tr == 3), T_SELLADO, "SELLADO (entrena en ajuste+seleccion)"
    for H in (4, 12, 24):
        y, base = RVF[H], RV24 * H / 24
        ok = np.isfinite(y) & np.isfinite(base) & (VOL >= 0)
        ent = ok & ent_tr & (th + 3600 * H <= t_pru)
        pru = ok & pru_tr
        g0 = y[ent].sum() / base[ent].sum()
        q0 = qlike(y[pru], g0 * base[pru])
        for var, cel, ncel in (("V1 hora", hora, 24), ("V3 tercil vol", VOL, 3), ("V4 hora x tercil", hora * 3 + VOL, 72)):
            sy = np.bincount(cel[ent], weights=y[ent], minlength=ncel)
            sb = np.bincount(cel[ent], weights=base[ent], minlength=ncel)
            g = sy / sb
            q = qlike(y[pru], g[cel[pru]] * base[pru])
            _, S = sumas_por_bloque(mes[pru], np.column_stack([q0 - q, np.ones(pru.sum()), q0]))
            r = boot(S, lambda T: np.stack([T[..., 0] / T[..., 1], T[..., 0] / T[..., 2]], axis=-1))
            prin = var.startswith("V1") and H == 4
            P.pon(f"C3-{sim}-{var.split()[0]}-H{H}", "C3" if prin else "C3-sec", "la calibracion por celda reduce el QLIKE de la sigma base (RV 24 h previas)",
                  f"{sim} {var} H={H}h", nom, pru.sum(), r["B"], "mejora de QLIKE (base - variante)", r, 0, en_holm="SI",
                  nota=f"QLIKE base={q0.mean():.4f}; mejora relativa={100 * r['valor'][1]:.2f}% [{100 * r['inf'][1]:.2f};{100 * r['sup'][1]:.2f}]; g min={g.min():.3f} max={g.max():.3f}; n_ent={int(ent.sum())}")

    # ---------------- D1: persistencia a 24 h
    for nombre_e, E, etiquetas in (("volatilidad", VOL, ["BAJO", "MEDIO", "ALTO"]), ("tendencia24", TEN[24], ["BAJA", "LATERAL", "ALZA"])):
        E24 = np.full(nh, -1)
        E24[:-24] = E[24:]
        for k in TRAMOS:
            ok = (E >= 0) & (E24 >= 0) & en_tramo(tr, k)
            if ok.sum() < 200:
                continue
            e, e2 = E[ok], E24[ok]
            cols = np.zeros((len(e), 7))
            cols[np.arange(len(e)), e] = 1
            cols[np.arange(len(e)), 3 + e] = (e == e2)
            cols[:, 6] = 1
            _, S = sumas_por_bloque(mes[ok], cols)
            r = boot(S, lambda T: T[..., 3:6] / T[..., 0:3] - T[..., 0:3] / T[..., 6:7])
            M = np.zeros((3, 3))
            np.add.at(M, (e, e2), 1)
            # duracion media de rachas horarias (dentro del tramo, sobre horas validas consecutivas)
            idx = np.flatnonzero(ok)
            corte = np.concatenate([[True], (np.diff(idx) != 1) | (e[1:] != e[:-1])])
            ini = np.flatnonzero(corte)
            largo = np.diff(np.concatenate([ini, [len(e)]]))
            est_r = e[ini]
            for j in range(3):
                trans.append({"simbolo": sim, "regimen": nombre_e, "estado": etiquetas[j], "muestra": TRAMO_NOMBRE[k], "n_horas": int(M[j].sum()),
                              "frecuencia": M[j].sum() / M.sum(), **{f"p_a_{etiquetas[i]}_24h": M[j, i] / M[j].sum() for i in range(3)},
                              "exceso_permanencia": r["valor"][j], "inf": r["inf"][j], "sup": r["sup"][j],
                              "racha_media_h": float(largo[est_r == j].mean()) if (est_r == j).any() else float("nan")})
                if k == PRINCIPAL:
                    P.pon(f"D1-{sim}-{nombre_e}-{etiquetas[j]}", "D1", "P(mismo estado a 24 h | estado) = frecuencia incondicional",
                          f"{sim} {nombre_e} {etiquetas[j]}", TRAMO_NOMBRE[k], M[j].sum(), r["B"], "exceso de permanencia a 24 h", r, j)

    # ---------------- D2: magnitud posterior por regimen
    for H in (4, 12, 24):
        y, base = RVF[H], RV24 * H / 24
        for k in TRAMOS:
            ok = np.isfinite(y) & np.isfinite(base) & (VOL >= 0) & (TEN[24] >= 0) & en_tramo(tr, k)
            if ok.sum() < 200:
                continue
            v, te, yy, bb = VOL[ok], TEN[24][ok], y[ok], base[ok]
            mk = [v == 2, v == 0, te != 1, te == 1]
            cols = []
            for msk in mk:
                cols += [np.where(msk, yy, 0), np.where(msk, bb, 0), msk.astype(float)]
            _, S = sumas_por_bloque(mes[ok], np.column_stack(cols))

            def f(T):
                la = np.log((T[..., 0] / T[..., 2]) / (T[..., 3] / T[..., 5]))
                sa, sbj = np.log(T[..., 0] / T[..., 1]), np.log(T[..., 3] / T[..., 4])
                dt = np.log(T[..., 6] / T[..., 7]) - np.log(T[..., 9] / T[..., 10])
                return np.stack([la, sa, sbj, dt], axis=-1)
            r = boot(S, f)
            nombres = ["ln(RV post ALTO/RV post BAJO)", "ln(RV post/base) en ALTO", "ln(RV post/base) en BAJO", "ln(RV post/base) |Z24|>1 menos LATERAL"]
            ns = [mk[0].sum() + mk[1].sum(), mk[0].sum(), mk[1].sum(), len(yy)]
            for j in range(4):
                desc_d.append({"simbolo": sim, "familia": "D2", "H": H, "N": 24, "estadistico": nombres[j], "muestra": TRAMO_NOMBRE[k], "n": int(ns[j]),
                               "valor": r["valor"][j], "inf": r["inf"][j], "sup": r["sup"][j], "p": r["p"][j]})
                if k == PRINCIPAL:
                    P.pon(f"D2-{sim}-H{H}-e{j + 1}", "D2", "magnitud posterior por regimen: estadistico = 0", f"{sim} H={H}h {nombres[j]}",
                          TRAMO_NOMBRE[k], ns[j], r["B"], nombres[j], r, j)

    # ---------------- D3: direccion posterior por tendencia (descriptor)
    for H in (4, 12, 24):
        for N in (24, 72):
            for k in TRAMOS:
                ok = np.isfinite(RET[H]) & (TEN[N] >= 0) & en_tramo(tr, k)
                if ok.sum() < 200:
                    continue
                te, x = TEN[N][ok], RET[H][ok]
                cols = np.column_stack([np.where(te == 2, x, 0), te == 2, np.where(te == 0, x, 0), te == 0, x, np.ones(len(x))]).astype(float)
                _, S = sumas_por_bloque(mes[ok], cols)

                def f(T):
                    al, ba, to = T[..., 0] / T[..., 1], T[..., 2] / T[..., 3], T[..., 4] / T[..., 5]
                    return 1e4 * np.stack([al - to, ba - to, al - ba], axis=-1)
                r = boot(S, f)
                nombres = ["ret post en ALZA menos global (pb)", "ret post en BAJA menos global (pb)", "ret post ALZA menos BAJA (pb)"]
                ns = [(te == 2).sum(), (te == 0).sum(), (te != 1).sum()]
                for j in range(3):
                    desc_d.append({"simbolo": sim, "familia": "D3", "H": H, "N": N, "estadistico": nombres[j], "muestra": TRAMO_NOMBRE[k], "n": int(ns[j]),
                                   "valor": r["valor"][j], "inf": r["inf"][j], "sup": r["sup"][j], "p": r["p"][j]})
                    if k == PRINCIPAL:
                        P.pon(f"D3-{sim}-H{H}-N{N}-e{j + 1}", "D3", "direccion posterior por tendencia (descriptor): estadistico = 0",
                              f"{sim} H={H}h N={N} {nombres[j]}", TRAMO_NOMBRE[k], ns[j], r["B"], nombres[j], r, j)
    print("hecho", sim, "horas", nh, "hasta", np.datetime64(int(th[-1]), "s"), flush=True)

# estabilidad del perfil horario entre tramos
ref = dict(estado_dev or {})
ref.update(estado)
for sim in SIMBOLOS:
    for H in (1, 4):
        nombres = [n for n in ("ajuste", "seleccion", "DESARROLLO", "SELLADO") if f"perfil-{sim}-H{H}-{n}" in ref]
        for i, a in enumerate(nombres):
            for b in nombres[i + 1:]:
                if {a, b} in ({"ajuste", "DESARROLLO"}, {"seleccion", "DESARROLLO"}):
                    continue
                if fase == "sellado" and "SELLADO" not in (a, b):
                    continue
                cc = float(np.corrcoef(ref[f"perfil-{sim}-H{H}-{a}"], ref[f"perfil-{sim}-H{H}-{b}"])[0, 1])
                resumen.append({"simbolo": sim, "H": H, "muestra": f"{a} vs {b}", "horas_de": "correlacion del perfil horario (24 valores)",
                                "h_max": "", "h_min": "", "cociente_rv": cc, "inf": float("nan"), "sup": float("nan")})

json.dump(estado, open(f"{sal}/CD_estado_{fase}.json", "w"))
escribe_tsv(f"{sal}/C_celdas_{fase}.tsv", desc_c)
escribe_tsv(f"{sal}/C_resumen_perfil_{fase}.tsv", resumen)
escribe_tsv(f"{sal}/D_transiciones_{fase}.tsv", trans)
escribe_tsv(f"{sal}/D_posterior_{fase}.tsv", desc_d)
P.escribe(f"{sal}/pruebas_CD_{fase}.tsv")
print("pruebas", len(P.filas))
for f in resumen:
    print("PERFIL", f["simbolo"], f["H"], f["muestra"], "|", f["horas_de"][:28], f["h_max"], f["h_min"], round(f["cociente_rv"], 3), round(f["inf"], 3), round(f["sup"], 3))
for f in P.filas:
    if f["familia"] in ("C3", "C3-sec"):
        print("C3", f["variante"], f["n_efectivo"], round(f["valor"], 5), round(f["ic95_inf"], 5), round(f["ic95_sup"], 5), f["nota"].split(";")[1])
