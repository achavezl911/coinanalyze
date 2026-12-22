"""MED-6 item 18 · las dos rutas que K31 no encontraba en K31-disposiciones.tsv, con su dueno y su cita comprobada."""

from banco_checks import ROOT


def test_las_rutas_sin_consumidor_en_el_panel_viejo_tienen_su_linea():
    """MED-6: con jsdom en la copia K31 vuelve a juzgar, y estas dos le salian ROJO."""
    lineas = [x.split("\t") for x in (ROOT / "harness/checks/K31-disposiciones.tsv").read_text(encoding="utf-8").splitlines()
              if x.startswith("/api/")]
    assert all(len(x) == 3 and x[1] in ("ENCHUFAR", "ENCHUFAR_CON_CONDICION", "RELOJ", "EXENTA") and x[2] for x in lineas)
    rutas = [x[0] for x in lineas]
    assert len(rutas) == len(set(rutas))
    fuentes = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "app").rglob("*.py"))
    for ruta, cita in (("/api/libro/mapa", "static/terminal/terminal-libro.js:38"),
                       ("/api/ai/context/liq-burst", "app/bot/estructura.py:38")):
        suyas = [x for x in lineas if x[0] == ruta]
        assert len(suyas) == 1, f"{ruta} tiene {len(suyas)} lineas"
        fichero, n = cita.split(":")
        assert f'"{ruta}"' in fuentes and cita in suyas[0][2], ruta
        assert ruta in (ROOT / fichero).read_text(encoding="utf-8").splitlines()[int(n) - 1], cita
