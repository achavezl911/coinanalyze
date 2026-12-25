"""L17 (plan de arreglos 2026-12-20, linea B; apagon 2026-12-19 punto 5 + Z5-25): el vigia de 143 mira las unidades de 143
que protege (unidad_fallo:<u>, unidad_vieja:<u>) y una tabla nocturna perdida no da por resuelta copia_vieja.
Nucleo puro con reloj plantado y respuestas de systemctl falsas (texto con la forma medida de `systemctl show
--timestamp=unix` en systemd 257); el borde, con una orden systemctl falsa (sh) y el python del sistema.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143_l17", ROOT / "tools/vigia143.py")
v = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(v)

AHORA = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
TOKEN = "123456:PLANTADO-l17-no-debe-salir"
LIB = "coinalyze-libretas"


# ---- (a) Z5-25: la prueba del hallazgo, tal cual (zona = tmp_path) ----
def test_a_z5_25_sin_tabla_no_se_confirma_que_se_actualizara_la_copia(tmp_path):
    zona = tmp_path
    ahora = datetime(2026, 12, 14, 12, tzinfo=UTC)
    punta = ("a" * 40, ahora - timedelta(days=5))
    ultima = (zona / "tabla", {"fin": ahora, "cab": {"rc": "0", "head": "b" * 40}})
    anteriores, _ = v.verify_noche(ahora, ultima, punta=punta)
    assert "copia_vieja" in anteriores
    actuales, inciertos = v.verify_noche(ahora + timedelta(minutes=5), None, punta=punta)
    _, resueltos = v.transicion(anteriores, actuales, frozenset(inciertos))
    assert "copia_vieja" not in resueltos


def test_a_z5_25_las_tres_salidas_sin_tabla_dejan_copia_vieja_sin_juzgar(tmp_path, monkeypatch, capsys):
    ahora = datetime(2026, 12, 14, 12, tzinfo=UTC)
    punta = ("a" * 40, ahora - timedelta(days=5))
    for existe in (False, True):  # sin directorio / sin ninguna tabla terminada
        p, sj = v.verify_noche(ahora, None, existe, punta)
        assert p == {} and set(sj) == {"verify_noche", "copia_vieja"} and "sin tabla de verify" in sj["copia_vieja"]
    # la tercera (Z5-25, «linea 418»): la lectura de la noche revienta en main
    def revienta(*_a):
        raise OSError("plantado")
    monkeypatch.setattr(v, "lee_noche", revienta)
    estado = tmp_path / "estado.json"
    estado.write_text(json.dumps({"notificados": {"copia_vieja": "copia_vieja: plantada"}}))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    assert v.main(["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(estado),
                   "--copia-fuera", str(tmp_path / "no.tsv"), "--repo", str(tmp_path / "no-repo"),
                   "--unidades", str(tmp_path / "no-hay-foto")], ahora, {}) == 0
    out = capsys.readouterr().out
    assert "SIN_JUZGAR copia_vieja: no puedo leer" in out and "0 resuelto(s)" in out and "resuelto\n" not in out


# ---- respuestas falsas de systemctl ----
def _m(t: datetime | None) -> str:
    return "" if t is None else f"@{int(t.timestamp())}"


def _srv(estado="inactive", result="success", fin=None, inicio=None, carga="loaded", activo=None) -> dict:
    return {"LoadState": carga, "ActiveState": estado, "Result": result, "InactiveEnterTimestamp": _m(fin),
            "InactiveExitTimestamp": _m(inicio), "ActiveEnterTimestamp": _m(activo)}


def _tim(desde: datetime | None = AHORA - timedelta(days=30), estado="active", carga="loaded") -> dict:
    return {"LoadState": carga, "ActiveState": estado, "Result": "success", "InactiveEnterTimestamp": "",
            "InactiveExitTimestamp": _m(desde), "ActiveEnterTimestamp": _m(desde)}


def respuesta(ahora: datetime = AHORA, **por_unidad) -> str:
    """El texto de `systemctl show --timestamp=unix -p <PROPS> <las 12>`: por omision, cada unidad acabo bien hace un
    minuto y su timer lleva 30 d activo. por_unidad: {"coinalyze_libretas": (srv, tim) o srv}. Las propiedades en un
    orden distinto del pedido, como las da systemd 257."""
    bloques = []
    for u in v.UNIDADES:
        dado = por_unidad.get(u.replace("-", "_"))
        srv, tim = dado if isinstance(dado, tuple) else (dado, None)
        srv = srv or _srv(fin=ahora - timedelta(minutes=1), inicio=ahora - timedelta(minutes=1, seconds=3))
        tim = tim or _tim()
        for nombre, p in ((f"{u}.service", srv), (f"{u}.timer", tim)):
            lineas = [f"{k}={val}" for k, val in sorted(p.items())] + [f"Id={nombre}", "ExecMainStatus=0"]
            bloques.append("\n".join(lineas[::-1]))
    return "\n\n".join(bloques) + "\n"


def juzga(ahora, texto_o_motivo, memoria=None):
    vista = v.parsea_show(texto_o_motivo) if "\n" in texto_o_motivo else texto_o_motivo
    return v.unidades(ahora, vista, memoria or {})


class Pasadas:
    """Lo que main hace entre pasadas, solo con las claves de unidades: estado (notificados + memoria) y avisos."""

    def __init__(self):
        self.notificados, self.memoria, self.avisos, self.resueltos = {}, {}, [], []

    def pasa(self, ahora, texto):
        p, sj, mem = juzga(ahora, texto, self.memoria)
        nuevos, resueltos = v.transicion(self.notificados, p, frozenset(sj))
        self.avisos += [(ahora, k) for k in nuevos]
        self.resueltos += [(ahora, k) for k in resueltos]
        self.notificados = {**{k: t for k, t in self.notificados.items() if k not in resueltos}, **nuevos}
        self.memoria = json.loads(json.dumps(v.memoria_json(mem)))  # como lo guarda estado.json
        return p, sj


def test_respuesta_por_omision_nada_y_sin_juzgar_vacio():
    p, sj, mem = juzga(AHORA, respuesta())
    assert (p, sj) == ({}, {}) and set(mem) == set(v.UNIDADES)
    assert all(m["exito"] == AHORA - timedelta(minutes=1) for m in mem.values())


# ---- (b) unidad_fallo: 9 min nada, 11 min un aviso, sigue igual sin segundo, vuelve a bien: un resuelto ----
def test_b_fallo_9_min_nada_11_un_aviso_sin_repetir_y_un_resuelto():
    fk = f"unidad_fallo:{LIB}"
    falla = AHORA  # entro en failed a las 00:00:00
    s = Pasadas()
    s.pasa(AHORA - timedelta(minutes=1), respuesta(coinalyze_libretas=_srv(fin=AHORA - timedelta(minutes=2))))
    p, _ = s.pasa(AHORA + timedelta(minutes=9), respuesta(coinalyze_libretas=_srv("failed", "exit-code", falla, falla)))
    assert fk not in p and s.avisos == []
    # la corrida de las 00:10 tambien fallo: systemd solo da ESA (00:10), el vigia recuerda la racha desde 00:00
    otra = AHORA + timedelta(minutes=10)
    p, _ = s.pasa(AHORA + timedelta(minutes=11), respuesta(coinalyze_libretas=_srv("failed", "exit-code", otra, otra)))
    assert fk in p and "falla desde 2026-12-18T00:00:00Z (11 min; tope 10 min)" in p[fk]
    assert "Result=exit-code" in p[fk] and [k for _, k in s.avisos].count(fk) == 1
    # pasada siguiente: en curso (systemd ya dice Result=success) y otra en failed: ningun aviso mas, ningun resuelto
    curso = AHORA + timedelta(minutes=15)
    s.pasa(curso + timedelta(seconds=1), respuesta(coinalyze_libretas=_srv("activating", "success", otra, curso)))
    s.pasa(AHORA + timedelta(minutes=21), respuesta(coinalyze_libretas=_srv("failed", "exit-code", curso, curso)))
    assert [k for _, k in s.avisos].count(fk) == 1 and s.resueltos == []
    # vuelve a acabar bien: un resuelto, una vez
    bien = AHORA + timedelta(minutes=25, seconds=3)
    s.pasa(AHORA + timedelta(minutes=26), respuesta(coinalyze_libretas=_srv(fin=bien, inicio=bien)))
    s.pasa(AHORA + timedelta(minutes=31), respuesta(coinalyze_libretas=_srv(fin=bien, inicio=bien)))
    assert [k for _, k in s.resueltos].count(fk) == 1 and "fallo_desde" not in s.memoria[LIB]
    # inactive con Result distinto de success (sin failed) tambien es fallo
    p, _, _ = juzga(AHORA, respuesta(coinalyze_k01b=_srv("inactive", "timeout", AHORA - timedelta(minutes=11))))
    assert "unidad_fallo:coinalyze-k01b" in p


# ---- (c) nunca corrio: con el timer pasado de su periodo, unidad_vieja; antes, nada ----
def test_c_nunca_corrio_con_su_timer_vencido_y_sin_vencer():
    vk = "unidad_vieja:coinalyze-k01b"
    periodo, margen, _ = v.UNIDADES["coinalyze-k01b"]
    nunca = _srv()  # inactive, success y sin ninguna marca: no corrio desde el arranque
    for hace, sale in ((periodo + margen + timedelta(seconds=1), True), (periodo + margen, False),
                       (periodo - timedelta(seconds=1), False)):
        p, sj, _ = juzga(AHORA, respuesta(coinalyze_k01b=(nunca, _tim(AHORA - hace))))
        assert (vk in p) is sale and vk not in sj and "unidad_fallo:coinalyze-k01b" not in p
    p, _, _ = juzga(AHORA, respuesta(coinalyze_k01b=(nunca, _tim(AHORA - timedelta(days=8)))))
    assert p[vk].startswith(f"{vk}: coinalyze-k01b nunca corrio desde que coinalyze-k01b.timer arranco")
    # el vigia la recuerda buena (antes de un reinicio de 143): manda la memoria, no el timer
    mem = {"coinalyze-k01b": {"exito": f"{AHORA - timedelta(days=3):%Y-%m-%dT%H:%M:%SZ}"}}
    assert juzga(AHORA, respuesta(coinalyze_k01b=(nunca, _tim(AHORA - timedelta(days=8)))), mem)[0] == {}
    # timer inactivo o unidad sin cargar: al momento
    p, _, _ = juzga(AHORA, respuesta(coinalyze_k01b=(nunca, _tim(None, "inactive"))))
    assert "coinalyze-k01b.timer no esta activo" in p[vk]
    p, sj, _ = juzga(AHORA, respuesta(coinalyze_k01b=_srv(carga="not-found")))
    assert "LoadState=not-found" in p[vk] and "unidad_fallo:coinalyze-k01b" in sj


# ---- (d) el borde: 2 x periodo + margen - 1 s nada, + 1 s unidad_vieja (el tope justo no salta) ----
@pytest.mark.parametrize("u", list(v.UNIDADES))
def test_d_borde_de_unidad_vieja(u):
    periodo, margen, _ = v.UNIDADES[u]
    tope, vk = 2 * periodo + margen, f"unidad_vieja:{u}"
    for delta, sale in ((-1, False), (0, False), (1, True)):
        fin = AHORA - tope - timedelta(seconds=delta)
        p, sj, _ = juzga(AHORA, respuesta(**{u.replace("-", "_"): _srv(fin=fin, inicio=fin)}))
        assert (vk in p) is sale and sj == {}, (u, delta)
    # con una corrida fallida encima (la ultima buena, de la memoria) cuenta igual
    fin = AHORA - tope - timedelta(seconds=1)
    mem = {u: {"exito": f"{fin:%Y-%m-%dT%H:%M:%SZ}"}}
    f = AHORA - timedelta(minutes=1)
    assert vk in juzga(AHORA, respuesta(**{u.replace("-", "_"): _srv("failed", "exit-code", f, f)}), mem)[0]


def test_d_topes_por_unidad():
    topes = {u: 2 * p + m for u, (p, m, _) in v.UNIDADES.items()}
    assert topes == {"coinalyze-libretas": timedelta(minutes=15, seconds=30),
                     "coinalyze-copia-fuera": timedelta(hours=27, minutes=1),
                     "coinalyze-diario-cuarto": timedelta(minutes=41),
                     "coinalyze-diario-dia": timedelta(hours=48, minutes=16),
                     "coinalyze-k01b": timedelta(days=14, hours=12, minutes=1),
                     "coinalyze-verify-noche": timedelta(hours=50, minutes=46),
                     "coin-copia-dato": timedelta(hours=49, minutes=1), "coin-liq-evento": timedelta(hours=49, minutes=1)}


def test_d_sin_ninguna_buena_conocida_y_solo_fallos():
    """La memoria no sabe de ninguna buena y la ultima fallo: la buena acabo ANTES de la primera fallida vista."""
    vk = f"unidad_vieja:{LIB}"
    f = AHORA - timedelta(minutes=2)
    p, sj, _ = juzga(AHORA, respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f)))
    assert vk not in p and "no se puede fechar" in sj[vk]  # ni problema ni resuelto
    # L17-R3: con la pasada de hace 7 min tambien vista; sin ella habria corridas sin ver y el texto lo diria
    mem = {LIB: {"fallo_desde": f"{AHORA - timedelta(minutes=16):%Y-%m-%dT%H:%M:%SZ}",
                 "visto": f"{AHORA - timedelta(minutes=7):%Y-%m-%dT%H:%M:%SZ}"}}
    p, sj, _ = juzga(AHORA, respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f)), mem)
    assert "ninguna pasada buena de coinalyze-libretas desde antes de 2026-12-17T23:44:00Z" in p[vk] and vk not in sj
    # una corrida colgada (en curso desde hace mas del tope) tambien
    c = AHORA - timedelta(minutes=16)
    assert vk in juzga(AHORA, respuesta(coinalyze_libretas=_srv("activating", "success", None, c)))[0]


# ---- (e) foto ausente, cortada o ilegible: sin_juzgar, y lo avisado no se resuelve ----
def _avisado() -> dict:
    return {f"unidad_fallo:{LIB}": "unidad_fallo:coinalyze-libretas: plantado",
            f"unidad_vieja:{LIB}": "unidad_vieja:coinalyze-libretas: plantado"}


def _sin(prop: str) -> str:
    """La respuesta por omision con el bloque de libretas.service sin la propiedad prop."""
    return "\n\n".join("\n".join(x for x in b.splitlines() if not x.startswith(prop + "="))
                       if f"Id={LIB}.service" in b else b for b in respuesta().split("\n\n"))


ILEGIBLES = {
    "marca no unix": respuesta().replace(f"InactiveEnterTimestamp=@{int((AHORA - timedelta(minutes=1)).timestamp())}",
                                         "InactiveEnterTimestamp=Thu 2026-12-17 23:59:00 UTC"),
    "sin bloque": "\n\n".join(b for b in respuesta().split("\n\n") if f"Id={LIB}.service" not in b),
    "propiedad que falta": _sin("Result"),
    "estado raro": respuesta(coinalyze_libretas=_srv("inventado")),
    "failed sin marca": respuesta(coinalyze_libretas=_srv("failed", "exit-code")),
}


@pytest.mark.parametrize("caso", list(ILEGIBLES))
def test_e_respuesta_ilegible_sin_juzgar_y_no_resuelve(caso):
    p, sj, mem = juzga(AHORA, ILEGIBLES[caso], {LIB: {"fallo_desde": "2026-12-17T23:00:00Z"}})
    assert {f"unidad_fallo:{LIB}", f"unidad_vieja:{LIB}"} <= set(sj), (caso, sj)
    assert not any(k.endswith(LIB) for k in p) and mem[LIB] == {"fallo_desde": AHORA - timedelta(hours=1)}
    assert v.transicion(_avisado(), p, frozenset(sj)) == ({}, [])


def _foto(tmp_path: Path, datos: bytes | str, ahora: datetime, nombre: str = "unidades.show") -> Path:
    """La foto del ExecStartPre de root (L17-R1), con su mtime = ahora - 5 s (de esta pasada)."""
    f = tmp_path / nombre
    f.write_bytes(datos.encode() if isinstance(datos, str) else datos)
    os.utime(f, ((ahora - timedelta(seconds=5)).timestamp(),) * 2)
    return f


# L17-R1: el vigia ya no corre systemctl; lo que antes salia de un systemctl roto (rc 1 sin bus, colgado, basura, no
# UTF-8) ahora llega como la foto que el paso de root deja: vacia, cortada por el tope, sin bloques o no UTF-8
@pytest.mark.parametrize("caso,datos,dice", [
    ("rc 1 sin bus", b"", "la foto de unidades esta vacia (el paso de root no la escribio: journalctl -u "
                          "coinalyze-vigia143)"),
    ("colgado", respuesta().encode()[:900], "la foto de unidades esta cortada (no acaba en salto de linea)"),
    ("basura", b"hola\n", "la foto de unidades esta incompleta: sin coinalyze-libretas.service o sin alguna de sus "
                           "propiedades (16 de 16)"),
    ("no utf-8", b"Id=coinalyze-libretas.service\n\377\376\n", "la foto de unidades no es UTF-8"),
])
def test_e_borde_foto_rota(tmp_path, caso, datos, dice):
    vista = v.foto(AHORA, v.lee_foto(_foto(tmp_path, datos, AHORA)))
    assert vista == dice, caso
    p, sj, _ = v.unidades(AHORA, vista, {})
    assert p == {} and len(sj) == 2 * len(v.UNIDADES) and set(sj.values()) == {dice}
    assert v.transicion(_avisado(), p, frozenset(sj)) == ({}, [])


def test_e_foto_que_no_existe_y_main_no_resuelve(tmp_path, capsys):
    assert v.lee_foto(tmp_path / "no-hay").startswith(f"no hay foto de unidades en {tmp_path / 'no-hay'}")
    estado = tmp_path / "estado.json"
    estado.write_text(json.dumps({"notificados": _avisado(), "unidades": {LIB: {"fallo_desde": "2026-12-17T23:00:00Z"}}}))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    assert v.main(["--seco", "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(estado), "--copia-fuera",
                   str(tmp_path / "no.tsv"), "--repo", str(tmp_path / "no-repo"), "--unidades", str(tmp_path / "no-hay"),
                   "--noche", str(tmp_path / "nn"), "--noche-root", str(tmp_path / "ni")],
                  AHORA, {}) == 0
    out = capsys.readouterr().out
    assert f"SIN_JUZGAR unidad_fallo:{LIB}: no hay foto de unidades" in out and "0 resuelto(s)" in out


# ---- (f) K49 del 12-18: libretas en failed desde las 00:00Z, pasadas cada 5 min ----
def _libretas_a_las(t: datetime, desfase: int) -> tuple[dict, datetime]:
    """libretas corre en cada :0/5 + desfase s y tarda 3 s; hasta las 00:00Z acaba bien, desde ahi falla. La vista es la
    foto del paso de root: si la corrida acaba de arrancar, espera a que acabe (test_vigia143_foto.py).
    -> (bloque de libretas.service, fin de la corrida que se ve)."""
    d = timedelta(seconds=desfase)
    s = (t - d).replace(second=0, microsecond=0) - timedelta(minutes=(t - d).minute % 5) + d
    fin = s + timedelta(seconds=3)
    return (_srv("failed", "exit-code", fin, s) if s >= AHORA else _srv(fin=fin, inicio=s)), fin


# a_la_vez: los dos timers son *:0/5 con AccuracySec=30s y systemd los pone en el MISMO punto de la ventana (desfase
# del vigia = desfase de libretas); aparte: libretas en punto (:00) y el vigia d s despues
@pytest.mark.parametrize("modo,desfase", [("a_la_vez", 0), ("a_la_vez", 29), ("aparte", 0), ("aparte", 3),
                                          ("aparte", 4), ("aparte", 20), ("aparte", 29)])
def test_f_k49_el_aviso_sale_en_la_primera_pasada_tras_las_0010_y_nunca_despues_de_las_0015(modo, desfase):
    s = Pasadas()
    fk, primero, primer_fallo = f"unidad_fallo:{LIB}", None, None
    pasadas = [AHORA + timedelta(minutes=5 * k, seconds=desfase) for k in range(-6, 13)]  # 23:30Z .. 01:00Z
    for t in pasadas:
        srv, fin = _libretas_a_las(t, desfase if modo == "a_la_vez" else 0)
        if srv["ActiveState"] == "failed":
            primer_fallo = primer_fallo or fin
        s.pasa(t, respuesta(t, coinalyze_libretas=srv))
        primero = primero or next((a for a, c in s.avisos if c == fk), None)
    esperada = next(t for t in pasadas if primer_fallo and t - primer_fallo > timedelta(minutes=10))
    assert primero == esperada, (modo, desfase, primero)
    # la primera pasada tras las 00:10Z con mas de 10 min en failed; nunca despues de la de las 00:15 (+ AccuracySec)
    assert AHORA + timedelta(minutes=10) < primero <= AHORA + timedelta(minutes=15, seconds=29)
    assert [c for _, c in s.avisos].count(fk) == 1 and s.resueltos == []
    vieja = [a for a, c in s.avisos if c == f"unidad_vieja:{LIB}"]  # ultima buena 23:55:0x + 15 min 30 s
    assert len(vieja) == 1 and vieja[0] <= AHORA + timedelta(minutes=15, seconds=29)


def test_f_la_foto_tras_la_espera_y_la_que_se_rindio(tmp_path):
    """L17-R1: la espera a la corrida de libretas que acaba de arrancar la hace el paso de root
    (tests/test_vigia143_foto.py, test_paso_root_espera...): su foto ya trae el failed. Si se rindio (libretas sigue en
    curso tras 24 s), la foto la trae activating con Result=success: manda la memoria, ni aviso nuevo ni resuelto."""
    ahora = datetime.now(UTC).replace(microsecond=0)
    fallo = respuesta(ahora, coinalyze_libretas=_srv("failed", "exit-code", ahora, ahora))
    vista = v.foto(ahora, v.lee_foto(_foto(tmp_path, fallo, ahora)))
    assert vista[f"{LIB}.service"]["ActiveState"] == "failed"
    curso = respuesta(ahora, coinalyze_libretas=_srv("activating", "success", ahora - timedelta(minutes=5), ahora))
    vista = v.foto(ahora, v.lee_foto(_foto(tmp_path, curso, ahora)))
    mem = {LIB: {"fallo_desde": f"{ahora - timedelta(minutes=20):%Y-%m-%dT%H:%M:%SZ}"}}
    p, sj, nueva = v.unidades(ahora, vista, mem)
    assert f"unidad_fallo:{LIB}" in p and nueva[LIB]["fallo_desde"] == ahora - timedelta(minutes=20)
    assert v.transicion(_avisado(), p, frozenset(sj)) == ({}, [])  # (la vieja tambien sale: 20 min sin una buena)


# ---- D1: una sola lista, cotejada con instala.sh y con los timers y servicios del repo ----
def _calendario(lineas: list[str]) -> timedelta:
    """Periodo de los OnCalendar de estos timers: '*:0/N', '*-*-* *:00/N:SS', '*-*-* HH:MM:SS' (uno o varios: el
    hueco mayor) y '<Dia> *-*-* HH:MM:SS' (semanal)."""
    exprs = [x.split("=", 1)[1].removesuffix(" UTC") for x in lineas]
    if all(re.fullmatch(r"\*:0/\d+", e) for e in exprs) and len(exprs) == 1:
        return timedelta(minutes=int(exprs[0].split("/")[1]))
    if len(exprs) == 1 and (m := re.fullmatch(r"\*-\*-\* \*:00/(\d+):\d\d", exprs[0])):
        return timedelta(minutes=int(m[1]))
    if len(exprs) == 1 and re.fullmatch(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \*-\*-\* \d\d:\d\d:\d\d", exprs[0]):
        return timedelta(days=7)
    horas = sorted(timedelta(hours=int(e[6:8]), minutes=int(e[9:11])) for e in exprs
                   if re.fullmatch(r"\*-\*-\* \d\d:\d\d:\d\d", e))
    assert len(horas) == len(exprs), exprs
    return max(b - a for a, b in zip(horas, horas[1:] + [horas[0] + timedelta(days=1)], strict=True))


def _segundos(x: str) -> timedelta:
    n = {"h": 3600, "min": 60, "s": 1}
    return timedelta(seconds=sum(int(a) * n[b] for a, b in re.findall(r"(\d+)(h|min|s)", x)))


def test_d1_la_lista_es_la_de_instala_sh_y_sus_periodos_y_margenes_salen_de_los_ficheros():
    instala = (ROOT / "deploy/143/instala.sh").read_text(encoding="utf-8")
    units = re.search(r"^UNITS=\((.*?)\)", instala, re.M | re.S)[1].split()
    servicios = {u.removesuffix(".service") for u in units if u.endswith(".service")}
    # L17-R2: menos las que instala.sh instala pero APAGA (disable --now): hoy solo el informe semanal. Al quitar su
    # disable para encenderlo, esta prueba obliga a devolverlo a UNIDADES (y el pin D4, a la linea de root)
    apagadas = {x.removesuffix(".timer") for linea in re.findall(r"^systemctl disable --now (.+)$", instala, re.M)
                for x in linea.split()}
    assert apagadas == {"coinalyze-bot-semanal"}
    assert set(v.UNIDADES) == servicios - {"coinalyze-vigia143"} - apagadas and len(v.UNIDADES) == 8
    encendidas = set(re.search(r"^systemctl enable --now ((?:.*\\\n)*.*)$", instala, re.M)[1].replace("\\\n", " ").split())
    assert encendidas == {f"{u}.timer" for u in [*v.UNIDADES, "coinalyze-vigia143"]}
    medido = {"coin-copia-dato": timedelta(hours=1), "coin-liq-evento": timedelta(hours=1)}  # CER-2: sin tope y con segundos de trabajo
    for u, (periodo, margen, fuente) in v.UNIDADES.items():
        fichero, linea = fuente.rsplit(":", 1)
        texto = (ROOT / fichero).read_text(encoding="utf-8").splitlines()
        assert texto[int(linea) - 1].startswith("OnCalendar="), fuente
        # el timer que instala.sh instala: deploy/143 primero, si no deploy/systemd (instala.sh, paso 2)
        tim = ROOT / "deploy/143" / f"{u}.timer"
        assert fichero == str((tim if tim.exists() else ROOT / "deploy/systemd" / f"{u}.timer").relative_to(ROOT))
        assert _calendario([x for x in texto if x.startswith("OnCalendar=")]) == periodo, u
        srv = ROOT / "deploy/143" / f"{u}.service"
        srv = srv if srv.exists() else ROOT / "deploy/systemd" / f"{u}.service"
        tope = [x for x in srv.read_text(encoding="utf-8").splitlines() if x.startswith("TimeoutStartSec=")]
        acc = [x for x in texto if x.startswith("AccuracySec=")]
        precision = _segundos(acc[0]) if acc else timedelta(minutes=1)
        assert not (tope and u in medido), u
        assert margen == (_segundos(tope[0]) if tope else medido.get(u, periodo)) + precision, u


# ---- L17-R2: el informe semanal esta APAGADO (orden del dueno 2026-12-21): ni se mira ni avisa ----
SEM = "coinalyze-bot-semanal"


def _semanal_caido(ahora: datetime) -> str:
    """Los dos bloques de coinalyze-bot-semanal como los dejo 143 el 2026-12-21: el .service en failed (prodsql rc=3,
    12:00:50Z) y el .timer apagado (disable --now: inactive, sin marcas)."""
    caida = ahora - timedelta(hours=8)
    srv = _srv("failed", "exit-code", caida, caida - timedelta(seconds=50))
    tim = _tim(None, estado="inactive")
    return "\n".join("\n".join([f"Id={n}", *(f"{k}={val}" for k, val in p.items())]) + "\n"
                     for n, p in ((f"{SEM}.service", srv), (f"{SEM}.timer", tim)))


def test_l17r2_el_semanal_no_esta_en_la_lista_ni_en_la_foto():
    assert SEM not in v.UNIDADES and not [n for n in v.NOMBRES if SEM in n]


def test_l17r2_una_foto_con_el_semanal_en_failed_y_su_timer_apagado_no_da_nada(tmp_path):
    """Una foto (de una linea de root vieja, p. ej.) que trae el semanal caido y apagado: ni problema ni sin_juzgar ni
    memoria de el; las otras 6 unidades se juzgan igual."""
    texto = respuesta() + "\n" + _semanal_caido(AHORA)
    vista = v.foto(AHORA, v.lee_foto(_foto(tmp_path, texto, AHORA)))
    assert isinstance(vista, dict) and vista[f"{SEM}.service"]["ActiveState"] == "failed"
    p, sj, mem = v.unidades(AHORA, vista, {SEM: {"exito": "2026-12-14T12:03:00Z"}})
    assert (p, sj) == ({}, {}) and set(mem) == set(v.UNIDADES) and SEM not in mem
    # con libretas caida tambien: solo libretas
    texto = respuesta(coinalyze_libretas=_srv("failed", "exit-code", AHORA - timedelta(minutes=12),
                                              AHORA - timedelta(minutes=12))) + "\n" + _semanal_caido(AHORA)
    p, sj, _ = v.unidades(AHORA, v.foto(AHORA, v.lee_foto(_foto(tmp_path, texto, AHORA, "otra.show"))), {})
    assert set(p) == {f"unidad_fallo:{LIB}"} and not [k for k in (*p, *sj) if SEM in k]


def test_l17r2_seco_con_el_semanal_caido_en_la_foto_no_lo_nombra(tmp_path):
    ahora = datetime.now(UTC).replace(microsecond=0)
    sc = _foto(tmp_path, respuesta(ahora) + "\n" + _semanal_caido(ahora), ahora)
    (tmp_path / "serie.jsonl").write_bytes(b"")
    r = subprocess.run(["/usr/bin/python3", "-I", str(ROOT / "tools/vigia143.py"), "--seco",
                        "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                        "--copia-fuera", str(tmp_path / "no.tsv"), "--noche", str(tmp_path / "no-noche"),
                        "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "no-repo"), "--unidades", str(sc)],
                       capture_output=True, text=True, timeout=120, check=False, cwd=tmp_path,
                       env={"PATH": "/usr/bin:/bin", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1"})
    assert r.returncode == 0, r.stderr[-2000:]
    assert "vigia143 " in r.stdout and " MAL unidad_" not in r.stdout and "SIN_JUZGAR unidad_" not in r.stdout
    assert SEM not in r.stdout + r.stderr


# ---- (g) el borde entero: el python del sistema, sin venv, con una foto; P21 ----
def test_g_seco_con_el_python_del_sistema_y_sin_token_en_nada(tmp_path):
    ahora = datetime.now(UTC).replace(microsecond=0)
    texto = respuesta(ahora, coinalyze_libretas=_srv("failed", "exit-code", ahora - timedelta(minutes=12),
                                                      ahora - timedelta(minutes=12)))
    sc = _foto(tmp_path, texto, ahora)
    (tmp_path / "serie.jsonl").write_bytes(b"")
    r = subprocess.run(["/usr/bin/python3", "-I", str(ROOT / "tools/vigia143.py"), "--seco",
                        "--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"),
                        "--copia-fuera", str(tmp_path / "no.tsv"), "--noche", str(tmp_path / "no-noche"),
                        "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "no-repo"), "--unidades", str(sc)],
                       capture_output=True, text=True, timeout=120, check=False, cwd=tmp_path,
                       env={"PATH": "/usr/bin:/bin", "TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1"})
    assert r.returncode == 0, r.stderr[-2000:]
    assert f"MAL unidad_fallo:{LIB}: {LIB}.service falla desde" in r.stdout
    assert re.search(r"\(12 min( \d+ s)?; tope 10 min\)", r.stdout), r.stdout
    assert "SIN_JUZGAR copia_vieja: sin tabla de verify" in r.stdout
    # L17-R1: el argv y el entorno de systemctl son los de la linea de root (tests/test_vigia143_foto.py)
    escrito = [r.stdout, r.stderr]
    assert sum(x.count(TOKEN) + x.count(TOKEN.split(":")[1]) for x in escrito) == 0
    assert not (tmp_path / "estado.json").exists()


def test_g_main_guarda_la_memoria_y_la_siguiente_pasada_la_usa(tmp_path, capsys):
    """Sin --seco (con un Telegram que falla, no se guarda; con uno local que contesta, si): la racha cruza pasadas."""
    import http.server
    import threading

    class T(http.server.BaseHTTPRequestHandler):
        recibidos: list = []

        def do_POST(self):  # noqa: N802
            T.recibidos.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), T)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        entorno = {"TELEGRAM_BOT_TOKEN": TOKEN, "TELEGRAM_CHAT_ID": "1",
                   "VIGIA143_TELEGRAM": f"http://127.0.0.1:{srv.server_address[1]}"}
        (tmp_path / "serie.jsonl").write_bytes(b"")
        base = ["--serie", str(tmp_path / "serie.jsonl"), "--estado", str(tmp_path / "estado.json"), "--copia-fuera",
                str(tmp_path / "no.tsv"), "--noche", str(tmp_path / "nn"), "--noche-root", str(tmp_path / "ni"),
                "--repo", str(tmp_path / "no-repo"), "--unidades", str(tmp_path / "unidades.show")]
        for minuto, srv_lib in ((0, _srv("failed", "exit-code", AHORA, AHORA)),
                                (11, _srv("failed", "exit-code", AHORA + timedelta(minutes=10),
                                          AHORA + timedelta(minutes=10))),
                                (16, _srv(fin=AHORA + timedelta(minutes=15, seconds=3), inicio=AHORA + timedelta(minutes=15)))):
            t = AHORA + timedelta(minutes=minuto)
            _foto(tmp_path, respuesta(t, coinalyze_libretas=srv_lib), t)
            assert v.main(base, t, entorno) == 0
        textos = [x["text"] for x in T.recibidos]
        fk = f"unidad_fallo:{LIB}"
        assert sum(fk in x and "ALERTA" in x for x in textos) == 1 and sum(fk in x and "resuelto" in x for x in textos) == 1
        e = json.loads((tmp_path / "estado.json").read_text())
        assert e["unidades"][LIB] == {"exito": "2026-12-18T00:15:03Z"} and fk not in e["notificados"]
        assert TOKEN not in (tmp_path / "estado.json").read_text() and TOKEN not in capsys.readouterr().out
    finally:
        srv.shutdown()
