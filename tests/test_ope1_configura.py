"""OPE1-N1 (primera red) · rotar una clave con scripts/configure_secrets.sh no cambia nada mas del fichero de entorno, y dice que ha
cambiado, por su nombre. El guion de verdad en el banco de tests/nginx_banco.py; lo que queda se lee con bash, como al cargarlo."""

from __future__ import annotations

import re
import subprocess

import pytest

pytest.register_assert_rewrite("nginx_banco")
from nginx_banco import GUION, Banco  # noqa: E402

from app.config import Settings  # noqa: E402

LISTA = dict(x.split("=") for x in re.search(r"for kv in \\\n(.*?); do", GUION.read_text(), re.S)[1].replace("\\\n", " ").split())
# Las que se preguntan y las sueltas, con un valor que no es el de fabrica
OTRAS = {"COINALYZE_BASE_URL": "https://proveedor.invalid/v9", "INGEST_INTERVAL_SECONDS": "75", "COINALYZE_RATE_LIMIT_UNITS": "31",
         "API_HOST": "127.0.0.2", "API_PORT": "8011", "PG_HOST": "10.0.0.9", "PG_PORT": "5433", "PG_DB": "otra", "PG_USER": "otro",
         "PG_SSLMODE": "require", "METRICS_ENABLED": "false", "LOG_LEVEL": "WARNING", "PG_POOL_MIN": "2", "PG_POOL_MAX": "9"}
RAROS = {"API_INTERNAL_ALLOWED_CIDRS": '["10.1.0.0/16", "127.0.0.1/32"]', "NGINX_ALLOWED_CIDRS": "10.2.0.0/16, 127.0.0.1/32",
         "TRUSTED_HOSTS": '["panel.invalid"]', "SYMBOLS": '["BTCUSDT_PERP.A","ETHUSDT_PERP.A","SOLUSDT_PERP.A"]'}
TODAS = {k: "false" if v == "true" else str(int(v) + 1) for k, v in LISTA.items()} | OTRAS


@pytest.fixture
def b(tmp_path):
    b = Banco(tmp_path)
    b.pon_en_el_entorno()
    yield b
    b.cierra()


def _pon(b, texto: str) -> str:
    entero = b.env.read_text() + texto
    b.env.write_text(entero)
    return entero


def _bash(b) -> dict[str, str]:
    orden = f'. "{b.env}"; for k in {" ".join([*TODAS, *RAROS])}; do printf "%s=%s\\0" "$k" "${{!k-(falta)}}"; done'
    r = subprocess.run(["bash", "-c", orden], capture_output=True, text=True, check=True, env={})
    return dict(x.split("=", 1) for x in r.stdout.split("\0") if x)


def _cambiadas(dicho: str) -> list[str]:
    m = re.search(r"(?m)^Claves cambiadas en \S+:(.*)$", dicho)
    assert (m is None) == ("No ha cambiado ninguna clave que ya tuviera valor" in dicho), dicho
    return m[1].split() if m else []


def test_con_todas_puestas_rotar_la_clave_solo_cambia_la_clave(b):
    antes = _pon(b, "# a mano, no tocar: HARD_DATA_RETENTION_DAYS=7\n" + "".join(f"{k}={v}\n" for k, v in TODAS.items())
                 + "".join(f"{k}='{v}'\n" for k, v in RAROS.items()) + "PROPIA='con  espacios y  # almohadilla'\n\n")
    b.guion(clave="recien-emitida-01")
    rotada = antes.replace("k" * 20, "recien-emitida-01")
    assert b.env.read_text() == rotada
    assert _cambiadas(b.dicho) == ["API_KEY"] and "recien-emitida-01" not in b.dicho and "añadidas" not in b.dicho
    b.guion()  # todo ENTER: ni un byte
    assert b.env.read_text() == rotada and _cambiadas(b.dicho) == []


def test_la_lista_de_nginx_que_se_escribe_es_la_de_ahora(b):
    _pon(b, "NGINX_ALLOWED_CIDRS='10.2.0.0/16'\n")
    b.guion()
    assert (b.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf").read_text() == "allow 10.2.0.0/16;\ndeny all;\n"


def test_con_algunas_solo_se_escriben_las_que_faltan(b):
    puestas = dict(list(TODAS.items())[::2])
    antes = _pon(b, "".join(f'{k}="{v}"\n' for k, v in puestas.items()))
    b.guion()
    faltaban = len(TODAS) - len(puestas) + 3  # y las dos listas de redes y TRUSTED_HOSTS
    assert b.env.read_text().startswith(antes) and _cambiadas(b.dicho) == [] and f"Y {faltaban} que no estaban en el fichero" in b.dicho
    hay = _bash(b)
    assert {k: hay[k] for k in puestas} == puestas
    assert {k: hay[k] for k in LISTA if k not in puestas} == {k: v for k, v in LISTA.items() if k not in puestas}


def test_sin_ninguna_lo_que_se_escribe_es_lo_que_ya_regia(b, monkeypatch):
    """Escribir una que falta tampoco cambia nada: el valor de fabrica del guion es el de app/config.py."""
    for k in (*TODAS, *RAROS):
        monkeypatch.delenv(k, raising=False)
    b.guion()
    hay = _bash(b)
    antes, ahora = Settings(_env_file=None), Settings(_env_file=None, **{k: hay[k] for k in LISTA})
    assert {k: getattr(antes, k) for k in LISTA} == {k: getattr(ahora, k) for k in LISTA}


@pytest.mark.parametrize("linea", [
    "HARD_DATA_RETENTION_DAYS=14\nHARD_DATA_RETENTION_DAYS=365\n",  # repetida: manda la ultima
    "  HARD_DATA_RETENTION_DAYS=365\n", "HARD_DATA_RETENTION_DAYS=365   \n", "HARD_DATA_RETENTION_DAYS='365'\n",
    "HARD_DATA_RETENTION_DAYS = 365\n",  # systemd la acepta; bash no
    "HARD_DATA_RETENTION_DAYS=365",  # sin salto al final: la siguiente no se pega
])
def test_la_retencion_escrita_de_otra_forma_tambien_se_respeta(b, linea):
    antes = _pon(b, linea)
    b.guion()
    dice = re.findall(r"(?m)^\s*HARD_DATA_RETENTION_DAYS\s*=\s*['\"]?(\d+)['\"]?\s*$", b.env.read_text())
    assert b.env.read_text().startswith(antes) and dice[-1] == "365" and len(dice) == linea.count("HARD")


def test_una_repetida_vale_lo_que_la_ultima_y_al_teclear_cambian_todas(b):
    _pon(b, "NGINX_ALLOWED_CIDRS=10.1.0.0/16\nNGINX_ALLOWED_CIDRS=10.2.0.0/16\nAPI_PORT=8001\nAPI_PORT=8002\n")
    b.guion()
    assert (b.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf").read_text() == "allow 10.2.0.0/16;\ndeny all;\n"
    assert re.findall(r"(?m)^API_PORT=.*", b.env.read_text()) == ["API_PORT=8001", "API_PORT=8002"]
    b.guion(clave="x" + "\n" * 5 + "8003")  # la clave, la URL, el intervalo, las unidades, el host y el puerto
    assert re.findall(r"(?m)^API_PORT=.*", b.env.read_text()) == ['API_PORT="8003"'] * 2 and _cambiadas(b.dicho) == ["API_KEY", "API_PORT"]


def test_comentada_es_que_falta(b):
    _pon(b, "#HARD_DATA_RETENTION_DAYS=365\n")
    b.guion()
    assert _bash(b)["HARD_DATA_RETENTION_DAYS"] == "14"


def test_si_se_queda_a_medias_tambien_dice_lo_que_ya_habia_escrito(b):
    b.guion(clave="recien-emitida-02" + "\n" * 11 + "10.0.0.0/33", rc=1)  # la lista de la API, mala
    assert re.search(r"(?m)^Claves cambiadas en \S+: API_KEY$", b.dicho) and "recien-emitida-02" in b.env.read_text()


def test_en_una_instalacion_nueva_entra_la_ip_de_la_maquina_y_despues_no_se_toca(b):
    b.env.unlink()
    b.crudo = b.token = "x" * 40  # el que habia ya no vale: el guion hace otro
    b.guion(rc=None)
    ip = subprocess.run(["hostname", "-I"], capture_output=True, text=True).stdout.split()
    hay = _bash(b)["TRUSTED_HOSTS"]
    assert hay == '["127.0.0.1","localhost"' + (f',"{ip[0]}"' if ip else "") + "]"
    b.env.write_text(b.env.read_text().replace(hay, '["panel.invalid"]'))
    b.guion(rc=None)
    assert _bash(b)["TRUSTED_HOSTS"] == '["panel.invalid"]' and (not ip or f"TRUSTED_HOSTS no lleva la IP de esta máquina ({ip[0]})" in b.dicho)
