"""L79 · la CI clona la historia entera. Con profundidad 1, las pruebas que comparan con un commit de antes se saltaban siempre."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github/workflows/ci.yml"


def test_el_checkout_trae_toda_la_historia_y_ningun_fetch_la_recorta():
    texto = re.sub(r"(?m)^\s*#.*\n", "", CI.read_text())
    assert texto.count("actions/checkout@") == 1
    assert re.search(r"uses: actions/checkout@v4\n +with:\n +fetch-depth: 0\n", texto)
    assert texto.count("git fetch ") == 3 and "--depth" not in texto and "--shallow" not in texto


def test_un_fetch_con_profundidad_1_recorta_un_clon_entero(tmp_path):
    """Por que ninguno lleva --depth: el clon deja de llegar al primer commit, y solo con eso."""
    def git(*a: str, en: Path) -> str:
        return subprocess.run(["git", "-c", "user.name=p", "-c", "user.email=p@p", "-C", str(en), *a], check=True,
                              capture_output=True, text=True).stdout.strip()
    origen = tmp_path / "origen"
    origen.mkdir()
    git("init", "-q", "-b", "main", en=origen)
    for i in range(3):
        git("commit", "-q", "--allow-empty", "-m", str(i), en=origen)
    git("clone", "-q", origen.as_uri(), str(tmp_path / "clon"), en=tmp_path)
    cuenta = lambda: git("rev-list", "--count", "origin/main", en=tmp_path / "clon")  # noqa: E731
    git("fetch", "-q", "--no-tags", "origin", "+main:refs/remotes/origin/main", en=tmp_path / "clon")
    assert cuenta() == "3"
    git("fetch", "-q", "--no-tags", "--depth=1", "origin", "+main:refs/remotes/origin/main", en=tmp_path / "clon")
    assert cuenta() == "1"


def test_ningun_salto_permitido_dice_que_el_clon_es_superficial():
    assert "profundidad 1" not in (ROOT / "tests/saltadas-permitidas.tsv").read_text()
