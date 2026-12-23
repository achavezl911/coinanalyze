"""Las pruebas largas: cada escenario por confirma.py solo y por el envoltorio, contra las cuentas de a_mano.py. Escribe tablas/PRUEBAS.tsv.

  larga.py ESCENARIO...   (los de 2028 pasan de 20 minutos: ESCENARIO:mira, :lee, :solo y :cuenta, en ese orden, son lo mismo a trozos)
                          uno1: limpio cinta precio segundos mes todo (lectura de 2027). uno2: limpio2 oi ventana todo2 (lectura de 2028)

Los escenarios dejan sus cajas en DATOS/pruebas; COMANDOS.sh las borra al final. Un FALLA en la columna `sale` es un fallo de la prueba.
"""
from __future__ import annotations

import json
import re
import sys
from functools import reduce

import a_mano as M
import numpy as np
import pandas as pd
import pasos as P

A = "2026-12-23"
D1, D2, DS, DP = "2027-02-10", "2027-08-04", "2027-06-15", "2027-04-20"  # dias malos: dos de cinta, uno de segundos y uno de precio
SALIDA = P.AQUI.parent / "tablas/PRUEBAS.tsv"


def sig(d: str, n: int = 1) -> str:
    return (pd.Timestamp(d) + pd.Timedelta(days=n)).strftime("%Y-%m-%d")


def cambia(a: str, z: str, valor):
    def f(x):
        x = np.array(x)
        x[M.m(a): M.m(z)] = valor(x) if callable(valor) else valor
        return x
    return f


def segundos_a_medias(z: dict) -> dict:
    """De 10:00 a 12:00 del dia DS no hay cinta: sin precio y, como los escribe la rejilla, compra menos venta y volumen a 0.

    Dos horas y no mas: con mas del 10 % del dia sin precio, e2.py ya tira el dia el solo (C18), aunque r.py (C19) lo siga leyendo."""
    i = (int(DS[-2:]) - 1) * 86400
    z["p"][i + 36000: i + 43200] = np.nan
    for k in "dv":
        z[k][i + 36000: i + 43200] = 0
    return z


def quieto(x):  # vela repetida: el precio que habia al empezar el dia
    return x[M.m(DP) - 1]


# como llega el dato malo, la lista que lo dice y los huecos para la cuenta a mano
CINTA = {"base/BTC_d_bin_perp.npy": lambda x: cambia(D2, sig(D2), 0)(cambia(D1, sig(D1), 0)(x))}
PRECIO = {f"base/BTC_{k}.npy": cambia(DP, sig(DP), quieto) for k in "ohlc"}
SEGUNDOS = {"base/BTC_d_bin_perp.npy": cambia(DS + " 10:00", DS + " 12:00", np.nan), "s1/s1_futuros_BTC_2027-06.npz": segundos_a_medias}
MES = [(f"2027-05-{d:02d} 10:00", f"2027-05-{d:02d} 11:20") for d in range(1, 17)]  # 16 dias de mayo sin 80 minutos: en 1 dia queda menos de medio mes; en los demas marcos, no
L_CINTA = [("cinta", "BTC", "bin_perp", d, sig(d)) for d in (D1, D2)]
L_PRECIO = [("precio", "BTC", "bin_perp", DP, sig(DP))]
H_CINTA = {"cinta": [(d, sig(d)) for d in (D1, D2)]}
H_PRECIO = {"precio": [(DP, sig(DP))]}
UNO = {"limpio": ({}, [], {}, []), "cinta": (CINTA, L_CINTA, H_CINTA, []), "precio": (PRECIO, L_PRECIO, H_PRECIO, []),
       "segundos": (SEGUNDOS, [], {}, [DS]),  # nadie lo dice en la lista: lo ve en la base
       "mes": ({"base/BTC_d_bin_perp.npy": lambda x: reduce(lambda y, t: cambia(*t, np.nan)(y), MES, x)}, [], {}, []),  # tampoco lo dice la lista
       "todo": (CINTA | PRECIO | SEGUNDOS | {"base/BTC_d_bin_perp.npy": lambda x: SEGUNDOS["base/BTC_d_bin_perp.npy"](CINTA["base/BTC_d_bin_perp.npy"](x))}, L_CINTA + L_PRECIO, H_CINTA | H_PRECIO, [DS])}


def fila(filas, esc, que, n, x, n_mano, x_mano, debe=True):
    """debe=False: aqui confirma.py solo TIENE que apartarse de la cuenta a mano (rojo)."""
    igual = int(n) == int(n_mano) and abs(x - x_mano) <= 1e-4 * max(abs(x_mano), 1e-3)
    filas.append({"escenario": esc, "que": que, "n": int(n), "cifra": x, "n_a_mano": int(n_mano), "a_mano": x_mano, "igual": igual, "sale": "bien" if igual == debe else "FALLA"})
    print(filas[-1], flush=True)


def cifras(texto: str) -> list[tuple[float, int]]:
    """Numeros de tres cifras significativas o mas que hay en un texto, con sus decimales."""
    out = []
    for x in re.findall(r"\d+\.\d+(?:e-?\d+)?|\d{3,}", texto):
        if len(x.replace(".", "").lstrip("0")) >= 3:
            out.append((float(x), len(x.split(".")[1]) if "." in x and "e" not in x else 0))
    return out


def fugas(texto: str, v: pd.DataFrame) -> list[tuple]:
    """Cifras de la lectura (a cualquier redondeo de tres cifras o mas) que estan en el texto."""
    dice, malas = set(cifras(texto)), []
    for i, f in v.iterrows():
        for col in ("valor", "control", "efecto", "li", "ls", "p", "p_holm"):
            for k in range(7):
                y = round(abs(f[col]), k)
                if (y, k) in dice and len(f"{y:.{k}f}".replace(".", "").lstrip("0")) >= 3:
                    malas.append((i, col, y))
    return malas


def mira_sin_fugas(filas, esc, c, base, lectura, hoy, v=None) -> str:
    """Primero (v = None) corre `mira` y comprueba que no deja medidas; luego, con la lectura hecha, busca sus cifras en lo que dijo."""
    if v is None:
        r = P.corre(c, base, "envoltorio", "mira", lectura, hoy=hoy)
        assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
        d = c / "datos" / lectura
        hay = {f.name for f in d.iterdir()} | {f.name for f in (d / "con-huecos").iterdir()} | {f.name for f in (d / "entera").iterdir()}
        de_mas = {f for f in hay if not f.startswith("gc_")} - {"entera", "con-huecos", "cerrojo", "MIRADA.tsv", "DIAS.tsv", "base", "s1", "tmp", "HECHA.json"}
        filas.append({"escenario": esc, "que": "mira no deja ninguna medida en disco", "n": len(de_mas), "n_a_mano": 0, "igual": not de_mas, "sale": "FALLA" if de_mas else "bien"})
        return "\n".join([r.stdout, r.stderr, *((d / f).read_text() for f in ("MIRADA.tsv", "DIAS.tsv"))])
    texto = (c / "MIRA.txt").read_text()
    malas = fugas(texto, v)
    grandes = v.loc[v["efecto"].abs() >= 1, "efecto"].abs()  # con dos decimales tienen tres cifras: el buscador las tiene que ver
    chivato = [len(fugas(f"{texto} {y:.2f}", v)) for y in (grandes.iloc[0], grandes.iloc[-1])]
    ok = not malas and all(chivato)
    filas.append({"escenario": esc, "que": "cifras de la lectura en lo que dice mira", "n": len(malas), "n_a_mano": 0, "igual": ok, "sale": "bien" if ok else "FALLA"})
    print(filas[-1], malas[:5], chivato, flush=True)
    return ""


def cuadran(filas, esc, c, lectura) -> None:
    x = json.loads((c / f"tconf/lecturas/{lectura}/CIERRE.json").read_text())["casos_que_no_cuadran"]
    filas.append({"escenario": esc, "que": "los casos que conto mira son los que leyo", "n": len(x), "n_a_mano": 0, "igual": not x, "sale": "FALLA" if x else "bien"})
    print(filas[-1], x, flush=True)


def lee(c, base, lectura, hoy, cual):
    r = P.corre(c, base, cual, "lee", lectura, hoy=hoy)
    if r.returncode:
        raise SystemExit(f"{cual} ha salido con {r.returncode}\n{r.stdout[-3000:]}\n{r.stderr[-3000:]}")
    if cual == "envoltorio":
        return P.envuelto(c, lectura).set_index("id")
    return P.solo(c, lectura).set_index("id")


def uno(esc: str, filas: list) -> None:
    cambios, lista, h, malos = UNO[esc]
    inv = P.DATOS / "inv1"
    base = P.base_con(esc, inv, cambios) if cambios else inv
    c = P.caja(esc, P.L1, lista)
    (c / "MIRA.txt").write_text(mira_sin_fugas(filas, esc, c, base, P.L1, "2027-09-24"))
    env = lee(c, base, P.L1, "2027-09-24", "envoltorio")
    mira_sin_fugas(filas, esc, c, base, P.L1, "2027-09-24", env)
    cuadran(filas, esc, c, P.L1)
    todos = P.envuelto(c, P.L1, "TODOS-LOS-DIAS").set_index("id")
    (c / "tfluc/preregistro/LEIDO.tsv").unlink()  # el sello del envoltorio cierra tambien confirma.py: se quita solo para comparar
    solo = lee(c, base, P.L1, "2027-09-24", "confirma")
    b = base / "base"
    mano = {"C2": M.c2(b, h, A, P.L1), "C6": M.c6(b, h, A, P.L1), "C18": M.c18(base / "s1", malos), "C19": M.c19(base / "s1", malos), "C20": M.c20(b, h, A, P.L1), "C26": M.c26(b, h, A, P.L1)}
    toca = {"limpio": [], "cinta": ["C2", "C6", "C20"], "precio": ["C2", "C6", "C20", "C26"], "segundos": ["C18", "C19"], "mes": [], "todo": list(mano)}[esc]
    for k, (n, x) in mano.items():
        fila(filas, esc, f"{k} envoltorio", env.loc[k, "n"], env.loc[k, "efecto"], n, x)
        fila(filas, esc, f"{k} confirma.py solo", solo.loc[k, "n"], solo.loc[k, "efecto"], n, x, k not in toca)
    iguales(filas, esc, "todos los dias (envoltorio) = confirma.py solo", todos, solo)
    if esc in ("limpio", "mes"):
        iguales(filas, esc, "envoltorio = confirma.py solo", env, solo)
    print(esc, "casos con los huecos puestos:", {k: int(x) for k, x in env["n"].items()}, flush=True)


def iguales(filas, esc, que, a, b) -> None:
    col = ["n", "n_ef", "valor", "control", "efecto", "li", "ls", "p", "p_holm"]
    ok = np.isclose(a[col].to_numpy(float), b[col].to_numpy(float), rtol=0, atol=0, equal_nan=True).all(1) & (a["veredicto"] == b["veredicto"]).to_numpy()
    filas.append({"escenario": esc, "que": que, "n": int(ok.sum()), "n_a_mano": len(ok), "igual": bool(ok.all()), "sale": "bien" if ok.all() else "FALLA"})
    print(filas[-1], flush=True)


# ------------------------------------------------------------------ lectura de 2028
OI_A, OI_Z = "2027-05-11 08:00", "2027-05-11 08:40"  # ocho lecturas: 5 a cero (ya NaN tras base.py) y 3 a medias; a los 15 min del ultimo cero vuelve bien
VP = "2027-10-06 09:00"  # 90 minutos sin velas


def oi_a_medias(x):
    x = np.array(x)
    i = M.m(OI_A) + 4 + 5 * np.arange(8)
    x[i[:5]] = np.nan
    x[i[5:]] = 0.5 * x[M.m(OI_A) - 1]
    return x


def oi_limpio(x):
    x = np.array(x)
    x[M.m(OI_A): M.m(OI_Z)] = np.nan
    return x


OI = {f"base/{s}_oi.npy": oi_a_medias for s in ("BTC", "ETH", "SOL")}
VENTANA = {f"base/BTC_{k}.npy": cambia(VP, "2027-10-06 10:30", np.nan) for k in "ohlc"}
DOS = {"limpio2": {}, "oi": OI, "ventana": VENTANA, "todo2": OI | VENTANA}


def dos(esc: str, filas: list, paso: str = "") -> None:
    inv, c, ref = P.DATOS / "inv2", P.PRUEBAS / esc, P.PRUEBAS / esc
    base = P.PRUEBAS / f"base-{esc}" if DOS[esc] else inv
    con_oi_malo, con_ventana = esc in ("oi", "todo2"), esc in ("ventana", "todo2")
    if con_oi_malo:
        ref = P.PRUEBAS / f"{esc}-mano"
    if paso in ("", "mira"):
        if DOS[esc]:
            P.base_con(esc, inv, DOS[esc])
        P.caja(esc, P.L2)
        (c / "MIRA.txt").write_text(mira_sin_fugas(filas, esc, c, base, P.L2, "2028-12-24"))
    if paso in ("", "lee"):
        lee(c, base, P.L2, "2028-12-24", "envoltorio")
    if paso in ("", "solo"):
        (c / "tfluc/preregistro/LEIDO.tsv").unlink()
        lee(c, base, P.L2, "2028-12-24", "confirma")
        if con_oi_malo:  # confirma.py solo con el OI limpiado a mano: de ahi salen los casos buenos
            limpio = P.base_con(esc + "-mano", inv, DOS[esc] | {k: oi_limpio for k in OI})
            P.caja(esc + "-mano", P.L2)
            lee(ref, limpio, P.L2, "2028-12-24", "confirma")
    if paso not in ("", "cuenta"):
        return
    env, solo = P.envuelto(c, P.L2).set_index("id"), P.solo(c, P.L2).set_index("id")
    mira_sin_fugas(filas, esc, c, base, P.L2, "2028-12-24", env)
    cuadran(filas, esc, c, P.L2)
    n, x = M.c35(base / "base", ref / f"solo/tfluc-futuro-{P.L2}/gq_casos.parquet", A, P.L2)
    fila(filas, esc, "C35 envoltorio", env.loc["C35", "n"], env.loc["C35", "efecto"], n, x)
    fila(filas, esc, "C35 confirma.py solo", solo.loc["C35", "n"], solo.loc["C35", "efecto"], n, x, not (con_oi_malo or con_ventana))
    if con_oi_malo and not con_ventana:
        iguales(filas, esc, "envoltorio = confirma.py solo con el OI limpiado a mano", env, P.solo(ref, P.L2).set_index("id"))
    if esc == "limpio2":
        iguales(filas, esc, "envoltorio = confirma.py solo", env, solo)
    print(esc, "casos:", {k: (int(env.loc[k, "n"]), int(solo.loc[k, "n"])) for k in env.index}, flush=True)


def main() -> None:
    for orden in sys.argv[1:]:
        (esc, _, paso), filas = orden.partition(":"), []
        if esc in UNO:
            uno(esc, filas)
        else:
            dos(esc, filas, paso)
        d = pd.DataFrame(filas, columns=None if filas else ["escenario", "que"])
        if SALIDA.exists():
            v = pd.read_csv(SALIDA, sep="\t")
            v = v[(v["escenario"] != esc) | (paso not in ("", "mira"))]
            d = pd.concat([v, d], ignore_index=True).drop_duplicates(["escenario", "que"], keep="last")
        SALIDA.parent.mkdir(exist_ok=True)
        d.to_csv(SALIDA, sep="\t", index=False, float_format="%.8g")
    if (d["sale"] != "bien").any():
        raise SystemExit("hay pruebas que fallan")


if __name__ == "__main__":
    main()
