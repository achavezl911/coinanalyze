"""LREP-R: harness/bin/prod pasa la entrada estandar SOLO a `coin-op VERBO --recibe --sha256 <64 hex>`, con los verbos que
reciben un fichero (el tren 10 llevo dos a produccion y prod no los conocia: «la entrada llego vacia», 2026-12-23).

Un `ssh` de mentira apunta si le llego -n y corre la orden remota con `sh -c`, con su entrada estandar solo si no hay -n
(como el de verdad). Un `coin-op` de mentira guarda lo que lee. Sin red y sin 140.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
BIN = RAIZ / "harness/bin"
VERBOS = ("repara-diario", "repone-oi", "repone-oi-historia", "repone-sesiones", "repone-velas", "bordes-cinta", "repone-cinta")
H = "ab" * 32

SSH = """#!/bin/bash
n=0
for a; do [ "$a" = -n ] && n=1; remoto=$a; done
printf '%s' "$remoto" > "$BANCO/remoto"; echo "$n" > "$BANCO/n"
if [ "$n" = 1 ]; then sh -c "$remoto" < /dev/null; else sh -c "$remoto"; fi
"""
COIN_OP = """#!/bin/sh
printf '%s\\n' "$*" > "$BANCO/args"
cat > "$BANCO/recibido"
echo "recibido bytes=$(wc -c < "$BANCO/recibido")"
"""


@pytest.fixture
def prod(tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    for n in ("prod", "_corta"):
        (b / n).write_bytes((BIN / n).read_bytes())
        (b / n).chmod(0o755)
    (b / "_entorno").write_text("PROD_SSH_USER=u\nPROD_HOST=h\nPROD_SSH_KEY=/dev/null\nPROD_KNOWN_HOSTS=/dev/null\n"
                                "MAX_BYTES=8000\n")
    falso = tmp_path / "falso"
    falso.mkdir()
    for n, t in (("ssh", SSH), ("coin-op", COIN_OP)):
        (falso / n).write_text(t)
        (falso / n).chmod(0o755)
    (tmp_path / "tmp").mkdir()

    def corre(*orden: str, entrada: bytes = b""):
        for n in ("remoto", "n", "args", "recibido"):
            (tmp_path / n).unlink(missing_ok=True)
        e = {"PATH": f"{falso}:{os.environ['PATH']}", "BANCO": str(tmp_path), "TMPDIR": str(tmp_path / "tmp")}
        r = subprocess.run(["sh", str(b / "prod"), *orden], input=entrada, capture_output=True, env=e, timeout=60)
        assert list((tmp_path / "tmp").iterdir()) == []
        return r

    corre.dir = tmp_path
    return corre


def leido(prod) -> bytes | None:
    f = prod.dir / "recibido"
    return f.read_bytes() if f.exists() else None


def test_los_verbos_que_reciben_un_fichero_en_coin_op_son_estos():
    """Un verbo nuevo con --recibe tiene que entrar tambien en prod, o en produccion no le llega nada."""
    puerta = (RAIZ / "deploy/140/coin-op").read_text()
    ramas = re.findall(r'^ *(\S+)\) diario "\$@"', puerta, re.M)  # «[3-5]:repara-diario|[34]:repone-oi|...) diario "$@" ;;»
    # CIN-1: repone_cinta sirve a dos verbos, y los dos reciben la misma lista (lista-cinta).
    ramas += re.findall(r'^ *(\S+)\) repone_cinta "\$@"', puerta, re.M)
    assert sorted([v.partition(":")[2] for r in ramas for v in r.split("|")] + ["repone-sesiones", "repone-velas"]) == sorted(VERBOS), ramas
    cabeceras = re.search(r"^declare -A CABECERAS=\((.*?)^\)", puerta, re.M | re.S)[1]  # sin su cabecera, recibe_diario no toma nada
    assert "recibe_diario lista-cinta" in puerta
    assert sorted(re.findall(r"^ *\[([a-z-]+)\]=", cabeceras, re.M)) == sorted({*VERBOS, "lista-cinta"} - {"bordes-cinta", "repone-cinta"})


@pytest.mark.parametrize("verbo", VERBOS)
@pytest.mark.parametrize("n", [0, 1, 4 * 1024 * 1024, 4 * 1024 * 1024 + 1])
def test_la_recepcion_pasa_la_entrada_entera_y_sin_n(prod, n, verbo):
    datos = os.urandom(n)
    r = prod("coin-op", verbo, "--recibe", "--sha256", H, entrada=datos)
    assert r.returncode == 0 and r.stdout == f"recibido bytes={n}\n".encode(), r
    assert leido(prod) == datos and hashlib.sha256(leido(prod)).digest() == hashlib.sha256(datos).digest()
    assert (prod.dir / "n").read_text() == "0\n"
    assert (prod.dir / "args").read_text() == f"{verbo} --recibe --sha256 {H}\n"
    # a 140 va la orden rehecha, sin base64 ni sh
    assert (prod.dir / "remoto").read_text().startswith(f"{{ coin-op {verbo} --recibe --sha256 {H}; }} 2>&1; printf ")


@pytest.mark.parametrize("orden", [
    f"coin-op repara-diario --recibe --sha256 {H[:-1]}",            # 63
    f"coin-op repara-diario --recibe --sha256 {H}0",                # 65
    f"coin-op repara-diario --recibe --sha256 {H.upper()}",
    f"coin-op repara-diario --recibe --sha256 {H} --escribe",
    f"coin-op repara-diario --recibe --sha256 {H}\ncat /etc/hostname",
    f"coin-op repara-diario --recibe --sha256 {H[:-1]};",
    f"coin-op repara-diario --recibe --sha256  {H}",
    f" coin-op repara-diario --recibe --sha256 {H}",
    f"coin-op repara-diario --sha256 {H}",
    f"/usr/local/sbin/coin-op repara-diario --recibe --sha256 {H}",
    f"cat x; coin-op repara-diario --recibe --sha256 {H}",
    f"coin-op repone-oi --recibe --sha256 {H[:-1]}",
    f"coin-op repone-oi --recibe --sha256 {H} --escribe",
    f"coin-op repone-oi-otra --recibe --sha256 {H}",
    f"coin-op repone-oi-historia  --recibe --sha256 {H}",
    f"coin-op repone-oi x --recibe --sha256 {H}",
    f"coin-op repone-sesiones --recibe --sha256 {H} --escribe",
    f"coin-op repone-sesiones --desde 2025-07-09 --hasta 2026-12-11 --sha256 {H}",
    f"coin-op repone-velas --recibe --sha256 {H} --escribe",
    f"coin-op repone-velas --desde 2026-08-01 --hasta 2026-12-23 --intervalo 5min --sha256 {H}",
    f"coin-op repone-velas --prueba BTCUSDT-aggTrades-2026-11-02.zip --sha256 {H}",
    "coin-op estado",
    "cat /etc/hostname",
])
def test_cualquier_otra_orden_sigue_con_n_y_no_lee_nada(prod, orden):
    r = prod(orden, entrada=b"tabla\tclave\n" * 10)
    assert (prod.dir / "n").read_text() == "1\n", (orden, r)
    assert leido(prod) in (None, b""), (orden, r)


def test_las_ordenes_de_siempre_dan_lo_mismo(prod):
    r = prod("printf", "fila", entrada=b"no se lee")
    assert (r.returncode, r.stdout, r.stderr) == (0, b"fila", b"")
    assert (prod.dir / "n").read_text() == "1\n"


def test_el_freno_sigue_delante(prod):
    r = prod(f"rm x; coin-op repara-diario --recibe --sha256 {H}", entrada=b"x")
    assert r.returncode == 3 and not (prod.dir / "remoto").exists()


def test_sin_marca_de_fin_no_es_verde(prod):
    """La recepcion tambien pasa por la marca: si el canal se corta, rc distinto de 0 e INCOMPLETA."""
    (prod.dir / "falso" / "ssh").write_text("#!/bin/sh\ncat > /dev/null; echo a; exit 255\n")
    r = prod("coin-op", "repara-diario", "--recibe", "--sha256", H, entrada=b"x")
    assert r.returncode == 255 and b"INCOMPLETA" in r.stderr
