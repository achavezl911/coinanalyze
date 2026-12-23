"""Piezas de las pruebas largas: monta una caja con su lista de huecos y corre en ella confirma.py solo o el envoltorio."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import numpy as np
import pandas as pd

AQUI = Path(__file__).resolve().parent
DATOS = Path(os.environ.get("TCONF_DATOS", "/datos/investigacion/trading12/tconf"))
PRUEBAS = DATOS / "pruebas"
L1, L2 = "2027-09-24", "2028-12-24"
CLAVE = ["familia", "hipotesis", "celda"]
GIT = ["-c", "user.name=pruebas", "-c", "user.email=pruebas@localhost"]


def git(caja: Path, *x: str) -> None:
    subprocess.run(["git", "-C", str(caja), *GIT, *x], check=True, stdout=subprocess.DEVNULL)


def caja(nombre: str, lectura: str, huecos: list[tuple] = (), revisado: bool = True) -> Path:
    c = PRUEBAS / nombre
    subprocess.run(["bash", str(AQUI / "caja.sh"), str(c)], check=True)
    pon_lista(c, lectura, huecos, revisado)
    return c


def pon_lista(c: Path, lectura: str, huecos: list[tuple], revisado: bool = True) -> None:
    filas = [("revisado", t, "*", "*", "2026-11-13", lectura, "futuro inventado") for t in ("cinta", "precio", "oi", "libro")] if revisado else []
    filas += [("hueco", *h, "plantado por la prueba") for h in huecos]
    pd.DataFrame(filas, columns=["clase", "tipo", "moneda", "mercado", "desde", "hasta", "fuente"]).to_csv(c / f"tconf/huecos/{lectura}.tsv", sep="\t", index=False)
    git(c, "add", "-A", "tconf/huecos")
    git(c, "commit", "-qm", "lista", "--allow-empty")


def base_con(nombre: str, inv: Path, cambios: dict) -> Path:
    """Copia por enlaces de una base inventada con unas series cambiadas: cambios = {fichero: funcion(array) -> array}. Lleva sus segundos al lado."""
    d = PRUEBAS / f"base-{nombre}"
    subprocess.run(["rm", "-rf", str(d)], check=True)
    for sub in ("base", "s1"):
        (d / sub).mkdir(parents=True)
        for f in (inv / sub).iterdir():
            k = f"{sub}/{f.name}"
            if k not in cambios:
                (d / sub / f.name).symlink_to(f.resolve())
            elif f.suffix == ".npy":
                np.save(d / sub / f.name, cambios[k](np.load(f)))
            else:
                with np.load(f) as z:
                    np.savez(d / sub / f.name, **cambios[k]({q: z[q] for q in z.files}))
    return d


def corre(c: Path, base: Path, cual: str, *argv: str, hoy: str = "2028-12-25", espera: bool = True, extra: dict | None = None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("TFLU_")}
    env |= {"BASE_HECHA": str(base / "base"), "TFLU_REJILLAS": str(base / "s1"), "TCONF_DATOS": str(c / "datos"), "PYTHONDONTWRITEBYTECODE": "1"} | (extra or {})
    if cual == "confirma":
        env["TFLU_SALIDA"] = str(c / "solo/tfluc")
    orden = ["bash", str(c / "tfluc/scripts/py.sh"), str(AQUI / "lanza.py"), str(c), hoy, cual, *argv]
    if not espera:
        return subprocess.Popen(orden, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
    return subprocess.run(orden, env=env, capture_output=True, text=True)


def solo(c: Path, lectura: str) -> pd.DataFrame:
    return pd.read_csv(c / f"tfluc/tablas/confirma-{lectura}/VEREDICTO.tsv", sep="\t")


def envuelto(c: Path, lectura: str, cual: str = "VEREDICTO") -> pd.DataFrame:
    return pd.read_csv(c / f"tconf/lecturas/{lectura}/{cual}.tsv", sep="\t")
