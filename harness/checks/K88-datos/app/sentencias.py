"""Arbol fijo de K88: ver LEEME.md."""

GUARDA_SQL = """
    INSERT INTO vela_fija(ts, cierre)
    VALUES($1, $2)
"""
AVISA_SQL = "INSERT INTO aviso_fijo(ts, texto) VALUES($1, $2)"
