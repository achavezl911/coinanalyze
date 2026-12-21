"""K15 solapado con Pytest: el MISMO veredicto que en serie, y rojo en todo camino en que no haya veredicto.

Los pasos se sacan de `.github/workflows/ci.yml` y se corren como el runner (`bash -e`, en orden, saltando tras un
fallo los que no llevan always()) en un clon de mentira con los checks de la lista cambiados por otros que leen su
veredicto del arbol medido. La vara es `tests/k15_en_serie.sh`: el paso de antes, tal cual.
"""

from __future__ import annotations

import os
import re
import signal
import subprocess
import textwrap
import time
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
CI = RAIZ / ".github/workflows/ci.yml"
ARRANQUE, PYTEST, JS = "Arranque de K15 en segundo plano", "Pytest", "JavaScript tests"
K15, CIERRE, MARCA = "Checks del arnes (K15)", "Cierre de K15 (ningun proceso vivo)", "Arbol probado (pull_request)"
TOPE = 1500

# El veredicto de cada check sale de $REPO/veredicto/<check>: un rc, «lento N», «cuelga» o «escapa» (cuelga y deja
# ademas un hijo en otra sesion, como el brazo de K88 que importa la aplicacion).
CHECK = """v=$(cat "$REPO/veredicto/$(basename "$0" .sh)") || exit 2
case "$v" in
  lento*) sleep "${v#lento }"; v=0 ;;
  escapa) setsid sleep 300 & sleep 300 ;;
  cuelga) sleep 300 ;;
esac
echo "rc $v · $(find "$REPO" -name 'basura*' | wc -l) basuras · $(cat "$REPO/codigo")"
exit "$v"
"""


def pasos() -> dict[str, dict[str, str]]:
    """{nombre: {if, run}} en el orden de ci.yml; sin yaml, que no esta en requirements.lock."""
    out: dict[str, dict[str, str]] = {}
    lineas, actual, i = CI.read_text(encoding="utf-8").splitlines(), None, 0
    while i < len(lineas):
        if m := re.match(r"      - name:\s*(.+?)\s*$", lineas[i]):
            actual = out.setdefault(m[1], {"if": "", "run": ""})
        elif actual is not None and (m := re.match(r"        if:\s*(.+?)\s*$", lineas[i])):
            actual["if"] = m[1]
        elif actual is not None and (m := re.match(r"        run:\s*(.+?)\s*$", lineas[i])):
            if m[1] != "|":
                actual["run"] = m[1]
            else:
                j = i + 1
                while j < len(lineas) and (not lineas[j].strip() or lineas[j].startswith(" " * 10)):
                    j += 1
                actual["run"] = textwrap.dedent("\n".join(lineas[i + 1:j])) + "\n"
                i = j - 1
        i += 1
    return out


PASOS = pasos()
LISTA = re.findall(r'^CHECKS="(.*)"$', PASOS[ARRANQUE]["run"], re.M)[0].split()
A, B, C = (Path(c).stem for c in LISTA)


def git(d: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(d), *args],
                          check=True, capture_output=True, text=True).stdout.strip()


class Banco:
    """origin con main, y un clon parado en el commit del PR: lo que deja actions/checkout."""

    def __init__(self, tmp: Path, main: dict[str, str], pr: dict[str, str], borra: str = "", tope: int = TOPE):
        self.origen, self.ws, self.temp = tmp / "origen", tmp / "ws", tmp / "temp"
        self.temp.mkdir()
        self.origen.mkdir()
        git(self.origen, "init", "-q", "-b", "main")
        (self.origen / "scripts").mkdir()
        guion = (RAIZ / "scripts/ci_k15.sh").read_text()
        assert guion.count(f"TOPE={TOPE} ") == 1
        (self.origen / "scripts/ci_k15.sh").write_text(guion.replace(f"TOPE={TOPE} ", f"TOPE={tope} "))
        for c in LISTA:
            (self.origen / c).parent.mkdir(parents=True, exist_ok=True)
            (self.origen / c).write_text(CHECK)
        self._arbol(main, "codigo de main")
        git(self.origen, "checkout", "-q", "-b", "pr")
        if borra:
            (self.origen / borra).unlink()
        self._arbol(pr, "codigo del PR")
        git(tmp, "clone", "-q", "--branch", "pr", str(self.origen), str(self.ws))
        self.env = {k: v for k, v in os.environ.items() if not re.match(r"GITHUB_|RUNNER_|K15_|K88_|REPO$|CHECKS$|VENV_PY$", k)}
        self.env |= {"GITHUB_WORKSPACE": str(self.ws), "RUNNER_TEMP": str(self.temp), "TMPDIR": str(self.temp),
                     "GITHUB_RUN_ID": "77", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_OUTPUT": str(tmp / "output")}
        self.dir = self.temp / "k15-77-1"

    def _arbol(self, veredictos: dict[str, str], codigo: str) -> None:
        (self.origen / "veredicto").mkdir(exist_ok=True)
        for c in (A, B, C):
            (self.origen / "veredicto" / c).write_text(veredictos.get(c, "0") + "\n")
        (self.origen / "codigo").write_text(codigo + "\n")
        git(self.origen, "add", "-A")
        git(self.origen, "commit", "-q", "-m", codigo)

    def corre(self, bloque: str) -> tuple[int, str]:
        # a FICHERO: con tuberia, un proceso que heredase la salida colgaria la prueba en vez de tumbarla
        salida = self.temp / "salida.txt"
        with salida.open("w") as f:
            rc = subprocess.run(["bash", "-e", "-c", bloque], cwd=self.ws, env=self.env, stdin=subprocess.DEVNULL,
                                stdout=f, stderr=subprocess.STDOUT, timeout=120).returncode
        return rc, salida.read_text()

    def paso(self, nombre: str) -> tuple[int, str]:
        return self.corre(PASOS[nombre]["run"])

    def job(self, durante=lambda: None, pytest_rc: int = 0) -> tuple[bool, dict[str, tuple[int, str]]]:
        """Los pasos desde el arranque de K15 hasta la marca, con las pruebas de mentira. (verde, {paso: (rc, salida)})."""
        nombres, hechos, bien = list(PASOS), {}, True
        for n in nombres[nombres.index(ARRANQUE):nombres.index(MARCA) + 1]:
            if n not in (ARRANQUE, PYTEST, JS, K15, CIERRE, MARCA) or not (bien or "always()" in PASOS[n]["if"]):
                continue
            if n == PYTEST:
                durante()
                hechos[n] = (pytest_rc, "")
            elif n == JS:
                hechos[n] = (0, "")
            else:
                hechos[n] = self.paso(n)
            bien = bien and hechos[n][0] == 0
        return bien, hechos

    def vivos(self) -> list[int]:
        marca, out = f"K15_MARCA={self.dir}".encode(), []
        for p in Path("/proc").glob("[0-9]*"):
            try:
                if marca in (p / "environ").read_bytes().split(b"\0"):
                    out.append(int(p.name))
            except OSError:
                pass
        return out

    def espera(self, cond, que: str) -> None:
        fin = time.monotonic() + 60
        while not cond():
            assert time.monotonic() < fin, f"no llego: {que}"
            time.sleep(0.05)

    def limpio(self) -> None:
        assert self.vivos() == []
        assert not self.dir.exists()
        assert len(git(self.ws, "worktree", "list").splitlines()) == 1


@pytest.fixture
def banco(tmp_path):
    hechos: list[Banco] = []

    def haz(**kw) -> Banco:
        hechos.append(Banco(tmp_path, kw.pop("main", {}), kw.pop("pr", {}), **kw))
        return hechos[-1]

    yield haz
    for b in hechos:
        for pid in b.vivos():
            os.kill(pid, signal.SIGKILL)


def hechos_de(salida: str) -> list[str]:
    """Lo que dice el gate: un renglon por check y arbol, el conteo y los errores. Ordenado: los dos arboles van a la vez."""
    return sorted(x for x in salida.splitlines() if re.match(r"  \S.* rc=|  \w+: \d+ en NOMED|VERDE: |::error::", x))


# ---- el mismo veredicto que en serie ----------------------------------------------------------

CASOS = {
    "todo verde": ({}, {}, True),
    "igual con un rojo en cada lado": ({A: "1"}, {B: "1"}, True),
    "PR uno por debajo": ({}, {B: "1"}, False),
    "PR uno por encima": ({A: "1"}, {}, True),
    "todo rojo en los dos": ({A: "1", B: "1", C: "1"}, {A: "1", B: "1", C: "1"}, True),
    "NOMED en main": ({B: "2"}, {}, False),
    "NOMED en el PR": ({}, {B: "2"}, False),
    "NOMED en los dos": ({B: "2"}, {B: "2"}, False),
    "rc que no es veredicto, 3": ({}, {C: "3"}, False),
    "rc de senal en main": ({C: "137"}, {}, False),
}


@pytest.mark.parametrize("caso", CASOS)
def test_da_lo_mismo_que_en_serie(banco, caso):
    main, pr, pasa = CASOS[caso]
    b = banco(main=main, pr=pr)
    rc, antes = b.corre((RAIZ / "tests/k15_en_serie.sh").read_text())
    verde, h = b.job()
    assert (rc == 0) is pasa, antes
    assert verde is pasa, h
    assert (h[K15][0] == 0) is pasa
    assert hechos_de(h[K15][1]) == hechos_de(antes)
    assert len([x for x in hechos_de(antes) if " rc=" in x]) == 6  # tres checks en cada arbol
    assert (MARCA in h) is pasa  # la marca del arbol, solo con K15 en verde
    b.limpio()


@pytest.mark.parametrize("caso", ["sin main", "sin un check"])
def test_sin_poder_medir_da_lo_mismo_que_en_serie(banco, caso):
    b = banco(borra=LISTA[1] if caso == "sin un check" else "")
    if caso == "sin main":
        git(b.origen, "branch", "-D", "main")
    rc, antes = b.corre((RAIZ / "tests/k15_en_serie.sh").read_text())
    verde, h = b.job()
    assert rc == 1 and not verde
    assert h[ARRANQUE][0] == 0 and h[K15][0] == 1  # lo dice el paso de siempre
    assert hechos_de(h[K15][1]) == hechos_de(antes) != []
    assert ("no se pudo traer origin/main" if caso == "sin main" else f"falta o no se puede leer {LISTA[1]}") in antes
    assert MARCA not in h
    b.limpio()


# ---- sin veredicto, rojo ----------------------------------------------------------------------


def test_colgado_es_rojo_al_pasar_el_tope_y_no_deja_a_nadie_vivo(banco):
    b = banco(pr={B: "escapa"}, tope=3)
    verde, h = b.job()
    assert not verde and h[K15][0] == 1
    assert "::error::K15 no tiene veredicto: colgado: pasa de 3 s" in h[K15][1]
    assert re.search(rf"{A} +PR +rc=0", h[K15][1])  # el registro, hasta donde llego
    assert MARCA not in h
    b.limpio()


def test_colgado_mas_que_las_pruebas_no_espera_otra_vez(banco):
    b = banco(main={B: "cuelga"}, tope=2)
    t: list[float] = []
    verde, h = b.job(durante=lambda: (time.sleep(4), t.append(time.monotonic())))
    assert not verde and "colgado: pasa de 2 s" in h[K15][1]


def test_muerto_con_kill_es_rojo(banco):
    b = banco(pr={B: "escapa"})

    def mata():
        b.espera(lambda: len(b.vivos()) > 4, "el gate en marcha")
        os.kill(int((b.dir / "pid").read_text()), signal.SIGKILL)

    t = time.monotonic()
    verde, h = b.job(durante=mata)
    assert not verde and h[K15][0] == 1
    assert "::error::K15 no tiene veredicto: el proceso murio" in h[K15][1]
    assert time.monotonic() - t < 60  # no espera al tope
    b.limpio()  # tampoco a los hijos que quedaron huerfanos


def test_un_conteo_muerto_no_se_esconde_tras_el_otro(banco):
    """Matan solo el conteo de main: no hay numero, y «vacio + 3» no puede leerse como 3."""
    b = banco(main={B: "cuelga"})

    def mata():
        raiz = int((b.dir / "pid").read_text())
        b.espera(lambda: (b.dir / "pr.n").exists() and (b.dir / "pr.n").read_text() == "3\n", "el conteo del PR")
        hijos = [int(x) for x in Path(f"/proc/{raiz}/task/{raiz}/children").read_text().split()]
        assert len(hijos) == 1
        os.kill(hijos[0], signal.SIGKILL)

    verde, h = b.job(durante=mata)
    assert not verde and "::error::el conteo no es numerico (main='' PR='3')" in h[K15][1]
    b.limpio()


def test_nunca_arranco_es_rojo(banco):
    b = banco()
    rc, salida = b.paso(K15)
    assert rc == 1 and "::error::K15 no tiene veredicto: el paso que lo arranca no dejo nada" in salida
    assert b.paso(CIERRE)[0] == 0


BUENO = "corrida=77-1\nsha={sha}\nrc=0\nsegundos=9\nfin\n"
RESULTADOS = {
    "bueno": (BUENO, ""),
    "en el tope": (BUENO.replace("=9", "=1500"), ""),
    "un segundo mas": (BUENO.replace("=9", "=1501"), "tardo 1501 s y el tope es 1500"),
    "ausente": (None, "el proceso murio"),
    "vacio": ("", "vacio o cortado"),
    "cortado en el rc": ("corrida=77-1\nsha={sha}\nrc=0", "vacio o cortado"),
    "cortado en el fin": (BUENO[:-2], "vacio o cortado"),
    "con lineas de mas": (BUENO + "fin\n", "vacio o cortado"),
    "de otra corrida": (BUENO.replace("77-1", "76-1"), "es de otra corrida"),
    "de otro intento": (BUENO.replace("77-1", "77-2"), "es de otra corrida"),
    "de otro commit": (BUENO.replace("{sha}", "a" * 40), "es de otro commit"),
    "sin rc": (BUENO.replace("rc=0", "rc="), "no trae un rc"),
    "sin segundos": (BUENO.replace("=9", "="), "no dice cuanto tardo"),
    "rojo": (BUENO.replace("rc=0", "rc=1"), None),
}


@pytest.mark.parametrize("caso", RESULTADOS)
def test_solo_vale_un_resultado_entero_de_esta_corrida_y_este_commit(banco, caso):
    texto, motivo = RESULTADOS[caso]
    b = banco()

    def cambia():
        b.espera(lambda: (b.dir / "resultado").exists() and not b.vivos(), "el resultado de verdad")
        (b.dir / "resultado").unlink()
        if texto is not None:
            (b.dir / "resultado").write_text(texto.format(sha=git(b.ws, "rev-parse", "HEAD")))

    verde, h = b.job(durante=cambia)
    assert verde is (motivo == ""), h
    assert "VERDE: main=3  PR=3" in h[K15][1]  # el registro sale tambien en rojo
    if motivo:
        assert re.search(rf"::error::K15 no tiene veredicto: .*{motivo}", h[K15][1]), h[K15][1]
    b.limpio()


def test_si_head_se_movio_el_resultado_es_de_otro_commit(banco):
    """La marca sube el arbol de HEAD: tiene que ser el que midio K15."""
    b = banco()
    verde, h = b.job(durante=lambda: git(b.ws, "commit", "-q", "--allow-empty", "-m", "otro"))
    assert not verde and "es de otro commit" in h[K15][1]


def test_llega_tarde_y_se_le_espera(banco):
    b = banco(pr={C: "lento 3"})
    verde, h = b.job()
    assert verde and "VERDE: main=3  PR=3" in h[K15][1]
    assert int(re.search(r"este paso espero (\d+) s", h[K15][1])[1]) >= 1


def test_los_dos_arboles_se_miden_a_la_vez(banco):
    b = banco(main={B: "cuelga"}, pr={B: "cuelga"})
    assert b.paso(ARRANQUE)[0] == 0
    try:  # con los dos colgados en B, en serie el PR no habria llegado a pasar por A
        b.espera(lambda: len(re.findall(rf"{A} +(?:main|PR) +rc=0", (b.dir / "registro").read_text())) == 2, "A en los dos")
    finally:
        assert b.paso(CIERRE)[0] == 0
    b.limpio()


def test_repetir_el_arranque_no_hereda_el_resultado_anterior(banco):
    b = banco()
    assert b.job()[0]
    assert b.paso(ARRANQUE)[0] == 0
    b.espera((b.dir / "resultado").exists, "el primer resultado")
    (b.dir / "resultado").write_text("viejo\n")
    assert b.paso(ARRANQUE)[0] == 0
    rc, salida = b.paso(K15)
    assert rc == 0 and salida.count("VERDE: main=3  PR=3") == 1, salida
    assert b.paso(CIERRE)[0] == 0


# ---- Pytest y K15 no se ven -------------------------------------------------------------------


def test_pytest_rojo_no_deja_vivo_el_segundo_plano(banco):
    b = banco(main={A: "escapa"}, pr={A: "escapa"})
    verde, h = b.job(durante=lambda: b.espera(lambda: len(b.vivos()) > 6, "el gate en marcha"), pytest_rc=1)
    assert not verde
    assert list(h) == [ARRANQUE, PYTEST, CIERRE]  # ni veredicto ni marca
    assert h[CIERRE][0] == 0
    b.limpio()


def test_k15_no_ve_lo_que_pytest_escribe_ni_al_reves(banco):
    b = banco(main={A: "lento 2"}, pr={A: "lento 2"})

    def ensucia():
        assert git(b.ws, "status", "--porcelain", "--ignored") == ""  # K15 en marcha: nada suyo en el workspace
        (b.ws / "harness/basura.py").write_text("x")
        (b.ws / "codigo").write_text("a medias\n")
        (b.ws / "veredicto" / B).write_text("1\n")
        (b.ws / LISTA[2]).write_text("exit 2\n")

    verde, h = b.job(durante=ensucia)
    assert verde, h
    renglones = [x for x in h[K15][1].splitlines() if " rc=" in x]
    assert len(renglones) == 6
    for x in renglones:
        assert x.endswith("0 basuras · codigo " + ("de main" if " main " in x else "del PR")), x


# ---- la forma de ci.yml -----------------------------------------------------------------------


def test_orden_y_condiciones():
    n = list(PASOS)
    assert n.index("Scope of the change (docs-only PR skips tests)") < n.index(ARRANQUE)
    orden = [n.index(x) for x in (ARRANQUE, PYTEST, JS, K15, CIERRE, MARCA)]
    assert orden == sorted(orden)
    # el fetch de main de las pruebas y el de K15 nunca a la vez: el de K15 va en primer plano y antes
    assert n.index(ARRANQUE) < n.index("Fetch main for the reglamento history test")
    omitir = "steps.omision.outputs.omitir != 'si'"
    assert PASOS[ARRANQUE]["if"] == PASOS[K15]["if"] == omitir  # tambien en un PR de solo docs, como antes
    assert PASOS[CIERRE]["if"] == omitir + " && always()"
    assert "continue-on-error" not in "".join(
        CI.read_text().split("- name: " + x + "\n")[1].split("- name: ")[0] for x in (ARRANQUE, K15, CIERRE))
