"""NGX · Banco de `coin-op nginx-instala`: una raiz de mentira con su fichero vivo y su release, una API de mentira y un nginx
propio (el de verdad, sin privilegios, con su prefijo y sus puertos; o tests/nginx_de_mentira.py). Nunca toca el del sistema.
"""

from __future__ import annotations

import base64
import contextlib
import http.client
import http.server
import os
import random
import re
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
PUERTA = RAIZ / "deploy/140/coin-op"
REPO = (RAIZ / "deploy/nginx/coinalyze.conf").read_text(encoding="utf-8")
HUECO = "__API_INTERNAL_TOKEN__"
CLAVE = "dueno:clave de prueba"
SIETE = {"Content-Security-Policy", "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy",
         "Cross-Origin-Opener-Policy", "Cross-Origin-Resource-Policy"}
# {nombre: (como esta escrito en nginx, lo que vale)}
TOKENS = {
    "hexadecimal": ("0123456789abcdef" * 4,) * 2,
    "con de todo": (r'''"a/b&c\\d|e\"f'g h#i;j{k}l.*[m]"''', r'''a/b&c\d|e"f'g h#i;j{k}l.*[m]'''),
    "comillas simples": (r"""'x"y\'z & /s/&/\\1'""", r"""x"y'z & /s/&/\1"""),
}
# Un `$` dentro de un valor no lo admite nginx (seria una variable): solo se prueba lo que se enseña y lo que se escribiria.
CON_DOLAR = (r'"p$x&/\\ \"q\" $(id) `r` \$HOME"', r'p$x&/\ "q" $(id) `r` \$HOME')
SIN_STATIC = re.sub(r"\n    # L76-A: los estaticos.*?\n    \}\n", "", REPO, flags=re.S)
assert SIN_STATIC.count("location") == REPO.count("location") - 1

def inventa(semilla: int) -> tuple[list[str], str]:
    """Un release posterior inventado: el fichero de hoy con una, dos o tres cosas cambiadas de nombre, de sitio, de forma,
    partidas, quitadas o repetidas. Con la misma semilla, el mismo."""
    r = random.Random(semilla)
    texto, hechas = REPO, []
    LINEA, SITIO = r"(?m)^ +[a-z_]+ [^{}\n]*;\n", r"(?ms)^    location [^\n]*\{\n.*?^    \}\n"

    def una(patron):
        m = r.choice(list(re.finditer(patron, texto)) or [None])
        return m and (m.start(), m.end(), m[0])

    def con_token():
        return una(rf"(?m)^ +[^\n]*{HUECO}[^\n]*;\n") if r.random() < 0.7 else una(LINEA)
    otra = r.choice(["X-Api-Token", "Authorization", "X-Internal-Key"])
    for paso in range(1 + semilla % 3):
        que = ("nombre", "sitio", "partida", "quitada", "repetida", "forma")[semilla % 6] if not paso else r.choice(
            ("nombre", "sitio", "partida", "quitada", "repetida", "forma"))
        if que == "nombre":
            texto = texto.replace("X-Internal-Token", otra, r.choice([1, 2, -1]))
        elif que == "sitio" and r.random() < 0.6 and (x := una(SITIO)):
            texto = texto[:x[0]] + texto[x[1]:]
            a = r.choice([m.start() for m in re.finditer(SITIO, texto)] or [x[0]])
            texto = texto[:a] + x[2] + texto[a:]
        elif que == "sitio":
            texto = f"server {{\n    listen 127.0.0.1:{r.randrange(33000, 60000)};\n    return 404;\n}}\n" + texto
        elif que == "partida" and (x := con_token()):
            corte = r.choice([m.start() for m in re.finditer(r"(?<=\S) (?=\S)", x[2])])
            texto = texto[:x[0]] + x[2][:corte] + "\n            " + x[2][corte + 1:] + texto[x[1]:]
        elif que == "quitada":
            if r.random() < 0.3:
                texto = re.sub(rf"(?m)^[^\n]*{HUECO}[^\n]*\n", "", texto)
            elif x := r.choice([con_token(), una(SITIO)]):
                texto = texto[:x[0]] + texto[x[1]:]
        elif que == "repetida" and (x := r.choice([con_token(), una(SITIO), una(r"(?ms)^server \{\n.*?^\}\n")])):
            texto = texto[:x[0]] + x[2] + texto[x[0]:]
        elif que == "forma":
            texto = texto.replace(HUECO, r.choice([f'"{HUECO}"', f'"Bearer {HUECO}"', f"Bearer {HUECO}", "__OTRO__", "$http_x"]),
                                  r.choice([1, -1]))
        hechas.append(que)
    return hechas, texto


DOBLES = {
    "python3": r"""#!/bin/bash
if [[ -z ${PRELUDIO-} ]]; then exec /usr/bin/python3 "$@"; fi
[[ $1 == -I && $2 == - ]] || exit 99
shift 2
exec /usr/bin/python3 -I -c "$(cat "$PRELUDIO"; cat)" "$@"
""",
    "systemctl": r"""#!/bin/bash
echo "systemctl $*" >> "@TMP@/traza"
cat "/proc/$$/environ" "/proc/$PPID/environ" "/proc/$PPID/cmdline" >> "@TMP@/procesos"
gasta() { [[ -s @TMP@/averias/$1 ]] && sed -i 1d "@TMP@/averias/$1"; }
case $1 in
  show) cat "@TMP@/motor/nginx.pid" ;;
  reload)
    [[ $2 == nginx ]] || exit 9
    if gasta recarga; then exit 1; fi
    if gasta senales; then for s in HUP INT TERM; do kill -$s "$PPID" "$(awk '/^PPid/ {print $2}' "/proc/$PPID/status")"; done; fi
    if gasta sorda; then exit 0; fi
    if gasta quita-clave; then : > "@TMP@/averias/sin-clave"; fi
    if gasta tira-api; then : > "@TMP@/averias/api"; fi
    if [[ -n "@NGINX@" ]]; then "@NGINX@" -c "@TMP@/motor/nginx.conf" -e "@TMP@/motor/error.log" -s reload
    else kill -HUP "$(cat "@TMP@/motor/nginx.pid")"; fi ;;
  *) exit 9 ;;
esac
""",
    "nginx": r"""#!/bin/bash
echo "nginx $*" >> "@TMP@/traza"
[[ $* == -t ]] || exit 9
cat "/proc/$$/environ" "/proc/$PPID/environ" "/proc/$PPID/cmdline" >> "@TMP@/procesos"
if [[ -s @TMP@/averias/dice ]]; then cat "@TMP@/averias/dice"; exit 1; fi
if [[ -n "@NGINX@" ]]; then exec "@NGINX@" -c "@TMP@/motor/nginx.conf" -e "@TMP@/motor/error.log" -t; fi
if n=$(grep -n directiva_rota "@VIVO@"); then
    echo "2026/12/22 00:00:00 [emerg] 1#1: unknown directive \"directiva_rota\" in @VIVO@:${n%%:*}"
    exit 1
fi
""",
    "logger": '#!/bin/bash\necho "logger $*" >> "@TMP@/traza"\n',
}


def puertos(n: int) -> list[int]:
    """Libres, y por debajo de los que el sistema da por su cuenta: nadie los toma entre mirarlos y usarlos."""
    salen: list[int] = []
    while len(salen) < n:
        puerto = random.randrange(12000, 32000)
        with socket.socket() as s, contextlib.suppress(OSError):
            s.bind(("0.0.0.0", puerto))
            salen += [puerto] if puerto not in salen else []
    return salen


class Api(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        b: Banco = self.server.banco
        bien = self.headers.get("X-Internal-Token") == b.token and not (b.averias / "api").exists()
        self.send_response(200 if bien else 403)
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(b"api" if bien else b"no")

    do_HEAD = do_GET


class Banco:
    def __init__(self, tmp: Path, nginx: str = "", token: tuple[str, str] = TOKENS["con de todo"]):
        self.tmp, self.nginx, (self.crudo, self.token) = tmp, nginx, token
        self.raiz = tmp / "raiz"
        self.http, self.tls, self.api = puertos(3)
        self.sitios = self.raiz / "etc/nginx/sites-available"
        self.vivo = self.sitios / "coinalyze"
        self.copias = self.raiz / "var/lib/coin-op-nginx"
        self.log = self.raiz / "var/log/coin-op.log"
        self.averias, self.motor, self.bin = tmp / "averias", tmp / "motor", tmp / "bin"
        for d in (self.sitios, self.raiz / "etc/nginx/sites-enabled", self.raiz / "etc/nginx/snippets", self.copias.parent,
                  self.log.parent, self.raiz / "run/lock", self.averias, self.motor, self.bin):
            d.mkdir(parents=True)
        (self.raiz / "etc/nginx/sites-enabled/coinalyze").symlink_to("../sites-available/coinalyze")
        (self.raiz / "etc/nginx/snippets/coinalyze-allowlist.conf").write_text("allow 127.0.0.1/32;\nallow ::1/128;\ndeny all;\n")
        (self.raiz / "etc/nginx/coinalyze.htpasswd").write_text(CLAVE.replace(":", ":{PLAIN}") + "\n")
        self.cert, self.llave = (self.raiz / f"etc/nginx/coinalyze.{x}" for x in ("crt", "key"))
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
                        "-subj", "/CN=prueba", "-keyout", self.llave, "-out", self.cert], check=True, capture_output=True)
        for nombre, texto in DOBLES.items():
            f = self.bin / nombre
            f.write_text(texto.replace("@TMP@", str(tmp)).replace("@NGINX@", nginx).replace("@VIVO@", str(self.vivo)))
            f.chmod(0o755)
        self.release(REPO)
        # El vivo: el del release anterior (sin /static/) con el token, y un comentario de alguien que lo repite.
        self.viejo = self.adapta(SIN_STATIC).replace(HUECO, self.crudo) + f"# apunte: el token es {self.token}, ojo\n# y otro {self.crudo}\n"
        self.vivo.write_bytes(self.viejo.encode())
        self.vivo.chmod(0o640)
        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", self.api), Api)
        self.servidor.daemon_threads, self.servidor.banco = True, self
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()
        self.arranca()

    # ---- montaje
    def adapta(self, texto: str) -> str:
        """El fichero del repositorio, con las rutas y los puertos del banco."""
        for a, b in (("/etc/nginx/", f"{self.raiz}/etc/nginx/"), ("8090", str(self.http)), ("8443", str(self.tls)), (":8000", f":{self.api}")):
            assert a in texto
            texto = texto.replace(a, b)
        return texto

    def release(self, texto: str, sha: str = "abc123de" * 5):
        R = self.raiz / "opt/coinalyze/releases" / sha
        (R / "deploy/nginx").mkdir(parents=True, exist_ok=True)
        (R / "static/js").mkdir(parents=True, exist_ok=True)
        (R / "static/js/a.js").write_text("1\n")
        self.plantilla = R / "deploy/nginx/coinalyze.conf"
        self.plantilla.write_bytes(self.adapta(texto).encode())
        nuevo = self.adapta(texto).replace("__CABECERA__", "X-Internal-Token")
        for hueco in (HUECO, "__OTRO__"):
            nuevo = nuevo.replace(f' "{hueco}"', f" {self.crudo}").replace(hueco, self.crudo)
        self.nuevo = nuevo.encode()
        actual = self.raiz / "opt/coinalyze/current"
        actual.unlink(missing_ok=True)
        actual.symlink_to(f"releases/{sha}")
        self.sha = sha

    def arranca(self):
        self.pid = self.motor / "nginx.pid"
        if self.nginx:
            temporales = "".join(f"{x}_temp_path {self.motor}/{x};\n" for x in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
            (self.motor / "nginx.conf").write_text(
                f"pid {self.pid};\nerror_log {self.motor}/error.log;\nworker_processes 2;\nevents {{ worker_connections 512; }}\nhttp {{\n"
                f"access_log {self.motor}/access.log;\n{temporales}include {self.raiz}/etc/nginx/sites-enabled/*;\n}}\n")
            subprocess.run([self.nginx, "-c", self.motor / "nginx.conf", "-e", self.motor / "error.log"], check=True, timeout=30)
        else:
            subprocess.Popen([sys.executable, Path(__file__).with_name("nginx_de_mentira.py"), self.vivo, self.cert, self.llave,
                              str(self.tls), str(self.api), CLAVE, self.averias, self.pid], start_new_session=True)
        fin = time.monotonic() + 30
        while not (self.pid.exists() and self.pid.read_text().strip()):
            assert time.monotonic() < fin
            time.sleep(0.02)

    def cierra(self):
        self.servidor.shutdown()
        self.servidor.server_close()
        os.kill(int(self.pid.read_text()), signal.SIGTERM)

    # ---- uso
    def llama(self, *args: str, rc: int | None = 0, preludio: str = "", antes=None) -> str:
        (self.tmp / "traza").write_text("")
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "COINOP_RAIZ": str(self.raiz), "SSH_CONNECTION": "192.0.2.1 1 192.0.2.2 22"}
        if preludio:
            (self.tmp / "preludio.py").write_text(preludio)
            env["PRELUDIO"] = str(self.tmp / "preludio.py")
        lineas = self.log.read_text().count("\n") if self.log.exists() else 0
        r = subprocess.run([PUERTA, "nginx-instala", *args], env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=240,
                           preexec_fn=antes)
        self.dicho = r.stdout.decode() + r.stderr.decode()
        self.rc = r.returncode
        assert rc is None or r.returncode == rc, (r.returncode, self.dicho)
        registro = self.log.read_text()
        assert registro.count("\n") == lineas + 1 and registro.endswith(f" rc={r.returncode}\n"), registro
        assert "nginx-instala" in registro.splitlines()[-1]
        self.sin_token(self.dicho)
        return self.dicho

    @property
    def llamadas(self) -> list[str]:
        return [x for x in (self.tmp / "traza").read_text().splitlines()
                if not x.startswith("logger ") and not x.startswith("systemctl show")]

    @property
    def recargas(self) -> int:
        return self.llamadas.count("systemctl reload nginx")

    def sin_token(self, dicho: str):
        """El token no sale por ningun lado: ni en la salida, ni en los registros, ni en un fichero que otro pueda leer."""
        dentro = self.crudo[1:-1] if self.crudo[0] in "\"'" else self.crudo
        # tampoco a trozos: cada racha de ocho caracteres del hexadecimal, y lo mas largo sin espacios de los otros
        trozos = {self.crudo, self.token, dentro} | ({self.token[:8]} if re.fullmatch("[0-9a-f]+", self.token) else {"b&c", "&/", "d|e"})
        # y ninguna racha de seis con alguna letra: seis cifras seguidas las tiene cualquier hora
        seis = {x[i:i + 6] for x in (self.token, dentro) for i in range(len(x) - 5) if re.search("[a-zA-Z]", x[i:i + 6])}
        procesos = self.tmp / "procesos"
        for donde, texto in (("salida", dicho), ("registro", self.log.read_text()), ("traza", (self.tmp / "traza").read_text()),
                             ("ordenes y entornos", procesos.read_text() if procesos.exists() else "")):
            for t in trozos | seis:
                assert t not in texto, (donde, texto)
        for f in self.raiz.rglob("*"):
            if f != self.plantilla and f.is_file() and not f.is_symlink() and self.token.encode() in f.read_bytes():
                if f.parent == self.copias:
                    assert f.stat().st_mode & 0o777 == 0o600 and self.copias.stat().st_mode & 0o777 == 0o700, f
                else:
                    assert f.parent.name in ("sites-available", "sites-enabled") and f.stat().st_mode & 0o777 in (0o600, self.vivo.stat().st_mode & 0o777), f

    def foto(self) -> dict:
        return {str(f.relative_to(self.raiz)): (f.lstat().st_mode, f.lstat().st_mtime_ns if f.is_file() else 0,
                                                f.readlink() if f.is_symlink() else f.read_bytes() if f.is_file() else None)
                for f in self.raiz.rglob("*") if f != self.log and "lock" not in f.parts}

    def pide(self, ruta: str, clave: str | None = CLAVE) -> tuple[int, dict[str, str]]:
        contexto = ssl.create_default_context()
        contexto.check_hostname, contexto.verify_mode = False, ssl.CERT_NONE
        c = http.client.HTTPSConnection("127.0.0.1", self.tls, timeout=20, context=contexto)
        c.request("GET", ruta, headers={"Authorization": "Basic " + base64.b64encode(clave.encode()).decode()} if clave else {})
        r = c.getresponse()
        r.read()
        c.close()
        return r.status, dict(r.getheaders())

    def con_limite(self, ruta: str) -> bool:
        """Lo que hoy rechaza nginx con 200 peticiones seguidas de verdad, con su clave."""
        contexto = ssl.create_default_context()
        contexto.check_hostname, contexto.verify_mode = False, ssl.CERT_NONE
        una = f"HEAD {ruta} HTTP/1.1\r\nHost: x\r\nAuthorization: Basic {base64.b64encode(CLAVE.encode()).decode()}\r\n"
        with socket.create_connection(("127.0.0.1", self.tls), timeout=20) as s, contexto.wrap_socket(s) as c:
            c.sendall(((una + "\r\n") * 199 + una + "Connection: close\r\n\r\n").encode())
            todo = b""
            while x := c.recv(65536):
                todo += x
        codigos = {int(x) for x in re.findall(rb"(?m)^HTTP/1\.[01] (\d{3}) ", todo)}
        assert codigos in ({200}, {503}, {200, 503}), codigos
        return 503 in codigos
