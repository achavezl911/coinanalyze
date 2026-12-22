"""HASHES.tsv: sha256 y tamano de programas, pruebas, preregistros, resultados y rejillas. Con --comprueba, dice que cambio."""
import glob
import hashlib
import os
import sys

from lib import AQUI, DATOS

RUTA = os.path.join(AQUI, "HASHES.tsv")


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        while trozo := f.read(1 << 24):
            h.update(trozo)
    return h.hexdigest()


def main():
    rutas = []
    for p in ("PREREGISTROS.tsv", "HIPOTESIS.tsv", "preregistro/*", "scripts/*.py", "scripts/*.sh", "tests/*.py", "resultados/*.tsv"):
        rutas += [(os.path.relpath(r, AQUI), r) for r in sorted(glob.glob(os.path.join(AQUI, p)))]
    rutas += [("DATOS/" + os.path.basename(r), r) for r in sorted(glob.glob(f"{DATOS}/m1_*.npz") + glob.glob(f"{DATOS}/s1_*.npz"))]
    ahora = {n: (sha(r), os.path.getsize(r)) for n, r in rutas}
    if "--comprueba" in sys.argv:
        with open(RUTA, encoding="utf-8") as f:
            antes = {n: h for n, h, _ in (x.split("\t") for x in f.read().splitlines()[1:])}
        mal = [n for n in sorted(set(antes) | set(ahora)) if antes.get(n) != ahora.get(n, ("",))[0]]
        print(len(ahora), "ficheros;", "todos iguales" if not mal else "distintos: " + ", ".join(mal))
        return bool(mal)
    with open(RUTA, "w", encoding="utf-8") as f:
        f.write("fichero\tsha256\tbytes\n" + "".join(f"{n}\t{h}\t{b}\n" for n, (h, b) in ahora.items()))
    datos = sum(b for n, (_, b) in ahora.items() if n.startswith("DATOS/"))
    print(len(ahora), "ficheros;", f"rejillas {datos / 1e9:.2f} GB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
