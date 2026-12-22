"""L25 punto 2 (Z5-23): harness/bin/prod no da por buena una respuesta que la red corto.

Un `ssh` de mentira corre de verdad la orden remota con `sh -c` y corta donde se le pide. Sin red y sin 140.
"""
from __future__ import annotations

import os
import random
import re
import subprocess
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / "harness/bin"
RS = b"\x1e"

# CORTA=<n>  deja pasar n bytes de lo que manda 140 y sale con RC_SSH; sin CORTA pasa todo. ANTES/DESPUES: lo que
# dice el propio ssh por su stderr. La ultima palabra es la orden remota.
SSH = """#!/bin/bash
for remoto; do :; done
printf '%s' "$remoto" > "$BANCO/remoto"
[ -n "$ANTES" ] && echo "$ANTES" >&2
[ "$CORTA" = 0 ] || sh -c "$remoto" < /dev/null > "$BANCO/todo" 2> "$BANCO/err"
cat "$BANCO/err" >&2
if [ -n "$CORTA" ]; then head -c "$CORTA" "$BANCO/todo"; else cat "$BANCO/todo"; fi
[ -n "$DESPUES" ] && echo "$DESPUES" >&2
exit "${RC_SSH:-0}"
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
    (falso / "ssh").write_text(SSH)
    (falso / "ssh").chmod(0o755)
    tmp = tmp_path / "tmp"
    tmp.mkdir()

    def corre(orden: str, **env):
        for n in ("todo", "err"):
            (tmp_path / n).write_bytes(b"")
        e = {"PATH": f"{falso}:{os.environ['PATH']}", "BANCO": str(tmp_path), "TMPDIR": str(tmp),
             **{k: str(v) for k, v in env.items()}}
        r = subprocess.run(["sh", str(b / "prod"), orden], capture_output=True, env=e, timeout=60, cwd=tmp_path)
        assert list(tmp.iterdir()) == [], "quedo un temporal"
        assert b"fin-prod" not in r.stdout + r.stderr and RS not in r.stdout + r.stderr, r
        return r

    corre.dir = tmp_path
    corre.bin = b
    return corre


def incompleta(r) -> bool:
    return r.returncode != 0 and b"INCOMPLETA" in r.stderr and b"INCOMPLETA" not in r.stdout


# ---- la prueba original ----------------------------------------------------------------------------------------------

def test_original_z5_23_una_lectura_interrumpida_no_devuelve_exito(tmp_path):
    fuente = (BIN / "prod").read_text()
    guion = """set -eu
cmd='ls'
PROD_SSH_KEY= PROD_KNOWN_HOSTS= PROD_SSH_USER= PROD_HOST=
ssh() { printf 'primera fila\\n'; return 255; }
""" + fuente[fuente.index("enc=$("):]
    (tmp_path / "prod").write_text(guion)
    (tmp_path / "_entorno").write_text("TODO=1\n")
    (tmp_path / "_corta").write_text((BIN / "_corta").read_text())
    (tmp_path / "_corta").chmod(0o700)
    r = subprocess.run(["sh", "prod"], cwd=tmp_path, capture_output=True, text=True)
    assert r.stdout == "primera fila\n"
    assert r.returncode == 255 and "INCOMPLETA" in r.stderr, r


# ---- cortes ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rc_ssh", [0, 255])
@pytest.mark.parametrize("corta", [0, 1, 5, 6, 11, 12], ids=["antes", "un_byte", "sin_salto", "una_fila", "casi", "toda"])
def test_corte_antes_en_medio_y_detras_de_la_salida(prod, corta, rc_ssh):
    r = prod("echo uno11; echo dos22", CORTA=corta, RC_SSH=rc_ssh)
    assert r.stdout == b"uno11\ndos22\n"[:corta]
    assert incompleta(r) and r.returncode == (rc_ssh or 6), r


@pytest.mark.parametrize("despues", ["", "client_loop: send disconnect: Broken pipe"])
def test_corte_en_cada_byte_de_la_marca(prod, despues):
    """La marca a medias no prueba nada y no llega al que llama; con el ultimo byte la respuesta esta entera."""
    prod("printf fila")
    marca = (prod.dir / "todo").read_bytes()[len(b"fila"):]
    assert re.fullmatch(rb"\x1efin-prod:[0-9]{16}:0\x1e", marca), marca
    cola = despues.encode() + b"\n" if despues else b""
    for n in range(len(marca) + 1):
        r = prod("printf fila", CORTA=4 + n, RC_SSH=255, DESPUES=despues)
        assert r.stdout == b"fila" + cola, (n, r)
        assert (r.returncode == 0 and r.stderr == b"") if n == len(marca) else incompleta(r), (n, r)


def test_ssh_no_entra(prod):
    r = prod("ls /", CORTA=0, RC_SSH=255, ANTES="ssh: connect to host h port 22: Connection timed out")
    assert incompleta(r) and r.returncode == 255 and b"Connection timed out" in r.stdout


@pytest.mark.parametrize("orden", ["echo a; kill -9 $$; echo b", "echo a; kill -HUP $$; echo b", "echo a; sh -c 'kill -9 $$'"])
def test_el_shell_remoto_muere_antes_de_acabar(prod, orden):
    r = prod(orden)
    assert incompleta(r) and r.returncode == 6 and b"senal" in r.stderr
    assert r.stdout.startswith(b"a\n") and b"\nb\n" not in r.stdout


def test_una_marca_ajena_o_de_otra_vez_no_vale(prod):
    """Atrasada: la de una corrida anterior; escrita: el propio texto de prod. Ninguna es la de esta llamada."""
    prod("true")
    vieja = (prod.dir / "todo").read_bytes().strip(RS).decode()
    b = prod.bin / "prod"
    b.write_text(b.read_text().replace("ssh -n", f"printf '\\036{vieja}\\036' | tr -d '\\036' | tr 'f' 'F'; ssh -n"))
    r = prod("echo x", CORTA=2)
    assert incompleta(r)
    assert r.stdout.endswith(b"x\n")


# ---- completa ------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rc", [0, 1, 2, 124, 128, 193, 254, 255])
def test_completa_con_cualquier_rc_de_la_orden(prod, rc):
    """El rc de la orden no es el del canal: entera es entera, y prod sale 0 como siempre."""
    r = prod(f"echo fila; exit {rc}")
    assert (r.returncode, r.stdout, r.stderr) == (0, b"fila\n", b"")


@pytest.mark.parametrize("rc,entera", [(128, True), (129, False), (192, False), (193, True)])
def test_borde_de_las_senales(prod, rc, entera):
    r = prod(f"echo fila; exit {rc}")
    assert r.stdout == b"fila\n" and (r.returncode == 0) == entera and incompleta(r) != entera


SALIDAS = {
    "vacia": "true", "sin_salto": "printf abc", "lineas_vacias": r"printf '\n\n\n'", "stderr": "echo a; echo b >&2; echo c",
    "falla": "ls /no/existe", "binaria": "head -c 5000 /bin/sh", "rs": r"printf 'a\036fin-prod:b\036\nc\036'",
    "acaba_en_rs": r"printf 'a\036'", "barra": r"printf 'a\\n&/b\\'", "ñ": "echo ñandú", "7999": "head -c 7999 /dev/zero | tr '\\0' x",
    "8000": "head -c 8000 /dev/zero | tr '\\0' x", "8001": "head -c 8001 /dev/zero | tr '\\0' x", "larga": "seq 1 30000",
}


@pytest.mark.parametrize("todo", ["0", "1"])
@pytest.mark.parametrize("caso", SALIDAS)
def test_diferencial_completa_byte_a_byte_con_la_base(prod, caso, todo):
    """Lo mismo que daba el final de b5d76915: `ssh ... "printf %s $enc | base64 -d | sh" 2>&1 | _corta`.

    Caso «stderr»: antes ssh traia los dos canales por separado y su orden dependia de la red; ahora los une 140 y salen
    en el orden en que se escribieron. Los bytes son los mismos."""
    orden = SALIDAS[caso]
    espera = subprocess.run(["sh", "-c", orden], stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
    if todo == "0" and len(espera) > 8000:
        espera = (espera[:8000] + f"\n[CORTADO: 8000 bytes de {len(espera)}. "
                  "Acota la consulta; no pongas TODO=1 por inercia]\n".encode())
    tmp = prod.dir
    e = {"PATH": f"{tmp / 'falso'}:{os.environ['PATH']}", "BANCO": str(tmp), "TMPDIR": str(tmp / "tmp"), "TODO": todo}
    r = subprocess.run(["sh", str(prod.bin / "prod"), orden], capture_output=True, env=e, timeout=60)
    assert r.returncode == 0 and r.stderr == b"" and not list((tmp / "tmp").iterdir())
    if caso == "falla":
        assert b"/no/existe" in r.stdout and b"fin-prod" not in r.stdout
    else:
        assert r.stdout == espera


def test_el_aviso_de_ssh_sigue_saliendo_donde_salia(prod):
    r = prod("printf fila", ANTES="Warning: Permanently added h")
    assert (r.returncode, r.stdout) == (0, b"Warning: Permanently added h\nfila")


def test_si_falla_el_filtro_tampoco_es_verde(prod):
    (prod.bin / "_corta").write_text("#!/bin/sh\ncat; exit 4\n")
    r = prod("echo x")
    assert r.returncode == 4 and incompleta(r)


# ---- el freno de solo lectura no cambia --------------------------------------------------------------------------------

def test_el_freno_es_el_mismo_texto_y_no_llega_a_ssh(prod):
    t = (BIN / "prod").read_text()
    freno = t[t.index('cmd="$*"'):t.index("enc=$(")]
    orden_mala = ["rm x", "mv a b", "sudo dd if=x", "sed -i s/a/b/ f", "echo x | tee f", "systemctl restart x", "psql -c x",
                  "echo a > f", "echo a >> /etc/x", "cat x 2> err"]
    for o in orden_mala:
        r = prod(o)
        assert r.returncode == 3 and r.stdout == b"" and b"DENEGADO por el arnes" in r.stderr, (o, r)
        assert not (prod.dir / "remoto").exists(), o
    assert prod("").returncode == 2
    assert prod("cat /no 2>/dev/null; echo b 2>&1").returncode == 0
    rng = random.Random(25)
    piezas = ["rm", "ls", ">", "2>&1", "/dev/null", ">/dev/null", "mv", "a", "chmod", "grep", "|", "tee", "sed -i", "apt"]
    guardia = 'set -eu\n' + freno + 'echo PASA\n'
    for _ in range(60):
        o = " ".join(rng.choices(piezas, k=4))
        (prod.dir / "remoto").unlink(missing_ok=True)
        g = subprocess.run(["sh", "-c", guardia, "prod", o], capture_output=True, text=True)
        if g.returncode == 3:
            assert prod(o).returncode == 3 and not (prod.dir / "remoto").exists(), o
