"""De la cifra vieja a la nueva: todas las tablas de los estudios repetidos, brazo contra brazo.

    compara.py puerta     las tablas del brazo `viejo` contra las publicadas en su commit: letra por letra (PUERTA.tsv)
    compara.py tablas     CONTRASTES.tsv (n, efecto, IC, Holm y clase), CIFRAS.tsv (toda cifra que cambia) y TABLAS.tsv (cuantas no)
    compara.py bytes A B  dos arboles de corridas distintas: mismos bytes en todas las tablas (DOS_CORRIDAS.tsv)
"""
from __future__ import annotations

import csv
import hashlib
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

from prepara import AQUI, ARBOL, COMMITS, REPO, T12

TBAL = ["D1_CONTRASTES", "D1_NIVELES", "D2_TAMANOS", "D2_EJEMPLO_1M", "D2_VIGENTES", "D3_FIJOS", "D3_COBERTURA", "A0_IDENTIDAD", "A_CONTRASTES", "A_EXPLORATORIO", "T49_PREGUNTAS",
        "T48_MAPAS", "E_CONTRASTES", "C_TAMANOS", "CONFIRMA_USADO"]
T52 = ["T52_frecuencia", "T52_valor", "T52_contrastes", "T52_Q1", "T52_Q2", "T52_Q3", "T52_Q4", "T52_Q5", "T52_huecos"]
USADO = ["REP2_usado_T52", "REP2_usado_frecuencia", "REP2_usado_avisos"]
TCTX = ["q54_1_quien", "q54_2_aguantar", "q54_2_por_lado", "q54_3_largos_oi", "q54_3_liquidaciones", "q54_4_rango", "q54_5_rasgos", "q54_5_trampas", "q54_familia", "q56_1_completa",
        "q56_1_control", "q56_2_cascada", "q56_2_cotejo", "q56_2_real", "q56_3_curva", "q56_3_escape", "q56_4_correlacion", "q56_5_sol", "q56_familia", "q56_purga", "b_estabilidad",
        "b_familia", "b_perfil", "b_regimen", "b_sesiones", "r_robustez", "r_rodante"]
T52A = ["SIGMA4H", "FRECUENCIA"]
JUEGO = {"tbalc": ("", TBAL), "tdisc": ("tablas/", T52), "t52a": ("tablas/", T52A), "tctxc": ("resultados/", TCTX)}
FUERA = {"segundos"}  # tiempos de maquina
CLAVES = {"tercil", "valor", "ano", "horas", "grupo", "corte", "hora", "dia", "tercil_previo"}  # numericas que son clave y no cifra
TEXTO = {"nota", "clase", "clase_c", "mantiene", "descartada", "veredicto", "calibrada", "pasa_de_10", "p_holm", "n_us", "holm", "que_ventaja"}


def lee(p: Path) -> list[dict]:
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def numero(x: str) -> float | None:
    try:
        return float(x)
    except ValueError:
        return None


def claves(filas: list[dict]) -> list[str]:
    cab = list(filas[0])
    return [c for c in cab if c not in TEXTO and c not in FUERA and (c in CLAVES or any(numero(r[c]) is None and r[c] not in ("", "NA") for r in filas))]


def indice(filas: list[dict], ks: list[str]) -> dict:
    out, veces = {}, Counter()
    for r in filas:
        k = " · ".join(r[c] for c in ks)
        veces[k] += 1
        out[k, veces[k]] = r
    return out


def igual(a: str, b: str) -> bool:
    x, y = numero(a), numero(b)
    return a == b or (x is not None and y is not None and (x == y or (x != x and y != y)))


def escribe(nombre: str, cab: list[str], filas: list[list]) -> None:
    with open(AQUI / nombre, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter="\t", lineterminator="\n")
        w.writerow(cab)
        w.writerows(filas)


def puerta() -> None:
    filas = []
    for e, (sub, ts) in JUEGO.items():
        for t in ts:
            ruta = f"{T12}/{e}/{sub}{t}.tsv"
            pub = subprocess.run(["git", "-C", str(REPO), "show", f"{COMMITS[e][0]}:{ruta}"], check=True, capture_output=True).stdout
            mio = (ARBOL / "viejo" / ruta).read_bytes()
            nota = ""
            if pub != mio:
                a, b = (list(csv.DictReader(x.decode().splitlines(), delimiter="\t")) for x in (pub, mio))
                dif = [(i, c, x[c], y[c]) for i, (x, y) in enumerate(zip(a, b, strict=False)) for c in x if x[c] != y.get(c)]
                nota = f"{len(a)} y {len(b)} filas; {len(dif)} celdas distintas: {dif[:4]}"
                if len(a) == len(b) and {d[1] for d in dif} <= FUERA:
                    nota = "solo cambia el tiempo de maquina (segundos)"
            filas.append([e, t, "si" if pub == mio else ("cifras si" if nota.startswith("solo") else "NO"), nota])
    escribe("PUERTA.tsv", ["estudio", "tabla", "igual_letra_por_letra", "nota"], filas)
    print(Counter(x[2] for x in filas))
    for x in filas:
        if x[2] == "NO":
            print(x)


def contraste(e: str, x: dict) -> tuple:
    """(contraste, tipo, tramo, n, efecto, lo, hi, holm, clase) de una fila de HIPOTESIS (TBAL) o de T52_contrastes."""
    if e == "tbalc":
        return x["id"] + " · " + x["hipotesis"], x["tipo"], x["tramo"], x["n"], x["efecto"], x["lo"], x["hi"], x["p_holm"], x["clase"]
    return x["hipotesis"] + " · " + x["que"], x["familia"], x["tramo"], x["n"], x["efecto"], x["li"], x["ls"], x["holm"], x["clase"]


def tablas() -> None:
    con, cif, res = [], [], []
    cab = ["estudio", "contraste", "tipo", "tramo"]
    for e, f in (("tbalc", "HIPOTESIS.tsv"), ("tdisc", "tablas/T52_contrastes.tsv")):
        fs = [lee(ARBOL / b / T12 / e / f) for b in ("viejo", "nuevo")]
        if e == "tbalc":  # lo que no se repite (T39 y las escaleras del libro propio) no entra
            fs = [[x for x in y if x["origen"] not in ("T39_RANGOS.tsv", "B_EXPLORATORIO.tsv") and "ESCALERA" not in x["origen"]] for y in fs]
        a, b = ({(k[0], k[1], k[2]): k for k in (contraste(e, x) for x in y)} for y in fs)
        assert len(a) == len(fs[0]) and set(a) == set(b), (e, len(a), len(fs[0]), sorted(set(a) ^ set(b))[:4])
        for k in a:
            con.append([e, *k, "", *a[k][3:], *b[k][3:], "", "", "", "", "", "", "si" if a[k][8] != b[k][8] else "no"])
    for fam in ("q54_familia", "q56_familia", "b_familia"):
        tres = [{(x["familia"], x["celda"]): x for x in lee(ARBOL / b / T12 / "tctxc" / "resultados" / f"{fam}.tsv")} for b in ("viejo", "nuevo", "con")]
        for k in tres[0]:
            for t, s in (("ajuste", "aj"), ("seleccion", "se"), ("tramo ya usado", "us")):
                v = [[y[k][f"n_{s}"], y[k][f"est_{s}"], y[k][f"lo_{s}"], y[k][f"hi_{s}"], y[k]["p_holm"] if s == "aj" else "", y[k]["mantiene"] if s == "us" else y[k]["clase"]] for y in tres]
                con.append(["tctxc", k[1], k[0], t, "", *v[0], *v[1], *v[2], "si" if len({x[5] for x in v}) > 1 else "no"])
    lado = ["n", "efecto", "lo", "hi", "holm", "clase"]
    escribe("CONTRASTES.tsv", [*cab, "_", *(f"{c}_vieja" for c in lado), *(f"{c}_nueva" for c in lado), *(f"{c}_nueva_con_OI_de_la_cinta" for c in lado), "cambia_de_clase"], con)
    for e, (sub, ts) in JUEGO.items():
        for t in ts + (USADO if e == "tdisc" else []):
            for brazo in ("nuevo", "con") if e == "tctxc" else ("nuevo",):
                a, b = (lee(ARBOL / x / T12 / e / f"{sub}{t}.tsv") for x in ("viejo", brazo))
                ks = claves(a)
                ia, ib = indice(a, ks), indice(b, ks)
                n = cambian = 0
                peor = 0.0
                for k in [*ia, *(x for x in ib if x not in ia)]:
                    for c in [c for c in a[0] if c not in ks and c not in FUERA]:
                        x, y = ia.get(k, {}).get(c, "(no estaba)"), ib.get(k, {}).get(c, "(ya no esta)")
                        n += 1
                        if not igual(x, y):
                            cambian += 1
                            p, q = numero(x), numero(y)
                            if p and q is not None and q == q:
                                peor = max(peor, abs(q / p - 1))
                            cif.append([e, t, brazo, k[0] + (f" #{k[1]}" if k[1] > 1 else ""), c, x, y])
                res.append([e, t, brazo, len(a), len(b), n, cambian, f"{100 * peor:.3g}"])
                (AQUI / "nuevas" / brazo / e).mkdir(parents=True, exist_ok=True)
                shutil.copy(ARBOL / brazo / T12 / e / f"{sub}{t}.tsv", AQUI / "nuevas" / brazo / e)
    escribe("CIFRAS.tsv", ["estudio", "tabla", "brazo", "fila", "cifra", "vieja", "nueva"], cif)
    escribe("TABLAS.tsv", ["estudio", "tabla", "brazo", "filas_viejas", "filas_nuevas", "cifras", "cambian", "mayor_cambio_pct"], res)
    for x in res:
        print(*x, sep="\t")
    print("contrastes:", len(con), "cambian de clase:", [x[:4] + [x[10], x[16], x[22]] for x in con if x[-1] == "si"])


def dos(a: str, b: str) -> None:
    filas = []
    for brazo in ("nuevo", "con"):
        for e, (sub, ts) in JUEGO.items():
            if not (Path(a) / brazo / T12 / e).exists():
                continue
            for t in ts + (USADO if e == "tdisc" else []):
                x, y = (Path(r) / brazo / T12 / e / f"{sub}{t}.tsv" for r in (a, b))
                if t in ("FRECUENCIA",):
                    h = [hashlib.sha256(repr([{c: v for c, v in f.items() if c not in FUERA} for f in lee(p)]).encode()).hexdigest() for p in (x, y)]
                else:
                    h = [hashlib.sha256(p.read_bytes()).hexdigest() for p in (x, y)]
                filas.append([brazo, e, t, h[0], "si" if h[0] == h[1] else "NO"])
    escribe("DOS_CORRIDAS.tsv", ["brazo", "estudio", "tabla", "sha256", "igual_en_la_segunda"], filas)
    print(Counter(x[4] for x in filas), [x[:3] for x in filas if x[4] == "NO"])


if __name__ == "__main__":
    {"puerta": puerta, "tablas": tablas, "bytes": lambda: dos(*sys.argv[2:4])}[sys.argv[1]]()
