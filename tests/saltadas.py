"""L18 · En la CI una prueba saltada es un fallo, salvo que este en tests/saltadas-permitidas.tsv.

Solo se activa con GITHUB_ACTIONS=true (lo registra tests/conftest.py); fuera de la CI no cambia nada.

Las columnas de la lista y la regla, en tests/saltadas_lista.py. La lista solo puede encoger. Son fallo:
  · un salto que no esta en la lista;
  · una linea caducada;
  · una linea que no corresponde a ningun salto (la prueba ya corre, o ya no existe);
  · una lista que falta o esta mal escrita.

La cuenta es de CADA corrida de pytest (un job de la CI, una corrida). Con pytest-xdist el coordinador suma lo de
sus procesos: los saltos de una prueba le llegan como informe; los de un modulo entero los manda cada proceso en
`workeroutput`, porque xdist junta los que comparten motivo y sitio y dejaria ver solo el primero.
Si un job corre solo una parte de la suite, juzga las lineas de los ficheros que le tocan enteros y nombra las
demas: no las da por buenas en silencio. Una linea cuyo fichero ya no existe es fallo en todos.

Un xfail(run=False) tampoco se ejecuta: cuenta como salto. Un xfail que corre y falla, no.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path

import pytest
from saltadas_lista import NOMBRE, Linea, Veredicto, juzga, lee

LISTA = Path(__file__).resolve().parent / NOMBRE
_CLAVE = "saltadas_l18"


def _motivo(rep: pytest.CollectReport | pytest.TestReport) -> str:
    texto = getattr(rep, "wasxfail", None) or (rep.longrepr[2] if isinstance(rep.longrepr, tuple) else str(rep.longrepr))
    return " ".join(texto.removeprefix("Skipped: ").split())


def _es_salto(rep: pytest.CollectReport | pytest.TestReport) -> bool:
    if not rep.skipped:
        return False
    return not hasattr(rep, "wasxfail") or "[NOTRUN]" in rep.wasxfail


class Saltadas:
    """Plugin de pytest: apunta los saltos y, en el proceso que coordina (o el unico), los juzga."""

    def __init__(self, config: pytest.Config, lista: Path = LISTA) -> None:
        self.config, self.lista = config, lista
        self.saltos: dict[str, str] = {}
        self.quitadas: set[str] = set()  # las que -k, -m, --deselect o --lf dejaron fuera
        self.en_proceso = hasattr(config, "workerinput")
        self.procesos = self.con_cuenta = 0
        self.veredicto: Veredicto | None = None

    # ---- apuntar
    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        if _es_salto(report):
            self.saltos[report.nodeid] = _motivo(report)

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if _es_salto(report):
            self.saltos[report.nodeid] = _motivo(report)

    def pytest_deselected(self, items: Iterable[pytest.Item]) -> None:
        self.quitadas.update(i.nodeid for i in items)

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error) -> None:
        self.procesos += 1
        cuenta = getattr(node, "workeroutput", {}).get(_CLAVE)
        if cuenta is not None:
            self.con_cuenta += 1
            self.saltos.update(cuenta["saltos"])
            self.quitadas.update(cuenta["quitadas"])

    # ---- juzgar
    def _le_toca(self, linea: Linea) -> bool:
        raiz = self.config.rootpath
        fichero = raiz / linea.fichero
        if not fichero.is_file():
            return True
        if any(q == linea.prueba or q.split("::", 1)[0] == linea.prueba for q in self.quitadas):
            return False
        if self.config.option.ignore or self.config.option.ignore_glob:
            return False
        desde = self.config.invocation_params.dir
        return any("::" not in arg and fichero.resolve().is_relative_to((desde / arg).resolve())
                   for arg in self.config.args)

    @pytest.hookimpl(trylast=True)
    def pytest_sessionfinish(self, session: pytest.Session, exitstatus: int) -> None:
        if self.en_proceso:
            self.config.workeroutput[_CLAVE] = {"saltos": self.saltos, "quitadas": sorted(self.quitadas)}
            return
        if self.config.option.collectonly:
            return
        entera = exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED) and not (
            session.shouldstop or session.shouldfail)
        hoy = datetime.now(UTC).date()
        try:
            lineas, errores = lee(self.lista.read_text(encoding="utf-8"))
        except OSError as exc:
            lineas, errores = [], [f"no se pudo leer {self.lista.name}: {exc.strerror}"]
        # una corrida cortada ya sale en rojo: no se puede decir que una linea sobre
        self.veredicto = v = juzga(self.saltos, lineas, hoy, self._le_toca if entera else lambda ln: False)
        v.fallos[:0] = errores
        if self.procesos and not self.con_cuenta:
            v.fallos.insert(0, "ningun proceso de xdist entrego su cuenta de saltos: no se sabe que modulos se saltaron")
        if v.fallos and session.exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter) -> None:
        v = self.veredicto
        if v is None:
            return
        tr = terminalreporter
        tr.section("pruebas saltadas (L18)")
        for texto in v.permitidas:
            tr.line(f"permitida: {texto}")
        for texto in v.sin_juzgar:
            tr.line(f"sin juzgar en esta corrida parcial: {texto}")
        for texto in v.fallos:
            tr.line(f"FALLO: {texto}", red=True)
        if v.fallos:
            tr.line("Que hacer: que la prueba corra en la CI (dependencia en pyproject.toml, dato pequeno en el repo) o "
                    f"una linea con motivo y fecha en tests/{self.lista.name}; una linea que sobra o caduco se quita.")
        tr.line(f"{len(self.saltos)} saltada(s): {len(v.permitidas)} permitida(s), {len(v.fallos)} fallo(s)")


def activa(config: pytest.Config, entorno: dict[str, str]) -> bool:
    """True si la corrida es de la CI: registra el plugin."""
    if entorno.get("GITHUB_ACTIONS") != "true":
        return False
    config.pluginmanager.register(Saltadas(config), "saltadas-l18")
    return True
