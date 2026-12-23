"""Fallos plantados en la enmienda 1 y en el congelado, uno a uno y en una copia: las pruebas tienen que caer en todos. `mutantes.py CARPETA`."""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ENMIENDA, LECTURA = "tconff/tests/test_enmienda.py", "tconf/tests/test_lectura.py"
M = [  # fichero, lo que hay, lo que se pone, que rompe, prueba que tiene que caer
    ("tfluc/scripts/empuje.py", "2 * validas < todas", "2 * validas <= todas", "sale tambien el mes con la mitad justa", ENMIENDA),
    ("tfluc/scripts/empuje.py", 'v["e"] + m <= z)\n    if not q.any()', 'v["e"] <= z)\n    if not q.any()', "cuenta en el mes una vela que no cabe en la ventana", ENMIENDA),
    ("tfluc/scripts/e.py", 'if t == "futuro" and mascara is None:', "if mascara is None:", "la regla del mes toca tambien lo ya publicado", ENMIENDA),
    ("tfluc/scripts/e.py", "SEMANAS_MINIMAS = 30", "SEMANAS_MINIMAS = 29", "lee con 29 semanas", ENMIENDA),
    ("tfluc/scripts/e.py", 'x[x[:, 0] > 0] if x[:, 0].any() else x[:1]', "x[x[:, 0] > 0]", "se cae con una celda sin una sola vela", ENMIENDA),
    ("tfluc/scripts/base.py", '_pon(todas["i"], todas["oi_base"])', '_pon(d["i"], d["oi_base"])', "el OI vuelve a pedir operaciones en su minuto", ENMIENDA),
    ("tfluc/scripts/base.py", '_pon(todas["i"], todas["oi_base"])', '_pon(todas["i"], todas["oi_base"].fillna(0))', "el OI que falta vale 0", ENMIENDA),
    ("tfluc/scripts/base.py", 'd = todas[todas["cobertura"] == 1]', "d = todas", "un minuto sin operaciones pasa como dato", ENMIENDA),
    ("tfluc/scripts/base.py", "in todas.dropna(subset=", "in d.dropna(subset=", "el pago vuelve a pedir operaciones en su minuto", ENMIENDA),
    ("tconf/scripts/cuentas.py", "    e = e[~np.isin(mes_de(e), E.meses_sin_dato(v, m, a, z + m))]", "    e = e[:]", "el envoltorio cuenta velas que la lectura quita", ENMIENDA),
    ("tfluc/preregistro/CONGELADO.tsv", "C16\tE1", "C16\tE9", "una celda congelada se pierde", LECTURA),
]


def main() -> None:
    d, vivos = Path(sys.argv[1]), []
    for n, (f, a, b, que, prueba) in enumerate(M, 1):
        shutil.rmtree(d, ignore_errors=True)
        for x in ("tfluc", "tconf", "tconff"):
            shutil.copytree(RAIZ / x, d / x)
        g = d / f
        t = g.read_text()
        assert t.count(a) == 1, (que, t.count(a))
        g.write_text(t.replace(a, b))
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--basetemp", str(d / "tmp"), str(d / prueba)], capture_output=True, text=True)
        cae = [x.split("::")[1].split(" ")[0] for x in r.stdout.split("\n") if x.startswith("FAILED")]
        print(f"{n}\t{que}\t{'cazado por ' + cae[0] if r.returncode == 1 and cae else 'VIVO'}", flush=True)
        if r.returncode != 1 or not cae:
            vivos.append(que)
    shutil.rmtree(d, ignore_errors=True)
    if vivos:
        raise SystemExit(f"{len(vivos)} de {len(M)} siguen vivos")


if __name__ == "__main__":
    main()
