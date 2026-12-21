"""capta-healthz recorta la serie una vez al dia, no cada minuto: el 2026-12-21 reescribia 29 MB por minuto."""
import json
import subprocess
from pathlib import Path

import pytest

GUION = Path(__file__).resolve().parents[1] / "harness" / "bin" / "capta-healthz"


def corre(tmp_path: Path, lineas: int) -> tuple[int, int, list[str]]:
    serie = tmp_path / "serie.jsonl"
    serie.write_text("".join(f'{{"t":"{i}","h":{{}}}}\n' for i in range(lineas)))
    bindir = tmp_path / "bin"
    bindir.mkdir()
    curl = bindir / "curl"
    curl.write_text('#!/bin/bash\nprintf \'{"status":"ok"}\'\n')
    curl.chmod(0o755)
    texto = GUION.read_text()
    destino = "S=/srv/coinanalyze/harness/estado/healthz-serie.jsonl"
    assert destino in texto
    guion = tmp_path / "capta"
    guion.write_text(texto.replace(destino, f"S={serie}").replace("B=/srv/coinanalyze/harness;", f"B={tmp_path};"))
    antes = serie.stat().st_ino
    subprocess.run(["bash", str(guion)], check=True, env={"PATH": f"{bindir}:/usr/bin:/bin", "NETRC": "x", "API_PROD": "x"})
    return antes, serie.stat().st_ino, serie.read_text().splitlines()


@pytest.mark.parametrize("lineas", [0, 4319, 4320, 4321, 5759])
def test_no_reescribe_mientras_no_sobre_un_dia(tmp_path, lineas):
    antes, despues, filas = corre(tmp_path, lineas)
    assert antes == despues, "el fichero se ha reescrito entero"
    assert len(filas) == lineas + 1 and json.loads(filas[-1])["h"] == {"status": "ok"}


def test_al_sobrar_un_dia_deja_tres(tmp_path):
    antes, despues, filas = corre(tmp_path, 5760)
    assert antes != despues
    assert len(filas) == 4320 and json.loads(filas[-1])["h"] == {"status": "ok"}
    assert json.loads(filas[0])["t"] == "1441"
