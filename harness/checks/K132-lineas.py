"""K132 · Trinquete de lineas: ningun .py de app/ (recursivo) sobre TOPE; los congelados no suben de su cifra.

Lineas como wc -l (saltos de linea). rc 0 VERDE (con aviso si un congelado bajo), 1 ROJO, 2 NO MEDIDO."""

import os
import sys
from pathlib import Path

TOPE = 2000
AQUI = Path(__file__).resolve().parent
LISTA = AQUI / "K132-congelados.tsv"


def no_medido(texto):
    print(f"NO MEDIDO: {texto}")
    sys.exit(2)


def congelados():
    if not LISTA.is_file():
        no_medido(f"no encuentro {LISTA.name}")
    filas = {}
    for n, linea in enumerate(LISTA.read_text(encoding="utf-8").splitlines(), 1):
        if not linea.strip() or linea.startswith("#"):
            continue
        campos = linea.split("\t")
        if (len(campos) != 3 or not campos[1].isdigit() or int(campos[1]) <= TOPE
                or not campos[2].strip() or campos[0] in filas):
            no_medido(f"{LISTA.name}:{n}: se espera fichero<TAB>cifra>{TOPE}<TAB>razon, sin repetir")
        filas[campos[0]] = int(campos[1])
    return filas


def lineas(ruta):
    return ruta.read_bytes().count(b"\n")


def comprueba(arbol):
    lista = congelados()
    app = arbol / "app"
    medidos = {p.relative_to(arbol).as_posix(): lineas(p) for p in sorted(app.rglob("*.py")) if p.is_file()}
    if not medidos:
        no_medido(f"ningun .py en {app}")
    rojos, avisos = [], []
    for fichero, n in medidos.items():
        if n > TOPE and fichero not in lista:
            rojos.append(f"{fichero}: {n} lineas > {TOPE} y no esta congelado")
    for fichero, cifra in lista.items():
        n = medidos.get(fichero)
        if n is None:
            rojos.append(f"{fichero}: congelado en {cifra} y ya no existe: quitalo de {LISTA.name}")
        elif n <= TOPE:
            rojos.append(f"{fichero}: congelado en {cifra} y tiene {n} <= {TOPE}: quitalo de {LISTA.name}")
        elif n > cifra:
            rojos.append(f"{fichero}: {n} lineas, sube de su cifra congelada {cifra}")
        elif n < cifra:
            avisos.append(f"AVISO: {fichero}: {n} lineas, baja de su cifra congelada {cifra}: "
                          f"baja la cifra a mano en {LISTA.name}")
    congelados_txt = ", ".join(f"{f} {medidos.get(f, '-')}/{c}" for f, c in lista.items())
    if rojos:
        print(f"ROJO: {len(rojos)} fallo(s): {rojos[0]}")
        print("\n".join(rojos[1:] + avisos))
        print(f"congelados (lineas/cifra): {congelados_txt}")
        return 1
    aviso = f", {len(avisos)} aviso(s)" if avisos else ""
    print(f"VERDE: {len(medidos)} .py de app/, ninguno > {TOPE} fuera de {len(lista)} congelado(s){aviso}")
    print("\n".join(avisos + [f"congelados (lineas/cifra): {congelados_txt}"]))
    return 0


if __name__ == "__main__":
    raiz = os.environ.get("K132_REPO") or os.environ.get("REPO") or AQUI.parents[1]
    sys.exit(comprueba(Path(raiz)))
