"""FIN1 · los plantados de los controles de las paginas (K111, K112, K113, K120, K121 y K123) muerden las paginas de HOY.

Cada control planta un fallo con un `sed` sobre una copia de static/ y exige que cambie justo lo que dice. Corren enteros solo donde hay un
Chromium; si alguien reescribe la linea que uno muerde, aqui se sabe sin navegador, con las funciones y las ordenes del propio control."""
import re
import subprocess

import pytest
from ojo11_base import RAIZ

CHECKS = RAIZ / "harness/checks"


def ordenes(k):
    texto = (CHECKS / f"{k}-control.bash").read_text(encoding="utf-8")
    funcion = re.search(r"^planta(?:_pagina)?\(\) \{.*?^\}$", texto, re.M | re.S).group(0)
    variables = re.findall(r"^(?:[A-Z]+=[\w./-]+(?:; )?)+$", texto, re.M)
    if k == "K120":
        plantados = [(m.group(1), f"planta {m.group(2)}") for m in re.finditer(r"^juzga (\w+) \w+ (.+)$", texto, re.M)]
    else:
        plantados = [(f"linea {texto[:m.start()].count(chr(10)) + 1}", m.group(1).strip())
                     for m in re.finditer(r"^ *(planta_pagina (?!\(\)).*?)(?:; m=\$\?|; [A-Za-z_]+=\$\?| && m=0| \|\| m=1)?$", texto, re.M)]
    return funcion, variables, plantados


@pytest.mark.parametrize("k,cuantos", [("K111", 29), ("K112", 23), ("K113", 17), ("K120", 9), ("K121", 6), ("K123", 4)])
def test_cada_plantado_muerde_la_pagina_de_hoy(tmp_path, k, cuantos):
    funcion, variables, plantados = ordenes(k)
    assert len(plantados) >= cuantos, "un control pierde plantados: que sea a proposito"
    guion = [f"REPO={RAIZ}", f"T={tmp_path}", *variables, funcion]
    for nombre, orden in plantados:
        guion += ['rm -rf "$T/sobre"; mkdir -p "$T/sobre/flujo" "$T/sobre/libro" "$T/sobre/espacio" "$T/sobre/terminal"', orden, f'echo "$?|{nombre}"']
    r = subprocess.run(["bash"], input="\n".join(guion) + "\n", capture_output=True, text=True, timeout=120)
    dichos = [x.split("|", 1) for x in r.stdout.splitlines() if "|" in x]
    assert len(dichos) == len(plantados), r.stderr[-400:]
    assert [n for rc, n in dichos if rc != "0"] == [], r.stderr[-400:]
