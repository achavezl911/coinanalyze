"""Imprime un fichero de texto (o un tramo) de /datos; leerlo con cat pide aprobacion."""
import sys

ruta = sys.argv[1]
ini = int(sys.argv[2]) if len(sys.argv) > 2 else 0
fin = int(sys.argv[3]) if len(sys.argv) > 3 else 10**9
with open(ruta, encoding="utf-8") as f:
    for i, linea in enumerate(f, 1):
        if ini <= i <= fin:
            sys.stdout.write(linea)
