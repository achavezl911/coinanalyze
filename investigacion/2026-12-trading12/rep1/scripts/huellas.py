"""HASHES.tsv: sha256 de cada fichero publicado y, por grupo de insumos, el de la lista «ruta sha256» de sus ficheros."""
from __future__ import annotations

import hashlib

import rep  # antes que los modulos del estudio

# isort: split
import comun as C
from bytes import sha


def main() -> None:
    antes = C.V2.parent / "v2-antes"
    ultimo = rep.CIEGO[:7]  # de noviembre de 2026 solo se usa hasta el dia 12: el resto se borra al hacer la base
    grupos = {
        "cinta reparada, velas_1m de los seis mercados": (C.V2, [f for s in C.ACTIVOS for f in (C.V2 / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet")]),
        "cinta de antes, los velas_1m sustituidos": (antes, [f for s in C.ACTIVOS for f in (antes / "velas_1m").glob(f"bolsa=*/mercado=*/simbolo={s}/*/*.parquet")]),
        "velas publicadas de 1 min": (C.VISION, [f for s in C.ACTIVOS for f in (C.VISION / "klines").glob(f"{s}USDT-1m-*.zip") if f.name.split("-1m-")[1][:7] <= ultimo]),
        "metricas publicas (ratio de cuentas)": (C.VISION, [f for s in C.ACTIVOS for f in (C.VISION / "metrics").glob(f"{s}USDT-metrics-*.zip") if f.name.split("-metrics-")[1][:10] < rep.CIEGO]),
        "profundidad publica BTC": (C.VISION, [f for f in (C.VISION / "bookdepth").glob("BTCUSDT-bookDepth-*.zip") if f.name.split("-bookDepth-")[1][:10] < rep.CIEGO]),
    }
    with (rep.REP / "HASHES.tsv").open("w") as g:
        g.write("clase\tque\tficheros\tbytes\tsha256\n")
        for nom, (raiz, fs) in grupos.items():
            fs = sorted(fs)
            lista = "".join(f"{f.relative_to(raiz)} {sha(f)}\n" for f in fs)
            g.write(f"insumo\t{nom}\t{len(fs)}\t{sum(f.stat().st_size for f in fs)}\t{hashlib.sha256(lista.encode()).hexdigest()}\n")
            print(nom, len(fs), flush=True)
        for f in sorted(rep.REP.rglob("*")):
            if f.is_file() and f.name != "HASHES.tsv" and "__pycache__" not in f.parts:
                g.write(f"publicado\t{f.relative_to(rep.REP)}\t1\t{f.stat().st_size}\t{sha(f)}\n")


if __name__ == "__main__":
    main()
