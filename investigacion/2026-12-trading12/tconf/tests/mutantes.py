"""Fallos plantados en el envoltorio, uno a uno, en una copia: las pruebas rapidas tienen que caer en todos. `mutantes.py CARPETA`."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
M = [  # fichero, lo que hay, lo que se pone, que rompe
    ("huecos", "SALTO_OI = 7, 30, 0.10", "SALTO_OI = 7, 25, 0.10", "(b) la sospecha dura 25 minutos"),
    ("huecos", "abs(x[i] - antes_de_la_racha)", "abs(x[i] - buena)", "(b) contra la ultima aceptada y no contra la de antes de la racha"),
    ("huecos", "ADELANTE = 3 * DIA + 60", "ADELANTE = DIA", "(c) solo el primer dia de la ventana"),
    ("huecos", "x[j * 86400: (j + 1) * 86400] = np.nan", "x[j * 86400: j * 86400 + 43200] = np.nan", "(d) media jornada de segundos"),
    ("huecos", "                    x[r] = np.nan", "                    x[r] = 0", "(a) el hueco vale 0"),
    ("huecos", "    f.unlink()\n", "", "(a) escribe por el enlace y estropea la base entera"),
    ("envoltorio", 'cobertura(self.con / "base"', 'cobertura(self.entera / "base"', "la cobertura se mide sin los huecos"),
    ("envoltorio", 'if len(corta := n[~n["llega"]]):', 'if len(corta := n[~n["llega"]]) > 30:', "lee con una celda por debajo de su minimo"),
    ("envoltorio", "    x.anota(ya, n)\n    v = x.mide(x.con, x.datos / \"medida\", True)", "    v = x.mide(x.con, x.datos / \"medida\", True)\n    x.anota(ya, n)", "sella despues de medir"),
    ("envoltorio", 'if ya["huella"] != huella:', "if False:", "termina una lectura cortada con otros bytes"),
    ("envoltorio", "fcntl.LOCK_EX | fcntl.LOCK_NB", "fcntl.LOCK_SH | fcntl.LOCK_NB", "deja correr dos a la vez"),
    ("envoltorio", 'x.datos / "medida", True)', 'x.datos / "medida", False)', "decide la cuenta sin la marca de ventana"),
    ("envoltorio", "if mal := x.sin_commit():", "if mal := []:", "lee con una lista sin guardar en git"),
    ("estudio", "    if mal:\n        return mal\n", "    return []\n", "no mira las huellas de lo congelado"),
    ("estudio", "        del os.environ[k]\n", "        pass\n", "deja pasar variables sueltas de la consola"),
]


def main() -> None:
    d, vivos = Path(sys.argv[1]), []
    for n, (f, a, b, que) in enumerate(M, 1):
        shutil.rmtree(d, ignore_errors=True)
        for x in ("tfluc", "tconf"):
            shutil.copytree(RAIZ / x, d / x)
        g = d / f"tconf/scripts/{f}.py"
        t = g.read_text()
        assert t.count(a) == 1, (que, t.count(a))
        g.write_text(t.replace(a, b))
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", str(d / "tconf/tests/test_huecos.py"), str(d / "tconf/tests/test_lectura.py")], capture_output=True, text=True)
        cae = [x.split("::")[1].split(" ")[0] for x in r.stdout.split("\n") if x.startswith("FAILED")]
        print(f"{n}\t{que}\t{'cazado por ' + cae[0] if r.returncode == 1 and cae else 'VIVO'}", flush=True)
        if r.returncode != 1 or not cae:
            vivos.append(que)
    shutil.rmtree(d, ignore_errors=True)
    if vivos:
        raise SystemExit(f"{len(vivos)} de {len(M)} siguen vivos")


if __name__ == "__main__":
    main()
