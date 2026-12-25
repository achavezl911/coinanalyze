"""L17-R3 · el vigia de 143 deja de salir a la vez que coinalyze-libretas (medido en 143: 828 pares, mediana 2 ms) y no
juzga unidad_vieja sobre una corrida en curso. Aqui: (1) su linea de timer frente a las de las demas unidades de 143, y
(2) el nucleo con corridas simuladas de libretas (duraciones medidas y averias) a lo largo de horas."""

from __future__ import annotations

import functools
import importlib.util
import re
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143_l17_pruebas_r3", ROOT / "tests/test_vigia143_unidades.py")
l17 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(l17)
v, LIB, AHORA, _srv, respuesta, juzga = l17.v, l17.LIB, l17.AHORA, l17._srv, l17.respuesta, l17.juzga
VK, FK = f"unidad_vieja:{LIB}", f"unidad_fallo:{LIB}"
S, MIN = timedelta(seconds=1), timedelta(minutes=1)
TOPE = 2 * v.UNIDADES[LIB][0] + v.UNIDADES[LIB][1]  # 15 min 30 s
DIA = 86400


# ---- 1 · los timers de 143 ----
def _timer(u: str) -> Path:
    f = ROOT / "deploy/143" / f"{u}.timer"
    return f if f.exists() else ROOT / "deploy/systemd" / f"{u}.timer"


def _instantes(expr: str) -> set[int]:
    """Segundos del dia (UTC) de un OnCalendar de los de 143 (el dia de la semana no cuenta: como si fuera todos)."""
    hora = re.sub(r"^((Mon|Tue|Wed|Thu|Fri|Sat|Sun) )?\*-\*-\* ", "", expr.removesuffix(" UTC"))
    partes = hora.split(":")
    if len(partes) == 2:  # *:0/5
        partes.append("00")
    hs = range(24) if partes[0] == "*" else [int(partes[0])]
    desde, _, paso = partes[1].partition("/")
    ms = range(int(desde), 60, int(paso)) if paso else [int(desde)]
    return {h * 3600 + m * 60 + int(partes[2]) for h in hs for m in ms}


def _ventana(u: str) -> tuple[set[int], int]:
    """-> (instantes nominales, AccuracySec en segundos: systemd arranca en [instante, instante + AccuracySec))."""
    texto = _timer(u).read_text(encoding="utf-8")
    acc = re.findall(r"^AccuracySec=(.*)$", texto, re.M)
    return (set().union(*(_instantes(e) for e in re.findall(r"^OnCalendar=(.*)$", texto, re.M))),
            int(l17._segundos(acc[0]).total_seconds()) if acc else 60)


def test_1_el_vigia_sale_cada_5_min_a_los_2_min_30_s_de_libretas():
    vigia, precision = _ventana("coinalyze-vigia143")
    libretas, holgura = _ventana(LIB)
    assert vigia == {(t + 150) % DIA for t in libretas} and len(vigia) == 288 and precision == 1
    # la corrida mas larga medida (103 s), arrancada al final de su ventana, ya acabo cuando sale el vigia
    assert holgura + 103 < 150


def test_1_ningun_timer_de_143_tiene_un_instante_del_vigia_y_solo_una_ventana_lo_contiene():
    vigia, _ = _ventana("coinalyze-vigia143")
    dentro = {}
    for f in [*sorted((ROOT / "deploy/143").glob("*.timer")), _timer(LIB)]:
        if f.stem == "coinalyze-vigia143":
            continue
        ins, acc = _ventana(f.stem)
        assert not ins & vigia, f.stem
        dentro[f.stem] = sorted({t for t in vigia for i in ins if i <= t < i + acc})
    assert len(dentro) == 9  # CER-2: con coin-copia-dato y coin-liq-evento
    # la de diario-dia es [00:07:00, 00:08:00) y contiene las 00:07:30: por eso AccuracySec=1s en el vigia
    assert {u: d for u, d in dentro.items() if d} == {"coinalyze-diario-dia": [7 * 60 + 30]}


@pytest.mark.skipif(shutil.which("systemd-analyze") is None, reason="sin systemd-analyze")
def test_1_systemd_analyze_calendar_de_la_linea_del_timer():
    expr = re.findall(r"^OnCalendar=(.*)$", _timer("coinalyze-vigia143").read_text(encoding="utf-8"), re.M)
    assert len(expr) == 1
    r = subprocess.run(["systemd-analyze", "calendar", "--base-time=2026-12-22 00:00:00 UTC", "--iterations=13", expr[0]],
                       capture_output=True, text=True, timeout=60, check=False,
                       env={"PATH": "/usr/bin:/bin", "TZ": "UTC", "LC_ALL": "C"})
    assert r.returncode == 0, r.stderr
    horas = re.findall(r"2026-12-22 (\d\d:\d\d:\d\d) UTC", r.stdout)
    assert horas == [f"{(m + 2) // 60:02d}:{(m + 2) % 60:02d}:30" for m in range(0, 65, 5)]


# ---- 2, 3 y 4 · corridas simuladas ----
@functools.cache
def _desfase() -> int:
    """Segundos entre el timer de libretas y el del vigia, de los ficheros (en la base, 0: a la vez)."""
    return min((t - i) % 300 for t in _ventana("coinalyze-vigia143")[0] for i in _ventana(LIB)[0])


class Libretas:
    """libretas arranca en cada AHORA + 5 min x k + retardo (k desde -1); corridas[k + 1] = (segundos que dura, acaba bien);
    None = no arranca. Con una en curso, el timer no arranca otra. La foto es la del paso de root: hasta 12 esperas de
    2 s si esta en curso; en curso, systemd dice Result=success y guarda el fin de la anterior."""

    def __init__(self, corridas: list, retardo: int = 0):
        self.corridas = []
        for k, c in enumerate(corridas):
            inicio = AHORA + 5 * (k - 1) * MIN + retardo * S
            if c is not None and not (self.corridas and self.corridas[-1][1] > inicio):
                self.corridas.append((inicio, inicio + c[0] * S, c[1]))

    def bloque(self, t: datetime) -> dict:
        i = max(k for k, c in enumerate(self.corridas) if c[0] <= t)
        inicio, fin, bien = self.corridas[i]
        if fin > t:
            return _srv("activating", "success", self.corridas[i - 1][1] if i else None, inicio)
        return _srv(fin=fin, inicio=inicio) if bien else _srv("failed", "exit-code", fin, inicio)

    def foto(self, t: datetime) -> tuple[datetime, dict]:
        for _ in range(12):
            if self.bloque(t)["ActiveState"] != "activating":
                break
            t += 2 * S
        return t + S, self.bloque(t)


def _corre(corridas: list, desfase: int | None = None, retardo: int = 0):
    """Una pasada del vigia por corrida, desfase s despues de cada tanda (por omision, el de los ficheros). Con desfase 0
    los dos salen a la vez, con el mismo retardo. -> (Pasadas, [(ahora, problemas, sin_juzgar)])."""
    lib, s, vistas = Libretas(corridas, retardo), l17.Pasadas(), []
    desfase = (_desfase() if desfase is None else desfase) or retardo
    s.textos = {}
    for k in range(len(corridas)):
        ahora, srv = lib.foto(AHORA + 5 * (k - 1) * MIN + desfase * S)
        p, sj = s.pasa(ahora, respuesta(ahora, coinalyze_libretas=srv))
        for q, x in p.items():
            s.textos.setdefault(q, x)
        vistas.append((ahora, p, sj))
    return s, vistas


TRES_HORAS = 36


@pytest.mark.parametrize("retardo", [0, 29])
@pytest.mark.parametrize("duran", [(1,), (24,), (40,), (76,), (103,), (1, 24, 40, 76, 103, 290), (103, 290, 76, 290)])
def test_2_corridas_sanas_tres_horas_ni_un_aviso_ni_un_resuelto(duran, retardo):
    s, vistas = _corre([(duran[k % len(duran)], True) for k in range(TRES_HORAS)], retardo=retardo)
    assert (s.avisos, s.resueltos) == ([], [])
    # las que acaban antes de los 2 min 30 s se ven todas; la de 290 s, en curso, deja unidad_vieja sin juzgar y lo dice
    ciegas = [sj[VK] for _, _, sj in vistas if VK in sj]
    assert len(ciegas) == sum(duran[k % len(duran)] == 290 for k in range(TRES_HORAS))
    assert all(re.fullmatch(rf"{LIB}: pasada en curso desde \S+Z: su resultado aun no se puede ver", x) for x in ciegas)


def test_2_a_la_vez_y_cuatro_corridas_largas_seguidas_no_es_un_aviso():
    """El falso medido en 143, sin el desfase (dos timers a la vez): cuatro pasadas seguidas encuentran a libretas en curso
    y la ultima buena recordada pasa de 15 min 30 s con todas las corridas buenas."""
    s, vistas = _corre([(10, True)] * 3 + [(40, True), (76, True), (103, True), (40, True)] + [(10, True)] * 3, desfase=0)
    assert sum(VK in sj for _, _, sj in vistas) == 4 and (s.avisos, s.resueltos) == ([], [])


def _iso(t: datetime) -> str:
    return f"{t:%Y-%m-%dT%H:%M:%SZ}"


def _en_curso(inicio: datetime, fin: datetime | None, mem: dict):
    return juzga(AHORA, respuesta(coinalyze_libretas=_srv("activating", "success", fin, inicio)),
                 {LIB: {k: _iso(t) for k, t in mem.items()}})


def test_2_bordes_de_la_corrida_en_curso():
    viejo = {"exito": AHORA - TOPE - 5 * MIN}
    for lleva, hace_fin, calla in ((10 * MIN, TOPE, True), (10 * MIN + S, TOPE, False), (10 * MIN, TOPE + S, False),
                                   (10 * MIN - S, TOPE - S, True)):
        p, sj, _ = _en_curso(AHORA - lleva, AHORA - hace_fin, viejo)
        assert (VK in sj, VK in p) == (calla, not calla), (lleva, hace_fin)
        # ni salta ni se resuelve: lo avisado sigue avisado
        assert v.transicion({VK: "plantado"}, p, frozenset(sj)) == ({}, [])
    # la anterior no acabo nunca (ausente: 143 arranco hace un momento): como siempre, manda la memoria
    p, sj, _ = _en_curso(AHORA - S, None, viejo)
    assert VK in p and VK not in sj
    # deactivating tambien es en curso; una sana y reciente en la memoria tampoco se juzga (ni se da por resuelta)
    p, sj, _ = juzga(AHORA, respuesta(coinalyze_libretas=_srv("deactivating", "success", AHORA - 5 * MIN, AHORA - MIN)),
                     {LIB: {"exito": _iso(AHORA - 5 * MIN)}})
    assert p == {} and list(sj) == [VK]


def test_2_diario_dia_que_arranca_con_el_vigia_no_da_nada():
    """La unica ventana de 143 que contiene un instante del vigia (00:07:30)."""
    curso = _srv("activating", "success", AHORA - timedelta(hours=23, minutes=58), AHORA - S)
    p, sj, _ = juzga(AHORA, respuesta(coinalyze_diario_dia=curso),
                     {"coinalyze-diario-dia": {"exito": _iso(AHORA - timedelta(hours=23, minutes=58))}})
    assert p == {} and list(sj) == ["unidad_vieja:coinalyze-diario-dia"]


def test_3_borde_de_dos_topes_sin_ver_un_resultado():
    for hace, salta in ((2 * TOPE - S, False), (2 * TOPE, False), (2 * TOPE + S, True)):
        for mem in ({"exito": AHORA - hace}, {"fallo_desde": AHORA - hace}, {"visto": AHORA - hace},
                    {"exito": AHORA - 9 * TOPE, "fallo_desde": AHORA - 8 * TOPE, "visto": AHORA - hace}):
            p, sj, _ = _en_curso(AHORA - MIN, AHORA - 2 * MIN, mem)
            assert (VK in p, VK in sj) == (salta, not salta), (hace, mem)
    assert p[VK] == (f"{VK}: no se ha podido ver el resultado de ninguna pasada de {LIB} desde {_iso(AHORA - hace)}, hace "
                     f"31 min 1 s (tope 31 min); ahora ActiveState=activating: journalctl -u {LIB}")


@pytest.mark.parametrize("bien", [True, False])
def test_3_corridas_que_nunca_se_ven_acabar_un_aviso_que_dice_solo_eso(bien):
    """290 s cada una (o a la vez y de 40 s): la foto no distingue las buenas de las malas. Salta una vez, en la primera
    pasada a mas de 31 min del ultimo resultado visto, y se resuelve una vez al ver una buena."""
    for dura, desfase, sale in ((290, None, 27 * MIN + 55 * S), (40, 0, 30 * MIN + 25 * S)):
        s, _ = _corre([(3, True)] + [(dura, bien)] * 12 + [(3, True)] * 3, desfase)
        assert s.avisos == [(AHORA + sale, VK)] and [k for _, k in s.resueltos] == [VK], (dura, s.avisos)
        assert s.textos[VK].startswith(f"{VK}: no se ha podido ver el resultado de ninguna pasada de {LIB} desde "
                                       "2026-12-17T23:55:03Z, hace ")
        assert "ultima pasada buena" not in s.textos[VK]


def test_3_sin_ningun_resultado_visto_nunca_tambien_salta():
    """El vigia empieza (estado vacio) y cada pasada la encuentra en curso: cuenta desde la primera que se le escapo."""
    s, vistas = _corre([(290, True)] * 12)
    assert s.avisos == [(AHORA + 32 * MIN + 55 * S, VK)] and s.resueltos == []  # la primera acabo a las 23:59:50Z
    assert "ninguna pasada de coinalyze-libretas desde 2026-12-17T23:59:50Z, hace 33 min 5 s" in s.textos[VK]
    assert all(VK in sj for _, _, sj in vistas[:7])


@pytest.mark.parametrize("dura", [3, 40, 103])
def test_k49_fallos_durante_horas_un_aviso_antes_de_15_min_y_un_resuelto(dura):
    """El fallo real de K49 (3 s cada corrida) y los que duran 40 y 103 s: con el desfase se ven acabar todos."""
    s, _ = _corre([(10, True)] + [(dura, False)] * 36 + [(10, True)] * 3)
    assert [(t, k) for t, k in s.avisos if k == FK] == [(AHORA + 12 * MIN + 31 * S, FK)]
    assert [(t, k) for t, k in s.avisos if k == VK] == [(AHORA + 12 * MIN + 31 * S, VK)]
    assert sorted(s.resueltos) == [(AHORA + 182 * MIN + 31 * S, k) for k in (FK, VK)]
    assert s.textos[FK].startswith(f"{FK}: {LIB}.service falla desde {_iso(AHORA + dura * S)} (")
    assert "; tope 10 min); ahora ActiveState=failed Result=exit-code" in s.textos[FK]
    assert s.textos[VK].startswith(f"{VK}: la ultima pasada buena de {LIB} acabo 2026-12-17T23:55:10Z, hace 17 min 21 s")


def test_corrida_colgada_y_unidad_parada_un_aviso_cada_una():
    # colgada desde las 00:00Z: a los 2 y 7 min 30 s calla; a los 12 min 30 s lleva mas de 10 min y se juzga como siempre
    s, vistas = _corre([(10, True), (10 ** 6, True)] + [None] * 10)
    assert s.avisos == [(AHORA + 12 * MIN + 55 * S, VK)] and s.resueltos == []
    assert [VK in sj for _, _, sj in vistas[:4]] == [False, True, True, False]
    assert s.textos[VK] == (f"{VK}: la ultima pasada buena de {LIB} acabo 2026-12-17T23:55:10Z, hace 17 min 45 s "
                            "(tope 15 min 30 s = 2 x 5 min + 5 min 30 s)")
    # parada (nadie la arranca): la primera pasada a mas de 15 min 30 s de la ultima buena
    s, _ = _corre([(10, True)] + [None] * 10)
    assert s.avisos == [(AHORA + 12 * MIN + 31 * S, VK)] and s.resueltos == []


def test_4_los_textos_dicen_que_hubo_pasadas_sin_ver():
    """Una buena vista, tres sin ver y un fallo visto: ni «la ultima pasada buena» ni «falla desde» a secas."""
    s, vistas = _corre([(10, True), (290, True), (290, True), (290, True), (10, False), (290, False), (290, False),
                        (10, False), (10, False)])
    _, p, _ = vistas[4]
    assert p[VK] == (f"{VK}: la ultima pasada buena de {LIB} que vio este vigia acabo 2026-12-17T23:55:10Z, hace 22 min 21 s "
                     "(tope 15 min 30 s = 2 x 5 min + 5 min 30 s); no vio el resultado de todas las posteriores")
    assert FK not in p
    _, p, _ = vistas[7]
    assert p[FK].startswith(f"{FK}: {LIB}.service falla desde 2026-12-18T00:15:10Z (17 min 21 s; tope 10 min), sin haber "
                            "visto el resultado de todas las pasadas desde entonces; ahora ActiveState=failed")
    assert [k for _, k in s.avisos] == [VK, FK]


def test_4_en_curso_tras_una_que_no_se_vio_acabar():
    """La corrida de ahora lleva mas de 10 min (se juzga) y la anterior acabo sin que nadie viera su resultado."""
    for hace_fin, dice in ((11 * MIN, True), (18 * MIN, False)):  # la vista por ultima vez acabo hace 18 min
        p, sj, m = _en_curso(AHORA - 10 * MIN - S, AHORA - hace_fin, {"exito": AHORA - 18 * MIN})
        assert p[VK].startswith(f"{VK}: la ultima pasada buena de {LIB}{' que vio este vigia' if dice else ''} acabo ")
        assert p[VK].endswith("no vio el resultado de todas las posteriores") is dice and VK not in sj
        p, _, m = _en_curso(AHORA - 10 * MIN - S, AHORA - hace_fin, {"fallo_desde": AHORA - 18 * MIN})
        assert ("sin haber visto el resultado de todas" in p[FK]) is dice
        assert ("ninguna pasada buena vista de" in p[VK]) is dice and ("sin_ver" in m[LIB]) is dice


def test_4_hueco_entre_dos_pasadas_del_vigia_sin_foto():
    """Tarde: entre el ultimo resultado visto y el fallo de ahora caben otras corridas (el vigia no corrio o no hubo foto).
    El borde: un periodo + 1 min justo entre una y la siguiente aun es la siguiente."""
    for hueco, dice in ((6 * MIN, False), (6 * MIN + S, True)):
        ini = AHORA - 9 * MIN - 50 * S
        mem = {LIB: {"exito": _iso(ini - 7 * MIN), "fallo_desde": _iso(ini - hueco)}}
        p, _, m = juzga(AHORA, respuesta(coinalyze_libretas=_srv("failed", "exit-code", ini + S, ini)), mem)
        assert ("no vio el resultado de todas" in p[VK]) is dice and ("sin haber visto" in p[FK]) is dice, hueco
        assert m[LIB].get("visto") == ini + S
    # sin ninguna buena conocida: «ninguna pasada buena vista»
    mem = {LIB: {"fallo_desde": _iso(AHORA - TOPE - S)}}
    p, _, _ = juzga(AHORA, respuesta(coinalyze_libretas=_srv("failed", "exit-code", AHORA - S, AHORA - 2 * S)), mem)
    assert f"ninguna pasada buena vista de {LIB} desde antes de" in p[VK] and "no se vio el resultado de todas" in p[VK]


def test_repetida_y_fuera_de_orden_la_memoria_no_retrocede():
    f = AHORA - 2 * MIN
    s = l17.Pasadas()
    s.memoria = {LIB: {"exito": _iso(AHORA - 7 * MIN)}}
    fallo = respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f - S))
    s.pasa(AHORA, fallo)
    una = dict(s.memoria[LIB])
    s.pasa(AHORA + S, fallo)  # la misma foto otra vez
    assert s.memoria[LIB] == una == {"exito": _iso(AHORA - 7 * MIN), "fallo_desde": _iso(f)}
    # una en curso cuya anterior acabo ANTES de lo ya visto no abre un hueco
    s.pasa(AHORA + 2 * S, respuesta(coinalyze_libretas=_srv("activating", "success", f - 5 * MIN, AHORA)))
    assert s.memoria[LIB] == una
    # y con una buena se olvida todo lo de la racha: estado.json queda como antes de L17-R3
    s.memoria[LIB].update(visto=_iso(AHORA), sin_ver=_iso(AHORA))
    s.pasa(AHORA + 4 * MIN, respuesta(coinalyze_libretas=_srv(fin=AHORA + 3 * MIN, inicio=AHORA + 3 * MIN)))
    assert s.memoria[LIB] == {"exito": _iso(AHORA + 3 * MIN)}
