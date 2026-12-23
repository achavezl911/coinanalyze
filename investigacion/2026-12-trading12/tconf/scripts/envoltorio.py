"""La lectura futura de tfluc cumpliendo sus reglas, sin tocar su codigo. Ver preregistro/PROTOCOLO.md.

  envoltorio.py mira FECHA   que dias hay, cuales se quitan y por que, cuantos casos tendria cada celda y desde cuando se podria leer.
                             No calcula ni ensena ningun resultado. Se puede correr cualquier dia y las veces que haga falta.
  envoltorio.py lee FECHA    hace esa lectura UNA vez y la sella. Si se corto a la mitad, termina esa misma, con los mismos bytes.

Sale con 0 si ha ido bien, 2 si no se lee y no se gasta nada, y 3 si la lectura ya esta abierta o hecha y no se puede seguir.
"""
from __future__ import annotations

import fcntl
import json
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import estudio as S
import huecos as H
import numpy as np
import pandas as pd

AQUI = S.AQUI
DATOS = Path(os.environ.get("TCONF_DATOS", "/datos/investigacion/trading12/tconf"))
PROPIOS = ["scripts/envoltorio.py", "scripts/estudio.py", "scripts/huecos.py", "scripts/cuentas.py", "scripts/mide_gq.py"]


class NoSeLee(Exception):
    """No toca, no se puede o falta algo: no se ha gastado nada (codigo 2) o la lectura ya estaba abierta o hecha (codigo 3)."""

    def __init__(self, texto: str, codigo: int = 2):
        super().__init__(texto)
        self.codigo = codigo


def ahora() -> datetime:
    return datetime.now(UTC)


class Lectura:
    """Una lectura: sus carpetas, su lista de huecos y el estudio congelado ya importado con su entorno."""

    def __init__(self, fecha: str):
        self.e = S.carga()
        if fecha not in self.e["lecturas"]:
            raise NoSeLee(f"no existe la lectura {fecha}; hay {', '.join(self.e['lecturas'])}")
        if mal := S.distintos(self.e):
            raise NoSeLee("el estudio no es el congelado: " + "; ".join(mal))
        self.fecha, self.hasta = fecha, self.e["lecturas"][fecha]["hasta"]
        self.datos = DATOS / fecha
        self.entera, self.con = self.datos / "entera", self.datos / "con-huecos"
        self.f_lista = AQUI / f"huecos/{fecha}.tsv"
        self.sello = AQUI / f"lecturas/{fecha}"
        self.rejillas = Path(os.environ.get("TFLU_REJILLAS", "/datos/investigacion/trading12/tctx"))
        meses = self.e["lecturas"][fecha]["segundos"]
        self.meses = [m for m in meses if all((self.rejillas / f"s1_{k}_BTC_{m}.npz").exists() for k in ("futuros", "spot"))]
        self.sin_segundos = [m for m in meses if m not in self.meses]  # antes de tiempo todavia no estan: `mira` cuenta lo que hay
        self.env = S.entorno(self.e, fecha, self.con, self.datos / "medida")
        self.K = S.importa(self.e, self.env)
        self.a, self.z = H.minuto(self.e["desde"]), H.minuto(self.hasta)
        self.atras = self.a - self.e["mirada_atras_dias"] * H.DIA
        self.celdas = S.celdas(self.e, fecha)
        if not self.f_lista.exists():
            raise NoSeLee(f"falta la lista de huecos huecos/{fecha}.tsv; si no hay ninguno, tiene que decirlo con sus filas `revisado`")
        try:
            self.lista = H.lista(self.f_lista, self.K.ACTIVOS)
        except ValueError as x:
            raise NoSeLee(f"la lista de huecos esta mal: {x}") from x
        self.revisado = {t: H.revisado_hasta(self.lista, t, self.atras) for t in H.MERCADOS}

    # ---------------------------------------------------------------- datos
    def insumos(self) -> list[Path]:
        import comun as C

        fs = [f for s in C.ACTIVOS for f in (C.V2 / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet")]
        fs += [f for s in C.ACTIVOS for c, p in (("klines", "1m-"), ("metrics", "metrics-"), ("funding", "fundingRate-")) for f in (C.VISION / c).glob(f"{s}USDT-{p}*.zip")]
        fs += [*(C.VISION / "bookdepth").glob("BTCUSDT-bookDepth-*.zip"), *(C.OFICIAL / f"bybit_ratio_cuentas_1h_{s}USDT.csv" for s in C.ACTIVOS)]
        return sorted(fs) + [self.rejillas / f"s1_{k}_BTC_{m}.npz" for m in self.meses for k in ("futuros", "spot")]

    def prepara(self) -> None:
        """La base del estudio (entera, sin tocar) y su copia con los huecos. Si los ficheros de origen son los mismos, no se rehace."""
        foto = json.dumps([[str(f), f.stat().st_size, f.stat().st_mtime_ns] for f in self.insumos()])
        hecha = self.entera / "HECHA.json"
        if not hecha.exists() or hecha.read_text() != foto:
            shutil.rmtree(self.entera, ignore_errors=True)
            self.entera.mkdir(parents=True)
            self.K.corre([("base", "prof", *self.K.ACTIVOS)], self.env | {"TFLU_SALIDA": str(self.entera)})
            hecha.write_text(foto)
        s1 = self.entera / "s1"
        if not s1.exists():
            s1.symlink_to(self.rejillas)
        shutil.rmtree(self.con, ignore_errors=True)
        self.quitado = H.pon(self.entera / "base", self.con, self.lista, self.K.ACTIVOS, self.atras, self.meses, self.rejillas)

    def cobertura(self) -> dict[str, float]:
        """La cuenta de confirma.py, sobre la base CON los huecos: un hueco dicho no es dato."""
        return self.K.cobertura(self.con / "base", self.hasta)

    def cuenta(self) -> pd.DataFrame:
        import cuentas

        if "gq" in set(self.celdas["guion"]):
            self.K.corre([("zonas",)], self.env)
        return cuentas.cuenta(self.celdas)

    def dias(self) -> pd.DataFrame:
        """Dia a dia, de la mirada atras al final: que serie no tiene todos sus minutos y por que (la lista o el propio origen)."""
        filas = []
        for s in self.K.ACTIVOS:
            for k in ["c", "sc", "oi", *("d_" + m for m in self.K.MERCADOS)]:
                ent, con = (np.isfinite(np.load(d / "base" / f"{s}_{k}.npy", mmap_mode="r")[self.atras: self.z]) for d in (self.entera, self.con))
                if k == "oi":
                    ent, con = (x.reshape(-1, 5).any(1) for x in (ent, con))
                x = pd.DataFrame({"dia": np.arange(self.atras, self.z, 5 if k == "oi" else 1) // H.DIA, "ent": ent, "con": con}).groupby("dia").agg(todos=("con", "size"), ent=("ent", "sum"), con=("con", "sum"))
                x = x[x["con"] < x["todos"]]
                filas.append(pd.DataFrame({"dia": x.index, "serie": f"{s}_{k}", "faltan": x["todos"] - x["con"], "de": x["todos"], "del_origen": x["todos"] - x["ent"]}))
        return pd.concat(filas, ignore_index=True)

    # ---------------------------------------------------------------- sello
    def leidas(self) -> list[str]:
        return pd.read_csv(self.K.LEIDO, sep="\t")["lectura"].tolist() if self.K.LEIDO.exists() else []

    def abierta(self) -> dict | None:
        """La apertura de esta lectura, si la hay: en el repositorio o en la carpeta de datos (que comparten todos los arboles)."""
        for f in (self.sello / "APERTURA.json", self.datos / "APERTURA.json"):
            if f.exists():
                x = json.loads(f.read_text())
                if x["arbol"] != str(AQUI):
                    raise NoSeLee(f"la lectura {self.fecha} esta abierta desde otro arbol ({x['arbol']}, {x['utc']})", 3)
                return x
        return None

    def huella(self) -> dict:
        """Todo lo que decide la cifra: si dos huellas son iguales, la lectura es la misma."""
        base = {str(f.relative_to(self.con)): S.sha(f) for c in ("base", "s1") for f in sorted((self.con / c).iterdir()) if f.name != "resumen.json" and not f.name.startswith("gc_")}
        return {"estudio": S.sha(S.FICHERO), "lista": S.sha(self.f_lista), "codigo": {f: S.sha(AQUI / f) for f in PROPIOS}, "base_con_huecos": base}

    def sin_commit(self) -> list[str]:
        """La lista, el estudio y el codigo tienen que estar guardados en git ANTES de leer (regla del dato, seccion 4)."""
        rutas = [str(AQUI / x) for x in ("scripts", "estudio", "huecos", "preregistro")] + [str(self.e["raiz"] / x) for x in ("scripts", "preregistro/CONGELADO.tsv", "PREREGISTROS.tsv")]
        r = subprocess.run(["git", "-C", str(AQUI), "status", "--porcelain", "--untracked-files=all", "--", *rutas], capture_output=True, text=True)
        return ["no hay repositorio git"] if r.returncode else r.stdout.split("\n")[:-1]

    def abre(self, huella: dict) -> dict:
        """Sella ANTES de medir. Modo x: si dos llegaran aqui a la vez, solo una crea el fichero."""
        commit = subprocess.run(["git", "-C", str(AQUI), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        x = {"lectura": self.fecha, "utc": f"{ahora():%Y-%m-%dT%H:%M:%SZ}", "arbol": str(AQUI), "commit": commit, "huella": huella}
        with (self.datos / "APERTURA.json").open("x") as f:
            f.write(json.dumps(x, indent=1))
        return x

    def anota(self, x: dict, mirada: pd.DataFrame) -> None:
        """Lo que se sella en el repositorio. Si un corte lo dejo a medias, se vuelve a escribir igual: la huella ya se ha comprobado."""
        self.sello.mkdir(parents=True, exist_ok=True)
        (self.sello / "APERTURA.json").write_text(json.dumps(x, indent=1))
        if self.fecha not in self.leidas():  # con esto confirma.py solo se niega tambien
            with self.K.LEIDO.open("a") as f:
                if f.tell() == 0:
                    f.write("lectura\tutc\tsha_congelado\n")
                f.write(f"{self.fecha}\t{x['utc']}\t{S.sha(self.e['raiz'] / 'preregistro/CONGELADO.tsv')}\n")
        mirada.to_csv(self.sello / "MIRADA.tsv", sep="\t", index=False)
        self.quitado.to_csv(self.sello / "QUITADO.tsv", sep="\t", index=False)
        shutil.copy(self.f_lista, self.sello / "HUECOS.tsv")
        pd.DataFrame([[str(f), f.stat().st_size, S.sha(f)] for f in self.insumos()], columns=["fichero", "bytes", "sha256"]).to_csv(self.sello / "INSUMOS.tsv", sep="\t", index=False)

    # ---------------------------------------------------------------- medida
    def guiones(self) -> list[tuple[str, ...]]:
        q = set(self.celdas["guion"])
        return [("zonas",)] * ("gq" in q) + [(g, "futuro") for g in ("e", "e2", "eq", "f", "gq", "r") if g in q]

    def mide(self, salida: Path, tablas: Path, con_marca: bool) -> pd.DataFrame:
        """Los guiones congelados sobre una base, en su orden, y su veredicto. Con marca, gq pasa por mide_gq.py (punto (c))."""
        shutil.rmtree(tablas, ignore_errors=True)
        tablas.mkdir(parents=True)
        env = S.entorno(self.e, self.fecha, salida, tablas)
        for g in self.guiones():
            if g[0] == "gq" and con_marca:
                print("corre mide_gq futuro", flush=True)
                subprocess.run(["bash", str(self.e["raiz"] / "scripts/py.sh"), str(AQUI / "scripts/mide_gq.py"), "futuro"], check=True,
                               env=os.environ | env | {"TCONF_GUIONES": str(self.e["raiz"] / "scripts")}, stdout=subprocess.DEVNULL)
            else:
                self.K.corre([g], env)
        q = self.K.congelado()
        q = q[q["lectura"] == self.fecha]
        return self.K.veredicto(q.merge(self.K.tablas(tablas).drop(columns=["estado"]), on=self.K.CLAVE, how="left"))


# -------------------------------------------------------------------- ordenes
def pegas(x: Lectura, n: pd.DataFrame) -> list[str]:
    """Lo que impide leer con los datos de hoy, aparte de la fecha."""
    mal = [f"la lista no dice que se haya revisado {t} despues de {H.fecha(z)}" for t, z in x.revisado.items() if z < x.z]
    mal += [f"faltan los segundos de BTC de {m}" for m in x.sin_segundos]
    mal += [f"{k} tiene el {100 * v:.1f} % de sus minutos y hace falta el {100 * x.e['cobertura']:.0f} %" for k, v in x.cobertura().items() if v < x.e["cobertura"]]
    if len(corta := n[~n["llega"]]):
        mal.append("no llegan a su minimo " + ", ".join(f"{f.id} (n {f.n}, n_ef {f.n_ef})" for f in corta.itertuples()) + "; las reglas congeladas no dejan leer por partes, asi que espera la lectura entera")
    return mal


def desde_cuando(x: Lectura, n: pd.DataFrame) -> list[str]:
    """La fecha de la lectura si la celda llega; si no, cuando llegaria al ritmo de los dias que ya hay."""
    con = np.isfinite(np.load(x.con / "base/BTC_c.npy", mmap_mode="r")[x.a: x.z])
    dias = (len(con) - int(np.argmax(con[::-1]))) / H.DIA if con.any() else 0
    out = []
    for f in n.itertuples():
        if f.llega:
            out.append(x.fecha)
            continue
        falta = max(f.minimo_n / f.n, f.minimo_n_ef / f.n_ef) if min(f.n, f.n_ef) else np.inf
        cuando = f"{pd.Timestamp(x.e['desde']) + pd.Timedelta(days=int(np.ceil(dias * falta))):%Y-%m-%d}" if np.isfinite(falta) and dias else ""
        out.append("todavia no hay casos" if not cuando else x.fecha if cuando <= x.hasta else f"{cuando}, fuera de la ventana: pide congelar otra fecha")
    return out


def con_cerrojo(fecha: str, hace) -> int:
    """Una orden cada vez, tambien entre arboles distintos: `mira` rehace la copia con huecos que `lee` puede estar usando."""
    x = Lectura(fecha)
    x.datos.mkdir(parents=True, exist_ok=True)
    with (x.datos / "cerrojo").open("w") as c:
        try:
            fcntl.flock(c, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise NoSeLee(f"hay otra orden en marcha con la lectura {fecha}") from None
        return hace(x)


def mira(x: Lectura) -> int:
    fecha = x.fecha
    estado = "hecha" if (x.sello / "CIERRE.json").exists() else "abierta y sin terminar" if x.abierta() else "sin leer"
    print(f"Lectura {fecha}: {estado}. Ventana {x.e['desde']} a {x.hasta} (sin incluir), con {x.e['mirada_atras_dias']} dias de mirada atras. Hoy es {ahora():%Y-%m-%d}.")
    x.prepara()
    d, q = x.dias(), x.quitado
    print(f"\nHuecos de la lista: {int((x.lista['clase'] == 'hueco').sum())}. Revisado hasta: " + ", ".join(f"{t} {H.fecha(z)}" for t, z in x.revisado.items()))
    fin = {}
    for s, g in d.groupby("serie"):  # los dias vacios del final son dias que aun no han llegado
        vacios = g.loc[g["faltan"] == g["de"], "dia"].to_numpy()
        ult = x.z // H.DIA
        while len(vacios) and vacios[-1] == ult - 1:
            ult, vacios = ult - 1, vacios[:-1]
        fin[s] = ult
    print("Hay dato hasta el " + (H.fecha(min(fin.values()) * H.DIA)[:10] if fin else x.hasta) + " (sin incluir) en todas las series.")
    d = d[d["dia"] < d["serie"].map(fin)]
    por = q.groupby(["dia", "serie"])["motivo"].agg(lambda m: "; ".join(sorted(set(m)))) if len(q) else pd.Series(dtype=object)
    filas = [{"dia": H.fecha(f.dia * H.DIA)[:10], "serie": f.serie, "sin dato": f"{f.faltan} de {f.de}", "por que": "; ".join([*([por[f.dia, f.serie]] if (f.dia, f.serie) in por.index else []), *([f"{f.del_origen} no estan en el origen"] if f.del_origen else [])])}
             for f in d.itertuples()]
    filas += [{"dia": H.fecha(f.dia * H.DIA)[:10], "serie": f.serie, "sin dato": str(f.quitados), "por que": f.motivo} for f in q[q["serie"].str.startswith(("s1_", "prof"))].itertuples()]
    t = pd.DataFrame(filas).sort_values(["dia", "serie"]) if filas else pd.DataFrame()
    print(f"\nDias con algo sin dato: {t['dia'].nunique() if len(t) else 0}")
    print(t.head(400).to_string(index=False) if len(t) else "ninguno")
    n = x.cuenta()
    n["se podria leer"] = desde_cuando(x, n)
    print("\nCasos que tendria cada celda (ningun resultado calculado)")
    print(n.to_string(index=False))
    mal = pegas(x, n)
    if hoy := x.K.puede(fecha, f"{ahora():%Y-%m-%d}", x.leidas()):
        mal.insert(0, hoy)
    print("\n" + ("Hoy no se puede leer:\n- " + "\n- ".join(mal) if mal else "Se puede leer: envoltorio.py lee " + fecha))
    for nom, tabla in (("MIRADA.tsv", n), ("DIAS.tsv", t)):
        tabla.to_csv(x.datos / nom, sep="\t", index=False)
    return 0


def lee(x: Lectura) -> int:
    if (x.sello / "CIERRE.json").exists():
        raise NoSeLee(f"la lectura {x.fecha} ya se hizo; no hay segunda. Su resultado esta en {x.sello.relative_to(AQUI)}/VEREDICTO.tsv", 3)
    ya = x.abierta()
    if no := x.K.puede(x.fecha, f"{ahora():%Y-%m-%d}", [] if ya else x.leidas()):
        raise NoSeLee(no)
    if mal := x.sin_commit():
        raise NoSeLee("hay que guardar en git antes de leer: " + "; ".join(mal))
    x.prepara()
    huella = x.huella()
    if ya:
        if ya["huella"] != huella:
            otros = [k for k in huella if huella[k] != ya["huella"].get(k)]
            raise NoSeLee(f"la lectura se abrio el {ya['utc']} con otros bytes ({', '.join(otros)}): ni se termina ni se repite", 3)
        print("Se termina la lectura abierta el", ya["utc"])
    n = x.cuenta()
    if not ya:
        if mal := pegas(x, n):
            raise NoSeLee("(y no se gasta) " + "; ".join(mal))
        ya = x.abre(huella)
    x.anota(ya, n)
    v = x.mide(x.con, x.datos / "medida", True)
    todos = x.mide(x.entera, x.datos / "medida-todos", False) if len(x.quitado) else v
    distintas = [f"{a.id}: {a.n} contadas y {b} leidas" for a, b in zip(n.itertuples(), v["n"], strict=True) if a.n != b]
    v.to_csv(x.sello / "VEREDICTO.tsv", sep="\t", index=False, float_format="%.6g")
    todos.to_csv(x.sello / "TODOS-LOS-DIAS.tsv", sep="\t", index=False, float_format="%.6g")
    cierre = {"utc": f"{ahora():%Y-%m-%dT%H:%M:%SZ}", "casos_que_no_cuadran": distintas, "sha256": {f.name: S.sha(f) for f in sorted(x.sello.iterdir())}}
    (x.sello / "CIERRE.json").write_text(json.dumps(cierre, indent=1))
    col = ["id", *x.K.CLAVE, "n", "efecto", "li", "ls", "p_holm", "veredicto"]
    print("Decide este, con los huecos quitados:\n" + v[col].to_string())
    print("\nAl lado, con todos los dias (no decide):\n" + todos[col].to_string() if len(x.quitado) else "\nNo se ha quitado nada: con todos los dias sale lo mismo.")
    for t in distintas:
        print("OJO, casos que no cuadran:", t)
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] not in ("mira", "lee"):
        print(__doc__)
        return 2
    try:
        return con_cerrojo(argv[1], {"mira": mira, "lee": lee}[argv[0]])
    except NoSeLee as x:
        print("NO SE LEE:", x)
        return x.codigo


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
