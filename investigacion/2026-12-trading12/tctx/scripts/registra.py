"""Anota en PREREGISTROS.tsv la hora UTC y el sha256 de cada preregistro nuevo. Uno ya anotado no se vuelve a fechar."""
import datetime as dt
import hashlib
import os

AQUI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA = os.path.join(AQUI, "PREREGISTROS.tsv")


def main():
    ya = {}
    if os.path.exists(RUTA):
        with open(RUTA, encoding="utf-8") as f:
            for fila in f.read().splitlines()[1:]:
                u, n, h = fila.split("\t")
                ya[n] = (u, h)
    for clave in [f"preregistro/{n}" for n in sorted(os.listdir(os.path.join(AQUI, "preregistro")))] + ["scripts/confirma.py"]:
        with open(os.path.join(AQUI, clave), "rb") as f:
            h = hashlib.sha256(f.read()).hexdigest()
        if clave in ya:
            assert ya[clave][1] == h, f"{clave} cambio despues de registrarse"
            continue
        ya[clave] = (f"{dt.datetime.now(dt.UTC):%Y-%m-%dT%H:%M:%SZ}", h)
    with open(RUTA, "w", encoding="utf-8") as f:
        f.write("UTC\tfichero\tsha256\n" + "".join(f"{u}\t{n}\t{h}\n" for n, (u, h) in ya.items()))
    print(len(ya), "preregistros")


if __name__ == "__main__":
    main()
