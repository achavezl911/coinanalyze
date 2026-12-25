"""NGX · `coin-op nginx-instala`: las pruebas de tests/nginx_casos.py con el nginx de mentira, y las que no necesitan ninguno."""

import re
import shutil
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
    # LOG-1-R: la puerta solo nombra un reinicio, el del bot, en la linea que le dice al operador como hacerlo
    # CAB-2 (CER1-N12): y journal-instala, que reinicia journald para que tome su tope
    assert [x for x in re.findall(r"^.*systemctl restart.*$", texto, re.M) if "systemd-journald" not in x] == [
        "    echo 'Las conexiones abiertas siguen como estaban. Para que el bot lo tome: systemctl restart coinalyze-bot'"]
    assert not re.search(r'"restart"', texto)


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
    assert "+        proxy_set_header X-Internal-Token «valor oculto»;" in dicho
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
    ("Token __API_INTERNAL_TOKEN__;", "Token __OTRO_VALOR__;", "OTRO_VALOR (líneas 50, 72, 95, 110, 123 del release) no tiene valor"),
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
    assert "Usos de TOPE_CUERPO: 1 antes, 1 después" in dicho and "Usos de API_INTERNAL_TOKEN: 6 antes, 5 después" in dicho
    b.llama("--escribe")
    assert b.vivo.read_bytes() == b.nuevo.replace(b"__TOPE_CUERPO__", b"16k")


def test_lo_que_empieza_a_mitad_de_linea_no_se_nombra(b):  # noqa: F811
    """Un valor con `;` sin comillas se parte: lo que sigue parece el nombre de otra directiva y es medio secreto."""
    b.vivo.write_text(b.viejo.replace(b.crudo + ";", "primera;segundamitad x;", 1))
    dicho = b.llama(rc=2)
    assert "segundamitad" not in dicho and "línea 50: ***" in dicho


@pytest.mark.parametrize(("nombre", "sale"), [
    ("abcdefabcdefabcdef", "***"), ("ab12cd34ef56", "***"), ("Ab-cdef", "***"), ("a", "***"),
    ("http2", "http2"), ("uninitialized_variable_warn", "uninitialized_variable_warn"), ("if", "if"),
])
def test_un_valor_suelto_en_su_linea_no_pasa_por_un_nombre(b, nombre, sale):  # noqa: F811
    b.vivo.write_text(b.viejo.replace(f"X-Internal-Token {b.crudo};", f"X-Internal-Token;\n{nombre} x;", 1))
    dicho = b.llama(rc=2)
    assert f"línea 51: {sale}\n" in dicho and (sale == nombre or nombre not in dicho.replace("abc123de", "") or len(nombre) == 1)


def test_deshacer_ensena_los_huecos_tapados_en_las_dos_puntas(b):  # noqa: F811
    b.llama("--escribe")
    dicho = b.llama("--deshace")
    assert "-        proxy_set_header X-Internal-Token «valor oculto»;" in dicho


def test_de_lo_que_no_esta_en_ningun_release_solo_sale_el_nombre(b):  # noqa: F811
    """Lo instalo el verbo de un release que ya no esta en la maquina: sus valores no se pueden comparar con nada."""
    b.release(REPO.replace("    server_tokens off;", """    server_tokens off;
    add_header X-Propia-Cabecera "valor-propio" always;
    # nota-propia
    error_page 404 # nota-de-dentro
        /pagina-propia; keepalive_timeout 77s;""").replace("    location / {", f"""    location /ruta-propia/ {{
        internal;
        proxy_set_header X-Internal-Token {HUECO};
    }}

    location / {{"""), "b" * 40)
    dicho = b.llama()
    assert '+    add_header X-Propia-Cabecera "valor-propio" always;' in dicho and "+    location /ruta-propia/ {" in dicho  # es de un release
    b.llama("--escribe")
    shutil.rmtree(b.plantilla.parents[2])
    b.release(REPO, "c" * 40)
    dicho = b.llama("--deshace")
    for linea in ("-    add_header «valor oculto»;", "-    location «valor oculto» {", "-        internal;", "-    # ***",
                  "-    error_page «valor oculto»; *** «valor oculto»;", "  location «valor oculto»: 1 antes, 0 después"):
        assert linea in dicho.splitlines(), linea
    for suyo in ("ropia", "nota-de-dentro", "77s", "keepalive"):
        assert suyo not in dicho


def test_la_cabecera_que_falta_solo_se_nombra_si_es_de_un_release(b):  # noqa: F811
    ultima = '    add_header Cross-Origin-Resource-Policy "same-origin" always;\n'
    b.release(REPO.replace(ultima, ultima + '    add_header X-Propia "valor" always;\n', 1), "b" * 40)
    b.llama("--escribe")
    shutil.rmtree(b.plantilla.parents[2])
    b.release(REPO, "c" * 40)
    b.llama("--escribe")
    (b.averias / "sin-cabecera").touch()
    assert "/api/healthz no trae la cabecera «valor oculto» de la configuración" in b.llama("--deshace", "--escribe", rc=4)
    assert "Propia" not in b.dicho


@pytest.mark.parametrize(("dice", "sale"), [
    ('unknown "segunda" variable in @:50', "[emerg] @:50"),
    ('invalid value "primera"segunda"tercera" in @:50', "[emerg] @:50"),
    ('invalid value primera"segunda"tercera of 16k in @:50', "*** of 16k in @:50"),
    ('invalid value "primera"segund in @:50', "[emerg] @:50"),
    ('"proxy_set_header" directive is duplicate in @:50', '"proxy_set_header" directive is duplicate in @:50'),
])
def test_el_error_de_nginx_solo_dice_lo_que_es_de_un_release(pon, dice, sale):  # noqa: F811
    b = pon(token=("'primera\"segunda\"tercera'", 'primera"segunda"tercera'))  # noqa: F811
    (b.averias / "dice").write_text(f"2026/12/22 00:00:00 [emerg] 1#1: {dice}\n".replace("@", str(b.vivo)))
    dicho = b.llama("--escribe", rc=1)
    assert sale.replace("@", str(b.vivo)) in dicho and "segund" not in dicho and "tercera" not in dicho


def test_el_error_de_nginx_no_dice_un_valor_del_vivo_que_no_esta_en_ningun_release(pon):  # noqa: F811
    """nginx los cita tambien sin comillas, y una ruta de /etc/nginx es un valor como otro cualquiera."""
    b = pon(token=("SECRETO", "SECRETO"))  # noqa: F811
    b.release(REPO.replace("    server_tokens off;", """    server_tokens off;
    include /etc/nginx/snippets/ruta-propia.conf;
    listen 127.0.0.1:4567;
    limit_rate 7m;"""), "b" * 40)
    b.llama("--escribe")
    shutil.rmtree(b.plantilla.parents[2])
    b.release(REPO, "c" * 40)
    ruta = f"{b.raiz}/etc/nginx/snippets/ruta-propia.conf"
    (b.averias / "dice").write_text(f"""2026/12/22 00:00:00 [emerg] 1#1: open() "{ruta}" failed (calling fopen({ruta}, r)) in {b.vivo}:35
nginx: [emerg] bind() to 127.0.0.1:4567 failed (98: Address already in use)
nginx: [emerg] 7m is not 17m in {ruta}:3
""")
    dicho = b.llama("--escribe", rc=1)
    assert f'open() "***" failed (calling fopen(***, r)) in {b.vivo}:35' in dicho and "bind() to *** failed (98: Address already in use)" in dicho
    assert "*** is not 17m in ***:3" in dicho and "propia" not in dicho and "4567" not in dicho


def test_un_release_que_no_se_entiende_no_ensena_ni_estorba(b):  # noqa: F811
    b.vivo.write_text(b.viejo + "# nota de alguien\n")
    antes = b.llama()
    assert antes.count("-# ***") == 3
    otros = b.raiz / "opt/coinalyze/releases"
    for nombre, texto in (("d" * 40, 'server { "sin cerrar'), ("no-es-un-release", "# nota de alguien\n"), ("e" * 40, None)):
        (otros / nombre / "deploy/nginx").mkdir(parents=True)
        f = otros / nombre / "deploy/nginx/coinalyze.conf"
        if texto is None:
            f.symlink_to(b.vivo)  # un enlace al vivo haria publico todo lo del vivo
        else:
            f.write_text(texto)
            f.chmod(0o600)
    assert b.llama() == antes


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


@pytest.mark.parametrize("lecturas", [1, 2, 3, 4])
def test_deshacer_vuelve_a_la_ultima_aunque_cambie_el_segundo_al_nombrarla(b, lecturas):  # noqa: F811
    """La copia se nombra con la hora y se ordena por su nombre. Un reloj que pasa de segundo tras tantas lecturas: la segunda copia tiene que
    seguir detras de la primera (salio en la CI del 2026-12-25: --deshace volvia a la primera)."""
    reloj = """
import time as _t
_v = [{antes}] * {lecturas} + [{antes} + 200_000]  # ns
_gm = _t.gmtime
_t.time_ns = lambda: _v.pop(0) if len(_v) > 1 else _v[0]
_t.gmtime = lambda s=None: _gm(_t.time_ns() / 1e9 if s is None else s)
"""
    base = 1_800_000_000 * 10**9
    b.llama("--escribe", preludio=reloj.format(antes=base + 500_000_000, lecturas=lecturas))
    puesto = b.vivo.read_bytes()
    b.release(REPO.replace("proxy_read_timeout 30s", "proxy_read_timeout 45s"), "b" * 40)
    b.llama("--escribe", preludio=reloj.format(antes=base + 999_900_000, lecturas=lecturas))
    b.llama("--deshace", "--escribe")
    assert b.vivo.read_bytes() == puesto, sorted(f.name for f in b.copias.iterdir())
