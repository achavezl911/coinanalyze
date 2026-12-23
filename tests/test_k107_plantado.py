"""El control de K107 planta un defecto en una copia de app/entradas/ruta.py. Si la linea que busca cambia, el control sale con
rc 2 antes de probar nada, y nadie se entera porque nada lo corre solo: paso con L42 (K107-N1). Aqui se mira el plantado."""

import re
import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CONTROL = (RAIZ / "harness/checks/K107-control.bash").read_text(encoding="utf-8")


def test_el_plantado_de_la_ruta_cambia_una_linea_y_deja_vivos_a_todos(tmp_path):
    ordenes = re.findall(r"""^sed -i ('[^']+') "\$T/malo/app/entradas/ruta\.py"$""", CONTROL, re.M)
    assert len(ordenes) == 1
    copia = tmp_path / "ruta.py"
    shutil.copy(RAIZ / "app/entradas/ruta.py", copia)
    antes = copia.read_text(encoding="utf-8").splitlines()
    subprocess.run(["sed", "-i", ordenes[0][1:-1], str(copia)], check=True)
    ahora = copia.read_text(encoding="utf-8").splitlines()
    assert len(ahora) == len(antes)
    distintas = [(a, b) for a, b in zip(antes, ahora, strict=True) if a != b]
    assert len(distintas) == 1, "el plantado ya no muerde: busca la linea que decide que DISPARADOS siguen vivos"
    assert "RES.ABIERTO" in distintas[0][0] and "RES.ABIERTO" not in distintas[0][1]
    compile("\n".join(ahora), "ruta.py", "exec")


def test_las_horas_de_los_plantados_van_en_utc():
    assert re.search(r"^export PGTZ=UTC\b", CONTROL, re.M)
