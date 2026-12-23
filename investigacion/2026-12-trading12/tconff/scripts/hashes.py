"""HASHES.tsv: lo publicado aqui, las metricas bajadas otra vez y la base propia. Y en ../tfluc/HASHES.tsv, las lineas `publicado` (sus insumos no se tocan)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
DATOS = Path(os.environ.get("TCONFF_DATOS", "/datos/investigacion/trading12/tconff"))


def sha(f: Path) -> str:
    h = hashlib.sha256()
    with f.open("rb") as g:
        while x := g.read(1 << 22):
            h.update(x)
    return h.hexdigest()


def linea(clase: str, raiz: Path, f: Path) -> str:
    return f"{clase}\t{f.relative_to(raiz)}\t1\t{f.stat().st_size}\t{sha(f)}"


def publicados(raiz: Path) -> list[str]:
    return [linea("publicado", raiz, f) for f in sorted(raiz.rglob("*")) if f.is_file() and f.name != "HASHES.tsv" and "__pycache__" not in f.parts]


def main() -> None:
    met = sorted((DATOS / "metrics").glob("*.zip"))
    lista = "".join(f"{f.name} {sha(f)}\n" for f in met)
    filas = [f"insumo\tmetricas publicas bajadas otra vez, 2026-07-20..2026-11-15\t{len(met)}\t{sum(f.stat().st_size for f in met)}\t{hashlib.sha256(lista.encode()).hexdigest()}"]
    base = DATOS / "estudio/base"
    filas += [linea("base", base, f) for f in sorted(base.iterdir())] + publicados(AQUI)
    (AQUI / "HASHES.tsv").write_text("clase\tque\tficheros\tbytes\tsha256\n" + "\n".join(filas) + "\n")
    est = AQUI.parent / "tfluc"
    deja = [x for x in (est / "HASHES.tsv").read_text().splitlines() if not x.startswith("publicado\t")] + publicados(est)
    (est / "HASHES.tsv").write_text("\n".join(deja) + "\n")
    print(len(filas), "huellas aqui;", len(deja) - 1, "en tfluc")


if __name__ == "__main__":
    main()
