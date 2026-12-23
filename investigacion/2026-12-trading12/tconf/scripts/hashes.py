"""HASHES.tsv: sha256 de cada fichero publicado aqui y de los congelados del estudio que usa la lectura."""
from __future__ import annotations

import estudio as S


def main() -> None:
    e = S.carga()
    if mal := S.distintos(e):
        raise SystemExit("; ".join(mal))
    with (S.AQUI / "HASHES.tsv").open("w") as g:
        g.write("clase\tfichero\tbytes\tsha256\n")
        for f, h in e["ficheros"].items():
            g.write(f"congelado\t{e['carpeta']}/{f}\t{(e['raiz'] / f).stat().st_size}\t{h}\n")
        for f in sorted(S.AQUI.rglob("*")):
            r = f.relative_to(S.AQUI)
            if f.is_file() and f.name != "HASHES.tsv" and "__pycache__" not in f.parts and r.parts[0] != "lecturas":
                g.write(f"publicado\t{r}\t{f.stat().st_size}\t{S.sha(f)}\n")


if __name__ == "__main__":
    main()
