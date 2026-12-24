"""MED-6 item 11 · K115: las 52 horas del corte de noviembre, declaradas, y orderflow_cobertura desde donde esta entera.

La falta que escaparia: un borde sacado del dato («la primera hora con minutos completos») esconderia una perdida en
cabeza, y una exencion ancha taparia una hora de al lado. El reloj es el de la noche del 2026-12-22."""

from __future__ import annotations

import importlib.util
import re
import uuid
from datetime import timedelta

import pytest
from banco_checks import CHECKS

H1 = timedelta(hours=1)
AHORA = "2026-12-22T13:40:00Z"
CABECERA = "tabla\thora\tfilas\tbytes\tsha256\tescrito"
PERDIDAS = {"futures_trades_realtime": ("2026-11-17T03:00:00Z", "2026-11-18T01:00:00Z", 23),
            "orderbook_snapshot": ("2026-11-16T21:00:00Z", "2026-11-18T01:00:00Z", 29)}
RETENCION = {"orderflow_cinta": 48, "libro_foto": 72, "orderflow_celda": 2880, "scalp_signal_snapshot": 168,
             "futures_trades_realtime": 48, "orderbook_snapshot": 24, "libro_cobertura": 72, "orderflow_cobertura": 2880,
             "libro_honda": 72, "libro_minuto": 9600, "libro_reposicion": 9600}


class Escena:
    """Un manifiesto entero y una base que lo cumple, a un reloj dado; la prueba quita o cambia horas de cada lado."""

    def __init__(self, tmp_path, monkeypatch, capsys, ahora=AHORA):
        monkeypatch.setenv("K115_SUJETO", "local")
        monkeypatch.setenv("K115_AHORA", ahora)
        monkeypatch.setenv("K115_MANIFIESTO", str(tmp_path / "M.tsv"))
        spec = importlib.util.spec_from_file_location(f"k115_{uuid.uuid4().hex[:6]}", CHECKS / "K115-archivo.py")
        self.k = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.k)
        self.fichero, self.capsys, self.ahora = tmp_path / "M.tsv", capsys, self.k.lee(ahora)
        self.man, self.base = {}, {}
        fin = (self.ahora - timedelta(minutes=27)).replace(minute=0)  # el ultimo pase, a y 13
        for t in self.k.TABLAS:
            # sin NACE (libro_honda), desde la primera hora que K115 declare perdida: su lista la pega el operador (L13-H)
            huecos = self.k.PERDIDAS.get(t, ((), ""))[0]
            h = self.k.lee(self.k.NACE[t] or min([d for d, _ in huecos], default="2026-12-10T00:00:00Z"))
            while h < fin:
                n = 100 + int(h.timestamp()) // 3600 % 7
                p = PERDIDAS.get(t)
                if not (p and self.k.lee(p[0]) <= h <= self.k.lee(p[1])) and not (
                        t == "libro_honda" and self.k.perdida(t, h)):
                    self.man[(t, self.k.iso(h))] = n
                    self.base[(t, self.k.iso(h))] = n
                h += H1
        for (t, h) in self.base:  # la poda de 30 dias, hasta el 11-21 18:00Z: se queda solo los minutos cortos
            if t == "orderflow_cobertura" and h < "2026-11-21T19:00:00Z":
                self.base[(t, h)] = 4
        monkeypatch.setattr(self.k.Sujeto, "retencion", lambda _s: dict(RETENCION))
        monkeypatch.setattr(self.k.Sujeto, "sql", self._sql)

    def _sql(self, q):
        if "to_char(now()" in q:
            return [["2000-01-01T00:00:00Z"], ["BTC"]]
        if "min(" in q and "count(" not in q:  # la primera hora que tiene la base (L67-N6)
            return [[t, min((h for tt, h in self.base if tt == t), default="")] for t in re.findall(r"SELECT '(\w+)', to_char", q)]
        return [[t, h, str(self.base.get((t, h), 0))] for t, h in re.findall(r"SELECT '(\w+)', '([^']+)', count", q)]

    def juzga(self, orden=lambda x: x, mas=()) -> tuple[int, str]:
        lineas = [f"{t}\t{h}\t{n}\t9\t{'0' * 64}\t{self.k.iso(self.k.lee(h) + H1 + timedelta(minutes=13))}"
                  for (t, h), n in self.man.items()]
        self.fichero.write_text("\n".join([CABECERA, *orden(lineas), *mas]) + "\n", encoding="utf-8")
        rc = self.k.juzga()
        return rc, self.capsys.readouterr().out


@pytest.fixture
def escena(tmp_path, monkeypatch, capsys):
    return Escena(tmp_path, monkeypatch, capsys)


def test_la_noche_del_22_es_verde_y_dice_lo_que_exime(escena):
    rc, sale = escena.juzga()
    assert rc == 0 and sale.startswith("VERDE  K115"), sale[:900]
    assert "23 horas PERDIDAS y declaradas, 2026-11-17T03:00:00Z a 2026-11-18T01:00:00Z: el corte de noviembre" in sale
    assert "29 horas PERDIDAS y declaradas, 2026-11-16T21:00:00Z a 2026-11-18T01:00:00Z: el corte de noviembre" in sale
    assert "comparada desde 2026-11-21T19:00:00Z, declarado" in sale, sale


@pytest.mark.parametrize(("tabla", "hora"), [
    ("futures_trades_realtime", "2026-11-17T02:00:00Z"), ("futures_trades_realtime", "2026-11-18T02:00:00Z"),
    ("orderbook_snapshot", "2026-11-16T20:00:00Z"), ("orderbook_snapshot", "2026-11-18T02:00:00Z"),
    ("orderflow_celda", "2026-11-17T12:00:00Z")])
def test_una_hora_fuera_del_tramo_es_rojo(escena, tabla, hora):
    """Una unidad a cada lado, y otra tabla a esas mismas horas."""
    del escena.man[(tabla, hora)]
    escena.base.pop((tabla, hora))
    rc, sale = escena.juzga()
    letra = "a" if tabla == "orderflow_celda" else "d"  # dentro de su retencion es (a): la base deberia tenerla
    assert rc == 1 and f"({letra}) {tabla} {hora}" in sale, sale[:400]
    assert sale.count("\n   - ") == 0, sale[:900]  # una sola queja


@pytest.mark.parametrize(("tabla", "hora"), [("futures_trades_realtime", "2026-11-17T03:00:00Z"),
                                             ("orderbook_snapshot", "2026-11-18T01:00:00Z")])
def test_si_la_hora_aparece_la_declaracion_ha_caducado(escena, tabla, hora):
    escena.man[(tabla, hora)] = 10
    rc, sale = escena.juzga()
    assert rc == 1 and f"(d) {tabla} {hora}: declarada PERDIDA y esta en el manifiesto" in sale, sale[:400]
    assert "la declaracion de PERDIDAS ha caducado" in sale


def test_si_la_base_aun_la_tiene_tampoco_se_exime(escena, monkeypatch):
    monkeypatch.setitem(RETENCION, "orderbook_snapshot", 2880)
    escena.base[("orderbook_snapshot", "2026-11-17T05:00:00Z")] = 8
    rc, sale = escena.juzga()
    assert rc == 1 and "declarada PERDIDA y la base la tiene (8 filas)" in sale, sale[:400]


@pytest.mark.parametrize(("hora", "rojo"), [("2026-11-21T18:00:00Z", False), ("2026-11-21T19:00:00Z", True),
                                            ("2026-11-21T20:00:00Z", True)])
def test_el_borde_de_la_cobertura(escena, hora, rojo):
    escena.base[("orderflow_cobertura", hora)] -= 1
    rc, sale = escena.juzga()
    assert (rc == 1) is rojo, sale[:600]
    if rojo:
        assert f"(b) orderflow_cobertura {hora}" in sale


def test_minutos_completos_borrados_en_cabeza_son_rojo(escena):
    """La falta que escaparia: seis horas perdidas DESDE el borde, con «la primera hora con filas», serian otro borde."""
    for k in range(6):
        escena.base[("orderflow_cobertura", f"2026-11-21T{19 + k:02d}:00:00Z" if k < 5 else "2026-11-22T00:00:00Z")] = 0
    rc, sale = escena.juzga()
    assert rc == 1 and sale.count("(b) orderflow_cobertura") == 6 and "y la base tiene 0" in sale, sale[:900]


def test_las_horas_de_antes_del_borde_siguen_archivadas_o_son_rojo(escena):
    """No compararlas no es no mirarlas: una que falte en el manifiesto antes del borde es ROJO."""
    del escena.man[("orderflow_cobertura", "2026-11-01T05:00:00Z")]
    rc, sale = escena.juzga()
    assert rc == 1 and "orderflow_cobertura 2026-11-01T05:00:00Z" in sale, sale[:400]


def test_el_borde_lo_mueve_la_retencion(tmp_path, monkeypatch, capsys):
    """El 2027-04-01 la retencion ya paso del 11-21: se compara desde ahora - 120 d, y ni una hora antes."""
    e = Escena(tmp_path, monkeypatch, capsys, "2027-04-01T13:40:00Z")
    for h in ("2026-12-02T10:00:00Z", "2026-12-02T13:00:00Z"):  # ya podadas: 120 d antes son las 13:40Z del 12-02
        e.base[("orderflow_cobertura", h)] = 4
    e.base[("orderflow_cobertura", "2026-12-02T14:00:00Z")] = 0
    rc, sale = e.juzga()
    assert rc == 1 and "(b) orderflow_cobertura 2026-12-02T14:00:00Z" in sale and sale.count("(b) ") == 1, sale[:900]


def test_antes_de_que_la_tabla_llene_sus_30_dias_el_borde_es_el_de_siempre(tmp_path, monkeypatch, capsys):
    """Un reloj anterior a 11-21 19:00Z + 30 d (el de K115-control, 10-19): la regla vieja, sin fecha declarada."""
    e = Escena(tmp_path, monkeypatch, capsys, "2026-12-21T18:40:00Z")
    rc, sale = e.juzga()
    assert "declarado" not in sale and rc == 1 and "(b) orderflow_cobertura" in sale, sale[:400]


def test_un_manifiesto_desordenado_dice_lo_mismo_y_una_linea_repetida_se_ve(escena):
    igual = escena.juzga()
    assert escena.juzga(orden=lambda x: x[::-1]) == igual
    h = "2026-12-20T05:00:00Z"
    rc, sale = escena.juzga(mas=[f"libro_foto\t{h}\t1\t9\t{'0' * 64}\t{h}"])
    assert rc == 1 and f"libro_foto {h} esta 2 veces" in sale, sale[:400]


def test_un_archivador_parado_sigue_siendo_rojo(tmp_path, monkeypatch, capsys):
    e = Escena(tmp_path, monkeypatch, capsys)
    monkeypatch.setenv("K115_AHORA", "2026-12-22T16:40:00Z")
    rc, sale = e.juzga()
    assert rc == 1 and "(c) la ultima linea" in sale, sale[:400]


# ------------------------------------------------------------------------------- L67-N6: libro_minuto y libro_reposicion
NUEVAS = ("libro_minuto", "libro_reposicion")


@pytest.mark.parametrize("tabla", NUEVAS)
def test_si_se_dejan_de_archivar_es_rojo_desde_la_primera_hora_que_falta(escena, tabla):
    ultima = max(h for t, h in escena.man if t == tabla)
    del escena.man[(tabla, ultima)]
    rc, sale = escena.juzga()
    assert (rc == 1) is (escena.k.lee(ultima) + 2 * H1 + timedelta(minutes=15) <= escena.ahora), sale[:400]
    for h in ("2026-12-21T08:00:00Z", "2026-12-20T08:00:00Z"):
        del escena.man[(tabla, h)]
    rc, sale = escena.juzga()
    assert rc == 1 and sale.startswith(f"ROJO  K115 (a) {tabla} 2026-12-20T08:00:00Z: "), sale[:400]
    assert f"(a) {tabla} 2026-12-21T08:00:00Z" in sale


@pytest.mark.parametrize("tabla", NUEVAS)
def test_sin_una_sola_linea_cada_hora_de_la_base_es_rojo_y_ninguna_mas(escena, tabla):
    """El suelo es lo que la base tiene, no los 400 dias de su retencion: antes de nacer no se perdio nada."""
    escena.man = {k: n for k, n in escena.man.items() if k[0] != tabla}
    rc, sale = escena.juzga()
    assert rc == 1 and sale.startswith(f"ROJO  K115 (a) {tabla} 2026-12-10T00:00:00Z: ") and "(d)" not in sale, sale[:400]


@pytest.mark.parametrize("tabla", NUEVAS)
def test_las_filas_que_no_cuadran_y_la_hora_que_perdio_la_base(escena, tabla):
    escena.base[(tabla, "2026-12-15T03:00:00Z")] += 1
    rc, sale = escena.juzga()
    assert rc == 1 and f"(b) {tabla} 2026-12-15T03:00:00Z" in sale and sale.count("\n   - ") == 0, sale[:400]
    escena.base[(tabla, "2026-12-15T03:00:00Z")] -= 1
    # la base pierde su cabeza: las lineas del manifiesto siguen mandando, y la que falte ahi es (d)
    for h in [h for t, h in escena.base if t == tabla and h < "2026-12-12T00:00:00Z"]:
        del escena.base[(tabla, h)]
    assert escena.juzga()[0] == 0
    del escena.man[(tabla, "2026-12-11T05:00:00Z")]
    rc, sale = escena.juzga()
    assert rc == 1 and sale.startswith(f"ROJO  K115 (d) {tabla} 2026-12-11T05:00:00Z"), sale[:400]


def test_un_release_sin_la_tabla_la_deja_sin_juzgar_y_no_calla_a_las_demas(escena, monkeypatch):
    sin = {t: n for t, n in RETENCION.items() if t != "libro_reposicion"}
    monkeypatch.setattr(escena.k.Sujeto, "retencion", lambda _s: dict(sin))
    escena.man = {k: n for k, n in escena.man.items() if k[0] != "libro_reposicion"}
    rc, sale = escena.juzga()
    assert rc == 2 and sale.startswith("NO MEDIDO: K115 (b) sin juzgar") and "libro_reposicion" in sale.splitlines()[0], sale[:400]
    assert "libro_reposicion: el release no trae LIBRO_REPOSICION_RETENTION_DAYS" in sale
    escena.base[("libro_foto", "2026-12-21T05:00:00Z")] += 1
    rc, sale = escena.juzga()
    assert rc == 1 and "(b) libro_foto 2026-12-21T05:00:00Z" in sale, sale[:400]


def test_la_retencion_que_lee_del_arbol_y_la_hora_de_cada_tabla(monkeypatch):
    monkeypatch.setenv("K115_SUJETO", "local")
    monkeypatch.setenv("K115_REPO", str(CHECKS.parents[1]))
    spec = importlib.util.spec_from_file_location("k115_ret", CHECKS / "K115-archivo.py")
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    ret = k.Sujeto().retencion()
    assert {t: ret[t] for t in NUEVAS} == dict.fromkeys(NUEVAS, 9600) and set(ret) == set(k.TABLAS)
    guion = (CHECKS.parents[1] / "tools/archivo/archiva.sh").read_text()
    assert "declare -A TIEMPO=([libro_minuto]=minuto)" in guion and k.TIEMPO == {"libro_minuto": "minuto"}
