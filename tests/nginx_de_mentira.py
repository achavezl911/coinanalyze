"""NGX · Un nginx de mentira para la CI, que no tiene el de verdad: lo justo de deploy/nginx/coinalyze.conf que mira
`coin-op nginx-instala`. Las mismas pruebas corren contra el de verdad en test_nginx_instala_real.py.

nginx_de_mentira.py VIVO CERTIFICADO LLAVE PUERTO PUERTO_API CLAVE_BASIC AVERIAS PID
"""

import base64
import http.client
import http.server
import os
import re
import signal
import ssl
import subprocess
import sys
import time

VIVO, CERT, LLAVE, PUERTO, API, CLAVE, AVERIAS, PID = sys.argv[1:]
cupo: dict[str, tuple[float, float]] = {}
vigente: dict = {}


def carga(*_):
    with open(VIVO, encoding="utf-8") as f:
        texto = f.read()
    viejo = vigente.get("obrero")
    vigente.update(texto=texto, obrero=subprocess.Popen(["/usr/bin/sleep", "3600"]),
                   locs={m[1]: m[2] for m in re.finditer(r"^    location (?:= )?(\S+) \{\n(.*?)^    \}$", texto, re.M | re.S)})
    if viejo:
        viejo.kill()
        viejo.wait()


def fuera(*_):
    vigente["obrero"].kill()
    os._exit(0)


class Pide(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def do_GET(self):
        codigo, cuerpo = self.juzga()
        cabeceras = re.findall(r'^    add_header (\S+) "(.*)" always;$', vigente["texto"], re.M)
        if os.path.exists(AVERIAS + "/sin-cabecera"):
            cabeceras.pop()
        self.send_response(codigo)
        for k, v in cabeceras:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(cuerpo)

    do_HEAD = do_GET

    def juzga(self):
        ip, ruta = self.client_address[0], self.path
        loc = vigente["locs"][max((p for p in vigente["locs"] if ruta.startswith(p)), key=len)]
        if "limit_req zone=" in loc or os.path.exists(AVERIAS + "/limite-en-todo"):
            ahora = time.monotonic()
            quedan, visto = cupo.get(ip, (31.0, ahora))
            quedan = min(31.0, quedan + 30 * (ahora - visto))
            cupo[ip] = (quedan - (quedan >= 1), ahora)
            if quedan < 1:
                return 503, b"limite"
        if ip != "127.0.0.1":
            return 403, b"lista"
        if "auth_basic " in vigente["texto"] and not os.path.exists(AVERIAS + "/sin-clave") and self.headers.get("Authorization") != "Basic " + base64.b64encode(CLAVE.encode()).decode():
            return 401, b"clave"
        crudo = re.search(r"^        proxy_set_header X-Internal-Token (.*);$", loc, re.M)[1]
        token = re.sub(r"\\(.)", r"\1", crudo[1:-1] if crudo[0] in "\"'" else crudo)
        con = http.client.HTTPConnection("127.0.0.1", int(API), timeout=10)
        con.request("GET", ruta, headers={"X-Internal-Token": token})
        r = con.getresponse()
        return r.status, r.read()


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):
        pass


carga()
signal.signal(signal.SIGHUP, carga)
signal.signal(signal.SIGTERM, fuera)
servidor = Servidor(("127.0.0.1", int(PUERTO)), Pide)
contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
contexto.load_cert_chain(CERT, LLAVE)
servidor.socket = contexto.wrap_socket(servidor.socket, server_side=True)
with open(PID, "w") as f:
    f.write(str(os.getpid()))
servidor.serve_forever()
