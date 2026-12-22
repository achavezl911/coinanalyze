"""LR4 punto 5: lo que docs/ nombra de deploy/, scripts/ y harness/ existe en el repositorio.

Los dos manuales mandaban correr un guion de deploy/proxmox que nunca ha estado en el repositorio. Aqui cae cualquier ruta
nombrada que no exista; las que se nombran a sabiendas de que no estan van en EXCEPCIONES, con su razon.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MANUALES = ("docs/IMPLEMENTACION_DESDE_CERO.md", "docs/MANUAL_IMPLEMENTACION_FINAL.md")
# Con algo pegado delante es parte de otra ruta (/srv/x/deploy/..., coinalyze-deploy/.ssh); ./ y ../ si valen.
RUTA = re.compile(r"(?<![\w./~>-])(?:\.\.?/)*((?:deploy|scripts|harness)/[\w./*-]*)")
_VALIDACION = {f"VALIDATION_v{v}" for v in ("1.1.2", "1.2.0", "1.2.1", "1.2.2", "1.2.4", "1.2.5")}
_PARCHES = {"PATCHES_APPLIED_REVIEW", "PATCHES_APPLIED_v1.2.5"}
# ruta -> (por que se nombra sin existir, los documentos que pueden). Solo encoge: cae la que ya existe y el documento
# que ya no la nombra; un documento nuevo que la nombre tambien cae.
EXCEPCIONES = {
    "deploy/proxmox/install.sh": ("el instalador retirado en L60; el historial y los registros de versiones viejas lo dicen",
                                  {"HISTORIAL", "PATCHES_APPLIED", *_PARCHES, *_VALIDACION}),
    "scripts/update.sh": ("el despliegue a mano retirado (D-03): lo cuentan los registros viejos y, como retirado, los manuales",
                          {"HANDOFF_IA", "IMPLEMENTACION_DESDE_CERO", "MANUAL_IMPLEMENTACION_FINAL", *_PARCHES,
                           "VALIDATION_v1.1.2", "VALIDATION_v1.2.1", "VALIDATION_v1.2.5"}),
    "scripts/backtest_daily.py": ("no se ha escrito: esta en la lista de lo ofrecido y no hecho", {"HANDOFF_IA"}),
    "deploy/rollback": ("no es una ruta: son las dos acciones del workflow Deploy production", {"GITHUB_ACTIONS"}),
}


def nombradas(texto: str) -> list[tuple[int, str]]:
    """(linea, ruta) de cada una; el punto que cierra la frase no es de la ruta."""
    return [(n, m[1].rstrip(".-")) for n, linea in enumerate(texto.splitlines(), 1) for m in RUTA.finditer(linea)]


def existe(raiz: Path, ruta: str) -> bool:
    """Un comodin vale si casa con algo; el resto, como fichero o carpeta."""
    return any(raiz.glob(ruta.rstrip("/"))) if "*" in ruta else (raiz / ruta).exists()


def en_docs(raiz: Path) -> dict[str, list[str]]:
    salida: dict[str, list[str]] = {}
    for f in sorted((raiz / "docs").rglob("*.md")):
        for n, ruta in nombradas(f.read_text(encoding="utf-8")):
            salida.setdefault(ruta, []).append(f"{f.relative_to(raiz)}:{n}")
    return salida


def test_cada_ruta_nombrada_en_docs_existe():
    rutas = en_docs(RAIZ)
    assert len(rutas) > 20  # la busqueda miro algo
    faltan = [f"{donde} nombra {r}, que no existe" for r, sitios in rutas.items() if not existe(RAIZ, r)
              for donde in sitios if Path(donde.split(":")[0]).stem not in EXCEPCIONES.get(r, ("", ()))[1]]
    assert faltan == [], "\n".join(faltan)


@pytest.mark.parametrize("ruta", EXCEPCIONES)
def test_las_excepciones_solo_encogen(ruta):
    razon, documentos = EXCEPCIONES[ruta]
    assert not existe(RAIZ, ruta), "ya existe: quitala de EXCEPCIONES"
    assert {Path(d.split(":")[0]).stem for d in en_docs(RAIZ).get(ruta, [])} == documentos and len(razon) > 20


def test_la_busqueda_ve_cada_forma_de_nombrar(tmp_path):
    for d in ("docs", "scripts", "deploy/140"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "scripts" / "uno.sh").write_text("")
    texto = ("sudo ./scripts/uno.sh <X>\n`scripts/uno.sh`, [x](../scripts/uno.sh). Y scripts/uno.sh.\nscripts/*.sh y deploy/140/\n"
             "/srv/otro/scripts/no.sh ~coinalyze-deploy/.ssh/claves /home/deploy/x\n")
    (tmp_path / "docs" / "a.md").write_text(texto)
    assert nombradas(texto) == [(1, "scripts/uno.sh"), (2, "scripts/uno.sh"), (2, "scripts/uno.sh"), (2, "scripts/uno.sh"),
                                (3, "scripts/*.sh"), (3, "deploy/140/")]
    assert all(existe(tmp_path, r) for r in en_docs(tmp_path))
    for falta in ("scripts/un.sh", "scripts/uno.shh", "scripts/*.py", "deploy/143/", "harness/uno"):  # una letra de menos, otra de mas
        assert not existe(tmp_path, falta)
        assert nombradas(f"corre `{falta}`") == [(1, falta)]


def test_los_dos_manuales_dicen_como_se_fija_la_ip_hoy():
    textos = [(RAIZ / m).read_text(encoding="utf-8") for m in MANUALES]
    for texto in textos:
        assert "set_lxc_static_ip" not in texto and "script incluido" not in texto
        trozo = texto[texto.index("## 4. "):texto.index("## 5. ")]
        assert "no está automatizado" in trozo and "deploy/proxmox/README_STATIC_NETWORK.md" in trozo
        assert "pct config <CTID>" in trozo and "pct set <CTID> -net0" in trozo and "pct reboot <CTID>" in trozo
    assert textos[0] == textos[1]  # son el mismo texto con dos nombres: que no se separen
