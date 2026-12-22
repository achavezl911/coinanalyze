"""L55-P · los dias del extractor de movimientos salen del rango pedido, no de las carpetas que existen.

Si al primer o al ultimo dia pedido le faltaban todas las carpetas, el dia desaparecia de la lista sin una palabra (uno de en
medio, no). Ahora sale vacio, con sus horas en los huecos y sus activos en «sin_archivo», y la salida dice cuantos son."""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import anatomia_extrae as X  # noqa: E402

DIAS = ["2026-10-20", "2026-10-21", "2026-10-22", "2026-10-23"]
TRES = ["BTC", "ETH", "SOL"]


def _archivo(tmp_path, dias, activos=TRES, nada=()) -> Path:
    """Cinta con una operacion por activo y hora. De `nada` = {(dia, activo)} no hay ni una fila."""
    arch = tmp_path / "archivo"
    for dia in dias:
        for h in range(24):
            p = X.fichero(arch, "cinta", dia, h)
            p.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(p, "wt") as f:
                for s in activos:
                    if (dia, s) not in nada:
                        f.write(f"{dia} {h:02d}:07:01+00\tbinance_usdm\t{s}\t100\t1\t100\tt\t{h}\n")
    return arch


@pytest.fixture(autouse=True)
def _solo_cinta(monkeypatch):
    monkeypatch.setattr(X.C, "ESPERADO_DESDE", {"cinta": DIAS[0]})


def _corre(arch, salida, capsys, *args) -> tuple[dict, list[str]]:
    X.main([str(arch), str(salida), *args])
    return json.loads((salida / "huecos.json").read_text()), capsys.readouterr().out.rstrip("\n").split("\n")


def _filas(salida, s="BTC") -> list[list[str]]:
    with gzip.open(salida / f"base-{s}.tsv.gz", "rt") as f:
        return [x.rstrip("\n").split("\t") for x in f][1:]


@pytest.mark.parametrize("faltan", [[0], [3], [0, 3], [1], [0, 1], [2, 3], [0, 1, 2, 3], []], ids=[
    "el primero", "el ultimo", "los dos", "uno de en medio", "los dos primeros", "los dos ultimos", "todos", "ninguno"])
def test_7_un_dia_sin_carpetas_sale_como_hueco(tmp_path, capsys, faltan):
    vacios = [DIAS[i] for i in faltan]
    arch, salida = _archivo(tmp_path, [d for d in DIAS if d not in vacios]), tmp_path / "salida"
    h, dicho = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[3])
    assert h["dias"] == DIAS and h["sin_archivo"] == dict.fromkeys(vacios, TRES)
    assert h["horas_faltantes"].get("cinta", []) == [f"{d}T{x:02d}" for d in vacios for x in range(24)]
    assert dicho[-1] == f"sin archivo: {len(vacios)} dias" + (f" ({' '.join(vacios)})" if vacios else "")
    for s in TRES:
        filas = _filas(salida, s)
        assert len(filas) == 4 * 1440 and [int(f[0]) for f in filas[::1440]] == [X.Dia(arch, d).t0 for d in DIAS]
        for i in range(4):
            suyas = [f for f in filas[1440 * i:1440 * (i + 1)] if any(v not in ("", "0") for v in f[1:])]
            assert len(suyas) == (0 if i in faltan else 24)
        assert h["minutos_sin_precio"][s] == 4 * 1440 - 24 * (4 - len(faltan))
    for d in DIAS:
        mt = json.loads((salida / "dias" / f"{d}.json").read_text())
        assert (mt["completo"], mt["sin_archivo"]) == (d not in vacios, TRES if d in vacios else [])


def test_7_un_activo_sin_ninguna_fila_se_dice(tmp_path, capsys):
    arch, salida = _archivo(tmp_path, DIAS[:2], nada={(DIAS[1], "ETH")}), tmp_path / "salida"
    h, dicho = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[1])
    assert h["sin_archivo"] == {DIAS[1]: ["ETH"]} and h["horas_faltantes"] == {}
    assert dicho[-1] == f"sin archivo: 0 dias; {DIAS[1]} ETH" and f"{DIAS[1]} hecho, horas faltantes: 0; sin archivo: ETH" in dicho
    # tambien si el dia lo guardo una version que no lo decia, y sin rehacerlo
    meta = salida / "dias" / f"{DIAS[1]}.json"
    meta.write_text(json.dumps({k: v for k, v in json.loads(meta.read_text()).items() if k != "sin_archivo"}))
    h, dicho = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[1])
    assert h["sin_archivo"] == {DIAS[1]: ["ETH"]} and not any("hecho" in x for x in dicho)


def test_7_un_activo_oido_sin_operaciones_no_es_sin_archivo(tmp_path, capsys):
    """El cero certificado por la cobertura es un dato."""
    arch, salida = _archivo(tmp_path, DIAS[:1], nada={(DIAS[0], "SOL")}), tmp_path / "salida"
    p = X.fichero(arch, X.COBERTURA[0], DIAS[0], 5)
    p.parent.mkdir(parents=True)
    with gzip.open(p, "wt") as f:
        for v in sorted(X.PERP | X.SPOT):
            f.write(f"{DIAS[0]} 05:00:00+00\t{v}\tSOL\t60\t0\n")
    h, _ = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[0])
    assert h["sin_archivo"] == {}


def test_7_el_dia_que_llega_tarde_se_completa(tmp_path, capsys):
    arch, salida = _archivo(tmp_path, DIAS[1:3]), tmp_path / "salida"
    h, _ = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[2])
    assert list(h["sin_archivo"]) == [DIAS[0]]
    _archivo(tmp_path, DIAS[:1])
    h, dicho = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[2])
    assert h["sin_archivo"] == {} and h["horas_faltantes"] == {} and [x for x in dicho if "hecho" in x] == [
        f"{DIAS[0]} hecho, horas faltantes: 0"]


def test_7_un_dia_ya_guardado_no_se_pierde_si_sus_carpetas_se_van(tmp_path, capsys):
    """Antes, al ser el ultimo, desaparecia de la base sin decirlo; ahora se queda lo guardado."""
    arch, salida = _archivo(tmp_path, DIAS[:3]), tmp_path / "salida"
    _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[2])
    antes = (salida / "base-BTC.tsv.gz").read_bytes()[10:]           # sin la fecha de la cabecera del gzip
    for h in range(24):
        X.fichero(arch, "cinta", DIAS[2], h).unlink()
    (arch / "cinta" / DIAS[2]).rmdir()
    h, _ = _corre(arch, salida, capsys, "--desde", DIAS[0], "--hasta", DIAS[2])
    assert h["dias"] == DIAS[:3] and h["sin_archivo"] == {}
    assert (salida / "base-BTC.tsv.gz").read_bytes()[10:] == antes


def test_7_sin_hasta_llega_al_ultimo_con_carpetas_y_lo_dice(tmp_path, capsys):
    arch, salida = _archivo(tmp_path, DIAS[1:3]), tmp_path / "salida"
    h, dicho = _corre(arch, salida, capsys, "--desde", DIAS[0])
    assert h["dias"] == DIAS[:3] and h["sin_archivo"] == {DIAS[0]: TRES}
    assert dicho[-2:] == [f"sin --hasta: hasta el {DIAS[2]}, el ultimo dia con carpetas", f"sin archivo: 1 dias ({DIAS[0]})"]
    h, dicho = _corre(tmp_path / "no existe", tmp_path / "otra", capsys, "--desde", DIAS[0])
    assert h["dias"] == [] and dicho == ["0 dias; horas faltantes por dir: {}", "sin archivo: 0 dias"]


def test_7_los_bordes_del_rango(tmp_path, capsys):
    arch = _archivo(tmp_path, DIAS)
    assert X.dias_pedidos(arch, DIAS[1], DIAS[1]) == [DIAS[1]] and X.dias_pedidos(arch, DIAS[1], DIAS[2]) == DIAS[1:3]
    assert X.dias_pedidos(arch, DIAS[1], DIAS[0]) == [] and X.dias_pedidos(arch, "2026-10-24") == []
    assert X.dias_pedidos(arch, DIAS[3]) == [DIAS[3]] and X.dias_pedidos(arch, DIAS[0]) == DIAS
    for malo in (["--hasta", "2026-10-19"], ["--hasta", "ayer"], ["--hasta", "20261023"]):
        with pytest.raises(SystemExit) as e:
            X.main([str(arch), str(tmp_path / "salida"), "--desde", DIAS[0], *malo])
        assert e.value.code == 2 and not (tmp_path / "salida").exists()
    capsys.readouterr()
    dicho = []
    X.extrae(tmp_path / "no existe", tmp_path / "otra", "2026-08-01", log=dicho.append)
    assert dicho == [f"el archivo empieza el {X.C.ARCHIVO_DESDE}: los dias pedidos desde 2026-08-01 hasta ahi no salen"]
