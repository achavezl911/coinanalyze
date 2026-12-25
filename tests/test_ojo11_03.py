"""OJO11-03 · harness/bin/traspaso: sin COLA.md (o sin nada en espera) deja el apartado vacio; «(nada pendiente)» no puede salir.
Y el control: harness/bin/radar con la base muda falla y conserva las cifras de la vez anterior."""
import os
import subprocess

import pytest
from ojo11_base import RAIZ


def monta(tmp, guion, prodsql="exit 1"):
    casa = tmp / "harness"
    (casa / "bin").mkdir(parents=True)
    (casa / "estado").mkdir()
    texto = (RAIZ / "harness/bin" / guion).read_text().replace("/srv/coinanalyze/harness", str(casa)).replace(
        "/srv/coinanalyze", str(tmp))
    for nombre, t in ((guion, texto), ("prodsql", f"#!/bin/sh\n{prodsql}\n"), ("verify", "#!/bin/sh\necho checks\n"),
                      ("_entorno", ":\n")):
        (casa / "bin" / nombre).write_text(t)
        os.chmod(casa / "bin" / nombre, 0o755)
    return casa


def corre(casa, guion):
    return subprocess.run([str(casa / "bin" / guion)], capture_output=True, text=True, timeout=60,
                          env={**os.environ, "REPO": str(casa), "PATH": "/usr/bin:/bin"})


@pytest.mark.parametrize("cola", [pytest.param(None, id="sin_COLA"), pytest.param("K1 algo\n", id="nada_en_espera"),
                                  pytest.param("K9 espera PUERTA 1\n", id="control_con_uno")])
def test_lo_que_espera_al_dueno_siempre_dice_algo(tmp_path, cola):
    casa = monta(tmp_path, "traspaso")
    if cola:
        (casa / "COLA.md").write_text(cola)
    r = corre(casa, "traspaso")
    trozo = r.stdout.split("--- ESPERANDO A ")[1].split("---\n", 1)[1].split("=== FIN")[0].strip()
    assert r.returncode == 0
    assert trozo, "el apartado de lo que espera al dueno sale vacio: su «(nada pendiente)» cuelga del rc de head, que siempre es 0"


def test_control_radar_con_la_base_muda_falla_y_no_pisa_lo_de_antes(tmp_path):
    casa = monta(tmp_path, "radar")
    (casa / "estado/radar.tsv").write_text("gaps_total|7\n")
    r = corre(casa, "radar")
    assert r.returncode != 0 and (casa / "estado/radar.tsv").read_text() == "gaps_total|7\n", (r.returncode, r.stdout)
