"""FASE 2 · PR 32 R2 (T18b) · H1: K82 saca los nombres de tabla del volcado espejo-*.sql.gz, que pone devops, y verify
noche lo corre como root. Un nombre que no sea ^[a-z_][a-z0-9_]{0,62}$ deja el check en NO MEDIDO sin preguntar NADA al
espejo; con un volcado legitimo la salida es la de siempre.

El check corre de verdad (bash), copiado con /srv/coinanalyze cambiado por un directorio de la prueba; espejosql es un
doble que anota cada consulta y contesta el horizonte y los conteos de counts.json.
"""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
K82 = ROOT / "harness/checks/K82-el-espejo-contra-su-volcado.sh"
VOLCADO = "espejo-20261215.sql.gz"

ESPEJOSQL = f"""#!{sys.executable} -I
import json, re, sys
from pathlib import Path
d = Path(__file__).resolve().parent
with open(d / "llamadas.jsonl", "a", encoding="utf-8") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
q = sys.argv[1]
if "max(ts)" in q:
    print("2026-12-15")
else:
    n = json.loads((d / "counts.json").read_text())
    for t in re.findall(r"SELECT '([^']*)' AS t", q):
        print(f"{{t}}|{{n.get(t, 0)}}")
"""


def _tablas(n: int = 30) -> dict[str, int]:
    return {f"t{i:02d}_datos": i + 1 for i in range(n)}


def _volcado(tablas: dict[str, int], malo: str | None = None) -> bytes:
    """Con la forma de pg_dump: SET, CREATE TABLE, un COPY vacio y los bloques COPY ... FROM stdin; con sus filas y \\."""
    lineas = ["--", "-- PostgreSQL database dump", "--", "SET statement_timeout = 0;",
              "CREATE TABLE public.vacia (a integer);", "COPY public.vacia (a) FROM stdin;", "\\."]
    for i, (t, n) in enumerate(tablas.items()):
        if malo is not None and i == len(tablas) // 2:
            lineas += [malo, "1\tx", "2\ty", "\\."]
        lineas += [f"COPY public.{t} (id, v) FROM stdin;", *(f"{k}\tv{k}" for k in range(n)), "\\."]
    return gzip.compress(("\n".join(lineas) + "\n").encode())


def _corre(tmp_path: Path, volcado: bytes, cuentas: dict[str, int]) -> tuple[int, str, list]:
    srv = tmp_path / "srv"
    (srv / "harness/bin").mkdir(parents=True)
    (srv / "harness/env").write_text("", encoding="utf-8")
    esp = srv / "harness/bin/espejosql"
    esp.write_text(ESPEJOSQL, encoding="utf-8")
    esp.chmod(0o755)
    (srv / "harness/bin/counts.json").write_text(json.dumps(cuentas), encoding="utf-8")
    (srv / VOLCADO).write_bytes(volcado)
    guion = tmp_path / "K82.sh"
    guion.write_text(K82.read_text(encoding="utf-8").replace("/srv/coinanalyze", str(srv)), encoding="utf-8")
    r = subprocess.run(["bash", str(guion)], capture_output=True, text=True, timeout=60, check=False)
    log = srv / "harness/bin/llamadas.jsonl"
    llamadas = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return r.returncode, r.stdout, llamadas


# (linea COPY de devops, lo que de ella llegaba a la consulta en 58e596c4: el campo 2 sin «public.»)
MALOS = [
    ("COPY public.t;select pg_sleep(0)-- (a) FROM stdin;", "t;select"),
    ('COPY public."t from x;--" (a) FROM stdin;', '"t'),
    ("COPY public.t;select/**/pg_sleep(0)-- (a) FROM stdin;", "t;select/**/pg_sleep(0)--"),
    ('COPY public."T" (a) FROM stdin;', '"T"'),
    ("COPY public.Mayus (a) FROM stdin;", "Mayus"),
    ("COPY public.t'x (a) FROM stdin;", "t'x"),
    (f"COPY public.{'a' * 64} (a) FROM stdin;", "a" * 64),
    ("COPY public.t from x;-- (a) FROM stdin;", None),  # en 58e596c4 llegaba «t» (el campo 2), legitimo
]


@pytest.mark.parametrize(("linea", "llegaba"), MALOS, ids=[f"malo{i}" for i in range(len(MALOS))])
def test_r4_a_un_nombre_que_no_es_identificador_no_medido_y_nada_llega_al_espejo(tmp_path, linea, llegaba):
    rc, out, llamadas = _corre(tmp_path, _volcado(_tablas(), linea), {**_tablas(), "t": 2})
    assert llamadas == [], llamadas  # en 58e596c4 la consulta llega con el nombre de devops pegado
    assert rc == 2 and out.startswith(f"NO MEDIDO: el volcado {VOLCADO} trae un nombre de tabla que no es "
                                      "^[a-z_][a-z0-9_]{0,62}$"), out
    assert len(out.splitlines()) == 1


def test_r4_a_63_caracteres_si_es_un_nombre(tmp_path):
    largo = "b" * 63
    tablas = {**_tablas(), largo: 2}
    rc, out, llamadas = _corre(tmp_path, _volcado(tablas), tablas)
    assert rc == 0 and "31 de 31 tablas cuadran" in out, out
    assert f"SELECT '{largo}' AS t, count(*) AS n FROM \"{largo}\"" in llamadas[-1][0]  # entre comillas dobles


def test_r4_b_volcado_legitimo_la_salida_de_siempre(tmp_path):
    t = _tablas()
    rc, out, llamadas = _corre(tmp_path / "bien", _volcado(t), t)
    assert (rc, out) == (0, f"el espejo reproduce el volcado {VOLCADO}: 30 de 30 tablas cuadran al bit y 465 filas en "
                            "total, con el manifiesto DERIVADO del volcado en esta misma pasada y no escrito a mano\n")
    assert len(llamadas) == 2 and "max(ts)" in llamadas[0][0] and llamadas[1][0].count(" UNION ALL ") == 29
    rc, out, _ = _corre(tmp_path / "corta", _volcado(t), {**t, "t03_datos": 1, "t10_datos": 12})
    assert (rc, out) == (1, f"ROJO: la restauracion del espejo es CORTA en 1 de 30 tablas, 3 filas menos que el volcado "
                            f"{VOLCADO}: t03_datos(1/4)\n")
    rc, out, _ = _corre(tmp_path / "sobra", _volcado(t), {**t, "t10_datos": 12})
    assert rc == 0 and out.endswith("no escrito a mano · CON MAS FILAS QUE EL VOLCADO, informado y no gateado -- el "
                                    "espejo se ESCRIBE (los tests de persistencia corren contra el), asi que esto dice "
                                    "que ya no es una copia: 1 tablas\n"), out
    rc, out, llamadas = _corre(tmp_path / "corto", _volcado(_tablas(29)), t)
    assert rc == 2 and out.startswith("NO MEDIDO: el volcado ") and "solo rindio 29 tablas" in out, out
    assert len(llamadas) == 1  # solo el horizonte, como antes
