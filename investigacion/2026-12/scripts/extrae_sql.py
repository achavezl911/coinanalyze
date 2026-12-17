"""Extrae, literal, cada consulta SQL embebida en los guiones de W1 a investigacion/2026-12/sql/."""
import ast, os, re, sys
W = "/home/impl/wt-fable-investigacion/investigacion/2026-12"
os.makedirs(W + "/sql", exist_ok=True)
indice = []
for guion in ("w1_corte_a_txt.py", "w1_conciliacion.py", "contrastes.py"):
    ruta = W + "/scripts/" + guion
    arbol = ast.parse(open(ruta).read())
    n = 0
    for nodo in ast.walk(arbol):
        txt = None
        if isinstance(nodo, ast.Constant) and isinstance(nodo.value, str):
            txt = nodo.value
        elif isinstance(nodo, ast.JoinedStr):
            txt = "".join(v.value if isinstance(v, ast.Constant) else "{...}" for v in nodo.values)
        if txt and re.search(r"\bselect\b", txt, re.I) and re.search(r"\bfrom\b", txt, re.I) and len(txt) > 60:
            n += 1
            nombre = "%s_%02d.sql" % (guion[:-3], n)
            with open(W + "/sql/" + nombre, "w") as f:
                f.write("-- Extraido literal de scripts/%s (linea %d). DuckDB 2.0. {...} = parametro que pone el guion.\n" % (guion, nodo.lineno))
                f.write(txt.strip() + "\n")
            indice.append((nombre, guion, nodo.lineno, len(txt)))
with open(W + "/sql/LEEME.md", "w") as f:
    f.write("# sql/\n\nConsultas DuckDB tal como las ejecutan los guiones (la copia que manda es la del guion; estas se extraen\n"
            "con `extrae_sql.py` para leerlas sin abrir el Python). Las originales del asistente (q15.sql, q5.sql, d2.sql, al.sql)\n"
            "son de PostgreSQL contra produccion y estan en los insumos; aqui estan sus equivalentes sobre el corte.\n\n"
            "| fichero | guion | linea |\n|---|---|---|\n")
    for nombre, guion, linea, _ in indice:
        f.write("| %s | scripts/%s | %d |\n" % (nombre, guion, linea))
for i in indice:
    print(*i)
