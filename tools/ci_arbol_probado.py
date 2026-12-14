#!/usr/bin/env python3
"""¿El arbol que se acaba de empujar a main ya paso la CI entera en su pull_request?

POR QUE. Cada cambio corria la CI dos veces sobre el MISMO arbol: en su PR (refs/pull/N/merge) y
otra vez en main tras el squash. Con un solo ejecutor el despliegue esperaba esa segunda corrida
(~39 min, run 47752429339). La corrida de PR que pasa Pytest, JS y K15 deja el artefacto
`arbol-<HEAD^{tree}>`; la de main lo busca aqui y, si lo encuentra en una corrida que cumple TODO
lo de abajo, se salta las pruebas.

FALLA CERRADO. Este guion decide NO correr pruebas, asi que la unica salida que omite es la que
llega al final de `decidir` con todas las comprobaciones hechas. Cualquier otra cosa -API que falla
o tarda, JSON raro, sin marca, corrida no success, de otro flujo, de otro evento, de un fork, por el
carril rapido- deja
`omitir=no` y la CI corre todo como antes. Si el propio guion revienta, el paso no escribe nada y
ci.yml lee `omitir` vacio: tambien corre todo.

LA RED SE INYECTA (`pedir`): las pruebas le pasan un doble y no tocan GitHub. El token va en una
cabecera y no se imprime nunca: el repo es publico.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

FLUJO = ".github/workflows/ci.yml"
PREFIJO = "arbol-"
ARBOL_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
TIEMPO = 10  # s por peticion; el paso de ci.yml lleva ademas timeout-minutes
# La corrida de PR tuvo que ir por la suite COMPLETA: «Arbol probado» solo corre con pruebas=si.
# Por el carril rapido queda en skipped y main corre todo, aunque haya una marca.
TRABAJO = "lint-and-test"
PASOS_COMPLETA = ("Pytest", "Arbol probado (pull_request)")

Pedir = Callable[[str], Any]


def pedir_github(api: str, token: str) -> Pedir:
    def pedir(ruta: str) -> Any:
        req = urllib.request.Request(api.rstrip("/") + ruta)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=TIEMPO) as r:  # noqa: S310 (url fija de la API)
            return json.load(r)

    return pedir


def _corrida_valida(run: Any, repo: str) -> str | None:
    """None si la corrida respalda la omision; si no, el motivo."""
    if not isinstance(run, dict):
        return "la corrida no es un objeto"
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return f"acabo en {run.get('status')}/{run.get('conclusion')}"
    if run.get("event") != "pull_request":
        return f"evento {run.get('event')!r}, no pull_request"
    if str(run.get("path", "")).split("@")[0] != FLUJO:
        return f"flujo {run.get('path')!r}, no {FLUJO}"
    for campo in ("repository", "head_repository"):
        nombre = (run.get(campo) or {}).get("full_name")
        if nombre != repo:
            return f"{campo} {nombre!r}, no {repo}"
    return None


def _suite_completa(trabajos: Any) -> str | None:
    """None si el ultimo intento de la corrida paso los pasos que solo da el carril completo."""
    lista = trabajos.get("jobs") if isinstance(trabajos, dict) else None
    if not isinstance(lista, list):
        return "la API no devolvio los trabajos"
    pasos = {}
    for t in lista:
        if isinstance(t, dict) and t.get("name") == TRABAJO:
            pasos.update((p.get("name"), p.get("conclusion")) for p in t.get("steps") or [] if isinstance(p, dict))
    for nombre in PASOS_COMPLETA:
        if pasos.get(nombre) != "success":
            return f"paso {nombre!r} en {pasos.get(nombre)}: no corrio la suite completa"
    return None


def decidir(repo: str, arbol: str, pedir: Pedir) -> tuple[bool, str, int | None]:
    """(omitir, motivo, run_id). Solo devuelve omitir=True la ultima linea."""
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo or ""):
        return False, "repo con forma rara", None
    if not ARBOL_RE.match(arbol or ""):
        return False, "arbol con forma rara", None
    nombre = PREFIJO + arbol
    try:
        q = urllib.parse.urlencode({"name": nombre, "per_page": 100})
        lista = pedir(f"/repos/{repo}/actions/artifacts?{q}")
        artefactos = lista.get("artifacts") if isinstance(lista, dict) else None
        if not isinstance(artefactos, list):
            return False, "la API no devolvio una lista de artefactos", None
        rechazos = []
        for a in artefactos:
            if not isinstance(a, dict) or a.get("name") != nombre:
                continue  # el filtro de la API no se da por bueno: se compara aqui
            rid = (a.get("workflow_run") or {}).get("id")
            if not isinstance(rid, int) or isinstance(rid, bool):
                continue
            motivo = _corrida_valida(pedir(f"/repos/{repo}/actions/runs/{rid}"), repo) or _suite_completa(
                pedir(f"/repos/{repo}/actions/runs/{rid}/jobs?filter=latest&per_page=100"))
            if motivo is None:
                return True, f"arbol {arbol} ya probado en el run {rid}", rid
            rechazos.append(f"run {rid}: {motivo}")
    except Exception as e:  # noqa: BLE001 · cualquier fallo de red o de forma -> corre todo
        return False, f"consulta fallida ({type(e).__name__})", None
    if rechazos:
        return False, "marca sin corrida valida: " + "; ".join(rechazos[:3]), None
    return False, f"sin marca {nombre}", None


def main(argv: list[str] | None = None, pedir: Pedir | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--repo", required=True)
    p.add_argument("--arbol", required=True)
    a = p.parse_args(argv)
    if pedir is None:
        pedir = pedir_github(
            os.environ.get("GITHUB_API_URL", "https://api.github.com"),
            os.environ.get("GH_TOKEN", ""),
        )
    omitir, motivo, rid = decidir(a.repo, a.arbol, pedir)
    texto = f"pruebas omitidas: {motivo}" if omitir else f"se corre todo: {motivo}"
    print(texto)
    resumen = os.environ.get("GITHUB_STEP_SUMMARY")
    if resumen:
        with open(resumen, "a", encoding="utf-8") as f:
            f.write(texto + "\n")
    salida = os.environ.get("GITHUB_OUTPUT")
    if salida:  # LO ULTIMO: si algo de arriba revienta, omitir queda vacio y ci.yml corre todo
        with open(salida, "a", encoding="utf-8") as f:
            arbol = a.arbol if omitir else ""
            f.write(f"omitir={'si' if omitir else 'no'}\nrun={rid or ''}\narbol={arbol}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
