#!/bin/bash
# K16  particiones y retencion con red. app/partitioning.py es lo UNICO del arbol que
# borra datos por diseno y no lo importa ningun test.
#
# LO QUE ESTE CHECK LLAMABA «DUPLICADO» NO LO ERA, Y LO DEMUESTRA UN TEST QUE YA EXISTIA.
#
# Hasta el 2026-09-06 K16 enrojecia con «ensure_temporal_partitions declarada 2 veces en
# schema.sql» y llevaba ROJA 26 de 27 pasadas guardadas. Se midio y salieron CINCO objetos
# declarados dos veces, no uno. Se pidio puerta para borrar el segundo bloque, se concedio,
# se borro... y la CI del PR #151 fallo. **La puerta estaba mal concedida y el recorte esta
# deshecho.** Los dos tests que lo prohibian:
#
#   tests/test_partitioning_postgres.py::test_supported_deployment_path_includes_the_real_partition_migration
#   tests/test_pr20_semantics.py::test_pr20_schema_preserves_inline_partition_migration_as_exact_prior_transaction
#
# y el motivo esta escrito encima del primero (test_partitioning_postgres.py:245-252):
#
#   "schema.sql must be self-contained: the production deploy wrapper (deploy-coinalyze,
#    outside this repo) copies ONLY schema.sql to a scratch path before running `psql -f` on
#    it -- no sibling sql/migrations/ directory exists there. A relative \ir include would
#    silently fail to find its target in that environment (psql exits 0 on a missing \ir
#    target, so ON_ERROR_STOP does not catch it), which would make the deploy wrapper report
#    success while the real partition migration never ran. The migration is inlined directly
#    instead."
#
# O SEA QUE LAS LINEAS 1631-2165 NO SON UNA DUPLICACION: son
# sql/migrations/20260809_temporal_partitioning.sql copiado BYTE A BYTE como transaccion
# previa -535 lineas, de su BEGIN; a su COMMIT;-, y el test lo exige con
# `assert MIGRATION.strip() in schema`. (Desde ESQUEMA R1, #285, salvo el trigger de evento
# unico, que va envuelto en esquema_ddl(); ver envuelta() abajo.) Los cinco «duplicados» son objetos que esa migracion
# crea; sus primeras declaraciones (354, 377, 1470, 1541, 1593) estan todas FUERA.
#
# QUE HACE AHORA ESTE CHECK, Y QUE NO HACE:
#   · EXCLUYE la region incrustada y mide solo lo de FUERA. Medido el 2026-09-06: fuera hay
#     122 objetos CREATE y CERO duplicados.
#   · NO comprueba que la region siga igual al fichero de migracion. Se penso hacerlo y se
#     descarto al medirlo: `migracion_en_linea(MIGRATION) in schema` ya es esa pregunta, y la
#     contesta mejor -compara contra el FICHERO, no contra un marcador escrito a mano-.
#     Duplicar un test dentro de un check no es cobertura, es ruido.
#   · Los limites de la region se DERIVAN del fichero de migracion, con el mismo instrumento
#     que el test. Si alguien la mueve, el check la sigue; si alguien la edita, el que
#     enrojece es el test, que es su sitio.
#
# LO QUE SE GATEA, para lo de fuera: la DIVERGENCIA -dos cuerpos distintos donde el ultimo
# pisa al primero en silencio, y editar el equivocado no da error, simplemente no hace nada-.
# La duplicacion identica se CUENTA sin enrojecer. Los duplicados se derivan, no se teclean.
#
# LO QUE SE MIDIO Y SIGUE VALIENDO, aunque la conclusion fuera mala: entre las dos mitades,
# `:1993-1996` renombra las tablas, asi que el `CREATE TRIGGER` de :377 y el de dentro de la
# region tienen el MISMO TEXTO y tocan TABLAS DISTINTAS. Aplicando el esquema previo
# (91111f6~1) y encima el actual sobre bases desechables: con la region el trigger queda en 6
# relaciones, sin ella en 1 -solo el backup-. Sobre una base VACIA los dos casos dan lo mismo,
# porque sin tablas viejas no hay renombrado, y por eso la CI que aplica el fichero a una base
# desechable (ci.yml:65-72) es ciega a ESA diferencia. Guardado aqui para el dia que alguien
# cambie el contrato: la region no se puede quitar por rango.
#
# Las otras tres comprobaciones no se tocan: la cobertura de tests sobre partitioning, y el
# oraculo VIVO contra 140 -la funcion existe una sola vez y gestiona las tablas particionadas-.
#
# FIN1-N1 · CUALES SON ESAS TABLAS LO DICE EL CATALOGO, NO UNA LISTA DE AQUI. La de aqui tenia cinco nombres: con un
# schema.sql cortado a medias la funcion viva se quedo en cinco de dieciseis y K16 seguia VERDE. Ahora toda tabla
# particionada del esquema de la funcion tiene que estar, entre comillas, en ensure_temporal_partitions (crea la de
# manana) Y en drop_expired_temporal_partitions (la retencion). Un nombre sin tabla se cuenta y no enrojece: es una
# tabla que el esquema aun no creo. La migracion incrustada va ademas SIN sus copias de las dos funciones.
set -uo pipefail
_REPO_LLAMANTE=${REPO:-}
B=/srv/coinanalyze/harness; . "$B/env"
REPO=${_REPO_LLAMANTE:-${REPO:-/srv/coinanalyze/repo}}
PRODSQL=${K16_PRODSQL:-$B/bin/prodsql}
GESTIONADAS=""

[ -r "$REPO/sql/schema.sql" ] || { echo "NO MEDIDO: no se puede leer sql/schema.sql"; exit 2; }
command -v python3 >/dev/null 2>&1 || { echo "NO MEDIDO: no hay python3"; exit 2; }

fallos=""

# --- 1 · DUPLICADOS DERIVADOS, FUERA DE LA REGION INCRUSTADA ---------------------------
MIGRACION="$REPO/sql/migrations/20260809_temporal_partitioning.sql"
[ -r "$MIGRACION" ] || { echo "NO MEDIDO: no se puede leer sql/migrations/20260809_temporal_partitioning.sql, y sin el no se sabe que tramo de schema.sql es la migracion incrustada"; exit 2; }
dup=$(python3 - "$REPO/sql/schema.sql" "$MIGRACION" <<'PY' 2>&1
import re, sys
from pathlib import Path
texto = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
L = texto.splitlines()

# LA REGION INCRUSTADA · sus limites salen del FICHERO DE MIGRACION, no de una lista aqui.
# Es el mismo instrumento que usa el test que la exige, asi que si alguien mueve la region,
# este check la sigue; y si alguien la edita, el que enrojece es el test, que es su sitio.
mig = Path(sys.argv[2]).read_text(encoding="utf-8", errors="replace").strip()

# DESDE ESQUEMA R1 (#285, V-03) LA COPIA YA NO ES BYTE A BYTE: el DROP/CREATE del trigger de
# evento unico va por esquema_ddl(). Se busca la migracion CON ESA MISMA SUSTITUCION, contada
# == 1 como hace migracion_en_linea() en tests/test_partitioning_postgres.py:19, y si no, la
# copia literal de antes de #285. Se repite aqui y no se importa del test porque el check corre
# sobre arboles sin ese test (K16-control). Si la envoltura cambia otra vez, NOMED, no VERDE.
def envuelta(m):
    for viejo, nuevo in (
        ("DROP TRIGGER IF EXISTS liquidations_realtime_event_unique_trigger\n    ON liquidations_realtime;\n"
         "CREATE TRIGGER liquidations_realtime_event_unique_trigger",
         "SELECT esquema_ddl($ddl$CREATE TRIGGER liquidations_realtime_event_unique_trigger"),
        ("FOR EACH ROW EXECUTE FUNCTION enforce_liquidation_event_unique();",
         "FOR EACH ROW EXECUTE FUNCTION enforce_liquidation_event_unique()$ddl$);"),
    ):
        if m.count(viejo) != 1:
            return None
        m = m.replace(viejo, nuevo)
    return m

# DESDE FIN1-N1 la copia va ademas sin ensure_temporal_partitions ni drop_expired_temporal_partitions.
def sin_funciones(m):
    if m is None:
        return None
    a, b = (m.find(f"CREATE OR REPLACE FUNCTION {f}_temporal_{q}(") for f, q in (("ensure", "partitions"), ("apply", "retention")))
    return m[:a] + m[b:] if 0 <= a < b else None

i = -1
for forma, m in (("SIN_FUNCIONES", sin_funciones(envuelta(mig))), ("ENVUELTA", envuelta(mig)), ("LITERAL", mig)):
    if m is not None and texto.count(m) == 1:
        i, mig = texto.find(m), m
        break
if i < 0:
    print("SINREGION")
    raise SystemExit
r_ini = texto[:i].count("\n") + 1
r_fin = r_ini + mig.count("\n")

# ESQUEMA R1 (#285) envolvio 115 CREATE en `SELECT esquema_ddl($ddl$CREATE ...$ddl$);`. Sin el
# prefijo opcional el analizador dejaba de verlos: con el schema.sql de main contaba 85 objetos
# donde 6c5b193 daba 198, y un duplicado envuelto no se comparaba con nada.
RE_C = re.compile(
    r"^\s*(?:SELECT\s+esquema_ddl\(\$ddl\$\s*)?CREATE\s+(?:OR\s+REPLACE\s+)?"
    r"(TABLE|INDEX|UNIQUE\s+INDEX|FUNCTION|VIEW|MATERIALIZED\s+VIEW|TYPE|TRIGGER|SCHEMA|EXTENSION)\s+"
    r"(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][A-Za-z0-9_.]*)", re.IGNORECASE)

def cuerpo(ini):
    i, trozo, dolar = ini - 1, [L[ini - 1]], 0
    while i + 1 < len(L):
        i += 1
        trozo.append(L[i])
        dolar += L[i].count("$$")
        if dolar >= 2 and L[i].rstrip().endswith(";"):
            break
        if dolar == 0 and L[i].rstrip().endswith(";") and len(trozo) > 1:
            break
    return trozo

def tokens(t):
    # SE COMPARA EL CUERPO ENTERO COMO FLUJO DE TOKENS, no linea a linea: medir por linea
    # cuenta como diferencia el sitio donde alguien partio la linea. Ademas se pegan los
    # literales adyacentes ('a' 'b' -> 'ab'), que es lo que hace PostgreSQL.
    #
    # EL SEGUNDO .split() NO SOBRA. La primera version juntaba las lineas ya colapsadas con
    # " ".join(...), y una linea EN BLANCO aporta "" y deja DOS espacios seguidos: dos
    # cuerpos identicos con los blancos en distinto sitio salian divergentes. Dio 2
    # divergencias donde hay 1, y el control no lo cazo porque ningun fixture tenia los
    # blancos desplazados. Ahora hay uno (N5).
    txt = " ".join(x for x in t if not x.strip().startswith("--"))
    txt = " ".join(txt.split())
    # la envoltura de esquema_ddl() no es cuerpo: envuelta o no, la orden es la misma.
    txt = re.sub(r"^SELECT esquema_ddl\(\$ddl\$\s*", "", txt)
    txt = re.sub(r"\$ddl\$(?:\s*,\s*'[^']*')?\s*\);", ";", txt)
    return re.sub(r"' '", "", txt)

# SOLO LO DE FUERA DE LA REGION. Dentro no se mira, y no por pereza: lo de dentro no es un
# duplicado sino la migracion copiada byte a byte, y ya lo vigila quien debe (ver cabecera).
obj = {}
for n, l in enumerate(L, 1):
    if r_ini <= n <= r_fin:
        continue
    m = RE_C.match(l)
    if m:
        obj.setdefault((" ".join(m.group(1).upper().split()), m.group(2).lower()), []).append(n)

total = len(obj)
dups = {k: v for k, v in obj.items() if len(v) > 1}
diverge, iguales = [], []
for (tipo, nom), ls in sorted(dups.items()):
    cuerpos = [tokens(cuerpo(x)) for x in ls]
    etq = f"{tipo.lower()} {nom} ({','.join(map(str, ls))})"
    (diverge if len(set(cuerpos)) > 1 else iguales).append(etq)
print(f"REGION {r_ini} {r_fin} {forma}")
print(f"TOTAL {total}")
print(f"DIVERGEN {len(diverge)}")
for d in diverge:
    print(f"  D {d}")
print(f"IGUALES {len(iguales)}")
for i in iguales:
    print(f"  I {i}")
PY
); rc_dup=$?
if [ "$rc_dup" != "0" ]; then
  echo "NO MEDIDO: no se pudo analizar schema.sql: $(printf '%s' "$dup" | tail -1 | cut -c1-110)"; exit 2
fi
# SI LA REGION NO ESTA, NO SE MIDE. Sin ella no se puede excluir, y el check reportaria como
# duplicados los cinco objetos que la migracion crea -que es justo el error que costo la
# puerta-. Ademas, si no esta, el que tiene que hablar es el test, no este check.
case "$dup" in
  SINREGION*) echo "NO MEDIDO: sql/schema.sql ya no contiene la migracion incrustada (ni envuelta como en #285 ni literal); eso lo juzga tests/test_partitioning_postgres.py, no este check"; exit 2 ;;
esac
r_ini=$(printf '%s\n' "$dup" | awk '/^REGION/{print $2}')
r_fin=$(printf '%s\n' "$dup" | awk '/^REGION/{print $3}')
r_forma=$(printf '%s\n' "$dup" | awk '/^REGION/{print $4}')
n_obj=$(printf '%s\n' "$dup" | awk '/^TOTAL/{print $2}')
n_div=$(printf '%s\n' "$dup" | awk '/^DIVERGEN/{print $2}')
n_ig=$(printf '%s\n' "$dup" | awk '/^IGUALES/{print $2}')
# CERO OBJETOS NO ES CERO DEFECTOS: si el analizador deja de reconocer los CREATE, cero
# duplicados es indistinguible de un fichero limpio. Sin sujeto, NOMED.
[ "${n_obj:-0}" -ge 50 ] || { echo "NO MEDIDO: solo $n_obj objetos CREATE en schema.sql; el analizador no esta reconociendolos"; exit 2; }
if [ "${n_div:-0}" -gt 0 ]; then
  fallos="$fallos $n_div objeto(s) de schema.sql declarados dos veces con cuerpos DISTINTOS -el ultimo pisa al primero en silencio-:$(printf '%s\n' "$dup" | sed -n 's/^  D /  /p' | tr '\n' ' ')"
fi

# --- 2 · lo unico que borra por diseno tiene que estar cubierto -------------------------
cubierto=$(grep -rl 'app\.partitioning\|from app import partitioning' "$REPO/tests/" 2>/dev/null | wc -l)
[ "$cubierto" -ge 1 ] || fallos="$fallos; ningun test importa app/partitioning, que es lo unico que borra por diseno"

# --- 3 y 4 · el oraculo VIVO contra 140 -------------------------------------------------
vivas=$("$PRODSQL" "SELECT count(*) FROM pg_proc WHERE proname='ensure_temporal_partitions'" 2>/dev/null | grep -E '^[0-9]+$' | head -1)
[ -n "$vivas" ] || { echo "NO MEDIDO: prodsql no respondio (${fallos:-canal})"; exit 2; }
[ "$vivas" -eq 1 ] || fallos="$fallos; en 140 hay $vivas funciones ensure_temporal_partitions"

# Si manana alguien anade una tabla particionada y no entra en las dos funciones, se queda sin particiones nuevas y sin
# retencion, en silencio. Una linea por tabla: nombre|esta en ensure|esta en drop. Y al final, FIN|<n>|<nombres sin tabla>.
vivo=$("$PRODSQL" "WITH f AS (
  SELECT e.pronamespace AS esquema, regexp_replace(e.prosrc, '--[^[:cntrl:]]*', '', 'g') AS crea,
         coalesce((SELECT regexp_replace(d.prosrc, '--[^[:cntrl:]]*', '', 'g') FROM pg_proc d
         WHERE d.proname='drop_expired_temporal_partitions' AND d.pronamespace=e.pronamespace LIMIT 1), '') AS tira
    FROM pg_proc e WHERE e.proname='ensure_temporal_partitions' LIMIT 1
), t AS (
  SELECT c.relname::text AS tabla, f.crea, f.tira FROM f JOIN pg_class c ON c.relnamespace=f.esquema
   WHERE c.relkind='p' AND NOT c.relispartition
), l AS (
  SELECT 1 AS orden, tabla||'|'||(position(quote_literal(tabla) IN crea)>0)::int||'|'||(position(quote_literal(tabla) IN tira)>0)::int AS linea FROM t
  UNION ALL
  SELECT 2, 'FIN|'||(SELECT count(*) FROM t)||'|'||coalesce((SELECT string_agg(m[1], ' ' ORDER BY m[1])
    FROM f, regexp_matches(split_part(split_part(crea, 'ARRAY[', 2), ']', 1), '''([a-z_]+)''', 'g') m
   WHERE m[1] NOT IN (SELECT tabla FROM t)), '')
) SELECT linea FROM l ORDER BY orden, linea" 2>/dev/null)
fin=$(printf '%s\n' "$vivo" | grep -E '^FIN\|[0-9]+\|')
n_tablas=$(printf '%s\n' "$fin" | cut -d'|' -f2)
sin_tabla=$(printf '%s\n' "$fin" | cut -d'|' -f3)
if [ "$vivas" -ge 1 ]; then
  # Sin tablas particionadas, o con menos lineas de las que dice el FIN, no hay sujeto: NOMED, no VERDE.
  [ "${n_tablas:-0}" -ge 1 ] || { echo "NO MEDIDO: el catalogo de 140 no da ninguna tabla particionada (${fallos:-canal})"; exit 2; }
  while IFS='|' read -r t crea tira; do
    [ "$t" = FIN ] && continue
    GESTIONADAS="$GESTIONADAS $t"
    [ "$crea" = 1 ] || fallos="$fallos; ensure_temporal_partitions no gestiona $t: sin particion nueva, sus escrituras fallan"
    [ "$tira" = 1 ] || fallos="$fallos; drop_expired_temporal_partitions no gestiona $t: sin retencion"
  done <<< "$vivo"
  [ "$(printf '%s' "$GESTIONADAS" | wc -w)" -eq "$n_tablas" ] || { echo "NO MEDIDO: 140 dice $n_tablas tablas particionadas y llegaron $(printf '%s' "$GESTIONADAS" | wc -w)"; exit 2; }
fi

[ -z "${fallos# }" ] || { printf '%s\n' "${fallos#; }" | sed 's/^ //'; exit 1; }
echo "ningun objeto de schema.sql diverge consigo mismo (de $n_obj CREATE fuera de la migracion incrustada), $cubierto test(s) sobre partitioning, y las funciones vivas gestionan las $n_tablas tablas particionadas"
[ -z "$sin_tabla" ] || printf '  AVISO, no defecto: la funcion nombra tablas que 140 no tiene (un esquema a medias o por aplicar): %s\n' "$sin_tabla"
printf '  la migracion incrustada (lineas %s-%s, copia %s) NO se mira aqui: es %s copiado,\n' \
  "$r_ini" "$r_fin" "$r_forma" "sql/migrations/20260809_temporal_partitioning.sql"
printf '  y que siga siendolo lo exige tests/test_partitioning_postgres.py:275 con migracion_en_linea(MIGRATION) in schema.\n'
if [ "${n_ig:-0}" -gt 0 ]; then
  printf '  DEUDA, no defecto: %s objeto(s) FUERA de la region declarados dos veces con el MISMO cuerpo. Se cuenta, no enrojece.\n' "$n_ig"
  printf '%s\n' "$dup" | sed -n 's/^  I /    /p'
fi
exit 0
