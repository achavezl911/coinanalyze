#!/usr/bin/env python3
"""Ayudante de K105 · juzga el REGISTRO DE ENTRADAS con lo que el guion reunio en un directorio.

Lee ficheros, y de la base UNA cosa que el guion no reune: hasta donde llega BLS en macro_event
(bls_guardado, solo lectura y por el mismo canal que el guion). Usa el cargador del reglamento
(app/entradas/reglamento.py) y la validacion de la foto (app/entradas/foto.py) del arbol que lo invoca.

Brazos (campana 135, C5):
  a  el reglamento registrado es el del release, huella a huella, y todo lo registrado sigue en el
     fichero (codigo incluido); cada contenido es su huella; y cada fila del registro lleva las
     huellas y los parametros de SU version (campana 136: corren dos a la vez)
  b  append-only por CATALOGO: BEFORE UPDATE OR DELETE (fila) y BEFORE TRUNCATE (sentencia),
     activos, con la funcion que lanza; y el BEFORE INSERT que pone la hora y el tope
  c  todo DISPARADO y toda SOMBRA traen lo de C3; ningun DISPARADO sin la pata spot (MC12)
  d  ningun insumo de la foto posterior a su registro; ningun retraso sobre el tope DE SU VERSION
     -el del reglamento del release, no el que trae la fila, que lo pone el cliente-; y como DATO,
     cuantas velas de la foto se compararon con las asentadas y cuantas difieren
  e  uno vivo por clave (zonas que se solapan cuentan como la misma clave)
  f  el calendario vigente DEL RELEASE cubre ahora + la caducidad maxima; la etiqueta de evento sale del
     calendario de SU registro; ningun evento anterior a su revision; y la retencion del ohlcv
     1min de 140 >= caducidad maxima + 7 dias de gracia (signal_outcomes). Y lo que el fichero no
     puede decir (CAL-4): las publicaciones de BLS no van en el, salen de macro_event, asi que su
     cobertura solo es cierta si el ultimo evento de BLS guardado es posterior al fin del tramo
     [ahora, ahora + caducidad maxima], o a cubre_hasta si llega antes. Si no lo es, f sale NO
     MEDIDO: falta el dato, que no es lo mismo que un dia sin publicaciones

Salida: lineas de veredicto; rc 0 VERDE, 1 ROJO, 2 NO MEDIDO. Con cero DISPARADOS y SOMBRAS
en la ventana se juzgan a, b, e y f, y c y d salen NO MEDIDO: nunca VERDE. Un ROJO manda sobre
cualquier NO MEDIDO.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

GRACIA_DIAS = 7  # MISSING_DATA_FINAL_GRACE, app/signal_outcomes.py:22
TABLAS = ("entrada_reglamento", "entrada_registro", "entrada_latido")
FILA, ANTES, INSERT, DELETE, UPDATE, TRUNCATE = 1, 2, 4, 8, 16, 32

# El prefijo de la clave, no «source»: app/external_macro.py lo pone a todo lo de BLS, venga del
# .ics o de otra pagina suya. Sin filas, max() es NULL y «hasta» llega vacio: nunca una fecha.
SQL_BLS = ("SELECT json_build_object('hasta', to_char(max(event_at) AT TIME ZONE 'UTC', "
           "'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"')) FROM macro_event WHERE starts_with(event_key, 'bls-')")


def _carga(directorio: Path, nombre: str, defecto=None):
    ruta = directorio / nombre
    if not ruta.exists() or not ruta.read_text(encoding="utf-8").strip():
        return defecto
    return json.loads(ruta.read_text(encoding="utf-8"))


def _instante(texto) -> datetime:
    momento = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    return momento if momento.tzinfo else momento.replace(tzinfo=UTC)


def _zona(clave: str) -> tuple[float, float] | None:
    partes = clave.split(":")
    if len(partes) != 3 or partes[0] != "zona":
        return None
    try:
        return float(partes[1]), float(partes[2])
    except ValueError:
        return None


def brazo_a(R, doc, codigo, registradas, usados) -> list[str]:
    errores = [f"el reglamento del release no valida: {e}" for e in R.validar(doc)][:5]
    if errores:
        return errores
    esperadas = {(f["etiqueta"], f["bloque"]): f["huella"] for f in R.registros_esperados(doc)}
    for etiqueta, h in (codigo or {}).get("versiones", {}).items():
        esperadas[(etiqueta, "codigo")] = h
    en_base = {(r["etiqueta"], r["bloque"]): r for r in registradas}
    for v in R.versiones_en_curso(doc):
        for bloque in R.BLOQUES:
            fila = en_base.get((v["version"], bloque))
            if fila is None:
                errores.append(f"{v['version']}.{bloque} en curso y SIN REGISTRAR en la base")
            elif fila["huella"] != v["huellas"][bloque]:
                errores.append(f"{v['version']}.{bloque} registrado con otra huella")
    for (etiqueta, bloque), fila in en_base.items():
        if (etiqueta, bloque) not in esperadas:
            errores.append(f"{etiqueta}.{bloque} registrado y AUSENTE del fichero del release")
        elif esperadas[(etiqueta, bloque)] != fila["huella"]:
            errores.append(f"{etiqueta}.{bloque} registrado con huella distinta a la del fichero")
        if bloque != "codigo":
            from hashlib import sha256

            if sha256(fila["contenido"].encode("utf-8")).hexdigest() != fila["huella"]:
                errores.append(f"{etiqueta}.{bloque}: su contenido no es su huella")
    for version in sorted(usados):
        if (version, "codigo") not in en_base:
            errores.append(f"codigo {version} usado en el registro y sin registrar")
    return errores


HUELLAS_DE_BLOQUE = ("comun", "calendario", "lectura", "papel")


def por_version(R, doc, combos, disparados, filas) -> tuple[list[str], list[str]]:
    """CADA FILA CON LO DE SU VERSION (campana 136: corren dos a la vez, con topes distintos).

    La base juzga el DISPARADO tardio con el tope que TRAE la fila, que lo pone el cliente; aqui
    se contrasta con el reglamento del release: las huellas y el tope de cada fila son los de la
    version que dice ser (errores de `a` y de `d`), todo DISPARADO esta dentro del tope de SU
    version, y la foto lleva los parametros de su version. `combos` son las combinaciones
    distintas de (version, familia, tope, huellas) de TODO el registro, con cuantas filas."""
    a, d = [], []
    versiones = {v["version"]: v for v in doc["versiones"]}
    de_revision = {r["huella"] for r in doc["calendario"]["revisiones"]}
    topes = {e: float(R.valores(v["bloques"]["comun"])["tope_retraso_s"]) for e, v in versiones.items()}
    for c in combos:
        donde = (f"{c['n']} fila(s) de {c['version']} {c['familia']} (desde el registro "
                 f"{c['primero']})")
        v = versiones.get(c["version"])
        if v is None:
            a.append(f"{donde}: su version no esta en el reglamento del release")
            continue
        esperadas = {"huella_familia": v["huellas"].get(c["familia"])}
        esperadas.update({f"huella_{b}": v["huellas"][b] for b in HUELLAS_DE_BLOQUE})
        for campo, esperada in esperadas.items():
            if c[campo] != esperada:
                a.append(f"{donde}: {campo} no es la de {c['version']} en el release")
        if c["huella_calendario_datos"] is not None and c["huella_calendario_datos"] not in de_revision:
            a.append(f"{donde}: huella_calendario_datos no es de ninguna revision del release")
        if float(c["tope_retraso_s"]) != topes[c["version"]]:
            d.append(f"{donde}: llevan tope_retraso_s {float(c['tope_retraso_s']):g} y el de "
                     f"{c['version']} es {topes[c['version']]:g}")
    for f in disparados:
        tope = topes.get(f["version"])
        if tope is not None and float(f["retraso_s"]) > tope:
            d.append(f"registro {f['registro_id']}: DISPARADO de {f['version']} a "
                     f"{float(f['retraso_s']):g} s, sobre el tope de su version ({tope:g} s)")
    for fila in filas:
        v = versiones.get(fila["version"])
        if v is None:
            continue
        foto = json.loads(fila["foto"]) if isinstance(fila["foto"], str) else fila["foto"]
        parametros = foto.get("parametros") or {}
        suyos = {"comun": "comun", "calendario": "calendario", "familia": fila["familia"]}
        for clave, bloque in suyos.items():
            if bloque in v["bloques"] and parametros.get(clave) != R.valores(v["bloques"][bloque]):
                a.append(f"registro {fila['registro_id']}: los parametros «{clave}» de su foto no "
                         f"son los de {fila['version']} en el release")
    return a, d


def brazo_b(disparadores) -> list[str]:
    errores = []
    for tabla in TABLAS:
        propios = [d for d in disparadores if d["tabla"] == tabla]
        activos = [d for d in propios if d["activo"] in ("O", "A")]
        lanza = [d for d in activos if "append-only" in d["fuente"] and "RAISE EXCEPTION" in d["fuente"]]
        fila_ud = [d for d in lanza if d["tipo"] & ANTES and d["tipo"] & FILA
                   and d["tipo"] & UPDATE and d["tipo"] & DELETE]
        truncate = [d for d in lanza if d["tipo"] & ANTES and not d["tipo"] & FILA
                    and d["tipo"] & TRUNCATE]
        if not fila_ud:
            apagados = [d["nombre"] for d in propios if d["activo"] not in ("O", "A")]
            errores.append(f"{tabla}: sin BEFORE UPDATE OR DELETE activo que lance"
                           + (f" (desactivados: {', '.join(apagados)})" if apagados else ""))
        if not truncate:
            errores.append(f"{tabla}: sin BEFORE TRUNCATE activo que lance")
    hora = [d for d in disparadores if d["tabla"] == "entrada_registro" and d["activo"] in ("O", "A")
            and d["tipo"] & ANTES and d["tipo"] & FILA and d["tipo"] & INSERT]
    if not any("clock_timestamp" in d["fuente"] and "EN001" in d["fuente"] and "EN002" in d["fuente"]
               for d in hora):
        errores.append("entrada_registro: sin BEFORE INSERT activo que ponga la hora de la base y "
                       "rechace el DISPARADO tardio y los dos vivos")
    return errores


def brazos_cd(F, filas) -> tuple[list[str], list[str]]:
    c, d = [], []
    for fila in filas:
        for e in F.validar_fila(fila):
            destino = d if ("POSTERIOR" in e or "retraso" in e) else c
            destino.append(f"registro {fila['registro_id']} ({fila['estado']} {fila['symbol']}): {e}")
    return c, d


def brazo_e(disparados, abiertos) -> list[str]:
    errores = []
    grupos: dict[tuple, list[dict]] = {}
    for fila in disparados + abiertos:
        grupos.setdefault(
            (fila["version"], fila["symbol"], fila["familia"], fila["perfil"], fila["lado"]), []
        ).append(fila)
    for grupo, filas in grupos.items():
        for i, a in enumerate(filas):
            for b in filas[i + 1:]:
                if a["episodio"] == b["episodio"]:
                    continue
                za, zb = _zona(a["clave"]), _zona(b["clave"])
                misma = a["clave"] == b["clave"] or (
                    za and zb and za[0] <= zb[1] and zb[0] <= za[1]
                )
                if not misma:
                    continue
                fin_a = _instante(a["caduca_en"]) if a.get("caduca_en") else datetime.max.replace(tzinfo=UTC)
                fin_b = _instante(b["caduca_en"]) if b.get("caduca_en") else datetime.max.replace(tzinfo=UTC)
                if _instante(a["vela_cierre"]) < fin_b and _instante(b["vela_cierre"]) < fin_a:
                    errores.append(f"dos vivos en la clave {'/'.join(grupo)}: {a['clave']} "
                                   f"({a['estado']}) y {b['clave']} ({b['estado']})")
    return errores


def bls_guardado(sujeto: str) -> dict | None:
    """{"hasta": instante del ultimo evento de BLS de macro_event, o None si no hay ninguno}; None
    si no se pudo leer. El canal es el de «consulta» en el guion, con sus mismas variables."""
    entorno = {**os.environ, "TODO": "1"}
    if sujeto.startswith("local:"):
        entorno["PGOPTIONS"] = "-c timezone=UTC -c default_transaction_read_only=on"
        orden = ["psql", os.environ.get("K105_BASE", ""), "-X", "-A", "-t", "-q",
                 "-v", "ON_ERROR_STOP=1", "-c", SQL_BLS]
    else:
        canal = {"produccion": "prodsql", "espejo": "espejosql"}[sujeto]
        arnes = os.environ.get("K105_HARNESS") or "/srv/coinanalyze/harness"
        orden = [f"{arnes}/bin/{canal}", SQL_BLS]
    try:
        leido = json.loads(subprocess.run(orden, env=entorno, capture_output=True, text=True,
                                          timeout=60, check=True).stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return leido if isinstance(leido, dict) and "hasta" in leido else None


def _caducidad_min(R, doc) -> int:
    return max(
        max(R.valores(v["bloques"]["comun"])["caducidad_min"].values())
        for v in R.versiones_en_curso(doc)
    )


def bls_sin_cubrir(R, doc, ahora: datetime, bls: dict | None) -> list[str]:
    """Lo que le falta a f para poder medirse. El tramo es [ahora, ahora + caducidad maxima], o hasta
    cubre_hasta si llega antes: lo que pase de ahi ya lo condena brazo_f. Lo que falta va PRIMERO:
    harness/bin/verify se queda con 70 caracteres de la linea, y 32 son «NO MEDIDO: K105 f (calendario): »."""
    vigente = R.revision_vigente(doc, ahora)
    if vigente is None:
        return []  # ya es ROJO en brazo_f
    if bls is None:
        return ["BLS: no se pudo leer macro_event; no se sabe hasta donde llega"]
    fin = min(ahora + timedelta(minutes=_caducidad_min(R, doc)), R.instante(vigente["cubre_hasta"]))
    hasta = bls["hasta"]
    if hasta is None:
        return ["BLS: ningun evento en macro_event, y el calendario manual dice cubrir hasta "
                f"{vigente['cubre_hasta']}"]
    if R.instante(hasta) > fin:
        return []
    return [f"BLS solo hasta {hasta} en macro_event, y el calendario manual dice cubrir hasta "
            f"{vigente['cubre_hasta']}"]


def brazo_f(R, doc, filas, ahora: datetime, retencion_dias, calendarios_base) -> list[str]:
    errores = []
    revisiones = {r["revision"]: r for r in doc["calendario"]["revisiones"]}
    vigente = R.revision_vigente(doc, ahora)
    caducidad = _caducidad_min(R, doc)
    if vigente is None:
        errores.append("no hay revision de calendario vigente")
    else:
        hasta = R.instante(vigente["cubre_hasta"])
        if hasta < ahora + timedelta(minutes=caducidad):
            errores.append(f"el calendario vigente ({vigente['revision']}) cubre hasta "
                           f"{vigente['cubre_hasta']} y hace falta ahora + {caducidad} min "
                           f"({(ahora + timedelta(minutes=caducidad)).strftime('%Y-%m-%dT%H:%MZ')})")
    origenes = [("registrado", c) for c in calendarios_base] + [
        ("en el fichero", r) for r in doc["calendario"]["revisiones"]
    ]
    for donde, contenido in origenes:
        desde = R.instante(contenido["vigente_desde"])
        for e in contenido.get("eventos", []):
            if R.instante(e["hora_utc"]) < desde:
                errores.append(f"evento {e['clave']} {donde} con hora {e['hora_utc']} anterior a "
                               f"la revision que lo trae ({contenido['vigente_desde']})")
    for fila in filas:
        foto = json.loads(fila["foto"]) if isinstance(fila["foto"], str) else fila["foto"]
        cal = foto.get("calendario") or {}
        etiquetas = (foto.get("decision") or {}).get("etiquetas") or []
        if not ({"evento", "calendario sin cubrir"} & set(etiquetas)):
            continue
        rev = revisiones.get(cal.get("revision"))
        if rev is None or (foto.get("huellas") or {}).get("calendario_datos") != rev["huella"]:
            errores.append(f"registro {fila['registro_id']}: su etiqueta de calendario no sale del "
                           f"calendario de su registro ({cal.get('revision')})")
    if retencion_dias is None:
        errores.append("HARD_DATA_RETENTION_DAYS de 140 sin leer")
    elif retencion_dias * 1440 < caducidad + GRACIA_DIAS * 1440:
        errores.append(f"HARD_DATA_RETENTION_DAYS={retencion_dias} < caducidad maxima "
                       f"({caducidad} min) + {GRACIA_DIAS} dias de gracia")
    return errores


def main() -> int:
    directorio = Path(sys.argv[1])
    repo = Path(sys.argv[2])
    sys.path.insert(0, str(repo))
    from app.entradas import foto as F
    from app.entradas import reglamento as R

    sujeto = (directorio / "sujeto").read_text(encoding="utf-8").strip()
    doc = _carga(directorio, "reglamento.json")
    codigo = _carga(directorio, "codigo.json", {})
    registradas = _carga(directorio, "registradas.json", [])
    disparadores = _carga(directorio, "disparadores.json", [])
    filas = _carga(directorio, "filas.json", [])
    vivos = _carga(directorio, "vivos.json", [])
    combos = _carga(directorio, "combos.json", [])
    abiertos = _carga(directorio, "abiertos.json", [])
    usados = set(_carga(directorio, "codigos_usados.json", []))
    # sin fichero, o con null: la consulta no contesto. 0 comparadas es otra cosa, y es verdad (CTL1)
    velas = _carga(directorio, "velas.json", {"comparadas": None})
    sin_velas = velas.get("comparadas") is None
    ahora = _instante((directorio / "ahora").read_text(encoding="utf-8").strip())
    retencion = (directorio / "retencion").read_text(encoding="utf-8").strip()
    retencion_dias = int(retencion) if retencion.isdigit() else None
    ventana = (directorio / "ventana_dias").read_text(encoding="utf-8").strip()
    calendarios_base = [json.loads(r["contenido"]) for r in registradas
                        if r["bloque"] == R.BLOQUE_CALENDARIO_DATOS]

    if doc is None:
        print(f"ROJO  el release no trae config/entradas/reglamento.json (juzgado: {sujeto})")
        return 1
    def juzga(funcion, *args):
        try:
            return funcion(*args)
        except Exception as exc:  # noqa: BLE001 - un brazo que no se puede juzgar condena
            return [f"no se pudo juzgar: {type(exc).__name__}: {exc}"]

    resultado = {
        "a": juzga(brazo_a, R, doc, codigo, registradas, usados),
        "b": juzga(brazo_b, disparadores),
        "e": juzga(brazo_e, vivos, abiertos),
        "f": juzga(brazo_f, R, doc, filas, ahora, retencion_dias, calendarios_base),
    }
    try:
        c, d = brazos_cd(F, filas)
    except Exception as exc:  # noqa: BLE001
        c, d = [f"no se pudo juzgar: {type(exc).__name__}: {exc}"], []
    try:
        a_suyo, d_suyo = por_version(R, doc, combos, vivos, filas)
    except Exception as exc:  # noqa: BLE001 - lo que no se puede juzgar condena
        a_suyo, d_suyo = [f"no se pudo juzgar cada fila con su version: {type(exc).__name__}: {exc}"], []
    sin_bls = juzga(bls_sin_cubrir, R, doc, ahora, bls_guardado(sujeto))
    hay = len(filas)
    resultado["a"] = resultado["a"] + a_suyo
    resultado["c"], resultado["d"] = c, d + d_suyo
    rojos = [k for k in "abcdef" if resultado[k]]
    nombres = {"a": "reglamento", "b": "append-only", "c": "foto", "d": "futuro",
               "e": "uno_vivo", "f": "calendario"}
    if rojos:
        primero = rojos[0]
        print(f"ROJO  K105 {primero} ({nombres[primero]}): {resultado[primero][0]} "
              f"(juzgado: {sujeto})")
    elif sin_velas:
        print(f"NO MEDIDO: K105 no pudo comparar las velas de las fotos con las asentadas: la consulta no contesto "
              f"(juzgado: {sujeto})")
    elif sin_bls:
        print(f"NO MEDIDO: K105 f (calendario): {sin_bls[0]} (juzgado: {sujeto})")
    elif hay == 0:
        print(f"NO MEDIDO: a b e f VERDE; c d sin DISPARADOS ni SOMBRAS en {ventana} dias "
              f"(juzgado: {sujeto})")
    else:
        print(f"VERDE {hay} DISPARADOS y SOMBRAS con su foto, reglamento registrado = release, "
              f"cada fila con las huellas y el tope de su version, append-only por catalogo, "
              f"calendario cubierto (juzgado: {sujeto})")
    for k in "abcdef":
        falta = sin_bls if k == "f" else []
        estado = "ROJO" if resultado[k] else (
            "NO MEDIDO" if falta or (k in "cd" and hay == 0) else "VERDE")
        print(f"  {k} {nombres[k]:12s} {estado} · {len(resultado[k])} fallo(s)"
              + (f" · {resultado[k][0]}" if resultado[k] else ""))
        for e in resultado[k][1:4] + falta:
            print(f"      {e}")
    print("  dato  velas de la foto comparadas con las asentadas: "
          + ("SIN MEDIR, la consulta no contesto" if sin_velas else f"{velas['comparadas']}, difieren: {velas['difieren']}"))
    print(f"  dato  {hay} DISPARADOS y SOMBRAS en {ventana} dias; {len(vivos)} DISPARADOS en el "
          f"registro; {len(abiertos)} VIGILANDO abiertos; {len(registradas)} filas de reglamento")
    por_v: dict[str, int] = {}
    for combo in combos:
        por_v[combo["version"]] = por_v.get(combo["version"], 0) + int(combo["n"])
    print(f"  dato  filas del registro por version, cada una juzgada con lo suyo: "
          f"{', '.join(f'{v} {n}' for v, n in sorted(por_v.items())) or 'ninguna'}; el release "
          f"corre {', '.join(v['version'] for v in R.versiones_en_curso(doc))}")
    if rojos:
        return 1
    return 2 if hay == 0 or sin_bls or sin_velas else 0


if __name__ == "__main__":
    raise SystemExit(main())
