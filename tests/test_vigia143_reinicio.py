"""L17-R4 · tras un arranque de 143 systemd no guarda nada de las corridas anteriores: el vigia no dice como hecho lo que no
pudo ver, la edad cuenta desde el arranque mientras no se vea un resultado, y una unidad parada de verdad sigue avisando.
Un 143 simulado (los horarios de las 6 unidades, cortes de corriente y arranques) dice la verdad de cada corrida, y cada
frase del vigia se coteja con ella."""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("vigia143_l17_pruebas_r4", ROOT / "tests/test_vigia143_unidades.py")
l17 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(l17)
v, LIB, _srv, _tim, respuesta = l17.v, l17.LIB, l17._srv, l17._tim, l17.respuesta
CUARTO, COPIA, DIA, K01B, VERIFY = ("coinalyze-diario-cuarto", "coinalyze-copia-fuera", "coinalyze-diario-dia",
                                    "coinalyze-k01b", "coinalyze-verify-noche")
S, MIN, H = timedelta(seconds=1), timedelta(minutes=1), timedelta(hours=1)
TOPE = {u: 2 * p + m for u, (p, m, _) in v.UNIDADES.items()}
TRAS = {u: min(t, timedelta(hours=27)) for u, t in TOPE.items()}  # lo que espera tras un arranque sin ver nada
_CON_ARRANQUE = "arranque" in inspect.signature(v.unidades).parameters  # la base (1be507fa) no sabe de arranques


def _t(x: str) -> datetime:
    return datetime.fromisoformat(x)


def _iso(t: datetime) -> str:
    return f"{t:%Y-%m-%dT%H:%M:%SZ}"


class Vigia:
    """Lo que main hace entre pasadas con las claves de unidades: notificados, memoria e identidad del arranque."""

    def __init__(self, memoria: dict | None = None, boot: str | None = None):
        self.notificados, self.memoria, self.boot = {}, memoria or {}, boot
        self.avisos, self.resueltos = [], []  # [(ahora, clave, texto)], [(ahora, clave)]

    def pasa(self, ahora: datetime, vista: dict | str, boot: str, arranque: datetime | None) -> tuple[dict, dict]:
        extra = {"arranque": arranque, "otro": boot != self.boot} if _CON_ARRANQUE else {}
        p, sj, mem = v.unidades(ahora, vista, self.memoria, **extra)
        nuevos, resueltos = v.transicion(self.notificados, p, frozenset(sj))
        self.avisos += [(ahora, k, x) for k, x in nuevos.items()]
        self.resueltos += [(ahora, k) for k in resueltos]
        self.notificados = {**{k: x for k, x in self.notificados.items() if k not in resueltos}, **nuevos}
        self.memoria, self.boot = json.loads(json.dumps(v.memoria_json(mem))), boot
        return p, sj


def _vista(ahora: datetime, arranque: datetime, sanas: bool = False, **por_unidad) -> dict:
    """La foto de un 143 que arranco en arranque. Una unidad de la que no se dice nada: con sanas, acabo bien hace 1 min;
    si no, no corrio desde el arranque."""
    todas = {} if sanas else {u.replace("-", "_"): (_srv(), _tim(arranque)) for u in v.UNIDADES}
    return v.parsea_show(respuesta(ahora, **{**todas, **{k: (x, _tim(arranque)) for k, x in por_unidad.items()}}))


# ---- (a) el caso real del 2026-12-19 ----
CORTE, ARRANQUE = _t("2026-12-19T19:02:39Z"), _t("2026-12-19T22:00:47Z")
VK, FK = f"unidad_vieja:{CUARTO}", f"unidad_fallo:{CUARTO}"


def _antes_del_corte() -> Vigia:
    """Ultima pasada con foto antes del corte (18:57:30Z): vio la buena de las 18:45:23Z. La de las 19:00:22Z, no."""
    s, fin = Vigia(), _t("2026-12-19T18:45:23Z")
    s.pasa(_t("2026-12-19T18:57:30Z"), _vista(CORTE, CORTE - 9 * H, True, coinalyze_diario_cuarto=_srv(fin=fin, inicio=fin - 3 * S)),
           "uno", CORTE - 9 * H)
    assert s.memoria[CUARTO] == {"exito": _iso(fin)} and s.avisos == []
    return s


def test_a_caso_real_la_unidad_sana_no_da_ningun_aviso():
    s = _antes_del_corte()
    for m in (2, 7, 12):  # 22:02:30Z, 22:07:30Z, 22:12:30Z: aun no toco (22:15:20Z)
        ahora = _t(f"2026-12-19T22:{m:02d}:30Z")
        p, sj = s.pasa(ahora, _vista(ahora, ARRANQUE, True, coinalyze_diario_cuarto=_srv()), "dos", ARRANQUE)
        assert VK not in p and VK in sj, p.get(VK)
        assert sj[VK].startswith(f"{CUARTO}: 143 arranco 2026-12-19T22:00:47Z, hace ")
    ahora, fin = _t("2026-12-19T22:17:30Z"), _t("2026-12-19T22:15:23Z")
    p, sj = s.pasa(ahora, _vista(ahora, ARRANQUE, True, coinalyze_diario_cuarto=_srv(fin=fin, inicio=fin - 3 * S)), "dos", ARRANQUE)
    assert VK not in p and VK not in sj and (s.avisos, s.resueltos) == ([], [])
    assert s.memoria[CUARTO] == {"exito": _iso(fin)}  # con una buena vista se olvida todo lo del arranque


@pytest.mark.parametrize("camino", ["sin marcas", "en curso sin fin anterior"])
def test_a_caso_real_parada_de_verdad_avisa_a_su_tope_y_dice_lo_que_no_vio(camino):
    s, ahora = _antes_del_corte(), _t("2026-12-19T22:02:30Z")
    while not s.avisos and ahora < ARRANQUE + 3 * H:
        srv = _srv() if camino == "sin marcas" else _srv("activating", "success", None, ARRANQUE + 5 * S)
        s.pasa(ahora, _vista(ahora, ARRANQUE, True, coinalyze_diario_cuarto=srv), "dos", ARRANQUE)
        ahora += 5 * MIN
    assert [(_iso(t), k) for t, k, _ in s.avisos] == [("2026-12-19T22:42:30Z", VK)]  # 22:00:47Z + 41 min = 22:41:47Z
    assert s.avisos[0][2] == (
        f"{VK}: la ultima pasada buena de {CUARTO} que vio este vigia acabo 2026-12-19T18:45:23Z, hace 3 h 57 min 7 s "
        "(tope 41 min = 2 x 15 min + 11 min); no vio el resultado de todas las posteriores que pudo haber; 143 arranco "
        "2026-12-19T22:00:47Z, hace 41 min 43 s, y desde entonces no se ha visto ningun resultado")


# ---- decision 1: sin marcas, tambien si nadie dice que hubo un arranque ----
@pytest.mark.parametrize("srv", [_srv(), _srv("activating", "success", None, l17.AHORA - 11 * MIN)])
def test_1_sin_marcas_de_una_unidad_ya_vista_el_texto_no_lo_da_por_hecho(srv):
    exito = l17.AHORA - TOPE[LIB] - S
    p, sj, m = l17.juzga(l17.AHORA, respuesta(coinalyze_libretas=srv), {LIB: {"exito": _iso(exito)}})
    x = p[f"unidad_vieja:{LIB}"]
    assert f"la ultima pasada buena de {LIB} que vio este vigia acabo {_iso(exito)}" in x
    assert x.endswith("; no vio el resultado de todas las posteriores que pudo haber") and "arranco" not in x
    assert m[LIB]["sin_ver"] == exito + S
    # las tres frases de R3, con una racha de fallos y sin ninguna buena conocida
    p, _, _ = l17.juzga(l17.AHORA, respuesta(coinalyze_libretas=srv), {LIB: {"fallo_desde": _iso(exito)}})
    assert ", sin haber visto el resultado de todas las pasadas que pudo haber desde entonces" in p[f"unidad_fallo:{LIB}"]
    x = p[f"unidad_vieja:{LIB}"]
    assert f"ninguna pasada buena vista de {LIB} desde" in x and x.endswith("; no se vio el resultado de todas las que pudo haber")


def test_1_sin_marcas_y_nada_en_la_memoria_sigue_igual():
    p, sj, m = l17.juzga(l17.AHORA, respuesta(coinalyze_libretas=(_srv(), _tim(l17.AHORA - 11 * MIN))))
    assert "nunca corrio desde que coinalyze-libretas.timer arranco" in p[f"unidad_vieja:{LIB}"] and m[LIB] == {}
    # con solo «visto» en la memoria (acabo una sin verse su resultado), «nunca» seria falso
    for mem, dice in (({}, "nunca"), ({LIB: {"visto": _iso(l17.AHORA - H)}}, "desde el arranque de 143")):
        p, _, _ = l17.juzga(l17.AHORA, respuesta(coinalyze_libretas=(_srv(), _tim(None, "inactive"))), mem)
        assert f"no consta que haya corrido {dice} y coinalyze-libretas.timer no esta activo" in p[f"unidad_vieja:{LIB}"]


# ---- decision 2: la identidad del arranque ----
def _proc(tmp_path: Path, monkeypatch, boot: str | None, stat: str | None) -> None:
    for nombre, texto in (("BOOT_ID", boot), ("INIT", stat)):
        f = tmp_path / nombre
        f.unlink(missing_ok=True)
        if texto is not None:
            f.write_text(texto)
        monkeypatch.setattr(v, nombre, f, raising=False)


def _stat(vivo: timedelta) -> str:
    """/proc/1/stat de un PID 1 que lleva vivo ese tiempo; el nombre, con espacios y parentesis."""
    import time
    tics = int((time.clock_gettime(time.CLOCK_BOOTTIME) - vivo.total_seconds()) * os.sysconf("SC_CLK_TCK"))
    return f"1 (sys (d) x) S {' '.join(['0'] * 18)} {tics} 0 0\n"


def test_2_lee_arranque_identidad_y_hora(tmp_path, monkeypatch):
    assert hasattr(v, "lee_arranque")
    una = _stat(10 * S)
    _proc(tmp_path, monkeypatch, "aaaa-1\n", una)
    ident, hora = v.lee_arranque(l17.AHORA)
    assert ident == f"aaaa-1/{una.split()[-3]}" and abs(l17.AHORA - 10 * S - hora) <= 2 * S and hora.microsecond == 0
    # el reloj de quien llama mueve la hora y no la identidad
    assert v.lee_arranque(l17.AHORA + 3 * H)[0] == ident
    # un arranque del nodo cambia boot_id; uno solo del contenedor, al menos el arranque de PID 1
    _proc(tmp_path, monkeypatch, "bbbb-2\n", una)
    assert v.lee_arranque(l17.AHORA)[0] != ident
    _proc(tmp_path, monkeypatch, "aaaa-1\n", _stat(5 * S))
    assert v.lee_arranque(l17.AHORA)[0] != ident
    # lo que falta es None, nunca un valor inventado
    _proc(tmp_path, monkeypatch, "aaaa-1\n", None)
    assert v.lee_arranque(l17.AHORA) == ("aaaa-1", None)
    _proc(tmp_path, monkeypatch, "aaaa-1\n", "1 (systemd) S 0\n")
    assert v.lee_arranque(l17.AHORA) == ("aaaa-1", None)
    _proc(tmp_path, monkeypatch, None, una)
    ident, hora = v.lee_arranque(l17.AHORA)
    assert ident is None and hora is not None


def test_2_lee_arranque_del_nucleo_de_verdad():
    assert hasattr(v, "lee_arranque")
    ahora = datetime.now(UTC)
    ident, hora = v.lee_arranque(ahora)
    assert ident == v.lee_arranque(ahora)[0] and (hora is None or hora <= ahora)


# ---- (d) estado de R3, de antes, ilegible y ninguno; por main ----
def _main(tmp_path: Path, monkeypatch, ahora: datetime, texto: str | None, estado: dict | None) -> tuple[dict, list]:
    """Una pasada entera de main (sin --seco), con el envio apuntado. -> (estado.json, textos enviados)."""
    enviados = []
    monkeypatch.setattr(v, "envia", lambda _tok, _chat, x, _base: enviados.append(x) or True)
    f = tmp_path / "estado.json"
    if estado is not None:
        f.write_text(json.dumps(estado))
    (tmp_path / "serie.jsonl").write_bytes(b"")
    if texto is not None:
        l17._foto(tmp_path, texto, ahora)
    assert v.main(["--serie", str(tmp_path / "serie.jsonl"), "--estado", str(f), "--copia-fuera", str(tmp_path / "no.tsv"),
                   "--noche", str(tmp_path / "nn"), "--noche-root", str(tmp_path / "ni"), "--repo", str(tmp_path / "nr"),
                   "--unidades", str(tmp_path / ("unidades.show" if texto is not None else "no-hay"))],
                  ahora, {"TELEGRAM_BOT_TOKEN": l17.TOKEN, "TELEGRAM_CHAT_ID": "1"}) == 0
    return json.loads(f.read_text()), [x for x in enviados if "unidad_" in x]


BUENA = l17.AHORA - 7 * MIN
ESTADOS = {
    "L17-R3": {"notificados": {}, "pasada": "x", "unidades": {LIB: {"exito": _iso(BUENA)}}},
    "L17-R3 con sus marcas": {"notificados": {}, "unidades": {LIB: {"exito": _iso(BUENA - 5 * MIN), "visto": _iso(BUENA),
                                                                   "fallo_desde": _iso(BUENA), "sin_ver": _iso(BUENA)}}},
    "antes de L17": {"notificados": {}},
    "ninguno": None,
}


@pytest.mark.parametrize("caso", list(ESTADOS))
def test_d_un_estado_sin_identidad_no_levanta_nada_y_la_apunta(tmp_path, monkeypatch, caso):
    _proc(tmp_path, monkeypatch, "aaaa-1\n", _stat(9 * H))
    # todo sano: ni un aviso, y la memoria queda como la de R3 (sin marcas de mas)
    e, enviados = _main(tmp_path, monkeypatch, l17.AHORA, respuesta(), ESTADOS[caso])
    assert enviados == [] and e["unidades"] == {u: {"exito": _iso(l17.AHORA - MIN)} for u in v.UNIDADES}
    assert e.get("arranque", "").startswith("aaaa-1/")


def test_d_un_estado_de_r3_tras_un_arranque_lo_trata_como_pudo_haber_sin_ver(tmp_path, monkeypatch):
    """La pasada que estrena L17-R4 es tambien la primera tras un arranque: ni aviso ni resuelto; y sin foto en esa pasada,
    la siguiente (que ya tiene la identidad guardada) tampoco lo pierde."""
    for foto in (True, False):
        _proc(tmp_path, monkeypatch, "aaaa-1\n", _stat(3 * MIN))
        nunca = {u.replace("-", "_"): (_srv(), _tim(l17.AHORA - 3 * MIN)) for u in v.UNIDADES}
        viejo = {"notificados": {VK: "plantado"}, "unidades": {CUARTO: {"exito": _iso(l17.AHORA - 3 * H)}}}
        e, enviados = _main(tmp_path, monkeypatch, l17.AHORA, respuesta(**nunca) if foto else None, viejo)
        assert enviados == [] and VK in e["notificados"]
        ident = e.get("arranque")
        ahora = l17.AHORA + 39 * MIN  # 42 min tras el arranque (el reloj es el plantado; PID 1 sigue siendo el mismo)
        monkeypatch.setattr(v, "lee_arranque", lambda _a, i=ident: (i, l17.AHORA - 3 * MIN), raising=False)
        del e["notificados"][VK]
        _, enviados = _main(tmp_path, monkeypatch, ahora, respuesta(ahora, **nunca), e)
        assert len(enviados) == 1 and "que vio este vigia acabo" in enviados[0] and "que pudo haber; 143 arranco" in enviados[0]
        monkeypatch.undo()


def test_2_main_reconoce_el_arranque_por_su_identidad_y_no_por_la_hora(tmp_path, monkeypatch):
    """Un corte tan corto que las horas no lo delatan (un fallo visto cada 5 min, antes y despues): solo la identidad."""
    f = l17.AHORA - MIN
    texto = respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f - S))
    una, otra = _stat(9 * H), _stat(2 * MIN)
    for guardado, dice in ((una, False), (otra, True)):  # el que corre ahora es siempre "una"
        viejo = {"notificados": {}, "arranque": f"aaaa-1/{guardado.split()[-3]}",
                 "unidades": {LIB: {"exito": _iso(f - 15 * MIN), "fallo_desde": _iso(f - 10 * MIN), "visto": _iso(f - 5 * MIN)}}}
        _proc(tmp_path, monkeypatch, "aaaa-1\n", una)
        e, enviados = _main(tmp_path, monkeypatch, l17.AHORA, texto, viejo)
        assert len(enviados) == 1 and enviados[0].count("que pudo haber") == (2 if dice else 0), enviados
        assert enviados[0].count("sin haber visto") == dice and e["arranque"] == f"aaaa-1/{una.split()[-3]}"


@pytest.mark.parametrize(("guardada", "leida"), [(None, "aaaa-1/7"), ("aaaa-1/7", None), (None, None)])
def test_2_sin_identidad_en_el_estado_o_sin_poder_leerla_se_duda(tmp_path, monkeypatch, guardada, leida):
    """No consta que sea el mismo arranque: pudo haber corridas que nadie vio. Con la misma identidad en los dos, no."""
    f = l17.AHORA - MIN
    texto = respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f - S))
    mem = {LIB: {"exito": _iso(f - 15 * MIN), "fallo_desde": _iso(f - 10 * MIN), "visto": _iso(f - 5 * MIN)}}
    for g, x, dice in ((guardada, leida, True), ("aaaa-1/7", "aaaa-1/7", False)):
        monkeypatch.setattr(v, "lee_arranque", lambda _a, i=x: (i, l17.AHORA - 9 * H))
        viejo = {"notificados": {}, "unidades": mem, **({"arranque": g} if g else {})}
        e, enviados = _main(tmp_path, monkeypatch, l17.AHORA, texto, viejo)
        assert len(enviados) == 1 and enviados[0].count("que pudo haber") == (2 if dice else 0), enviados
        assert e.get("arranque") == x


def test_d_racha_de_fallos_con_estado_de_r3_y_sin_arranque_solo_cambia_el_texto():
    """Sin arranque en medio (la ultima vista es posterior a el): salta lo mismo y en la misma pasada; dice «pudo»."""
    f = l17.AHORA - 2 * MIN
    texto = respuesta(coinalyze_libretas=_srv("failed", "exit-code", f, f - S))
    mem = {LIB: {"exito": _iso(f - 15 * MIN), "fallo_desde": _iso(f - 10 * MIN), "visto": _iso(f - 5 * MIN)}}
    antes, _, _ = v.unidades(l17.AHORA, v.parsea_show(texto), mem)
    s = Vigia(mem)
    p, sj = s.pasa(l17.AHORA, v.parsea_show(texto), "uno", l17.AHORA - 9 * H)
    assert set(p) == set(antes) == {f"unidad_fallo:{LIB}", f"unidad_vieja:{LIB}"} and sj == {}
    assert all("que pudo haber" in x and "arranco" not in x for x in p.values())


# ---- decision 3: bordes, y lo avisado antes del corte no se da por resuelto ----
@pytest.mark.parametrize("u", list(v.UNIDADES))
def test_3_borde_la_edad_cuenta_desde_el_arranque(u):
    clave, k = f"unidad_vieja:{u}", u.replace("-", "_")
    exito = ARRANQUE - 3 * TOPE[u]
    for dt, salta in ((-1, False), (0, False), (1, True)):
        ahora = ARRANQUE + TRAS[u] + dt * S
        for memoria in ({"exito": _iso(exito)}, {"fallo_desde": _iso(exito)}):
            for srv in (_srv(), _srv("activating", "success", None, ahora - 11 * MIN)):
                s = Vigia({u: memoria}, "uno")
                s.notificados = {clave: "plantado"}
                p, sj = s.pasa(ahora, _vista(ahora, ARRANQUE, **{k: srv}), "dos", ARRANQUE)
                assert (clave in p, clave in sj, s.resueltos) == (salta, not salta, []), (dt, memoria, srv)
    # un resultado visto justo en el arranque o despues: manda la memoria, como siempre
    ahora = ARRANQUE + TRAS[u]
    for dt, desde_arranque in ((-1, True), (0, False)):
        s = Vigia({u: {"exito": _iso(exito), "fallo_desde": _iso(ARRANQUE + dt * S)}}, "uno")
        p, _ = s.pasa(ahora, _vista(ahora, ARRANQUE), "dos", ARRANQUE)
        assert (clave not in p) is desde_arranque


def test_3_k01b_tras_un_arranque_no_espera_dos_semanas_mas_ni_salta_con_la_del_domingo():
    """Las dos condiciones a la vez: la ultima buena a mas de su tope y el arranque a mas de 27 h."""
    clave = f"unidad_vieja:{K01B}"
    for tras in (27 * H, 27 * H + S):
        for hace in (timedelta(days=2), TOPE[K01B], TOPE[K01B] + S):
            ahora = ARRANQUE + tras
            p, _ = Vigia({K01B: {"exito": _iso(ahora - hace)}}, "uno").pasa(ahora, _vista(ahora, ARRANQUE), "dos", ARRANQUE)
            assert (clave in p) is (tras > 27 * H and hace > TOPE[K01B]), (tras, hace)


def test_3_unidad_fallo_tambien_cuenta_desde_el_arranque():
    """Un fallo visto justo antes del corte: la buena siguiente pudo no verse. A los 10 min del arranque sin otra, salta."""
    clave = f"unidad_fallo:{LIB}"
    for dt, salta in ((0, False), (1, True)):
        s, ahora = Vigia({LIB: {"fallo_desde": _iso(CORTE - 6 * MIN)}}, "uno"), ARRANQUE + 10 * MIN + dt * S
        s.notificados = {clave: "plantado"}
        p, sj = s.pasa(ahora, _vista(ahora, ARRANQUE), "dos", ARRANQUE)
        assert (clave in p, clave in sj, s.resueltos) == (salta, not salta, [])
    assert "que pudo haber desde entonces; 143 arranco 2026-12-19T22:00:47Z, hace 10 min 1 s, y desde" in p[clave]


def test_3_en_curso_sin_ver_ningun_resultado_cuenta_desde_el_arranque():
    """Los 2 x tope de L17-R3 tambien: una segunda corrida en curso tras el arranque no salta por lo que duro el corte."""
    for dt, salta in ((0, False), (1, True)):
        ahora = ARRANQUE + 2 * TOPE[LIB] + dt * S
        s = Vigia({LIB: {"exito": _iso(CORTE - 5 * MIN)}}, "uno")
        p, sj = s.pasa(ahora, _vista(ahora, ARRANQUE, coinalyze_libretas=_srv("activating", "success", ahora - 2 * MIN,
                                                                             ahora - MIN)), "dos", ARRANQUE)
        assert (f"unidad_vieja:{LIB}" in p) is salta
    assert "no se ha podido ver el resultado de ninguna pasada" in p[f"unidad_vieja:{LIB}"]


def test_sin_poder_leer_el_arranque_la_edad_cuenta_como_antes_y_el_texto_lo_matiza():
    s, ahora = Vigia({CUARTO: {"exito": _iso(CORTE)}}, "uno"), ARRANQUE + MIN
    p, _ = s.pasa(ahora, _vista(ahora, ARRANQUE), "dos", None)
    assert "que vio este vigia acabo" in p[VK] and p[VK].endswith("posteriores que pudo haber")


# ---- (b) y (c): 143 simulado ----
# unidad -> (cada cuantos s, a que segundo del ciclo desde 1970, ventana de AccuracySec, Persistent, duraciones)
HORARIO = {
    LIB: (300, 0, 30, False, (3, 8, 11, 14, 24, 40, 76, 103, 290)),
    CUARTO: (900, 20, 60, False, (3, 20, 60, 200)),
    COPIA: (43200, 6300, 60, True, (600, 1500, 7000)),
    DIA: (86400, 420, 60, True, (30, 200, 700)),
    K01B: (604800, 3 * 86400 + 70200, 60, True, (3600, 20000, 40000)),  # 1970-01-04 fue domingo
    VERIFY: (86400, 22800, 60, False, (3000, 6000, 9000)),
    "coin-copia-dato": (86400, 10800, 60, True, (300, 1500, 7000)),  # CER-2: la hora y la duracion son supuestas (no estan en el repo)
    "coin-liq-evento": (86400, 14400, 60, True, (60, 600, 3000)),
}
CERCA = 6000
BASE = int(_t("2026-12-19T00:00:00Z").timestamp())


def _d(x: int) -> datetime:
    return datetime.fromtimestamp(x, UTC)


class Nodo:
    """La verdad: corridas[u] = [(inicio, fin, bien, tramo)]; fin None: la corto un corte. tramos = [(arranque, corte)].
    para = {u: desde cuando nadie la arranca}."""

    def __init__(self, rnd: random.Random, tramos: list, para: dict, p_fallo: float, entero: bool = False):
        self.tramos, self.corridas, self.cotas = tramos, {}, {}
        # las de cada 5 y 15 min se simulan hasta CERCA s de cada arranque; despues, sanas (14 d de libretas por arranque
        # no caben), salvo la parada, que ya no corre
        self.lejos = None if entero else tramos[-1][0] + CERCA
        self.fingidas = [u for u in (LIB, CUARTO) if u not in para]
        ultimo = tramos[-1][0]
        for u, (cada, fase, ventana, persiste, duran) in HORARIO.items():
            cs = self.corridas[u] = []
            for n, (on, off) in enumerate(tramos):
                desde = on if entero else max(on, tramos[0][1] - 3 * cada - 7200)
                hasta = off if entero or cada > 900 else min(off, on + CERCA)
                toca = range(desde + (fase - desde) % cada, hasta if on != tramos[0][0] else off, cada)
                horas = [t + rnd.randrange(ventana) for t in toca]
                if persiste and n and (on - tramos[n - 1][1]) > (fase - tramos[n - 1][1]) % cada:
                    horas.insert(0, on + rnd.randint(3, 60))
                libre = on
                for t in horas:
                    if t < libre or t >= min(off, para.get(u, off)):
                        continue
                    libre = t + rnd.choice(duran)
                    cs.append((t, libre if libre <= off else None, rnd.random() >= p_fallo, n))
            buena = max((f for _, f, bien, _ in cs if bien and f and u in para), default=0)
            self.cotas[u] = max(buena + int(TOPE[u].total_seconds()), ultimo + int(TRAS[u].total_seconds()))

    def foto(self, t: int) -> tuple[int, dict, dict]:
        """-> (tramo, vista de systemctl, {u: indice de la corrida cuyo resultado se ve})."""
        n = next(i for i, (on, off) in enumerate(self.tramos) if on <= t < off)
        vista, visto = {}, {}
        for u, cs in self.corridas.items():
            suyas = [i for i, c in enumerate(cs) if c[3] == n and c[0] <= t]
            srv = _srv()
            if suyas:
                ini, fin, bien, _ = cs[suyas[-1]]
                if fin is None or fin > t:
                    srv = _srv("activating", "success", _d(cs[suyas[-2]][1]) if len(suyas) > 1 else None, _d(ini))
                else:
                    visto[u] = suyas[-1]
                    srv = _srv(*(() if bien else ("failed", "exit-code")), fin=_d(fin), inicio=_d(ini))
            if self.lejos and t >= self.lejos and u in self.fingidas:
                srv = _srv(fin=_d(t - 60), inicio=_d(t - 63))
                visto.pop(u, None)
            vista[f"{u}.service"] = {"Id": f"{u}.service", **srv}
            vista[f"{u}.timer"] = {"Id": f"{u}.timer", **_tim(_d(self.tramos[n][0]))}
        return n, vista, visto


def _seg(x: str) -> int:
    return int(_t(x).timestamp())


def falsedad(texto: str, u: str, nodo: Nodo, t: int, vistas: set) -> str | None:
    """Cada afirmacion del texto frente a la verdad en el segundo t. vistas = corridas con el resultado visto. -> la falsa."""
    acabadas = [(fin, bien, i in vistas) for i, (_, fin, bien, _) in enumerate(nodo.corridas[u]) if fin is not None and fin <= t]

    def sin_ver_tras(x: int) -> bool:
        return any(f > x and not vista for f, _, vista in acabadas)

    if m := re.search(r"la ultima pasada buena de \S+( que vio este vigia)? acabo (\S+Z)", texto):
        x = _seg(m[2])
        if x != max((f for f, bien, vista in acabadas if bien and (vista or not m[1])), default=None):
            return m[0]
        if re.search(r"no vio el resultado de todas las posteriores(?! que pudo haber)", texto) and not sin_ver_tras(x):
            return "no vio todas las posteriores"
    if m := re.search(r"falla desde (\S+Z)", texto):
        x, matiz = _seg(m[1]), "sin haber visto el resultado de todas" in texto
        if (x, False) not in {(f, bien) for f, bien, _ in acabadas}:
            return m[0]
        if any(f > x and bien and (vista or not matiz) for f, bien, vista in acabadas):
            return m[0] + " (hubo una buena despues)"
        if matiz and "que pudo haber desde entonces" not in texto and not sin_ver_tras(x):
            return "sin haber visto todas"
    m = re.search(r"ninguna pasada buena (vista )?de \S+ desde antes de (\S+Z)", texto)
    if m and any(f > _seg(m[2]) and bien and (vista or not m[1]) for f, bien, vista in acabadas):
        return m[0]
    if m := re.search(r"143 arranco (\S+Z)", texto):
        x = _seg(m[1])
        if x != max(on for on, _ in nodo.tramos if on <= t) or any(f >= x and vista for f, _, vista in acabadas):
            return m[0]
    m = re.search(r"ninguna pasada de \S+ desde (\S+Z)", texto)
    if m and any(f > _seg(m[1]) and vista for f, _, vista in acabadas):
        return m[0]
    m = re.search(r"nunca corrio desde que \S+ arranco \((\S+Z)", texto)
    return m[0] if m and any(_seg(m[1]) <= ini <= t for ini, *_ in nodo.corridas[u]) else None


def _rejilla(desde: int, hasta: int) -> list[int]:
    """Los instantes del vigia (minutos 2, 7, 12 ... segundo 30) en [desde, hasta)."""
    return list(range(desde + (150 - desde) % 300, hasta, 300))


def _simula(rnd: random.Random, modo: str):
    """Uno o dos cortes al azar (o en mitad de una corrida, o justo cuando acaba). -> (nodo, vigia, falsas, parada).
    El vigia pasa cada 5 min la media hora antes del corte y 75 min tras cada arranque; despues, en los dos instantes que
    rodean cada tope (contado desde el arranque o desde la ultima buena) y cada 10 h."""
    corte = BASE + rnd.randrange(7 * 86400)
    if rnd.random() < 0.4:  # justo al acabar una corrida de una unidad (o a 1 s), o en mitad de ella
        cada, fase, *_ = HORARIO[rnd.choice(list(HORARIO))]
        corte = corte - (corte - fase) % cada + rnd.choice([rnd.randint(1, 60), 63, 103, 3000])
    tramos = [(corte - 30 * 86400, corte)]
    for _ in range(rnd.choice([1, 1, 2])):
        on = tramos[-1][1] + rnd.choice([rnd.randint(20, 300), rnd.randint(300, 4 * 3600), rnd.randint(3600, 3 * 86400)])
        tramos.append((on, on + rnd.randint(30, 3600)))
    ultimo = tramos[-1][0]
    tramos[-1] = (ultimo, ultimo + 40 * 86400)
    parada = rnd.choice(list(HORARIO)) if modo == "parada" else None
    para = {parada: corte + rnd.randint(-HORARIO[parada][0] // 2, HORARIO[parada][0])} if parada else {}
    nodo = Nodo(rnd, tramos, para, {"sana": 0, "parada": 0, "fallos": rnd.choice([0.2, 0.5, 0.9])}[modo])
    if corte == tramos[0][1] and rnd.random() < 0.2:  # exactamente al acabar: la ultima corrida acabada, si es reciente
        fines = [f for cs in nodo.corridas.values() for _, f, _, n in cs if n == 0 and f is not None and corte - f < 600]
        if fines:
            corte = max(fines)
            nodo.tramos[0] = (tramos[0][0], corte)
            for cs in nodo.corridas.values():
                cs[:] = [(i, f if f is None or n or f <= corte else None, b, n) for i, f, b, n in cs if n or i < corte]
    pasadas = {t for on, off in nodo.tramos[1:] for t in _rejilla(on, min(off, on + 4500))} | set(_rejilla(corte - 1800, corte))
    for cota in nodo.cotas.values():
        pasadas |= set(_rejilla(cota - 299, cota + 301))
    # y cada 10 h hasta el ultimo de esos topes, para que vea acabar las largas
    pasadas |= {_rejilla(x, x + 300)[0] for x in range(ultimo + CERCA, max(nodo.cotas.values()), 10 * 3600)}
    s, vistas, falsas = Vigia(), {u: set() for u in HORARIO}, []
    if modo != "fallos":  # el vigia ya llevaba dias: recuerda la ultima buena de antes de esa media hora
        for u, cs in nodo.corridas.items():
            i = max(i for i, (_, f, _, n) in enumerate(cs) if n == 0 and f and f < corte - 1800)
            vistas[u].add(i)
            s.memoria[u] = {"exito": _iso(_d(cs[i][1]))}
    for t in sorted(pasadas):
        n, vista, visto = nodo.foto(t)
        for u, i in visto.items():
            vistas[u].add(i)
        p, sj = s.pasa(_d(t), vista, f"boot-{n}", _d(nodo.tramos[n][0]))
        for k, x in (*p.items(), *sj.items()):
            u = k.split(":")[1]
            if (f := falsedad(x, u, nodo, t, vistas[u])) is not None:
                falsas.append((t, f, x))
    return nodo, s, falsas, parada


@pytest.mark.parametrize("tanda", range(6))
def test_b_3000_arranques_ni_una_frase_falsa_ni_un_aviso_falso(tanda):
    """500 por tanda con todas las unidades sanas: cualquier aviso es falso."""
    rnd, malas, avisos = random.Random(1000 + tanda), [], []
    for _ in range(500):
        _, s, falsas, _ = _simula(rnd, "sana")
        malas += falsas[:1]
        avisos += s.avisos + s.resueltos
    assert (len(malas), len(avisos)) == (0, 0), (malas[:2], avisos[:2])


@pytest.mark.parametrize("tanda", range(3))
def test_b_con_fallos_ni_una_frase_falsa(tanda):
    rnd, malas, avisos = random.Random(2000 + tanda), [], 0
    for _ in range(300):
        _, s, falsas, _ = _simula(rnd, "fallos")
        malas += falsas[:1]
        avisos += len(s.avisos)
    assert malas == [] and avisos > 300, malas[:3]


@pytest.mark.parametrize("tanda", range(3))
def test_b_una_unidad_parada_de_verdad_avisa_a_su_tope(tanda):
    """El aviso sale en la primera pasada a mas de un tope de lo ultimo entre su ultima buena y el ultimo arranque (si no
    habia salido antes del corte), una vez, y ningun arranque lo da por resuelto."""
    rnd, desde_arranque = random.Random(3000 + tanda), 0
    for _ in range(300):
        nodo, s, falsas, u = _simula(rnd, "parada")
        assert falsas == [] and s.resueltos == []
        clave, tope, ultimo = f"unidad_vieja:{u}", int(TOPE[u].total_seconds()), nodo.tramos[-1][0]
        assert {k for _, k, _ in s.avisos} == {clave} and len(s.avisos) == 1
        sale = int(s.avisos[0][0].timestamp())
        buena = max(f for _, f, bien, _ in nodo.corridas[u] if bien and f)
        if sale > ultimo:
            tras = ultimo + int(TRAS[u].total_seconds())
            vista = int(_t(re.search(r" acabo (\S+Z)", s.avisos[0][2])[1]).timestamp())  # la ultima buena que vio el vigia
            assert max(vista + tope, tras) < sale <= max(buena + tope, tras) + 300, (u, sale - tras)
            desde_arranque += buena < ultimo
        else:  # salio antes del ultimo arranque: ya llevaba un tope entero, con 143 encendido en ese momento
            assert sale > buena + tope
    assert desde_arranque > 100


# ---- decision 4: sin arranque, nada cambia ----
def test_4_sin_arranque_47_h_sanas_ni_un_aviso_ni_un_resuelto_y_la_memoria_solo_con_lo_de_r3():
    for semilla in range(4):
        rnd = random.Random(semilla)
        nodo = Nodo(rnd, [(BASE - 86400, BASE + 7 * 86400)], {}, 0, entero=True)
        s = Vigia()
        for t in _rejilla(BASE + 5 * 86400, BASE + 5 * 86400 + 47 * 3600):
            s.pasa(_d(t), nodo.foto(t)[1], "boot-0", _d(nodo.tramos[0][0]))
            assert not any("reinicio" in m for m in s.memoria.values())
        assert (s.avisos, s.resueltos) == ([], [])
