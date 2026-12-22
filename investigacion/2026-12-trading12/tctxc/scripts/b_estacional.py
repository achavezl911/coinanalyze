"""B1-B2 y tablas de estacionalidad: volumen, volatilidad, flujo neto y OI por hora, dia y sesion."""
import numpy as np
from avisos import Vista, horas
from lib import (
    CAB_FAMILIA,
    SALIDA,
    SIMBOLOS,
    T0,
    acumula,
    boot_media,
    carga,
    desfase_ny,
    escribe,
    familia,
    mes,
    movil,
    muestra,
    suma,
)
from scipy.stats import spearmanr

VARS = ("V", "S", "F", "O")
NOMBRES = {"V": "volumen", "S": "volatilidad", "F": "neto_agresor_pct", "O": "cambio_oi_pct"}


def variables(s):
    z = carga(s, "c", "pv", "pc", "oi")
    v = Vista(z)
    n = v.n // 60
    h = np.arange(n) * 60
    vol, com = horas(z, "pv"), horas(z, "pc")
    rv = np.sqrt(suma(acumula(v.r**2), h, h + 60))
    out = {}
    with np.errstate(invalid="ignore", divide="ignore"):
        for k, x in (("V", vol), ("S", rv)):
            out[k] = np.log(x / movil(acumula(x), n, 720)[:-1])
            out[k][~np.isfinite(out[k])] = np.nan
        out["F"] = (2 * com - vol) / vol * 100
        oi = z["oi"]
        fin = np.append(oi[60::60], np.nan)[:n]
        out["O"] = (fin / oi[h] - 1) * 100
        out["O"][np.abs(out["O"]) > 50] = np.nan  # salto de contratos: error de la fuente, no un cambio de posiciones
    return out, v.tercil()[h]


def perfil(x, g, k):
    """Media por grupo g (0..k-1); NaN si un grupo no tiene datos."""
    q = np.isfinite(x)
    n = np.bincount(g[q], minlength=k)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(n > 0, np.bincount(g[q], x[q], k) / n, np.nan)


def ganancia(x, g, k, anio, previo, prueba):
    """Por hora de prueba: (error de la constante - error del perfil) del ano anterior, y el error de la constante."""
    m = perfil(x[previo], g[previo], k)
    c = np.nanmean(x[previo])
    e0, e1 = (x[prueba] - c)**2, (x[prueba] - m[g[prueba]])**2
    return e0 - e1, e0


def razon(f):
    return f[:, 0].sum() / f[:, 1].sum()


def main():
    ny = desfase_ny()
    n = 2541 * 24
    i = np.arange(n) * 60
    anio = (T0 + i * np.timedelta64(1, "m")).astype("datetime64[Y]").astype(int) + 1970
    hora, dia = np.arange(n) % 24, (np.arange(n) // 24 + 2) % 7
    hny = ((i + ny[i]) // 60) % 24
    b1, b2, tabla, estab, ses, curva = {}, {}, [], [], [], []
    m = muestra(i, 0)
    for s in SIMBOLOS:
        x, ter = variables(s)
        for k in VARS:
            y = x[k]
            for nombre, g, kk in (("hora", hora, 24), ("dia", dia, 7)):
                ts, fs = [], []
                for a in range(2021, 2027):
                    prueba = (anio == a) if a < 2025 else (m == ("seleccion" if a == 2025 else "usado")) & (anio >= 2025)
                    # 2024 y 2025 se evaluan con el perfil de 2023: es lo preregistrado. El tramo ya usado, con el de 2024
                    # (el ultimo ano entero anterior), y familia() solo lo publica si pasan ajuste y seleccion
                    previo = anio == (2024 if a == 2026 else min(a - 1, 2023))
                    if np.isfinite(y[previo]).sum() < 2000:
                        continue
                    d, e = ganancia(y, g, kk, anio, previo, prueba)
                    # suma por dia: una fila por dia, bloques de mes
                    td = i[prueba] // 1440
                    q = np.isfinite(d)
                    u, inv = np.unique(td[q], return_inverse=True)
                    ts.append(u * 1440)
                    fs.append(np.stack([np.bincount(inv, d[q]), np.bincount(inv, e[q])], 1))
                if ts:
                    b1[f"B1|{s}|{NOMBRES[k]}|{nombre}"] = (np.concatenate(ts), np.concatenate(fs), razon)
                for g0 in range(kk):
                    for tramo, q in (("ajuste+seleccion", np.isin(m, ("ajuste", "seleccion"))), ("ajuste", m == "ajuste"), ("seleccion", m == "seleccion")):
                        q = q & (g == g0)
                        r = boot_media(y[q], mes(i[q]), replicas=2000)
                        tabla.append([s, NOMBRES[k], nombre, g0, tramo, r["n"], round(r["n_ef"], 1),
                                      *((float(np.exp(r[j])) if k in "VS" else r[j]) for j in ("est", "lo", "hi"))])
                p = {a: perfil(y[anio == a], g[anio == a], kk) for a in range(2020, 2026) if np.isfinite(y[(anio == a)]).sum() > 2000}
                for a in sorted(p):
                    if a - 1 in p and a <= 2024:
                        q = np.isfinite(p[a]) & np.isfinite(p[a - 1])
                        tipico = np.abs(p[a][q] - p[a - 1][q])
                        estab.append([s, NOMBRES[k], nombre, f"{a - 1}->{a}", float(spearmanr(p[a][q], p[a - 1][q]).statistic),
                                      float(np.median(tipico)), float(tipico.max())])
            for e, ne in enumerate(("calma", "medio", "movido")):
                q0 = np.isin(m, ("ajuste", "seleccion")) & (ter == e)
                pt = perfil(y[q0], hora[q0], 24)
                q1 = np.isin(m, ("ajuste", "seleccion")) & (ter >= 0)
                curva.append([s, NOMBRES[k], ne, int(np.isfinite(y[q0]).sum()), float(spearmanr(pt, perfil(y[q1], hora[q1], 24)).statistic),
                              int(np.nanargmax(pt)), float(np.nanmax(pt)), int(np.nanargmin(pt)), float(np.nanmin(pt))])
            if k in "VS":
                ts, fs = [], []
                for a in range(2021, 2026):
                    q = (dia < 5) & (hora >= 12) & (hora < 22)
                    prueba, previo = q & (anio == a) & (m != "usado"), q & (anio == min(a - 1, 2023))
                    if np.isfinite(y[previo]).sum() < 1000:
                        continue
                    pu, pn = perfil(y[previo], hora[previo], 24), perfil(y[previo], hny[previo], 24)
                    d = (y[prueba] - pn[hny[prueba]])**2 - (y[prueba] - pu[hora[prueba]])**2
                    w = np.isfinite(d)
                    u, inv = np.unique(i[prueba][w] // 1440, return_inverse=True)
                    ts.append(u * 1440)
                    fs.append(np.bincount(inv, d[w]) / np.bincount(inv))
                b2[f"B2|{s}|{NOMBRES[k]}"] = (np.concatenate(ts), np.concatenate(fs))
            # sesiones: cortes de la ruta actual y el corte de Nueva York
            med = i % 1440
            loc = (i + ny[i]) % 1440
            for nombre, q in (("asia 00-08 UTC", med < 480), ("europa 07-16 UTC", (med >= 420) & (med < 960)),
                              ("eeuu 13:30-20 UTC (horas 14-19)", (med >= 840) & (med < 1200)),
                              ("bolsa de Nueva York 10-16 local", (loc >= 600) & (loc < 960)), ("noche 20-24 UTC", med >= 1200)):
                for tipo, w in (("lunes a viernes", dia < 5), ("fin de semana", dia >= 5)):
                    f = q & w & np.isin(m, ("ajuste", "seleccion"))
                    r = boot_media(y[f], mes(i[f]), replicas=2000)
                    ses.append([s, NOMBRES[k], nombre, tipo, r["n"], round(r["n_ef"], 1), *((float(np.exp(r[j])) if k in "VS" else r[j]) for j in ("est", "lo", "hi"))])
        print(s, flush=True)
    fam = familia("B1", b1, purga=0) + familia("B2", b2, purga=0)
    for f in fam:  # la hipotesis de B1 es ganancia > 0: un perfil que EMPEORA no describe nada
        if f[0] == "B1" and f[5] < 0:
            f[15:] = ["RUIDO", "no mirado", np.nan, np.nan, np.nan, "NA"]
    escribe(f"{SALIDA}/b_familia.tsv", CAB_FAMILIA, fam)
    escribe(f"{SALIDA}/b_perfil.tsv", ["activo", "variable", "perfil", "grupo", "tramo", "horas", "n_ef", "media", "lo", "hi"], tabla)
    escribe(f"{SALIDA}/b_estabilidad.tsv", ["activo", "variable", "perfil", "anos", "spearman", "cambio_mediano", "cambio_maximo"], estab)
    escribe(f"{SALIDA}/b_sesiones.tsv", ["activo", "variable", "sesion", "dias", "horas", "n_ef", "media", "lo", "hi"], ses)
    escribe(f"{SALIDA}/b_regimen.tsv", ["activo", "variable", "estado", "horas", "spearman_con_el_total", "hora_max", "valor_max", "hora_min", "valor_min"], curva)


if __name__ == "__main__":
    main()
