"""A0-A3: comprobacion del calendario, volatilidad antes y despues, y direccion despues del evento."""
import numpy as np
from eventos_lib import (
    EV,
    TIPOS,
    Precio,
    controles,
    fechas_control,
    funding_entre,
    otros_en,
    pagos_funding,
)
from lib import (
    CAB_FAMILIA,
    COSTE_PB,
    ESTRES_PB,
    SALIDA,
    SIMBOLOS,
    N,
    acumula,
    boot_media,
    escribe,
    familia,
    holm,
    iso,
    mes,
    muestra,
    suma,
)

DESPUES = ((0, 15), (0, 60), (0, 240), (0, 1440))
ANTES = ((-1440, 0), (-240, 0), (-60, 0), (-15, 0))
TRAMOS = ((0, 5), (5, 15), (15, 30), (30, 60), (60, 120), (120, 240), (240, 480), (480, 1440))


def calendario(p):
    """A0: volumen y volatilidad de los minutos 0-4 contra la media de los minutos -30..-6 y contra sus controles."""
    vol = acumula(p.z["pv"].astype(float))

    def medidas(t):
        t = np.asarray(t)
        with np.errstate(invalid="ignore", divide="ignore"):
            return (np.log(suma(vol, t, t + 5) / 5 / (suma(vol, t - 30, t - 5) / 25)),
                    np.log(p.rv(t, t + 5)))

    filas, resumen = [], []
    for tipo in TIPOS[:5]:
        malas = total = azar = nazar = 0
        for t in EV[tipo]:
            if t + 5 > N:
                continue
            ct = [x for x in controles(tipo, t, -30, 5)]
            v, r = medidas([t])
            cv, cr = medidas(ct)
            if not np.isfinite(v[0]) or np.isfinite(cv).sum() < 4:
                filas.append([tipo, iso(t), "sin dato", np.nan, np.nan])
                continue
            mv, mr = np.nanmedian(cv), np.nanmedian(cr)
            mal = bool(v[0] < mv and r[0] < mr)
            total += 1
            malas += mal
            for j in range(len(ct)):  # la misma cuenta, como si cada control fuera el evento
                q = np.arange(len(ct)) != j
                if np.isfinite(cv[j]) and np.isfinite(cv[q]).sum() >= 4:
                    nazar += 1
                    azar += bool(cv[j] < np.nanmedian(cv[q]) and cr[j] < np.nanmedian(cr[q]))
            filas.append([tipo, iso(t), "parece mal" if mal else "bien", float(np.exp(v[0] - mv)), float(np.exp(r[0] - mr))])
        resumen.append([tipo, total, malas, malas / total, azar / nazar])
    escribe(f"{SALIDA}/a0_calendario.tsv", ["tipo", "utc", "lectura", "volumen_x_control", "volatilidad_x_control"], filas)
    escribe(f"{SALIDA}/a0_resumen.tsv", ["tipo", "n", "parecen_mal", "fraccion", "fraccion_si_la_fecha_fuera_cualquiera"], resumen)
    for f in resumen:
        print(*f)
    print([f[:2] + f[3:] for f in filas if f[2] == "parece mal" and f[1] > "2024"])


def diferencias(p, tipo, a, b):
    """D = ln RV(evento) - media ln RV(controles), solo ventanas sin otro evento."""
    ts, ds, crudo = [], [], []
    for t in EV[tipo]:
        if t + a < 0 or t + b > N or otros_en(t + a, t + b, t):
            continue
        x = p.rv(np.array([t + a]), np.array([t + b]))[0]
        ct = np.array(controles(tipo, t, a, b), dtype=int)
        if ct.size < 4:
            continue
        y = p.rv(ct + a, ct + b)
        y = y[np.isfinite(y)]
        if y.size < 4 or not np.isfinite(x):
            continue
        ts.append(t)
        ds.append(np.log(x) - np.log(y).mean())
        crudo.append((x, np.exp(np.log(y).mean())))
    return np.array(ts), np.array(ds), np.array(crudo)


def movimientos(precios, filas):
    """Tabla para leer: movimiento absoluto en evento y en control, por muestra conjunta ajuste + seleccion."""
    for s, p in precios.items():
        for tipo in TIPOS:
            for h in (15, 60, 240, 1440):
                e, c, sube, te = [], [], [], []
                for t in EV[tipo]:
                    if muestra(t) not in ("ajuste", "seleccion") or otros_en(t, t + h, t):
                        continue
                    r = p.mueve(np.array([t]), np.array([t + h]))[0]
                    ct = np.array(controles(tipo, t, 0, h), dtype=int)
                    k = p.mueve(ct, ct + h) if ct.size else np.array([])
                    k = np.abs(k[np.isfinite(k)])
                    if np.isfinite(r) and k.size >= 4:
                        e.append(abs(r) * 1e4)
                        c.append(k * 1e4)
                        sube.append(r > 0)
                        te.append(t)
                if len(e) < 10:
                    continue
                e, plano = np.array(e), np.concatenate(c)
                medio = np.array([k.mean() for k in c])
                d = boot_media(e - medio, mes(np.array(te)))
                filas.append([s, tipo, h, len(e), float(np.median(e)), float(e.mean()), float(np.quantile(e, 0.9)),
                              float(np.median(plano)), float(plano.mean()), float(np.quantile(plano, 0.9)),
                              d["est"], d["lo"], d["hi"], float(np.mean(sube)), "SIN CALIBRAR" if len(e) < 30 else "descriptivo, sin contraste"])


def direccion(precios, pagos):
    """A3: seguir el sentido de los primeros 15 minutos. Devuelve bruto y neto por celda, y la misma regla en control."""
    bruto, neto, ctrl = {}, {}, {}
    for s, p in precios.items():
        for tipo in ("CPI", "NFP", "FOMC", "VTO_MES"):
            for sale in (60, 240, 1440):
                ts, g, f, kt, kg = [], [], [], [], []
                for t in EV[tipo]:
                    if t + sale > N or otros_en(t, t + sale, t):
                        continue
                    r15, r = p.mueve(np.array([t, t + 15]), np.array([t + 15, t + sale]))
                    if np.isfinite(r15) and np.isfinite(r) and r15 != 0:
                        ts.append(t)
                        g.append(np.sign(r15) * r * 1e4)
                        f.append(np.sign(r15) * funding_entre(pagos[s], t + 15, t + sale) * 1e4)
                    ct = np.array(controles(tipo, t, 0, sale), dtype=int)
                    if ct.size:
                        k15, k = p.mueve(ct, ct + 15), p.mueve(ct + 15, ct + sale)
                        q = np.isfinite(k15) & np.isfinite(k) & (k15 != 0)
                        kt.extend(ct[q])
                        kg.extend(np.sign(k15[q]) * k[q] * 1e4)
                clave = f"{tipo}|{s}|{sale}"
                bruto[clave] = (np.array(ts), np.array(g))
                neto[clave] = (np.array(ts), np.array(g), np.array(f))
                ctrl[clave] = (np.array(kt), np.array(kg))
    return bruto, neto, ctrl


def main():
    precios = {s: Precio(s, "pv") if s == "BTC" else Precio(s) for s in SIMBOLOS}
    calendario(precios["BTC"])
    for nombre, ventanas in (("A1", DESPUES), ("A2", ANTES)):
        celdas = {}
        for tipo in TIPOS:
            for s, p in precios.items():
                for a, b in ventanas:
                    t, d, _ = diferencias(p, tipo, a, b)
                    celdas[f"{tipo}|{s}|{a}..{b}"] = (t, d)
        escribe(f"{SALIDA}/{nombre.lower()}_volatilidad.tsv", CAB_FAMILIA, familia(nombre, celdas))
    filas = []
    for s, p in precios.items():  # cuanto dura: tramos sin contraste, ajuste + seleccion
        for tipo in TIPOS:
            for a, b in TRAMOS:
                t, d, _ = diferencias(p, tipo, a, b)
                q = np.isin(muestra(t), ("ajuste", "seleccion"))
                m = boot_media(d[q], mes(t[q]))
                filas.append([s, tipo, a, b, m["n"], float(np.exp(m["est"])), float(np.exp(m["lo"])), float(np.exp(m["hi"]))])
    escribe(f"{SALIDA}/a1_duracion.tsv", ["activo", "tipo", "desde_min", "hasta_min", "n", "volatilidad_x_control", "lo", "hi"], filas)
    filas = []
    movimientos(precios, filas)
    escribe(f"{SALIDA}/a_movimiento.tsv",
            ["activo", "tipo", "minutos", "n", "evento_mediana_pb", "evento_media_pb", "evento_p90_pb", "control_mediana_pb",
             "control_media_pb", "control_p90_pb", "dif_media_pb", "lo", "hi", "fraccion_sube", "clase"], filas)
    pagos = {s: pagos_funding(s) for s in SIMBOLOS}
    bruto, neto, ctrl = direccion(precios, pagos)
    fam = familia("A3", bruto)
    filas = []
    for fila in fam:
        k = fila[1]
        t, g, f = neto[k]
        m = muestra(t)
        lado = np.sign(fila[5]) if np.isfinite(fila[5]) else 1.0
        out = []
        for tramo in ("ajuste", "seleccion"):
            q = m == tramo
            out.append(boot_media(lado * g[q] - lado * f[q] - COSTE_PB, mes(t[q])))
        ct, cg = ctrl[k]
        c = boot_media(lado * cg[muestra(ct) == "ajuste"], mes(ct[muestra(ct) == "ajuste"]))
        ok = fila[9] < 0.05 and out[0]["lo"] > 0 and out[1]["lo"] > 0
        clase = "CANDIDATA" if ok else ("SIN CALIBRAR" if fila[2] < 30 else "RUIDO")
        filas.append(fila[:15] + ["seguir" if lado > 0 else "ir en contra", out[0]["est"], out[0]["lo"], out[0]["hi"], out[1]["est"],
                                  out[1]["lo"], out[1]["hi"], out[0]["est"] - ESTRES_PB, c["n"], c["est"], c["lo"], c["hi"], clase])
    escribe(f"{SALIDA}/a3_direccion.tsv", CAB_FAMILIA[:15] + ["lado", "neto_aj", "neto_lo_aj", "neto_hi_aj", "neto_se", "neto_lo_se",
            "neto_hi_se", "neto_estres_aj", "n_control", "control_bruto", "control_lo", "control_hi", "clase"], filas)


if __name__ == "__main__":
    assert holm([0.01, 0.04])[0] == 0.02
    assert fechas_control("CPI", EV["CPI"][0])
    main()
