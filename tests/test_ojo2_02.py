"""OJO2-2 · K43 dice «las N rutas estan cubiertas» y sale 0 con todas las rutas del panel en HTTP 500 menos una.

El porton de NO MEDIDO compara las que no contestaron con TODAS las del censo, y en el censo estan tambien las EXENTA (stream,
healthz, symbols), que este check nunca pregunta: no puede cumplirse mientras quede una exenta."""

import json
import re
import sys

from banco_ojo2 import CANAL, RAIZ, arnes, corre, ejecutable

K43 = "K43-foto-unica.sh"
TEXTO = (RAIZ / "harness/checks" / K43).read_text(encoding="utf-8")
PAREJAS = [[c.strip() for c in ln.split("|")] for ln in re.search(r'\nPAREJAS="\n(.*?)\n"', TEXTO, re.S).group(1).splitlines()]
ESTADO = {p[0].split("#")[1]: {} for p in PAREJAS if p[0].startswith("/api/dashboard/state#")}
FOTO = {p[1]: {} for p in PAREJAS}
CURL = CANAL.replace('q = " ".join(sys.argv[1:])', 'q = sys.argv[-1]; pide = "-w" in sys.argv') \
            .replace("(sys.stdout if rc == 0 else sys.stderr).write(sale)",
                     'cuerpo, codigo = sale.rsplit("@", 1); sys.stdout.write(cuerpo + (chr(10) + codigo if pide else ""))')


def _corre(tmp, *reglas):
    h = arnes(tmp, env=f"NETRC=/dev/null\nAPI_PROD=http://x\nSIM=BTCUSDT_PERP.A\nVENV_PY={sys.executable}\n")
    ejecutable(h / "bin/panel-fuentes", (RAIZ / "harness/bin/panel-fuentes").read_text(encoding="utf-8"))
    f = tmp / "curl.json"
    f.write_text(json.dumps([("/api/ai/context", 0, json.dumps(FOTO) + "@200"), *reglas,
                             ("/api/", 0, '{"detail": "Internal Server Error"}@500')]), encoding="utf-8")
    ejecutable(tmp / "path/curl", CURL.format(py=sys.executable, reglas=str(f)))
    import os
    return corre(tmp, K43, PATH=f"{tmp}/path:{os.environ['PATH']}", K43_PEDIDAS="", VENV_PY=sys.executable)


def test_control_una_ruta_con_un_nombre_que_la_foto_no_trae_es_rojo(tmp_path):
    rc, sale = _corre(tmp_path, ("/api/dashboard/state", 0, json.dumps({**ESTADO, "setup": {"campo_nuevo": 1}}) + "@200"))
    assert rc == 1 and "campo_nuevo" in sale, sale[:500]


def test_con_las_demas_rutas_en_http_500_no_puede_ser_verde(tmp_path):
    rc, sale = _corre(tmp_path, ("/api/dashboard/state", 0, json.dumps(ESTADO) + "@200"))
    assert rc == 2, f"rc={rc}, {len(re.findall('HTTP 500', sale))} rutas en HTTP 500: {sale[:330]}"
