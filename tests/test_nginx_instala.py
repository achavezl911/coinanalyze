"""NGX · `coin-op nginx-instala`: las pruebas de tests/nginx_casos.py con el nginx de mentira, y las que no necesitan ninguno."""

import re
import subprocess

import pytest

pytest.register_assert_rewrite("nginx_casos", "nginx_banco")
from nginx_banco import CON_DOLAR, HUECO, PUERTA, REPO  # noqa: E402
from nginx_casos import *  # noqa: E402, F403
from nginx_casos import b, pon  # noqa: E402, F401


@pytest.fixture
def motor():
    return ""


# ------------------------------------------------------------------------------------------------ el verbo en la puerta
def test_el_verbo_esta_en_la_puerta_y_en_su_cabecera():
    texto = PUERTA.read_text()
    assert re.search(r'^    \[123\]:nginx-instala\) nginx_instala "\$\{@:2\}" ;;$', texto, re.M)
    assert "nginx-instala" in texto[:texto.index("set -euo pipefail")]
    assert "systemctl restart" not in texto and not re.search(r'"restart"', texto)


@pytest.mark.parametrize("args", [
    ("",), ("--escribe", "--deshace"), ("--escribe", "--escribe"), ("--deshace", "--deshace"), ("--deshace", "--escribe", "x"),
    ("--deshace --escribe",), ("--deshace --escribe", ""), ("", "--deshace --escribe"), ("--escribe ",), ("--Escribe",), ("-e",),
    ("/tmp/otra.conf",), ("--escribe", "/tmp/otra.conf"), ("--deshace", "nginx-20261222T000000000000Z.conf"), ("--escribe\n",),
    ("$(id)",), ("--deshace", "../x"),
])
def test_argumentos_raros(b, args):  # noqa: F811
    foto = b.foto()
    assert "coin-op: " in b.llama(*args, rc=2) and b.foto() == foto and b.llamadas == []


# ------------------------------------------------------------------------------------------------ cual es el fichero
def test_solo_ficheros_regulares_en_su_sitio(b):  # noqa: F811
    otro = b.raiz / "otro"
    enlace = b.raiz / "etc/nginx/sites-enabled/coinalyze"

    def rechaza():
        foto = b.foto()
        for args in ((), ("--escribe",)):
            assert "coin-op: " in b.llama(*args, rc=2) and b.foto() == foto
    # el del release, como los otros verbos
    datos = b.plantilla.read_bytes()
    b.plantilla.rename(otro)
    rechaza()
    b.plantilla.symlink_to(otro)
    rechaza()
    b.plantilla.unlink()
    b.plantilla.write_bytes(datos)
    # el vivo: lo que nginx tiene puesto, y en su sitio
    enlace.unlink()
    rechaza()
    enlace.symlink_to(otro)
    rechaza()
    enlace.unlink()
    enlace.symlink_to("../sites-available/coinalyze")
    b.llama()
    otro.unlink()
    # nginx tambien puede tener puesto el fichero mismo, sin enlace
    enlace.unlink()
    b.vivo = b.vivo.rename(enlace)
    assert "+    location /static/ {" in b.llama()


@pytest.mark.parametrize("mal", ["un fichero", "un enlace", "abierta al grupo", "abierta a todos"])
def test_la_carpeta_de_las_copias_es_de_root_y_cerrada(b, mal):  # noqa: F811
    if mal == "un fichero":
        b.copias.write_text("")
    elif mal == "un enlace":
        (b.raiz / "fuera").mkdir(mode=0o700)
        b.copias.symlink_to(b.raiz / "fuera")
    else:
        b.copias.mkdir()
        b.copias.chmod(0o750 if mal == "abierta al grupo" else 0o701)
    for args in ((), ("--escribe",), ("--deshace",)):
        b.llama(*args, rc=1 if mal == "un fichero" and args == ("--escribe",) else 2)
        assert "cerrada a los demás" in b.dicho or "No se pudo crear" in b.dicho
    assert b.vivo.read_bytes() == b.viejo.encode()


# ------------------------------------------------------------------------------------------------ leer y tapar
def test_un_token_con_dolar_se_tapa_y_se_conserva_igual(pon):  # noqa: F811
    """nginx no lo admitiria (es una variable): aqui se mira que ni el shell ni un reemplazo lo interpretan."""
    b = pon(token=CON_DOLAR)  # noqa: F811
    dicho = b.llama()
    assert "+        proxy_set_header X-Internal-Token ***;" in dicho
    for trozo in ("p$x", "$(id)", "`r`", "$HOME", '"q"'):
        assert trozo not in dicho


@pytest.mark.parametrize("token", [("SECRETO", "SECRETO"), ('"SEC\\"RETO"', 'SEC"RETO')], ids=["igual", "escrito de otra forma"])
def test_el_valor_dentro_de_una_linea_mas_larga(pon, token):  # noqa: F811
    b = pon(token=token)  # noqa: F811
    b.release(REPO.replace("    server_tokens off;", f"    server_tokens off;\n    add_header X-Nota 'antes {token[1]} despues' always;"))
    assert "+    add_header X-Nota 'antes *** despues' always;" in b.llama()


@pytest.mark.parametrize(("cual", "mal", "linea"), [
    ("una comilla sin cerrar", '    server_tokens "off;\n', 140), ("una llave de mas", "}\n", 98), ("sin punto y coma", "    server_tokens off\n}\n", 99),
    ("una llave sin cerrar", "server {\n", 99), ("pegado a la comilla", '    server_tokens "off"x;\n', 98), ("vacia", ";\n", 98),
])
def test_un_vivo_que_no_se_entiende(b, cual, mal, linea):  # noqa: F811
    texto = b.viejo[:b.viejo.index("# apunte")] + mal
    b.vivo.write_text(texto)
    dicho = b.llama("--escribe", rc=2)
    assert re.search(r"No se entiende el fichero vivo en la línea \d+\. No se ha escrito nada\.", dicho), dicho
    assert b.vivo.read_text() == texto


@pytest.mark.parametrize(("antes", "despues", "dice"), [
    ("Token __API_INTERNAL_TOKEN__;", 'Token "Bearer __API_INTERNAL_TOKEN__";', "que no es un argumento entero"),
    ("# L76-A:", "# __API_INTERNAL_TOKEN__ L76-A:", "dentro de un comentario"),
    ("Token __API_INTERNAL_TOKEN__;", "Token __OTRO_VALOR__;", "OTRO_VALOR (líneas 50, 76, 91, 104 del release) no tiene valor"),
])
def test_los_huecos_salen_del_fichero_del_release(b, antes, despues, dice):  # noqa: F811
    b.release(REPO.replace(antes, despues))
    b.vivo.write_bytes(b.viejo.replace(f"X-Internal-Token {b.crudo}", "X-Internal-Token __OTRO_VALOR__").encode()) if "OTRO" in despues else None
    assert dice in b.llama("--escribe", rc=2)


def test_un_hueco_nuevo_se_toma_del_vivo_sin_tocar_la_puerta(b):  # noqa: F811
    """Lo que hay que tomar de la maquina sale de los huecos del fichero, no de una lista en la puerta."""
    assert HUECO not in PUERTA.read_text() and "API_INTERNAL_TOKEN" not in PUERTA.read_text()
    b.release(REPO.replace("client_max_body_size 16k;", "client_max_body_size __TOPE_CUERPO__;"))
    dicho = b.llama()
    assert "Usos de TOPE_CUERPO: 1 antes, 1 después" in dicho and "Usos de API_INTERNAL_TOKEN: 5 antes, 4 después" in dicho
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo.replace(b"__TOPE_CUERPO__", b"16k")


def test_lo_que_empieza_a_mitad_de_linea_no_se_nombra(b):  # noqa: F811
    """Un valor con `;` sin comillas se parte: lo que sigue parece el nombre de otra directiva y es medio secreto."""
    b.vivo.write_text(b.viejo.replace(b.crudo + ";", "primera;segundamitad x;", 1))
    dicho = b.llama(rc=2)
    assert "segundamitad" not in dicho and "línea 50: ***" in dicho


def test_deshacer_ensena_los_huecos_tapados_en_las_dos_puntas(b):  # noqa: F811
    b.llama("--escribe")
    dicho = b.llama("--deshace")
    assert "-        proxy_set_header X-Internal-Token ***;" in dicho


# ------------------------------------------------------------------------------------------------ lo que comprueba al acabar
@pytest.mark.parametrize(("averia", "dice"), [
    ("sin-cabecera", "/api/healthz no trae la cabecera Cross-Origin-Resource-Policy de la configuración"),
    ("limite-en-todo", "/static/js/a.js tiene el límite de peticiones, y la configuración dice lo contrario"),
])
def test_si_nginx_no_hace_lo_que_dice_el_fichero_se_vuelve(b, averia, dice):  # noqa: F811
    (b.averias / averia).touch()
    assert dice in b.llama("--escribe", rc=3) and b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 2


def test_un_limite_que_ya_no_esta(b):  # noqa: F811
    """El de mentira solo limita con «limit_req zone=»; escrito de otra forma no lo ve: hace de un nginx que no lo pone."""
    b.release(REPO.replace("        limit_req zone=coinalyze_api burst=30 nodelay;", "        limit_req  zone=coinalyze_api burst=30 nodelay;"))
    assert "/api/healthz no tiene el límite de peticiones" in b.llama("--escribe", rc=3)
    assert b.vivo.read_bytes() == b.viejo.encode()


def test_sin_estaticos_en_el_release_no_se_empieza(b):  # noqa: F811
    (b.plantilla.parents[2] / "static/js/a.js").unlink()
    assert "no se sabría comprobar" in b.llama("--escribe", rc=2) and b.vivo.read_bytes() == b.viejo.encode() and b.recargas == 0


def test_la_puerta_no_tiene_errores_de_sintaxis_ni_un_programa_que_no_compile():
    assert subprocess.run(["bash", "-n", PUERTA], capture_output=True).returncode == 0
    programa = PUERTA.read_text().split("<<'PY' || rc=$?\n", 1)[1].split("\nPY\n", 1)[0]
    compile(programa, "nginx-instala", "exec")
