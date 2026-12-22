"""Banco T54-Q1..Q5. Cada pregunta deja su fila principal en resultados/q54_familia.tsv y sus tablas aparte."""
import datetime as dt

import numpy as np
from eventos_lib import (
    EV,
    Precio,
    controles,
    funding_entre,
    idx_a_ny,
    ny_a_idx,
    otros_en,
    pagos_funding,
)
from lib import (
    CAB_FAMILIA,
    SALIDA,
    SIMBOLOS,
    N,
    acumula,
    boot_fun,
    boot_media,
    dif_cola,
    dif_medias,
    escribe,
    familia,
    mes,
    movil,
    muestra,
    precio_antes,
    suma,
    tercil_previo,
)

ESTADOS = ("calma", "medio", "movido")
AMBAS = ("ajuste", "seleccion")


class Datos(Precio):
    def __init__(self, s):
        super().__init__(s, "pv", "pc", "sv", "sc", "sp", "oi")
        z = self.z
        self.fp = acumula(2.0 * z["pc"] - z["pv"])
        self.fs = acumula(2.0 * z["sc"] - z["sv"])
        self.vp, self.vs = acumula(z["pv"].astype(float)), acumula(z["sv"].astype(float))
        self.var7 = movil(self.v2, self.c.size, 10080)  # varianza media por minuto, 7 dias anteriores
        self.rv24 = np.sqrt(movil(self.v2, self.c.size, 1440) * 1440)[:-1]
        self.tercil = tercil_previo(self.rv24)
        self.pagos = pagos_funding(s)

    def oi_cambio(self, a, b):
        """Cambio % del OI en contratos entre la ultima marca de 5 min <= a y la ultima <= b (hasta 10 min atras)."""
        def marca(i):
            i = np.asarray(i) // 5 * 5
            x = self.z["oi"]
            v = np.where((i >= 0) & (i < N), x[np.clip(i, 0, N - 1)], np.nan)
            for k in (5, 10):
                v = np.where(np.isfinite(v), v, x[np.clip(i - k, 0, N - 1)])
            return v
        return (marca(b) / marca(a) - 1) * 100


def manda(d, t):
    """z de flujo en el sentido del movimiento en [t, t + 60): (perpetuo, spot, rendimiento)."""
    r = d.mueve(np.array([t]), np.array([t + 60]))[0]
    previas = t - 60 * np.arange(1, 721)
    out = []
    for ac in (d.fp, d.fs):
        x = suma(ac, np.array([t]), np.array([t + 60]))[0]
        h = suma(ac, previas, previas + 60)
        h = h[np.isfinite(h)]
        out.append(np.sign(r) * x / h.std() if h.size >= 360 and np.isfinite(r) else np.nan)
    return out[0], out[1], r


def q1(datos):
    filas, celda, tabla = [], None, []
    for s, d in datos.items():
        reg = []
        for tipo in ("CPI", "FOMC"):
            for t in EV[tipo]:
                if t + 60 > N or otros_en(t, t + 60, t):
                    continue
                loc = idx_a_ny(t)
                base = loc.date() - dt.timedelta(days=loc.weekday())
                finde = [ny_a_idx(base + dt.timedelta(days=7 * k + j), loc.hour, loc.minute) for k in range(-8, 9) for j in (5, 6)]
                grupos = {"evento": [t], "control": controles(tipo, t, 0, 60), "finde": [x for x in finde if 0 < x < N - 60]}
                m = {}
                for g, xs in grupos.items():
                    v = []
                    for x in xs:
                        zp, zs, r = manda(d, x)
                        if np.isfinite(zp) and np.isfinite(zs):
                            a, b = np.array([x]), np.array([x + 60])
                            vp, vs = suma(d.vp, a, b)[0], suma(d.vs, a, b)[0]
                            pr = [np.log(precio_antes(d.c, i) / precio_antes(d.z["sp"], i))[0] * 1e4 for i in (a, b)]
                            v.append((zp > zs, vp / (vp + vs), np.sign(r) * (pr[1] - pr[0]), zp, zs))
                    m[g] = np.nanmean(np.array(v, float), 0) if len(v) >= (1 if g == "evento" else 4) else np.full(5, np.nan)
                reg.append((t, tipo, m))
        t = np.array([x[0] for x in reg])
        e, c, f = (np.array([x[2][g] for x in reg]) for g in ("evento", "control", "finde"))
        if s == "BTC":
            celda = (t, e[:, 0] - c[:, 0])
        filas.append((f"T54-Q1|{s}", (t, e[:, 0] - c[:, 0])))
        q = np.isin(muestra(t), AMBAS)
        for j, nombre in enumerate(("manda_futuros", "parte_perpetuo_volumen", "prima_en_el_sentido_pb", "z_perpetuo", "z_spot")):
            for ref, x in (("control", c), ("fin_de_semana", f)):
                b = boot_media((e - x)[q, j], mes(t[q]))
                tabla.append([s, nombre, ref, b["n"], float(np.nanmean(e[q, j])), float(np.nanmean(x[q, j])), b["est"], b["lo"], b["hi"]])
    escribe(f"{SALIDA}/q54_1_quien.tsv", ["activo", "medida", "contra", "n", "evento", "referencia", "dif", "lo", "hi"], tabla)
    return celda, filas[1:]


def recorre(d, t, h, lado, sig):
    """Posicion abierta h horas antes de t: (viva en t - 60, delta de aguantar en log, minuto de salida, motivo)."""
    a, cierre, plazo = t - 60 * h, t - 60, t + 1440
    p0 = precio_antes(d.c, a)[0]
    if not np.isfinite(p0) or not np.isfinite(sig) or a < 0 or plazo > N:
        return None
    arriba = np.log(d.h[a:plazo] / p0) >= sig
    abajo = np.log(d.l[a:plazo] / p0) <= -sig
    gana, pierde = (arriba, abajo) if lado > 0 else (abajo, arriba)
    jg = int(gana.argmax()) if gana.any() else 10**9
    jp = int(pierde.argmax()) if pierde.any() else 10**9
    j = min(jg, jp)
    if a + j < cierre:
        return None  # ya cerrada antes de decidir
    pc = precio_antes(d.c, cierre)[0]
    en_cierre = lado * np.log(pc / p0)
    if j == 10**9:
        fin, res, motivo = plazo, lado * np.log(precio_antes(d.c, plazo)[0] / p0), "plazo"
    elif jp <= jg:  # empate en el mismo minuto = stop
        fin, res, motivo = a + jp + 1, -sig, "stop"
    else:
        fin, res, motivo = a + jg + 1, sig, "objetivo"
    exceso = np.nan
    if motivo == "stop":  # cuanto paso de largo el precio en el minuto del stop (deslizamiento posible, no medido)
        peor = np.log(d.l[fin - 1] / p0) if lado > 0 else -np.log(d.h[fin - 1] / p0)
        exceso = -sig - peor
    return res - en_cierre - lado * funding_entre(d.pagos, cierre, fin), fin, motivo, exceso


def q2(datos):
    tabla, extra, celda, lados = [], [], None, []
    for s, d in datos.items():
        filas, ts = [], []
        for t0 in EV["CPI"]:
            if t0 + 1440 > N or otros_en(t0 - 60, t0 + 1440, t0):
                continue
            for t, ev in [(t0, 1)] + [(x, 0) for x in controles("CPI", t0, -60, 1440)]:
                for h in (24, 18, 12, 6):
                    if t - 60 * h < 0:
                        continue
                    sig = np.sqrt(d.var7[t - 60 * h] * 1440)
                    for lado in (1, -1):
                        r = recorre(d, t, h, lado, sig)
                        if r is not None and np.isfinite(r[0]):
                            pronto = r[2] == "stop" and r[1] <= t + 60
                            filas.append((r[0] / sig, ev, r[0] * 1e4, lado, pronto, r[2] == "stop", r[2] == "objetivo", h, r[3] * 1e4))
                            ts.append(t)
        filas, ts = np.array(filas, float), np.array(ts)
        cel = (ts, filas[:, :2], dif_cola)
        # la media de largos y cortos juntos es 0 por construccion (barreras simetricas): se da por lado
        q0 = np.isin(muestra(ts), AMBAS)
        for lado, nombre in ((1, "largo"), (-1, "corto")):
            q = q0 & (filas[:, 3] == lado)
            b = boot_fun(filas[q][:, [2, 1]], mes(ts[q]), dif_medias, replicas=4000)
            ev = filas[q, 1] > 0.5
            lados.append([s, f"media_pb_{nombre}", int(ev.sum()), int((~ev).sum()), float(filas[q][ev, 2].mean()), float(filas[q][~ev, 2].mean()),
                          b["est"], b["lo"], b["hi"], "secundario"])
        q = q0 & (filas[:, 4] == 1)
        ev = filas[q, 1] > 0.5
        for nombre, fun in (("mediana", np.median), ("percentil_90", lambda x: np.quantile(x, 0.9))):
            lados.append([s, f"exceso_sobre_el_stop_pb_{nombre}", int(ev.sum()), int((~ev).sum()), float(fun(filas[q][ev, 8])),
                          float(fun(filas[q][~ev, 8])), np.nan, np.nan, np.nan, "EXPLORATORIO"])
        if s == "BTC":
            celda = cel
        else:
            extra.append((f"T54-Q2|{s}", cel))
        m = muestra(ts)
        for tramo in ("ajuste", "seleccion", "ambas"):
            q = np.isin(m, AMBAS if tramo == "ambas" else (tramo,))
            for nombre, col, fun in (("cola_5_sigmas", 0, dif_cola), ("cola_5_pb", 2, dif_cola), ("media_sigmas", 0, dif_medias),
                                     ("media_pb", 2, dif_medias), ("stop_entre_-60_y_+60", 4, dif_medias),
                                     ("acaba_en_stop", 5, dif_medias), ("acaba_en_objetivo", 6, dif_medias)):
                b = boot_fun(filas[q][:, [col, 1]], mes(ts[q]), fun, replicas=4000)
                ev = filas[q, 1] > 0.5

                def uno(x, fun=fun):
                    x = np.sort(x)
                    return float(x[:max(1, round(0.05 * x.size))].mean() if fun is dif_cola else x.mean())
                tabla.append([s, tramo, nombre, int(ev.sum()), int(len(set(ts[q][ev]))), int((~ev).sum()), uno(filas[q][ev, col]),
                              uno(filas[q][~ev, col]), b["est"], b["lo"], b["hi"]])
    escribe(f"{SALIDA}/q54_2_aguantar.tsv", ["activo", "tramo", "medida", "posiciones_cpi", "cpi", "posiciones_control", "cpi_valor",
            "control_valor", "dif", "lo", "hi"], tabla)
    escribe(f"{SALIDA}/q54_2_por_lado.tsv", ["activo", "medida", "n_cpi", "n_control", "cpi", "control", "dif", "lo", "hi", "nota"], lados)
    return celda, extra


def dif_estado(filas):
    """filas = (D, estado): D medio en calma menos D medio en movido."""
    a, b = filas[filas[:, 1] == 0, 0], filas[filas[:, 1] == 2, 0]
    return a.mean() - b.mean() if a.size and b.size else np.nan


dif_estado.casos = lambda f: min((f[:, 1] == 0).sum(), (f[:, 1] == 2).sum())


def q3(datos):
    tabla, extra, celda = [], [], None
    for s, d in datos.items():
        filas, ts = [], []
        for tipo in ("CPI", "NFP", "FOMC"):
            for t in EV[tipo]:
                if t + 60 > N or otros_en(t, t + 60, t) or d.tercil[t - 60] < 0:
                    continue
                r = d.mueve(np.array([t]), np.array([t + 60]))[0]
                if not r < 0:
                    continue
                ct = np.array(controles(tipo, t, 0, 60), dtype=int)
                ct = ct[d.mueve(ct, ct + 60) < 0] if ct.size else ct
                y, yc = np.maximum(0, -d.oi_cambio(np.array([t]), np.array([t + 60])))[0], np.maximum(0, -d.oi_cambio(ct, ct + 60))
                yc = yc[np.isfinite(yc)]
                sig = np.sqrt(d.var7[t] * 60)
                if np.isfinite(y) and yc.size >= 3:
                    filas.append((y - yc.mean(), d.tercil[t - 60], y, yc.mean(), -r / sig))
                    ts.append(t)
        filas, ts = np.array(filas, float), np.array(ts)
        cel = (ts, filas[:, :2], dif_estado)
        if s == "BTC":
            celda = cel
        else:
            extra.append((f"T54-Q3|{s}", cel))
        q0 = np.isin(muestra(ts), AMBAS)
        for e in range(3):
            q = q0 & (filas[:, 1] == e)
            b = boot_media(filas[q, 0], mes(ts[q]))
            if q.sum():
                tabla.append([s, ESTADOS[e], int(q.sum()), float(filas[q, 2].mean()), float(filas[q, 3].mean()), b["est"], b["lo"], b["hi"],
                              float(np.nanmean(filas[q, 4])), "SIN CALIBRAR" if q.sum() < 30 else "DESCRIPTOR"])
    escribe(f"{SALIDA}/q54_3_largos_oi.tsv", ["activo", "estado_previo", "n_eventos_con_bajada", "caida_oi_evento_pct", "caida_oi_control_pct",
            "dif", "lo", "hi", "bajada_en_sigmas", "clase"], tabla)
    return celda, extra


def q3_real():
    """Liquidaciones de verdad: agregadas de 5 min (2026-08-18..12-15) y propias (2026-11-09..12-15). Solo descriptivo."""
    from lib import carga

    tabla = []
    for s in SIMBOLOS:
        z = carga(s, "liq5_largos", "liq5_cortos", "liqe_largos", "liqe_cortos", "pv")
        vol = acumula(z["pv"].astype(float))
        for fuente, paso in (("liq5", 5), ("liqe", 1)):
            for lado in ("largos", "cortos"):
                x = z[f"{fuente}_{lado}"].astype(float)
                viva = np.flatnonzero(np.isfinite(x))
                if not viva.size:
                    continue
                a0, b0 = viva[0], viva[-1]
                # la agregada solo trae filas con liquidaciones: dentro de su periodo, sin fila = no hubo (hueco de fuente no distinguible)
                ac = acumula(np.nan_to_num(x[:b0 + 1])) if paso == 5 else acumula(x)
                ev = [(tipo, t) for tipo in ("CPI", "NFP", "FOMC") for t in EV[tipo] if a0 <= t and t + 60 <= b0]
                e, c = [], []
                for tipo, t in ev:
                    ct = np.array([k for k in controles(tipo, t, 0, 60) if a0 <= k and k + 60 <= b0], dtype=int)
                    e.append((suma(ac, np.array([t]), np.array([t + 60])) / suma(vol, np.array([t]), np.array([t + 60])))[0] * 1e4)
                    if ct.size:
                        c.extend(suma(ac, ct, ct + 60) / suma(vol, ct, ct + 60) * 1e4)
                e, c = np.array(e), np.array(c)
                e, c = e[np.isfinite(e)], c[np.isfinite(c)]
                tabla.append([s, fuente, lado, e.size, c.size, float(e.mean()) if e.size else np.nan, float(c.mean()) if c.size else np.nan,
                              float(np.median(e)) if e.size else np.nan, float(np.median(c)) if c.size else np.nan, "SIN CALIBRAR"])
    escribe(f"{SALIDA}/q54_3_liquidaciones.tsv", ["activo", "fuente", "lado", "n_eventos", "n_control", "pb_del_volumen_evento",
            "pb_del_volumen_control", "mediana_evento", "mediana_control", "clase"], tabla)


def rango(d, t):
    a, b = t - 720, t - 5
    with np.errstate(invalid="ignore"):
        ancho = np.log(np.nanmax(d.h[a:b]) / np.nanmin(d.l[a:b])) if np.isfinite(d.h[a:b]).mean() > 0.95 else np.nan
    sig = np.sqrt(d.var7[a] * 715)
    ia, ib = np.array([a]), np.array([b])
    vp, vs = suma(d.vp, ia, ib)[0], suma(d.vs, ia, ib)[0]
    v30 = suma(d.vp, ia - 43200, ia, 0.8)[0] / 43200 * 715
    return np.array([np.log(ancho / sig), d.oi_cambio(ia, ib)[0], suma(d.fs, ia, ib)[0] / vs * 100, suma(d.fp, ia, ib)[0] / vp * 100,
                     np.log(vp / v30)])


def q4(datos):
    tabla, extra, celda = [], [], None
    semanas = [k for k in range(-26, 27) if k]
    for s, d in datos.items():
        ts, dif, ev = [], [], []
        for tipo in ("CPI", "NFP", "FOMC"):
            for t in EV[tipo]:
                if t + 60 > N or t - 720 - 43200 < 0 or otros_en(t - 720, t - 5, t):
                    continue
                x = rango(d, t)
                ct = [k for k in controles(tipo, t, -720, 60, semanas) if k - 720 - 43200 >= 0]
                y = np.array([rango(d, k) for k in ct]).reshape(-1, 5)
                y = y[np.isfinite(y[:, 0]) & np.isfinite(y[:, 1])]
                if not np.isfinite(x[:2]).all() or len(y) < 5:
                    continue
                y = y[np.argsort(np.abs(y[:, 0] - x[0]), kind="stable")[:5]]
                ts.append(t)
                dif.append(x - y.mean(0))
                ev.append(np.concatenate([x, y.mean(0), [x[1] > 0 and x[2] > 0], [((y[:, 1] > 0) & (y[:, 2] > 0)).mean()]]))
        ts, dif, ev = np.array(ts), np.array(dif), np.array(ev, float)
        cel = (ts, dif[:, 1])
        if s == "BTC":
            celda = cel
        else:
            extra.append((f"T54-Q4|{s}", cel))
        q = np.isin(muestra(ts), AMBAS)
        for j, nombre in enumerate(("ln_ancho_sigmas", "cambio_oi_pct", "neto_spot_pct_volumen", "neto_perpetuo_pct_volumen", "ln_volumen_x_30d")):
            b = boot_media(dif[q, j], mes(ts[q]))
            tabla.append([s, nombre, b["n"], float(np.nanmean(ev[q, j])), float(np.nanmean(ev[q, 5 + j])), b["est"], b["lo"], b["hi"]])
        b = boot_media((ev[:, 10] - ev[:, 11])[q], mes(ts[q]))
        tabla.append([s, "oi_sube_y_spot_compra", b["n"], float(ev[q, 10].mean()), float(ev[q, 11].mean()), b["est"], b["lo"], b["hi"]])
    escribe(f"{SALIDA}/q54_4_rango.tsv", ["activo", "medida", "n", "antes_del_evento", "pareja", "dif", "lo", "hi"], tabla)
    return celda, extra


def ruptura(d, t):
    """Primera ruptura en [t, t + 60) del maximo o minimo de 24 h, o None. Conocida en j + 1; trampa conocida en j + 241."""
    if t - 1440 < 0 or t + 301 > N or np.isfinite(d.h[t - 1440:t]).mean() < 0.95:
        return None
    hi, lo = np.nanmax(d.h[t - 1440:t]), np.nanmin(d.l[t - 1440:t])
    c = d.c[t:t + 60]
    with np.errstate(invalid="ignore"):
        fuera = (c > hi) | (c < lo)
    if not fuera.any():
        return None
    j = t + int(fuera.argmax())
    lado = 1 if d.c[j] > hi else -1
    nivel = hi if lado > 0 else lo
    fin = precio_antes(d.c, j + 241)[0]
    if not np.isfinite(fin):
        return None
    return j, lado, float(lado * np.log(fin / nivel) < 0), lado * np.log(d.c[j] / nivel) / np.sqrt(d.var7[t] * 60)


def q5(datos):
    tabla, extra, rasgos, celda = [], [], [], None
    for s, d in datos.items():
        filas, ts, nev, nct = [], [], 0, 0
        rg = []
        for tipo in ("CPI", "NFP", "FOMC"):
            for t0 in EV[tipo]:
                if t0 + 301 > N or otros_en(t0, t0 + 300, t0):
                    continue
                for t, ev in [(t0, 1)] + [(x, 0) for x in controles(tipo, t0, 0, 300)]:
                    if muestra(t) in AMBAS:  # las frecuencias no miran el tramo ya usado
                        nev, nct = nev + ev, nct + 1 - ev
                    r = ruptura(d, t)
                    if r is None:
                        continue
                    filas.append((r[2], ev))
                    ts.append(t)
                    if ev and muestra(t) in AMBAS:
                        j = r[0]
                        ij = np.array([j + 1])
                        zp, zs, _ = manda(d, t)
                        rg.append((r[2], d.oi_cambio(np.array([t]), ij + 60)[0], np.log(suma(d.vp, np.array([t]), ij)[0] / (ij[0] - t) /
                                   (suma(d.vp, np.array([t - 1440]), np.array([t]))[0] / 1440)), d.tercil[t - 60], zp > zs, r[3], j - t))
        filas, ts = np.array(filas, float), np.array(ts)
        cel = (ts, filas, dif_medias)
        if s == "BTC":
            celda = cel
        else:
            extra.append((f"T54-Q5|{s}", cel))
        q = np.isin(muestra(ts), AMBAS)
        ev = filas[:, 1] > 0.5
        b = boot_fun(filas[q], mes(ts[q]), dif_medias, replicas=4000)
        tabla.append([s, nev, int((ev & q).sum()), float(filas[q & ev, 0].mean()), nct, int((~ev & q).sum()),
                      float(filas[q & ~ev, 0].mean()), b["est"], b["lo"], b["hi"], float((ev & q).sum() / nev), float((~ev & q).sum() / nct)])
        rg = np.array(rg, float)
        for j, nombre in enumerate(("cambio_oi_hasta_60min_despues_pct", "ln_volumen_x_24h", "estado_previo_0a2", "manda_futuros", "salida_en_sigmas",
                                    "minuto_de_ruptura"), 1):
            a, c = rg[rg[:, 0] == 1, j], rg[rg[:, 0] == 0, j]
            rasgos.append([s, nombre, int(np.isfinite(a).sum()), float(np.nanmean(a)), int(np.isfinite(c).sum()), float(np.nanmean(c)), "EXPLORATORIO"])
    escribe(f"{SALIDA}/q54_5_trampas.tsv", ["activo", "eventos", "rupturas_evento", "tasa_trampa_evento", "horas_control",
            "rupturas_control", "tasa_trampa_control", "dif", "lo", "hi", "frecuencia_ruptura_evento", "frecuencia_ruptura_control"], tabla)
    escribe(f"{SALIDA}/q54_5_rasgos.tsv", ["activo", "rasgo", "n_trampa", "media_trampa", "n_valida", "media_valida", "clase"], rasgos)
    return celda, extra


def main():
    np.seterr(invalid="ignore", divide="ignore")
    datos = {s: Datos(s) for s in SIMBOLOS}
    principal, replica = {}, {}
    for nombre, f in (("Q1", q1), ("Q2", q2), ("Q3", q3), ("Q4", q4), ("Q5", q5)):
        celda, extra = f(datos)
        principal[f"T54-{nombre}|BTC"] = celda
        replica |= dict(extra)
        print(nombre, flush=True)
    q3_real()
    escribe(f"{SALIDA}/q54_familia.tsv", CAB_FAMILIA, familia("Q54", principal) + familia("Q54-replica", replica))


if __name__ == "__main__":
    main()
