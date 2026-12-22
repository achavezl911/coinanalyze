"""LR4 punto 4 (AUD-L25R2): una etiqueta que tambien es un nombre de credencial no se come la asignacion de detras.

`**Token:** BYBIT_API_KEY="..."` tomaba BYBIT_API_KEY por el valor de Token, lo rechazaba y no miraba lo que seguia.
Ningun valor esta escrito aqui: salen de un generador, como en tests/test_l25r_secretos.py.
"""

from __future__ import annotations

import itertools
import time
from pathlib import Path

import pytest
from test_l25r_secretos import AUT, busca, sin_rastro, una, valor

# La rejilla de la auditoria: 9 etiquetas x 5 nombres x 12 asignaciones = 540 lineas. {n} el nombre y {v} el valor.
ETIQUETAS = ("Token:", "**Token:**", "**Token**:", "***Token:***", "TOKEN =", "- **Secret:**", "«Password»:",
             "**API_KEY:**", "**token:**")
NOMBRES = ("BYBIT_API_KEY", "TELEGRAM_API_TOKEN", "API_INTERNAL_TOKEN", "COINGLASS_API_KEY", "BYBIT_API_SECRET")
ASIGNACIONES = ("{n}={v}", '{n}="{v}"', "{n}='{v}'", "{n}: {v}", '{n}: "{v}"', "{n} = {v}", '{n} = "{v}"', "«{n}='{v}'»",
                '"{n}": "{v}"', "[{n}: {v}]", "{n}:{v}", "**{n}:** {v}")


def rejilla():
    for e, n, a in itertools.product(ETIQUETAS, NOMBRES, ASIGNACIONES):
        v = valor()
        yield f"{e} {a}".replace("{n}", n).replace("{v}", v), v


def test_la_rejilla_entera_540_de_540(tmp_path):
    lineas = list(rejilla())
    f = tmp_path / "rejilla.md"
    f.write_text("".join(f"{linea}\nlimpia\n" for linea, _ in lineas))
    r = busca(f)
    dichas = {int(x.rsplit(":", 1)[1]) for x in r.stdout.splitlines()}
    perdidas = [linea.replace(v, "<v>") for i, (linea, v) in enumerate(lineas) if 2 * i + 1 not in dichas]
    assert perdidas == [], f"{len(perdidas)} de {len(lineas)} sin ver"
    assert len(lineas) == len(dichas) == 540 and r.returncode == 1
    for _, v in lineas:
        sin_rastro(r.stdout + r.stderr, v)


@pytest.mark.parametrize("p", [
    '**Token:** BYBIT_API_KEY="{v}"', "**Token:** TELEGRAM_API_TOKEN: {v}", "Token: «BYBIT_API_KEY='{v}'»",
    "**token:** " + AUT + ": bearer {v}", 'Token: BYBIT_API_KEY="{v}"',
    "**Token:** PRIMERA_API_KEY: SEGUNDA_API_KEY: TERCERA_API_KEY: {v}",  # la cadena entera, no solo un paso
    "Token: postgresql+asyncpg://uno:{v}@maquina/base",  # el valor rechazado acaba en los dos puntos de la URL
    '**Token:** BYBIT_API_KEY="$CLAVE" y TELEGRAM_API_TOKEN: {v}',
])
def test_el_valor_de_detras_se_ve_y_su_gemela_sin_valor_calla(tmp_path, p):
    assert una(tmp_path, p.replace("{v}", valor(12))) and una(tmp_path, p.replace("{v}", valor(32)))
    assert not una(tmp_path, p.replace("{v}", "$CLAVE1234567890")) and not una(tmp_path, p.replace("{v}", "Q" * 32))
    corto = valor(5 if "://" in p else 11)  # el borde: uno menos del minimo
    assert not una(tmp_path, p.replace("{v}", corto))


def test_dos_en_una_linea_salen_una_vez_y_en_orden(tmp_path):
    f = tmp_path / "x"
    f.write_text(f'**Token:** BYBIT_API_KEY="{valor()}" **Token:** TELEGRAM_API_TOKEN: {valor()}\nlimpia\nTOKEN={valor()}\n'
                 f"**Token:** TELEGRAM_API_TOKEN: {valor()}")
    assert busca(f).stdout == "".join(f"   {f}:{n}\n" for n in (1, 3, 4))


def test_en_el_nombre_de_un_fichero(tmp_path):
    v = valor()
    f = tmp_path / f"Token: BYBIT_API_KEY='{v}'"
    f.write_text("limpio\n")
    r = busca(tmp_path)
    assert r.returncode == 1 and "nombre oculto" in r.stdout
    sin_rastro(r.stdout + r.stderr, v)


def test_acaba_con_muchos_rechazados_y_en_una_linea_enorme(tmp_path):
    """Un rechazado sin signo (sk-ant- de una sola clase) no puede dejar el bucle dando vueltas."""
    v = valor()
    f = tmp_path / "x"
    f.write_text("sk-ant-" + "q" * 40 + "\n" + "Token: BYBIT_API_KEY=$CLAVE " * 20_000 + "\n"
                 + "Token: BYBIT_API_KEY: " * 200 + "\n" + "x" * 300_000 + f' **Token:** BYBIT_API_KEY="{v}" ' + "y" * 300_000)
    t = time.monotonic()
    assert busca(f).stdout == f"   {f}:4\n"
    assert time.monotonic() - t < 100
    (tmp_path / f"sk-ant-{'q' * 40}").write_text("limpio\n")
    f.unlink()
    assert busca(tmp_path).returncode == 0


def test_este_fichero_sale_limpio():
    assert busca(Path(__file__)).returncode == 0
