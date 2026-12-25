"""NGX-S · scripts/configure_secrets.sh: ningun secreto en los argumentos ni en el entorno de una orden, el sitio de nginx cerrado
a los demas, y nada a medias si lo matan. Corre el guion de verdad en el banco de tests/nginx_banco.py, que le pone delante
ordenes que dejan escrito como se las llama (`guion` mira en cada corrida que no lleven ni un trozo de un token)."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time

import pytest

pytest.register_assert_rewrite("nginx_banco")
from nginx_banco import HUECO, REPO, SIN_STATIC, Banco  # noqa: E402

API_KEY, PG = "clave-de-la-api-0123", "clave-de-postgres-0123"
CERROJO = ".configure_secrets.lock"


@pytest.fixture
def b(tmp_path):
    b = Banco(tmp_path)
    b.pon_en_el_entorno()
    b.env.write_text(b.env.read_text().replace("k" * 20, API_KEY).replace("p" * 20, PG))
    yield b
    b.cierra()


def _espiado(b):
    dicho = (b.tmp / "espia").read_text()
    assert dicho.count("PATH=") == len(b.pasos) > 10
    return dicho


def _sin_restos(b):
    """Solo el entorno y el cerrojo: vacio, y que nadie mas pueda abrir."""
    cerrojo = b.env.parent / CERROJO
    assert (cerrojo.stat().st_size, cerrojo.stat().st_mode & 0o7777) == (0, 0o600)
    return sorted(f.name for f in b.env.parent.iterdir()) == [CERROJO, "coinalyze.env"]


def test_el_guion_entero_no_pasa_un_secreto_a_ninguna_orden(b):
    """Ni en argumentos ni en el entorno, aunque quien lo llama los tuviera exportados."""
    b.guion(con={"API_KEY": API_KEY, "API_INTERNAL_TOKEN": "exportado-por-quien-llama", "PG_PASSWORD": PG})
    ordenes = {x.split()[0] for x in b.pasos}
    assert {"sed", "mv", "chmod", "chown", "sync", "nginx", "systemctl", "install"} <= ordenes and len(b.pasos) > 100
    dicho = _espiado(b) + b.dicho
    assert not [x for x in (API_KEY, PG, "exportado-por-quien-llama") if x in dicho]
    env = b.env.read_text()
    assert f'API_KEY="{API_KEY}"\n' in env and f'PG_PASSWORD="{PG}"\n' in env and f'API_INTERNAL_TOKEN="{b.token}"\n' in env
    assert b.vivo.read_text() == b.viejo.replace(f"X-Internal-Token {b.gastados[0][0]};", f'X-Internal-Token "{b.token}";')
    assert _sin_restos(b) and [f.name for f in b.sitios.iterdir()] == ["coinalyze"]
    assert (b.pide("/api/healthz", None)[0], b.pide("/api/healthz")[0]) == (401, 200)


@pytest.mark.parametrize(("modo", "queda"), [(0o644, 0o640), (0o640, 0o640), (0o641, 0o640), (0o600, 0o600), (0o604, 0o600), (0o2640, 0o640), (0o666, 0o640)])
def test_el_sitio_de_nginx_acaba_cerrado_aunque_no_cambie(b, modo, queda):
    for _ in range(2):  # la segunda, sin nada que cambiar
        b.vivo.chmod(modo)
        b.guion("--solo-nginx")
        assert b.vivo.stat().st_mode & 0o7777 == queda
        assert (b.tmp / "duenos").read_text() == f"chown root:root {b.sitios}/.coinalyze.secretos\n"


def test_con_el_hueco_sin_rellenar(b):
    """El sitio puesto a mano por primera vez."""
    b.vivo.write_text(b.adapta(REPO))
    b.vivo.chmod(0o644)
    b.guion("--solo-nginx")
    assert b.vivo.read_text() == b.adapta(REPO).replace(HUECO, b.token) and b.vivo.stat().st_mode & 0o7777 == 0o640


def test_el_guion_entero_acaba_diciendo_que_se_reinicie_la_api(b):
    dicho = b.guion()
    hecho, sigue = dicho.index(f"Hecho: nginx tiene cargado el token de {b.env}.\n"), dicho.index("Reinicia y valida:\n  sudo systemctl restart coinalyze-api ")
    assert hecho < dicho.index("la API sigue con el de antes") < sigue


def _foto(b, args):
    """Todo lo de la maquina menos el cerrojo; con el guion entero, que escribe lo demas a proposito, solo el sitio de nginx."""
    return {f: x for f, x in b.foto().items() if not f.endswith(CERROJO) and (args or f.startswith("etc/nginx/sites-"))}


LINEA = f"proxy_set_header X-Internal-Token {HUECO};"
FORMAS = {
    "en dos lineas": f"proxy_set_header X-Internal-Token\n            {HUECO};", "en cuatro": f"proxy_set_header\n X-Internal-Token\n {HUECO}\n ;",
    "con mas espacios": f"proxy_set_header   X-Internal-Token \t {HUECO} ;", "en minusculas": f"proxy_set_header x-internal-token {HUECO};",
    "el nombre entre comillas": f"proxy_set_header 'X-Internal-Token' {HUECO};", "comillas simples": f"proxy_set_header X-Internal-Token '{HUECO}';",
    "con un comentario en medio": f"proxy_set_header X-Internal-Token # aqui va; el token\n {HUECO};",
    "detras de otra": f"proxy_set_header X-Otra a; {LINEA} proxy_set_header X-Mas b;",
}


@pytest.mark.parametrize("args", [(), ("--solo-nginx",)], ids=["entero", "solo"])
@pytest.mark.parametrize("cual", FORMAS)
def test_la_cabecera_escrita_de_otra_forma_se_cambia_bien(b, cual, args):
    """Antes, si no era `proxy_set_header X-Internal-Token algo;` en una linea, no cambiaba nada y decia que si."""
    forma = b.adapta(REPO).replace(LINEA, FORMAS[cual])
    assert forma.count(FORMAS[cual]) == 5
    b.vivo.write_text(forma.replace(HUECO, "un-token-de-antes"))
    assert "Hecho: nginx tiene cargado el token de " in b.guion(*args)
    quiere = forma.replace(f"'{HUECO}'", HUECO).replace(HUECO, f'"{b.token}"')
    assert b.vivo.read_text() == quiere


NO_SE_SABE = {
    "no esta": ("", "no lleva la cabecera X-Internal-Token"), "de mas": (LINEA[:-1] + " always;", "no se sabe cambiar"),
    "sin valor": ("proxy_set_header X-Internal-Token;", "no se sabe cambiar"), "un comentario": ("# " + LINEA, "no lleva la cabecera"),
    "comillas sin cerrar": (f'proxy_set_header X-Internal-Token "{HUECO};', "no se sabe cambiar"),
    "una comilla suelta al final": (LINEA, "no se entiende la línea"),
}


@pytest.mark.parametrize("args", [(), ("--solo-nginx",)], ids=["entero", "solo"])
@pytest.mark.parametrize("cual", NO_SE_SABE)
def test_si_no_se_sabe_poner_el_token_se_dice_y_el_sitio_no_se_toca(b, cual, args):
    linea, dice = NO_SE_SABE[cual]
    b.vivo.write_text(b.adapta(REPO).replace(LINEA, linea).replace(HUECO, "un-token-de-antes") + ('"' if "suelta" in cual else ""))
    b.vivo.chmod(0o644)
    foto = _foto(b, args)
    dicho = b.guion(*args, rc=2)
    assert dice in dicho and "NO está en nginx" in dicho
    assert "Hecho" not in dicho and "un-token" not in dicho and "la API sigue con el de antes" not in dicho
    assert _foto(b, args) == foto and b.vivo.stat().st_mode & 0o7777 == 0o644
    assert b.recargas == (0 if args else 1)  # entero, la lista de acceso nueva si entra
    assert args or ("No reinicies la API" in dicho and f'API_INTERNAL_TOKEN="{b.token}"\n' in b.env.read_text())


@pytest.mark.parametrize("args", [(), ("--solo-nginx",)], ids=["entero", "solo"])
def test_un_token_con_dolar_no_se_puede_poner(b, args):
    b.env.write_text(b.env.read_text().replace(b.token, "abc$defghi"))
    foto = _foto(b, args)
    dicho = b.guion(*args, rc=2)
    assert "nginx lo tomaría por una variable" in dicho
    assert "$def" not in dicho and "Hecho" not in dicho and _foto(b, args) == foto


@pytest.mark.parametrize("args", [(), ("--solo-nginx",)], ids=["entero", "solo"])
def test_si_nginx_no_tiene_activado_ese_fichero_no_se_dice_hecho(b, args):
    activo = b.raiz / "etc/nginx/sites-enabled/coinalyze"
    activo.unlink()
    activo.write_bytes(b.vivo.read_bytes())
    activo.chmod(0o600)
    antes = activo.read_bytes()
    dicho = b.guion(*args, rc=2)
    assert "no es el sitio que nginx tiene activado" in dicho
    assert "Hecho" not in dicho and activo.read_bytes() == antes


@pytest.mark.parametrize("args", [(), ("--solo-nginx",)], ids=["entero", "solo"])
def test_hecho_solo_se_dice_mirando_el_fichero_despues_de_cargarlo(b, args):
    """Escribirlo bien no basta: aqui alguien pone el de antes mientras nginx recarga."""
    antes = b.vivo.read_bytes()
    (b.tmp / "de antes").write_bytes(antes)
    dicho = b.guion(*args, rc=2, al_recargar=f'/usr/bin/cp "{b.tmp}/de antes" "{b.vivo}"')
    assert "no lleva el token del entorno" in dicho and "Hecho" not in dicho and b.vivo.read_bytes() == antes


def test_solo_nginx_no_toca_nada_mas(b):
    env, lista = b.env.read_bytes(), b.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf"
    acceso = lista.read_bytes()
    assert b.guion("--solo-nginx").endswith(
        f"Hecho: nginx tiene cargado el token de {b.env}.\n"
        "Si el token ha cambiado, la API sigue con el de antes y la página no contesta hasta que se reinicie:\n"
        "  sudo systemctl restart coinalyze-api\n")
    assert b.env.read_bytes() == env and lista.read_bytes() == acceso and b.recargas == 1


@pytest.mark.parametrize("env", ["", 'API_INTERNAL_TOKEN=""\n', "API_INTERNAL_TOKEN=replace_me\n"])
def test_sin_token_en_el_entorno_no_se_toca_nginx(b, env):
    b.env.write_text(env)
    foto = b.vivo.read_bytes()
    assert "no tiene API_INTERNAL_TOKEN" in b.guion("--solo-nginx", rc=1) and b.vivo.read_bytes() == foto and b.recargas == 0


def test_los_argumentos_que_no_son(b):
    for args in (("--solo",), ("",), ("--solo-nginx", "x"), ("--solo-nginx", "--solo-nginx")):
        assert "Uso: " in b.guion(*args, rc=2) and b.pasos == []


def test_nginx_t_en_rojo_dice_el_sitio_y_no_lo_que_cita(b):
    """nginx cita trozos de los valores. El fichero se queda con el token nuevo, que es el del entorno: volver al viejo dejaria la
    pagina sin la API."""
    trozo = b.token[10:22]
    (b.averias / "dice").write_text(f'nginx: [emerg] unknown "{trozo}" variable in {b.vivo}:50\nnginx: [emerg] bind() to {trozo} failed\n')
    dicho = b.guion("--solo-nginx", rc=1)
    assert f"nginx -t: error en {b.vivo}:50\n" in dicho and "ERROR: nginx -t no da por buena" in dicho and "NO está en vigor" in dicho
    assert b.recargas == 0 and b.token in b.vivo.read_text()


def test_la_recarga_que_sale_con_0_y_no_carga_nada(b):
    """Como el verbo: `reload` sale con 0 aunque nginx siga con la de antes; solo valen obreros nuevos."""
    (b.averias / "sorda").write_text("x\n")
    assert "nginx recibió la recarga y no cargó la configuración" in b.guion("--solo-nginx", rc=1)
    assert "ERROR: systemctl reload nginx ha fallado" in (_falla(b, "recarga"))


def _falla(b, averia):
    (b.averias / averia).write_text("x\n")
    return b.guion("--solo-nginx", rc=1)


def test_el_guion_entero_muerto_en_cualquier_paso_de_una_escritura(b):
    """La clave que se rota (con todas se hace igual; las que no cambian ya no se reescriben, OPE1-N1), cortada en cada paso: el fichero de entorno, entero, y los
    demas secretos en su sitio; el temporal no lo lee nadie mas y la siguiente corrida lo quita."""
    b.vivo.unlink()  # sin nginx: es otra parte
    nueva = API_KEY[::-1] + "2"
    b.guion(clave=nueva)
    ini = b.pasos.index(next(x for x in b.pasos if x.startswith("grep ") and "API_KEY" in x))
    fin = next(k for k, x in enumerate(b.pasos) if x.startswith("mv ")) + 2
    antes, nuevo, restos = f'API_KEY="{API_KEY}"\nAPI_INTERNAL_TOKEN="{b.token}"\nPG_PASSWORD="{PG}"\n', b.env.parent / ".coinalyze.env.secretos", 0
    for senal in ("KILL", "TERM@"):
        for corte in range(ini + 1, fin + 1):
            b.env.write_text(antes)
            b.guion(rc=None, corte=corte, senal=senal, cuando="despues", clave=nueva)
            assert b.rc, corte
            assert b.env.read_text().startswith((antes[:-1], antes[:-1].replace(API_KEY, nueva))) and b.env.stat().st_mode & 0o7777 == 0o640
            assert senal == "KILL" or not nuevo.exists(), b.pasos[-1]
            restos += nuevo.exists()
            assert not nuevo.exists() or nuevo.stat().st_mode & 0o137 == 0
    assert restos >= 3
    b.guion()
    assert _sin_restos(b)


@pytest.mark.parametrize("texto", [REPO, SIN_STATIC], ids=["el de hoy", "el de antes"])
def test_la_orden_que_se_dice_para_validar_tampoco_lo_lleva(b, texto, tmp_path):
    """Quien la copie no pone el token en los argumentos de curl."""
    b.release(texto)
    dicho = b.guion()
    linea = next(x for x in dicho.splitlines() if "curl" in x)
    orden = re.fullmatch(r"  sudo bash -lc '(.*)'", linea)[1]
    (tmp_path / "curl").write_text(f'#!/bin/bash\necho "$*" > {tmp_path}/args\ncat > {tmp_path}/entrada\necho "{{}}"\n')
    (tmp_path / "curl").chmod(0o755)
    subprocess.run(["bash", "-c", orden], check=True, env={"PATH": f"{tmp_path}:/usr/bin:/bin"}, capture_output=True)
    assert (tmp_path / "args").read_text() == "-fsS -H @- http://127.0.0.1:8000/api/healthz\n"
    assert (tmp_path / "entrada").read_text() == f"X-Internal-Token: {b.token}"


# ------------------------------------------------------------------------------------------------ dos corridas a la vez
class Parada:
    """Una corrida del guion que se para dentro de su primera escritura, con el temporal ya lleno, hasta `sigue`; si la prueba
    falla antes, se suelta sola al minuto y pico."""

    def __init__(self, b, *args):
        self.b, self.llego, self.via = b, b.tmp / "llego", b.tmp / "via libre"
        if not args:  # se rota la clave: con ENTER a todo ya no hay nada que escribir (OPE1-N1)
            b.env.write_text(b.env.read_text().replace(API_KEY, "la de antes"))
        for x in (self.llego, self.via):
            x.unlink(missing_ok=True)
        para = b.tmp / "para"
        para.mkdir(exist_ok=True)
        (para / "sync").write_text(f'#!/bin/bash\ntouch "{self.llego}"\nfor ((i = 0; i < 3000; i++)); do [[ ! -e "{self.via}" ]] || break; sleep 0.02; done\nexec /usr/bin/sync "$@"\n')
        (para / "sync").chmod(0o755)
        self.p = _corre(b, *args, delante=f"{para}:")
        fin = time.monotonic() + 60
        while not self.llego.exists():
            assert time.monotonic() < fin and self.p.poll() is None
            time.sleep(0.01)

    def sigue(self):
        self.via.touch()
        return _acaba(self.p)


def _corre(b, *args, delante="", espera=10):
    if not (b.tmp / "guion10.sh").exists():  # una vez: lo que otra corrida tiene abierto no se reescribe
        entero, b.ordenes = b.monta_guion()
        texto = entero.read_text()
        assert texto.count("flock -w 10 9 ") == 1
        for plazo in (1, 10):
            (b.tmp / f"guion{plazo}.sh").write_text(texto.replace("flock -w 10 9 ", f"flock -w {plazo} 9 "))
    p = subprocess.Popen(["bash", b.tmp / f"guion{espera}.sh", *args], cwd=b.tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         start_new_session=True, env={"PATH": delante + b.ordenes, "CORTE": "0"})
    p.stdin.write(API_KEY.encode() + b"\n" * 13)
    p.stdin.close()
    return p


def _acaba(p):
    dicho = p.stdout.read().decode()
    return p.wait(timeout=60), dicho


def _enteros(b):
    env = b.env.read_text()
    assert all(x in env for x in (f'API_KEY="{API_KEY}"\n', f'API_INTERNAL_TOKEN="{b.token}"\n', f'PG_PASSWORD="{PG}"\n'))
    assert b.vivo.read_text() == b.viejo.replace(f"X-Internal-Token {b.gastados[0][0]};", f'X-Internal-Token "{b.token}";')
    assert _sin_restos(b) and [f.name for f in b.sitios.iterdir()] == ["coinalyze"]


ENTERO, SOLO = (), ("--solo-nginx",)


@pytest.mark.parametrize(("una", "otra"), [(ENTERO, ENTERO), (ENTERO, SOLO), (SOLO, ENTERO), (SOLO, SOLO)])
def test_la_segunda_corrida_no_toca_nada_y_la_primera_acaba(b, una, otra):
    """Sin el cerrojo, la segunda le quitaba el temporal a la primera y el entorno se quedaba sin secretos."""
    primera = Parada(b, *una)
    foto = {f: (f.read_bytes(), f.stat().st_mode, f.stat().st_ino) for d in (b.env.parent, b.sitios) for f in d.iterdir()}
    assert len(foto) == 4  # el entorno, el cerrojo, el sitio y el temporal de la primera
    rc, dicho = _acaba(_corre(b, *otra, espera=1))
    assert (rc, dicho) == (1, "Hay otra corrida de configure_secrets.sh en marcha: esta no ha tocado nada.\n")
    assert foto == {f: (f.read_bytes(), f.stat().st_mode, f.stat().st_ino) for d in (b.env.parent, b.sitios) for f in d.iterdir()}
    rc, dicho = primera.sigue()
    assert rc == 0, dicho
    _enteros(b)


def test_la_segunda_espera_a_que_acabe_la_primera(b):
    primera = Parada(b)
    segunda = _corre(b, *SOLO)
    time.sleep(0.5)
    assert segunda.poll() is None
    for rc, dicho in (primera.sigue(), _acaba(segunda)):
        assert rc == 0, dicho
    _enteros(b)


def test_muerta_de_golpe_lo_que_dejo_a_medias_no_estorba_ni_se_cruza(b):
    """Un kill -9 solo al guion: la orden que estaba escribiendo sigue viva y con el cerrojo; hasta que acaba no entra otra."""
    primera = Parada(b)
    os.kill(primera.p.pid, signal.SIGKILL)
    primera.p.wait(timeout=60)
    rc, dicho = _acaba(_corre(b, espera=1))
    assert rc == 1 and "Hay otra corrida" in dicho
    primera.via.touch()
    rc, dicho = _acaba(_corre(b))
    assert rc == 0, dicho
    _enteros(b)


@pytest.mark.parametrize("resto", ["abierto", "enlace"])
@pytest.mark.parametrize("args", [ENTERO, SOLO], ids=["entero", "solo"])
def test_el_temporal_que_dejo_una_muerta_no_se_aprovecha(b, args, resto):
    """El nombre es fijo: lo que haya con el se quita antes de escribir, y si es un enlace no se escribe a traves de el."""
    ajeno = b.tmp / "ajeno"
    ajeno.write_text("de otro\n")
    for f in (b.env.parent / ".coinalyze.env.secretos", b.sitios / ".coinalyze.secretos"):
        if resto == "enlace":
            f.symlink_to(ajeno)
        else:
            f.write_text('API_KEY="a medias')
            f.chmod(0o666)
    rc, dicho = _acaba(_corre(b, *args))
    assert rc == 0, dicho
    _enteros(b)
    assert ajeno.read_text() == "de otro\n" and not b.env.is_symlink() and b.env.stat().st_mode & 0o7777 == 0o640
