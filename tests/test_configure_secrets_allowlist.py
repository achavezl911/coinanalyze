"""Z5-14 (L52) · scripts/configure_secrets.sh valida TODA la lista de acceso de nginx antes de tocar la vigente: temporal en
la misma carpeta y cambio de nombre. Una entrada mala o una lista vacia dejan la de antes y salen con error, y ningun
camino saca un secreto por pantalla. Nada toca /etc: rutas de prueba y ordenes del sistema de mentira."""

from __future__ import annotations

import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GUION = ROOT / "scripts/configure_secrets.sh"
ORIGINAL = "# puesta a mano\nallow 127.0.0.1/32;\n\nallow 127.0.0.1/32;\ndeny all;\n"  # comentario, linea en blanco y repetida


@pytest.fixture
def lista(tmp_path):
    f = tmp_path / "coinalyze-allowlist.conf"
    f.write_text(ORIGINAL)
    f.chmod(0o644)
    return f


def _escribe(lista: Path, cidrs: str | None, antes: str = "") -> subprocess.CompletedProcess:
    texto = GUION.read_text()
    funciones = texto[texto.index("DEFAULT_NGINX_ALLOWED_CIDRS="):texto.index("[[ $EUID")]
    funciones = funciones.replace("/etc/nginx/snippets", str(lista.parent))
    env = {k: v for k, v in os.environ.items() if k != "NGINX_ALLOWED_CIDRS"}
    if cidrs is not None:
        env["NGINX_ALLOWED_CIDRS"] = cidrs
    return subprocess.run(["bash", "-c", f"set -Eeuo pipefail\numask 077\n{funciones}\n{antes}\nwrite_nginx_allowlist"],
                          env=env, cwd=lista.parent, text=True, capture_output=True, timeout=60)


def _intacta(lista: Path) -> None:
    assert lista.read_text() == ORIGINAL and stat.S_IMODE(lista.stat().st_mode) == 0o644
    assert [x.name for x in lista.parent.iterdir()] == [lista.name]  # ni rastro del temporal


def test_z5_14_un_cidr_erroneo_conserva_la_lista_anterior(lista):
    r = _escribe(lista, "10.0.0.0/33")
    assert r.returncode != 0 and "CIDR inválido" in r.stderr
    _intacta(lista)


@pytest.mark.parametrize("cidrs", [
    "10.0.0.0/33", "::1/129", "10.0.0.0/-1", "10.0.0/24", "10.0.0.0/8 # oficina", "# comentario", "oficina",
    "127.0.0.1/32,10.0.0.0/33", "10.0.0.0/33,127.0.0.1/32", "10.0.0.0/8\n# comentario\n10.0.0.0/8",
    '["127.0.0.1/32","::1/128","10.0.0.0/33"]', '["127.0.0.1/32"', '["127.0.0.1/32",null]', '[["127.0.0.1/32"]]',
    "all", "10.0.0.0/8;allow all", "fe80::1%; allow all; #/128",
])
def test_una_entrada_mala_en_cualquier_sitio_no_cambia_nada(lista, cidrs):
    r = _escribe(lista, cidrs)
    assert r.returncode != 0 and r.stdout == "" and "no se ha cambiado" in r.stderr, r.stderr
    _intacta(lista)


@pytest.mark.parametrize("cidrs", ["", "   ", ",", " , ,", "[]", '[""]', '["", " "]', "''"])
def test_una_lista_vacia_es_un_error_y_nunca_acceso_abierto(lista, cidrs):
    r = _escribe(lista, cidrs)
    assert r.returncode != 0 and "no puede quedar vacío" in r.stderr
    _intacta(lista)
    lista.unlink()  # y si no habia lista, tampoco deja una vacia
    assert _escribe(lista, cidrs).returncode != 0 and list(lista.parent.iterdir()) == []


@pytest.mark.parametrize("cidrs,sale", [
    (None, ["127.0.0.1/32", "::1/128", "10.10.100.0/28"]),  # sin definir: la de fabrica, como siempre
    ("10.0.0.0/32", ["10.0.0.0/32"]),
    ("::1/128", ["::1/128"]),
    ("2001:DB8::/32,2001:db8:0::/32", ["2001:db8::/32"]),  # la misma red escrita de dos formas
    ("10.0.0.5", ["10.0.0.5/32"]),
    ("10.0.0.7/8", ["10.0.0.0/8"]),
    ("10.0.0.0/8,\n\n10.0.0.0/8,\n 127.0.0.1/32 ,", ["10.0.0.0/8", "127.0.0.1/32"]),  # lineas en blanco y repetidas
    ('["::1/128","","10.0.0.0/8","::1/128"]', ["::1/128", "10.0.0.0/8"]),
])
def test_una_lista_buena_sustituye_entera_a_la_anterior(lista, cidrs, sale):
    r = _escribe(lista, cidrs)
    assert r.returncode == 0 and r.stdout == r.stderr == "", r.stderr
    assert lista.read_text() == "".join(f"allow {c};\n" for c in sale) + "deny all;\n"
    st = lista.stat()
    assert stat.S_IMODE(st.st_mode) == 0o644 and st.st_uid == os.getuid()
    assert [x.name for x in lista.parent.iterdir()] == [lista.name]
    igual = lista.read_bytes()
    assert _escribe(lista, cidrs).returncode == 0 and lista.read_bytes() == igual  # repetida: lo mismo


def test_conserva_el_modo_de_la_vigente_y_la_primera_nace_0644(lista):
    lista.chmod(0o640)
    assert _escribe(lista, "10.0.0.0/8").returncode == 0 and stat.S_IMODE(lista.stat().st_mode) == 0o640
    lista.unlink()
    assert _escribe(lista, "10.0.0.0/8").returncode == 0 and stat.S_IMODE(lista.stat().st_mode) == 0o644


@pytest.mark.parametrize("orden", ["mv", "sync", "chown", "chmod", "python3"])
def test_si_falla_cualquier_paso_queda_la_anterior(lista, orden):
    r = _escribe(lista, "10.0.0.0/8", antes=f"{orden}(){{ return 1; }}")
    assert r.returncode != 0
    _intacta(lista)


def test_mientras_valida_se_sigue_leyendo_la_anterior(lista):
    """El cambio es un renombrado: quien lea durante la validacion ve la lista vieja entera."""
    r = _escribe(lista, "10.0.0.0/8", antes=f"sync(){{ cat {lista} >&2; }}")
    assert r.returncode == 0 and r.stderr == ORIGINAL and lista.read_text() == "allow 10.0.0.0/8;\ndeny all;\n"


# ---- el guion entero, con sus preguntas ----
CLAVE_API = "CLAVE-API-plantada-NO-DEBE-SALIR"


def _guion_entero(tmp: Path, cidr_nginx: str, sitio: bool = True, *, cidr_api: str = "", ordenes: dict | None = None) -> tuple[subprocess.CompletedProcess, Path, Path]:
    raiz, falsos = tmp / "raiz", tmp / "falsos"
    (raiz / "nginx/snippets").mkdir(parents=True)
    (raiz / "nginx/sites-available").mkdir()
    (raiz / "nginx/sites-enabled").mkdir()
    falsos.mkdir()
    if sitio:
        (raiz / "nginx/sites-available/coinalyze").write_text("proxy_set_header X-Internal-Token __API_INTERNAL_TOKEN__;\n")
        (raiz / "nginx/sites-enabled/coinalyze").symlink_to("../sites-available/coinalyze")
    lista = raiz / "nginx/snippets/coinalyze-allowlist.conf"
    lista.write_text(ORIGINAL)
    for n, cuerpo in {"chown": "exit 0", "nginx": f'echo nginx >> "{tmp}/recarga"', "systemctl": "exit 0",
                      "install": 'a=(); while [ $# -gt 0 ]; do case $1 in -o|-g) shift 2;; *) a+=("$1"); shift;; esac; done; '
                                 'exec /usr/bin/install "${a[@]}"', **(ordenes or {})}.items():
        if cuerpo is None:  # esa orden no esta en la maquina
            continue
        (falsos / n).write_text(f"#!/bin/bash\n{cuerpo}\n")
        (falsos / n).chmod(0o755)
    texto = GUION.read_text().replace("/etc/nginx", str(raiz / "nginx")).replace('"/etc/coinalyze"', f'"{raiz}/conf"')
    texto, n = re.subn(r"(?m)^\[\[ \$EUID -eq 0 \]\].*$", "", texto)
    assert n == 1 and "/etc/" not in texto
    respuestas = [CLAVE_API, *[""] * 10, cidr_api, cidr_nginx]
    r = subprocess.run(["bash", "-c", texto], cwd=ROOT, input="\n".join(respuestas) + "\n", text=True, capture_output=True,
                       timeout=120, env={**os.environ, "PATH": f"{falsos}:{os.environ['PATH']}"})
    return r, lista, raiz / "conf/coinalyze.env"


def _valor(env: Path, clave: str) -> str:
    return next(ln.split("=", 1)[1].strip("\"'") for ln in env.read_text().splitlines() if ln.startswith(clave + "="))


def _sin_secretos(r: subprocess.CompletedProcess, env: Path) -> None:
    secretos = [CLAVE_API, _valor(env, "API_INTERNAL_TOKEN"), _valor(env, "PG_PASSWORD")]
    assert all(len(s) > 20 for s in secretos)
    assert not [s for s in secretos if s in r.stdout + r.stderr]


@pytest.mark.parametrize("sitio", [True, False])
def test_el_guion_entero_con_un_cidr_malo_sale_con_error_y_no_guarda_nada_de_el(tmp_path, sitio):
    r, lista, env = _guion_entero(tmp_path, "10.0.0.0/33", sitio)
    assert r.returncode != 0 and "CIDR inválido" in r.stderr
    assert lista.read_text() == ORIGINAL and not (tmp_path / "recarga").exists()
    assert _valor(env, "NGINX_ALLOWED_CIDRS") == _valor(ROOT / ".env.example", "NGINX_ALLOWED_CIDRS")
    _sin_secretos(r, env)


def test_el_guion_entero_bueno_cambia_la_lista_y_no_saca_secretos(tmp_path):
    r, lista, env = _guion_entero(tmp_path, "10.0.0.0/8")
    assert r.returncode == 0, r.stderr
    assert lista.read_text() == "allow 10.0.0.0/8;\ndeny all;\n" and (tmp_path / "recarga").exists()
    assert _valor(env, "NGINX_ALLOWED_CIDRS") == "10.0.0.0/8" and _valor(env, "API_KEY") == CLAVE_API
    _sin_secretos(r, env)


def test_un_secreto_pegado_en_la_pregunta_de_los_cidr_no_se_repite(tmp_path):
    r, lista, env = _guion_entero(tmp_path, f"127.0.0.1/32,{CLAVE_API}")
    assert r.returncode != 0 and "la entrada 2 de 2" in r.stderr and lista.read_text() == ORIGINAL
    _sin_secretos(r, env)


# ---- L52-R: nginx no la recarga ----
FALLOS = {
    "sin-nginx": ({"nginx": None}, "no encuentro la orden nginx"),
    "configuracion-rota": ({"nginx": "echo '[emerg] unknown directive' >&2; exit 1"}, "nginx -t no da por buena"),
    "recarga-rechazada": ({"systemctl": "echo 'nginx.service is not active, cannot reload.' >&2; exit 1"}, "systemctl reload nginx ha fallado"),
}


@pytest.mark.parametrize("ordenes,por", FALLOS.values(), ids=FALLOS)
def test_si_nginx_no_recarga_sale_con_error_y_dice_que_manda_la_anterior(tmp_path, ordenes, por):
    r, lista, env = _guion_entero(tmp_path, "10.0.0.0/8", ordenes={"chmod": f'echo "$@" >> "{tmp_path}/chmod"; exec /usr/bin/chmod "$@"', **ordenes})
    assert r.returncode == 1 and f"ERROR: {por}" in r.stderr, r.stderr
    assert "NO está en vigor: nginx, si está en marcha, sigue con la ANTERIOR" in r.stderr
    assert lista.read_text() == "allow 10.0.0.0/8;\ndeny all;\n" and _valor(env, "NGINX_ALLOWED_CIDRS") == "10.0.0.0/8"
    assert "Configuración escrita en" in r.stdout and "coinalyze-daily nginx" not in r.stdout  # no manda reiniciar un nginx roto
    assert f"0640 {env}" in (tmp_path / "chmod").read_text()  # lo de despues se hace igual
    _sin_secretos(r, env)


def test_con_nginx_bien_la_salida_es_la_de_siempre(tmp_path):
    r, _, _ = _guion_entero(tmp_path, "")
    assert r.returncode == 0 and "restart coinalyze-api coinalyze-ingest coinalyze-ws coinalyze-scalp coinalyze-daily nginx\n" in r.stdout
    assert "vigor" not in r.stdout + r.stderr


# ---- L52-R: la lista de la API, con el mismo examen y antes de guardarla ----
@pytest.mark.parametrize("cidrs", [
    "10.0.0.0/33", "127.0.0.1/32,10.0.0.0/33", '["::1/129"]', '["127.0.0.1/32"', "[]", " , ", "oficina", "fe80::1%x/64",
    "'10.0.0.0/8'", '"10.0.0.0/8"',  # con comillas dentro: la de nginx las limpia, la API no arrancaria
])
def test_una_lista_mala_de_la_api_no_se_guarda(tmp_path, cidrs):
    r, lista, env = _guion_entero(tmp_path, "10.0.0.0/8", cidr_api=cidrs)
    assert r.returncode != 0 and "API_INTERNAL_ALLOWED_CIDRS" in r.stderr, r.stderr
    assert _valor(env, "API_INTERNAL_ALLOWED_CIDRS") == _valor(ROOT / ".env.example", "API_INTERNAL_ALLOWED_CIDRS")
    assert lista.read_text() == ORIGINAL and not (tmp_path / "recarga").exists()
    _sin_secretos(r, env)


@pytest.mark.parametrize("cidrs", ["", "10.0.0.0/32", "::1/128", "10.0.0.7/8, ,::1/128", '["127.0.0.1/32","","2001:db8::/32"]', "10.0.0.5"])
def test_una_lista_buena_de_la_api_se_guarda_como_se_tecleo_y_la_api_arranca(tmp_path, cidrs):
    from app.config import Settings

    r, _, env = _guion_entero(tmp_path, "", cidr_api=cidrs)
    assert r.returncode == 0, r.stderr
    guardada = subprocess.run(["bash", "-c", f'. "{env}"; printf %s "$API_INTERNAL_ALLOWED_CIDRS"'], capture_output=True, text=True).stdout
    assert guardada == (cidrs or '["127.0.0.1/32","::1/128","10.10.100.0/28"]')
    assert Settings(_env_file=None, API_INTERNAL_ALLOWED_CIDRS=guardada).API_INTERNAL_ALLOWED_CIDRS
