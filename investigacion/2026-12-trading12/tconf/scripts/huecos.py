"""Los huecos: la lista con su fuente, y como se ponen entre base.py y las medidas. Los cuatro puntos de la auditoria. Ver preregistro/PROTOCOLO.md.

La lista (TSV: clase tipo moneda mercado desde hasta fuente) se hace mirando la cinta, las velas, el OI y el libro; nunca un resultado.
- clase `revisado`: ese tipo se ha mirado de `desde` a `hasta` (moneda y mercado con *). Sin eso, «no hay huecos» no significa nada.
- clase `hueco`: de `desde` (dentro) a `hasta` (fuera), UTC y minuto justo, sin dato. Un hueco es NaN, nunca 0.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

COLUMNAS = ["clase", "tipo", "moneda", "mercado", "desde", "hasta", "fuente"]
ORIGEN = pd.Timestamp("2020-01-01", tz="UTC")
CINTA = ["bin_perp", "byb_perp", "okx_perp", "bin_spot", "byb_spot", "okx_spot"]
MERCADOS = {"cinta": CINTA, "precio": ["bin_perp", "bin_spot"], "oi": ["bin_perp", "byb_perp"], "libro": ["bin_perp"]}
DIA = 1440
RACHA, VENTANA_OI, SALTO_OI = 7, 30, 0.10  # minutos sin lectura que son una falta (llega cada 5), sospecha tras la racha y cuanto puede separarse
ADELANTE = 3 * DIA + 60  # lo que gq.recorrido exige que quede de dato tras T
VISITA = 168 * 60  # lo que r.ultima_visita mira hacia atras
SEGUNDOS = ["c", "sc", "d_bin_perp", "d_bin_spot"]  # si a un dia le falta un minuto de algo de esto, sus segundos no valen


def minuto(x) -> int:
    t = pd.Timestamp(x)
    t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    if t != t.floor("min"):
        raise ValueError(f"no es un minuto justo: {x}")
    return int((t - ORIGEN).total_seconds() // 60)


def fecha(i: int) -> str:
    return (ORIGEN + pd.Timedelta(minutes=int(i))).strftime("%Y-%m-%dT%H:%MZ")


def lista(f: Path, monedas: list[str]) -> pd.DataFrame:
    """La lista comprobada fila a fila, con a y z en minutos. Una fila mal escrita no se salta: para."""
    d = pd.read_csv(f, sep="\t", dtype=str, keep_default_na=False)
    if list(d.columns) != COLUMNAS:
        raise ValueError(f"columnas {list(d.columns)}; tienen que ser {COLUMNAS}")
    mal = []
    for n, x in enumerate(d.to_dict("records"), 2):
        if x["clase"] not in ("revisado", "hueco") or x["tipo"] not in MERCADOS:
            mal.append(f"linea {n}: clase o tipo que no existe")
        elif not x["fuente"].strip():
            mal.append(f"linea {n}: falta la fuente")
        elif x["clase"] == "revisado" and (x["moneda"], x["mercado"]) != ("*", "*"):
            mal.append(f"linea {n}: lo revisado se dice de todas las monedas y mercados (* y *)")
        elif x["clase"] == "hueco" and (x["moneda"] not in [*monedas, "*"] or x["mercado"] not in MERCADOS[x["tipo"]]):
            mal.append(f"linea {n}: {x['tipo']} no se usa de {x['moneda']} {x['mercado']}")
        else:
            try:
                if minuto(x["desde"]) >= minuto(x["hasta"]):
                    mal.append(f"linea {n}: acaba antes de empezar")
            except ValueError as e:
                mal.append(f"linea {n}: {e}")
    if mal:
        raise ValueError("; ".join(mal))
    return d.assign(a=[minuto(x) for x in d["desde"]], z=[minuto(x) for x in d["hasta"]])


def revisado_hasta(d: pd.DataFrame, tipo: str, desde: int) -> int:
    """Primer minuto SIN revisar de ese tipo, contando seguido desde `desde`."""
    q = d[(d["clase"] == "revisado") & (d["tipo"] == tipo)].sort_values("a")
    for a, z in zip(q["a"], q["z"], strict=True):
        if a <= desde < z:
            desde = z
    return desde


def series(tipo: str, mercado: str) -> list[str]:
    if tipo == "cinta":  # el precio del contado (sc) es el cierre de su cinta
        return ["d_" + mercado, "v_" + mercado] + (["sc"] if mercado == "bin_spot" else [])
    if tipo == "precio":
        return ["sc"] if mercado == "bin_spot" else ["o", "h", "l", "c"]
    return ["oi" if mercado == "bin_perp" else "oi_bybit"] if tipo == "oi" else []


def regla_oi(x: np.ndarray, desde: int) -> tuple[np.ndarray, list[int]]:
    """Punto (b). Tras una racha de lecturas que faltan, fuera las de los 30 minutos siguientes a la ultima que falta que se
    separen mas de un 10 % de la ultima buena de antes. Devuelve la serie y los minutos quitados. Solo mira hacia atras."""
    x, fuera = np.array(x, dtype=float), []
    antes = np.flatnonzero(np.isfinite(x[:desde]))[-1:]
    p = np.r_[antes, desde + np.flatnonzero(np.isfinite(x[desde:]))].astype(int)
    if not len(p):
        return x, fuera
    buena, antes_de_la_racha, previa, hasta = x[p[0]], x[p[0]], p[0], -1
    for i in p[1:]:
        if i - previa > RACHA:
            antes_de_la_racha, hasta = buena, i - 5 + VENTANA_OI
        if i <= hasta and abs(x[i] - antes_de_la_racha) > SALTO_OI * antes_de_la_racha * (1 + 1e-9):  # un 10 % justo no pasa de un 10 %
            fuera.append(int(i))
        else:
            buena = x[i]
        previa = i
    x[fuera] = np.nan
    return x, fuera


def _enlaza(origen: Path, destino: Path) -> None:
    """La base entera, por enlaces: lo que cambia se escribe aparte y la entera no se toca nunca."""
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    for f in sorted(origen.iterdir()):
        os.symlink(f.resolve(), destino / f.name)


def _escribe(f: Path, guarda) -> None:
    f.unlink()
    guarda(f)


def pon(entera: Path, salida: Path, d: pd.DataFrame, monedas: list[str], desde: int, meses: list[str], rejillas: Path) -> pd.DataFrame:
    """Puntos (a), (b) y (d): copia de la base con los huecos puestos. Devuelve lo que ha quitado: dia, serie, minutos y por que."""
    _enlaza(entera, salida / "base")
    notas = []
    h = d[d["clase"] == "hueco"]
    for s in monedas:
        que: dict[str, list] = {}
        for x in h[h["moneda"].isin([s, "*"])].to_dict("records"):
            for k in series(x["tipo"], x["mercado"]):
                que.setdefault(k, []).append((x["a"], x["z"], f"lista, {x['tipo']} {x['mercado']}: {x['fuente']}"))
        for k in sorted({*que, "oi"}):
            f = salida / "base" / f"{s}_{k}.npy"
            if not f.exists():
                continue  # la base de la prueba no lleva volumenes: nadie los lee
            x = np.load(f)
            for a, z, por in que.get(k, []):
                for dia in range(a // DIA, (z - 1) // DIA + 1):
                    r = slice(max(a, dia * DIA), min(z, (dia + 1) * DIA, len(x)))
                    if n := int(np.isfinite(x[r]).sum()):
                        notas.append((dia, f"{s}_{k}", n, por))
                    x[r] = np.nan
            if k == "oi":
                x, fuera = regla_oi(x, desde)
                for dia in sorted({i // DIA for i in fuera}):
                    notas.append((dia, f"{s}_oi", sum(i // DIA == dia for i in fuera), "regla de los 30 minutos tras una racha sin lectura"))
                if not fuera and k not in que:
                    continue
            _escribe(f, lambda g, x=x: np.save(g, x))
    libro = h[h["tipo"] == "libro"]
    if len(libro):
        f = salida / "base/prof_BTC.parquet"
        p = pd.read_parquet(f)
        queda = np.ones(len(p), bool)
        for x in libro.to_dict("records"):
            q = ((p["t"] >= x["a"] * 60) & (p["t"] < x["z"] * 60)).to_numpy()
            for dia, n in p.loc[q & queda, "t"].floordiv(86400).astype(int).value_counts(sort=False).items():
                notas.append((dia, "prof_BTC", int(n), f"lista, libro: {x['fuente']}"))
            queda &= ~q
        _escribe(f, lambda g: p[queda].to_parquet(g))
    notas += segundos(rejillas, salida, meses)
    return pd.DataFrame(notas, columns=["dia", "serie", "quitados", "motivo"])


def segundos(rejillas: Path, salida: Path, meses: list[str]) -> list[tuple]:
    """Punto (d). El codigo congelado lee como 0 un segundo sin dato: el dia que tiene un hueco se quita entero, en futuros y en contado."""
    s1 = salida / "s1"
    if s1.exists():
        shutil.rmtree(s1)
    s1.mkdir(parents=True)
    notas, b = [], {k: np.load(salida / "base" / f"BTC_{k}.npy", mmap_mode="r") for k in SEGUNDOS} if meses else {}
    for mes in meses:
        ini, dias = minuto(mes + "-01"), pd.Period(mes).days_in_month
        malos = {j: [k for k in SEGUNDOS if not np.isfinite(b[k][ini + j * DIA: ini + (j + 1) * DIA]).all()] for j in range(dias)}
        for k in ("futuros", "spot"):
            nom = f"s1_{k}_BTC_{mes}.npz"
            with np.load(rejillas / nom) as z:
                g = {q: z[q] for q in z.files}
            if any(len(x) != dias * 86400 for x in g.values()):
                raise ValueError(f"{nom}: no trae {dias} dias de segundos")
            if not any(malos.values()):
                os.symlink((rejillas / nom).resolve(), s1 / nom)
                continue
            for j, faltan in malos.items():
                if faltan:
                    notas.append((ini // DIA + j, f"s1_{k}", 86400, "dia entero de segundos: falta algun minuto de " + ", ".join(faltan)))
                    for x in g.values():
                        x[j * 86400: (j + 1) * 86400] = np.nan
            np.savez(s1 / nom, **g)
    return notas


def sin_precio(base: Path, s: str) -> np.ndarray:
    """Minutos sin precio acumulados: elemento i = cuantos hay antes del minuto i."""
    mal = sum(~np.isfinite(np.load(base / f"{s}_{k}.npy", mmap_mode="r")) for k in "ohlc") > 0
    return np.r_[0, np.cumsum(mal)]


def marca(d: pd.DataFrame, base: Path, desde: int, atras: int = 1) -> tuple[pd.DataFrame, int]:
    """Punto (c). t1 = -2, la marca congelada de «ventana sin dato», en cada caso (zona o placebo) de la ventana futura cuya
    ventana FIJA [e - atras, e + 3 dias + 60 min) tiene un minuto sin precio. Devuelve los casos y cuantas zonas ha quitado."""
    d, toca = d.copy(), np.zeros(len(d), bool)
    for s in d["s"].unique():
        ac = sin_precio(base, s)
        q = np.flatnonzero((d["s"] == s) & (d["e"] >= desde))
        e = d["e"].to_numpy()[q]
        toca[q] = ac[np.minimum(e + ADELANTE, len(ac) - 1)] > ac[np.maximum(e - atras, 0)]
    toca &= d["t1"].to_numpy() != -2
    d.loc[toca, "t1"] = -2
    return d, int((toca & (d["juego"] == 0)).sum())
