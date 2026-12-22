"""HIPOTESIS.tsv (todo lo probado, tambien lo tirado) y HASHES.tsv (cada fichero publicado y la base de la que sale). Se corre al final."""
from __future__ import annotations

import hashlib

import comun as C
import pandas as pd

AQUI = C.TABLAS.parent
COLUMNAS = ["tarea", "familia", "hipotesis", "que", "estado", "tramo", "n", "n_control", "n_ef", "unidad", "efecto", "li", "ls", "control", "p", "holm", "clase"]
TIRADO = [  # lo que se intento y no llego a contraste, o se corrigio: (tarea, que se hizo, por que se tiro)
    ("T53", "cambio automatico de tamano segun la volatilidad", "no se mide: rechazado en T46 (subio la perdida del peor 5 %)"),
    ("T53", "sigma_hora a 1 d", "no se define: el perfil horario se promedia en un dia entero"),
    ("T57", "funding de OKX", "SIN DATO: ni un pago en los ficheros ni en la captura"),
    ("T57", "base perpetuo - trimestral", "SIN DATO: la captura entro en main el 2026-12-22"),
    ("T52", "rafaga de 1 min como aviso del feed", "descartada por frecuencia: 8 a 17 por semana y moneda, el tope es 10"),
    ("T52", "Q1 con entradas sin sigma", "corregido: sin sigma no hay barreras y contaban como que no fallan; se repitio solo con sigma"),
    ("T52", "huecos de la captura desde 2026-10-17", "corregido: hasta el 2026-11-19 la tabla de cobertura solo tiene filas sueltas; se mide desde ahi"),
    ("T51", "volatilidad, rango, sesion y salida por tiempo con los dos lados", "nula por construccion (T51b.md): largo y corto son espejo y la media es siempre -coste"),
    ("T51", "Q3 con libro_cobertura entera", "corregido: la tabla borra a los 3 dias los minutos completos y parecian faltar el 57 %"),
]


def sha(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main() -> None:
    tablas = [pd.read_csv(C.TABLAS / f"{x}_contrastes.tsv", sep="\t") for x in ("T53", "T57", "T52", "T51", "X")]
    u = pd.read_csv(C.TABLAS / "CONFIRMA_usado.tsv", sep="\t")
    u = u.assign(tarea=u["hipotesis"].map(lambda x: "T53" if x.startswith(("cola", "Q1b", "Q2a", "Q4a")) else "T52" if x.startswith("Q3") else "T57"), familia="CONGELADO", que="una mirada a lo congelado",
                 estado="tramo ya usado", clase=u["veredicto"])
    d = pd.concat([*tablas, u], ignore_index=True)[COLUMNAS]
    extra = pd.DataFrame([{"tarea": t, "familia": "descartada", "hipotesis": h, "que": q, "estado": "tirada o corregida", "clase": "NO CUENTA"} for t, h, q in TIRADO])
    d = pd.concat([d, extra], ignore_index=True)
    d.to_csv(AQUI / "HIPOTESIS.tsv", sep="\t", index=False, float_format="%.5g", na_rep="NA")
    print(d.drop_duplicates(["tarea", "familia", "hipotesis"]).groupby(["familia", "clase"]).size().to_string())
    print("hipotesis distintas con contraste:", len(d[(d["familia"] != "descartada") & (d["familia"] != "CONGELADO")].drop_duplicates(["tarea", "familia", "hipotesis"])), "filas:", len(d))
    filas = [(str(p.relative_to(AQUI)), sha(p)) for p in sorted(AQUI.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts and p.name != "HASHES.tsv"]
    filas += [(f"datos:{p.relative_to(C.SALIDA)}", sha(p)) for p in sorted([*(C.SALIDA / "base").glob("*"), *C.SALIDA.glob("*.parquet")])]
    (AQUI / "HASHES.tsv").write_text("fichero\tsha256\n" + "".join(f"{a}\t{b}\n" for a, b in filas))
    print("ficheros:", len(filas))


if __name__ == "__main__":
    main()
