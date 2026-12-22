"""L60 (Z5-07, Z5-08): el instalador limpio se retiro. Nada lo llama y quien lo nombra dice como se despliega hoy."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
RETIRADOS = ("deploy/proxmox/install.sh", "deploy/proxmox/README.md", "deploy/apt/20auto-upgrades")
VIVOS = ("app", "deploy", "tools", "scripts", "harness/bin", "sql", "static", ".github", "config")


def _textos(*carpetas: str):
    for carpeta in carpetas:
        for f in sorted((RAIZ / carpeta).rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                yield f, f.read_text(encoding="utf-8", errors="replace")


def test_no_queda_ni_el_guion_ni_lo_que_solo_usaba_el():
    assert [r for r in RETIRADOS if (RAIZ / r).exists()] == []


def test_nada_vivo_lo_nombra():
    vistos = 0
    for f, texto in _textos(*VIVOS):
        vistos += 1
        assert not any(r in texto for r in RETIRADOS), f
        assert not re.search(r"(?<![\w/-])install\.sh", texto), f
    assert vistos > 100  # la busqueda miro algo


def test_cada_documento_que_lo_nombra_dice_como_se_despliega_hoy():
    nombran = [(f, t) for f, t in _textos("docs") if f.suffix == ".md" and re.search(r"\binstall\.sh", t)]
    assert len(nombran) == 10
    for f, texto in nombran:
        assert "se retiró" in texto and "DEPLOYMENT.md" in texto, f
        assert not re.search(r"^\s*\./deploy/proxmox/install\.sh", texto, re.M), f"{f}: aun manda ejecutarlo"


def test_los_dos_manuales_mandan_al_despliegue_por_releases():
    for doc in ("MANUAL_IMPLEMENTACION_FINAL.md", "IMPLEMENTACION_DESDE_CERO.md"):
        texto = (RAIZ / "docs" / doc).read_text(encoding="utf-8")
        assert "gh workflow run \"Deploy production\"" in texto and "deploy/140/unidades.txt" in texto
        assert "Instalación terminada" not in texto and "COINALYZE_API_KEY=" not in texto


def test_el_camino_de_hoy_crea_el_directorio_que_exigen_las_unidades():
    """Lo que Z5-07 echaba en falta: `current` lo pone el despliegue, no un instalador."""
    envoltorio = (RAIZ / "deploy/140/deploy-coinalyze").read_text(encoding="utf-8")
    assert 'CURRENT="$APP_ROOT/current"' in envoltorio and "APP_ROOT=/opt/coinalyze" in envoltorio
    for linea in (RAIZ / "deploy/140/unidades.txt").read_text(encoding="utf-8").splitlines():
        if linea.startswith("deploy/systemd/") and linea.split()[0].endswith(".service"):
            unidad = (RAIZ / linea.split()[0]).read_text(encoding="utf-8")
            donde = re.search(r"^WorkingDirectory=(.+)$", unidad, re.M)
            assert donde is None or donde[1] == "/opt/coinalyze/current", linea
