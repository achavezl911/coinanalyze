"""K131 sobre el árbol de la rama y sobre árboles plantados en tmp con el deploy/ de la rama."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CHECK = RAIZ / "harness/checks/K131-los-topes-de-memoria.sh"
OF = "deploy/140/coinalyze-orderflow.service"
TABLA = "deploy/140/topes-memoria.tsv"


def _k131(arbol=None):
    assert CHECK.is_file(), CHECK.name
    env = dict(os.environ)
    env.pop("K131_ARBOL", None)
    if arbol is not None:
        env["K131_ARBOL"] = str(arbol)
    r = subprocess.run([CHECK], env=env, capture_output=True, text=True, timeout=15)
    assert r.stdout, r.stderr
    return r.returncode, r.stdout


@pytest.fixture
def arbol(tmp_path):
    shutil.copytree(RAIZ / "deploy", tmp_path / "deploy")
    return tmp_path


def _cambia(arbol, rel, viejo, nuevo):
    ruta = arbol / rel
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count(viejo) == 1, (rel, viejo)
    ruta.write_text(texto.replace(viejo, nuevo), encoding="utf-8")


def _escribe(arbol, rel, texto):
    (arbol / rel).parent.mkdir(parents=True, exist_ok=True)
    (arbol / rel).write_text(texto, encoding="utf-8")


def _rojo(arbol, *frases):
    rc, salida = _k131(arbol)
    assert rc == 1 and salida.startswith("ROJO"), salida
    for frase in frases:
        assert frase in salida, (frase, salida)
    return salida


def _verde(arbol, *frases):
    rc, salida = _k131(arbol)
    assert rc == 0 and salida.startswith("VERDE"), salida
    for frase in frases:
        assert frase in salida, (frase, salida)


# (a) el árbol de la rama
def test_a_verde_en_el_arbol_de_la_rama():
    rc, salida = _k131()
    assert rc == 0 and salida.startswith("VERDE"), salida
    assert "coinalyze-orderflow.service: MemoryMax 303M, MemorySwapMax 169M" in salida, salida
    # lote 3: 1839 de la rama + 128 de coinalyze-derivados.service (lote 1)
    assert "2223 <= 5120" in salida, salida
    assert "coinalyze-api.service: sin tope" in salida, salida


# (b) la regla
def test_b_302m_es_rojo(arbol):
    _cambia(arbol, OF, "MemoryMax=303M", "MemoryMax=302M")
    salida = _rojo(arbol, "coinalyze-orderflow.service: MemoryMax 302M")
    assert "= 303M" in salida, salida


@pytest.mark.parametrize("nuevo", ["", "MemorySwapMax=infinity\n"])
def test_b_sin_tope_de_swap_es_rojo(arbol, nuevo):
    _cambia(arbol, OF, "MemorySwapMax=169M\n", nuevo)
    _rojo(arbol, "coinalyze-orderflow.service: MemoryMax 303M, MemorySwapMax sin tope", "= 169M")


def test_b_banco_233_1_pide_304(arbol):
    _cambia(arbol, TABLA, "\t233.0\t", "\t233.1\t")
    _rojo(arbol, "max(233.1, 208.9)) = 304M")


def test_b_si_140_supera_al_banco_gana_140(arbol):
    _cambia(arbol, TABLA, "\t208.9\t", "\t330.0\t")
    _rojo(arbol, "max(233.0, 330.0)) = 429M")


def test_b_banco_300_exacto_390(arbol):
    _cambia(arbol, TABLA, "\t233.0\t", "\t300.0\t")
    _cambia(arbol, OF, "MemoryMax=303M", "MemoryMax=390M")
    _verde(arbol, "MemoryMax 390M", "2310 <= 5120")


# (c) la unidad de medida
def test_c_bytes_exactos_son_303_mib(arbol):
    _cambia(arbol, OF, "MemoryMax=303M", "MemoryMax=317718528")
    _verde(arbol, "MemoryMax 303M, MemorySwapMax 169M")


@pytest.mark.parametrize("valor", ["303000000", "0.3G", "5%"])
def test_c_otra_unidad_es_rojo(arbol, valor):
    _cambia(arbol, OF, "MemoryMax=303M", f"MemoryMax={valor}")
    _rojo(arbol, "coinalyze-orderflow.service")


# (d) la cobertura
def test_d_tope_sin_fila_es_rojo(arbol):
    _cambia(arbol, "deploy/systemd/coinalyze-api.service", "[Service]\n", "[Service]\nMemoryMax=512M\n")
    _rojo(arbol, "coinalyze-api.service: MemoryMax 512M", "sin fila")


def test_d_dropin_del_manifiesto_gana(arbol):
    _escribe(arbol, "deploy/140/coinalyze-orderflow.service.d/50-x.conf", "[Service]\nMemoryMax=300M\n")
    with (arbol / "deploy/140/unidades.txt").open("a", encoding="utf-8") as f:
        f.write("deploy/140/coinalyze-orderflow.service.d/50-x.conf coinalyze-orderflow.service.d/50-x.conf\n")
    _rojo(arbol, "coinalyze-orderflow.service: MemoryMax 300M")


def test_d_fuera_del_manifiesto_no_cuenta(arbol):
    _cambia(arbol, "deploy/systemd/coinalyze-scalp@.service", "MemoryMax=512M", "MemoryMax=300M")
    _escribe(arbol, "deploy/systemd/coinalyze-scalp@.service.d/50-x.conf", "[Service]\nMemoryMax=300M\n")
    _verde(arbol, "2223 <= 5120")


@pytest.mark.parametrize("fila", ["coinalyze-nadie.service\tsin_banco\t64M\t-\t-\t-\t-\ta ojo\n",
                                  "coinalyze-api.service\tsin_banco\t-\t-\t-\t-\t-\t-\n"])
def test_d_fila_sin_unidad_o_sin_cita_es_rojo(arbol, fila):
    with (arbol / TABLA).open("a", encoding="utf-8") as f:
        f.write(fila)
    _rojo(arbol, fila.split("\t")[0])


# (e) la suma frente a la RAM de 140
def test_e_shared_buffers_6gb_es_rojo(arbol):
    _escribe(arbol, "deploy/140/postgresql/30-x.conf", "shared_buffers = 6GB\n")
    _rojo(arbol, "2223 > 1024")


@pytest.mark.parametrize("linea", ["shared_buffers = 4GB", "shared_buffers = 524288"])
def test_e_shared_buffers_4gib_es_verde(arbol, linea):
    _escribe(arbol, "deploy/140/postgresql/30-x.conf", f"{linea}\n")
    _verde(arbol, "2223 <= 3072", "30-x.conf:1")


def test_e_comentado_no_cuenta(arbol):
    _escribe(arbol, "deploy/140/postgresql/30-x.conf", "#shared_buffers = 7GB\n")
    _verde(arbol, "2223 <= 5120", "20-coinalyze-reinicio.conf:6")


# R1 · otras directivas de memoria: el repo solo usa MemoryMax y MemorySwapMax
API = "deploy/systemd/coinalyze-api.service"


@pytest.mark.parametrize("linea", ["MemoryLimit=300M", "MemoryHigh=300M", "MemoryLow=64M", "MemoryMin=64M",
                                   "MemoryZSwapMax=64M"])
def test_r1_otra_directiva_de_memoria_es_rojo(arbol, linea):
    _cambia(arbol, API, "[Service]\n", f"[Service]\n{linea}\n")
    n = (arbol / API).read_text(encoding="utf-8").splitlines().index(linea) + 1
    _rojo(arbol, "coinalyze-api.service: directiva de memoria no admitida: usa MemoryMax/MemorySwapMax",
          f"{linea} en {API}:{n}")


def test_r1_otra_directiva_en_dropin_del_manifiesto_es_rojo(arbol):
    _escribe(arbol, "deploy/140/coinalyze-orderflow.service.d/50-x.conf", "[Service]\nMemoryHigh=300M\n")
    with (arbol / "deploy/140/unidades.txt").open("a", encoding="utf-8") as f:
        f.write("deploy/140/coinalyze-orderflow.service.d/50-x.conf coinalyze-orderflow.service.d/50-x.conf\n")
    _rojo(arbol, "coinalyze-orderflow.service: directiva de memoria no admitida",
          "MemoryHigh=300M en deploy/140/coinalyze-orderflow.service.d/50-x.conf:2")


@pytest.mark.parametrize("linea", ["MemoryHigh=infinity", "MemoryHigh="])
def test_r1_sin_valor_o_infinity_es_verde(arbol, linea):
    _cambia(arbol, API, "[Service]\n", f"[Service]\n{linea}\n")
    _verde(arbol, "coinalyze-api.service: sin tope", "2223 <= 5120")


def test_r1_fuera_del_manifiesto_no_cuenta(arbol):
    _escribe(arbol, "deploy/systemd/coinalyze-scalp@.service.d/50-x.conf", "[Service]\nMemoryHigh=300M\n")
    _cambia(arbol, "deploy/systemd/coinalyze-scalp@.service", "[Service]\n", "[Service]\nMemoryLimit=300M\n")
    _verde(arbol, "2223 <= 5120")
