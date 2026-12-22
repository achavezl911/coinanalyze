#!/bin/bash
# Pone en los derivados los meses reparados y guarda los que habia. Lo corre el OPERADOR.
#   uso: bash investigacion/historia/poner_en_sitio.sh             cambia los ficheros de la lista
#        bash investigacion/historia/poner_en_sitio.sh --deshacer  deja todo como estaba
#   entorno: NUEVO (/datos/derivados/v2-reparado), VIEJO (/datos/derivados/v2), ANTES (/datos/derivados/v2-antes),
#            SOLO (regex sobre la ruta: cambia solo esas; vacio = todas)
# La lista es NUEVO/_control/cambios.tsv (lista_cambios.py): ruta, sha256 nuevo, sha256 que tiene que haber hoy en VIEJO
# («-» = no existe). Antes de tocar nada se comprueba todo: si un solo sha no es el de la lista, no empieza.
# Cada fichero se cambia de una vez (rename): quien abra VIEJO ve el de antes o el nuevo, nunca ninguno.
# Si algo falla a mitad, se deshace solo. Salidas: 0 hecho; 2 mal uso; 3 no ha empezado; 4 fallo y deshecho;
# 5 fallo y NO se pudo deshacer (mirar ANTES/_diario.tsv).
set -u -o pipefail
NUEVO=${NUEVO:-/datos/derivados/v2-reparado}; VIEJO=${VIEJO:-/datos/derivados/v2}
ANTES=${ANTES:-/datos/derivados/v2-antes}; SOLO=${SOLO:-}
PROC=${PROC:-/proc}  # solo para las pruebas: otra carpeta con la forma de /proc
LISTA="$NUEVO/_control/cambios.tsv"; DIARIO="$ANTES/_diario.tsv"
no() { echo "NO SE HA TOCADO NADA: $*" >&2; exit 3; }
sha() { local s; s=$(sha256sum -- "$1") || return 1; echo "${s%% *}"; }

# Quien tiene abierto algo de VIEJO. Lo que no se puede mirar tambien cuenta: no se da por cerrado.
abiertos() {  # sin grep -q: con pipefail, cortar la tuberia haria pasar por cerrado un proceso con muchos ficheros
  local p pid uid real; real=$(readlink -f "$VIEJO") || return 0
  for p in "$PROC"/[0-9]*; do
    pid=${p##*/}; [ "$pid" = "$$" ] && continue
    uid=$(stat -c %u "$p" 2>/dev/null) || continue
    if [ -r "$p/fd" ] && [ -x "$p/fd" ] && [ -r "$p/maps" ]; then
      { find "$p/fd/" "$p/cwd" -maxdepth 1 -type l -printf '%l\n'; sed -n 's|^[^/]*/|/|p' "$p/maps"; } 2>/dev/null |
        grep -E "^${real//./\\.}(/|$)" > /dev/null && echo "proceso $pid ($(tr '\0' ' ' < "$p/cmdline" 2>/dev/null | cut -c1-80))"
    elif [ "$uid" -ge 1000 ] && [ "$uid" -lt 60000 ] && [ -d "$p" ]; then
      echo "proceso $pid del usuario $uid: no se puede mirar que tiene abierto (correr con sudo)"
    fi
  done
  return 0
}

# Vuelve a poner lo guardado. Repetible: lo que ya esta en su sitio se salta.
deshaz() {
  local rel nuevo viejo mal=0
  while IFS=$'\t' read -r rel nuevo viejo; do
    rm -f -- "$VIEJO/$rel.nuevo"
    if [ "$viejo" = "-" ]; then
      if [ -e "$VIEJO/$rel" ]; then
        [ "$(sha "$VIEJO/$rel")" = "$nuevo" ] || { echo "no es el que se puso, no se borra: $rel" >&2; mal=1; continue; }
        rm -f -- "$VIEJO/$rel" || mal=1
      fi
    elif [ -e "$ANTES/$rel" ]; then
      [ "$(sha "$ANTES/$rel")" = "$viejo" ] || { echo "el guardado no casa: $rel" >&2; mal=1; continue; }
      # si el cambio no llego a hacerse, los dos nombres son el mismo fichero (ln): mv se niega
      if [ "$ANTES/$rel" -ef "$VIEJO/$rel" ]; then rm -f -- "$ANTES/$rel" || mal=1
      else mv -f -- "$ANTES/$rel" "$VIEJO/$rel" || mal=1; fi
    fi
    if [ "$viejo" != "-" ] && [ "$(sha "$VIEJO/$rel")" != "$viejo" ]; then echo "no ha vuelto: $rel" >&2; mal=1; fi
  done < "$DIARIO"
  [ "$mal" = 0 ] || return 1
  rm -f -- "$DIARIO"; find "$ANTES" -type d -empty -delete
}

[ $# -le 1 ] && { [ $# = 0 ] || [ "$1" = "--deshacer" ]; } || { sed -n '2,5p' "$0" >&2; exit 2; }
[ -d "$VIEJO" ] || no "no existe $VIEJO"
exec 9> "$(dirname "$VIEJO")/.poner_en_sitio.cerrojo" || no "no se puede escribir junto a $VIEJO"
flock -n 9 || no "ya hay otra en marcha"
quien=$(abiertos); [ -z "$quien" ] || no "hay procesos con ficheros de $VIEJO abiertos:"$'\n'"$quien"

if [ "${1:-}" = "--deshacer" ]; then
  [ -f "$DIARIO" ] || no "no hay nada que deshacer ($DIARIO no existe)"
  n=$(wc -l < "$DIARIO"); deshaz || { echo "NO se ha podido deshacer todo: mirar $DIARIO" >&2; exit 5; }
  echo "deshecho: $n ficheros como estaban, con su sha256 comprobado"; exit 0
fi

[ -f "$LISTA" ] || no "falta $LISTA"
[ ! -e "$DIARIO" ] || no "ya hay un cambio hecho o a medias en $ANTES: --deshacer primero"
n=0; tmp=$(mktemp) || no "sin fichero temporal"; trap 'rm -f "$tmp"' EXIT
while IFS=$'\t' read -r rel nuevo viejo; do
  [ "$rel" = ruta ] && continue
  [ -z "$SOLO" ] || [[ "$rel" =~ $SOLO ]] || continue
  case "$rel" in /*|*..*|"") no "ruta rara en la lista: $rel";; esac
  [ "$(sha "$NUEVO/$rel" 2>/dev/null)" = "$nuevo" ] || no "el nuevo no es el de la lista: $rel"
  if [ "$viejo" = "-" ]; then [ ! -e "$VIEJO/$rel" ] || no "en $VIEJO hay un fichero que la lista no espera: $rel"
  else [ "$(sha "$VIEJO/$rel" 2>/dev/null)" = "$viejo" ] || no "el de hoy no es el de la lista: $rel"; fi
  printf '%s\t%s\t%s\n' "$rel" "$nuevo" "$viejo" >> "$tmp"; n=$((n + 1))
done < "$LISTA"
[ "$n" -gt 0 ] || no "ningun fichero que cambiar"
mkdir -p "$ANTES" && cp -- "$tmp" "$DIARIO" || no "no se puede escribir en $ANTES"

falla() {
  echo "FALLO en $1: se deshace" >&2; trap - INT TERM HUP
  if deshaz; then echo "deshecho: todo como estaba" >&2; exit 4; fi
  echo "NO se ha podido deshacer todo: mirar $DIARIO" >&2; exit 5
}
trap 'falla "una senal"' INT TERM HUP
while IFS=$'\t' read -r rel nuevo viejo; do
  d=$(dirname "$rel"); mkdir -p "$ANTES/$d" "$VIEJO/$d" || falla "$rel"
  # guardar es un enlace al mismo fichero; el rename de despues solo cambia el nombre de VIEJO
  [ "$viejo" = "-" ] || ln -- "$VIEJO/$rel" "$ANTES/$rel" || falla "$rel"
  cp -- "$NUEVO/$rel" "$VIEJO/$rel.nuevo" || { rm -f -- "$VIEJO/$rel.nuevo"; falla "$rel"; }
  [ "$viejo" = "-" ] || [ "$(id -u)" != 0 ] || chown --reference="$ANTES/$rel" -- "$VIEJO/$rel.nuevo"
  mv -f -- "$VIEJO/$rel.nuevo" "$VIEJO/$rel" || { rm -f -- "$VIEJO/$rel.nuevo"; falla "$rel"; }
done < "$DIARIO"
while IFS=$'\t' read -r rel nuevo viejo; do
  [ "$(sha "$VIEJO/$rel")" = "$nuevo" ] || falla "$rel (sha del puesto)"
  [ "$viejo" = "-" ] || [ "$(sha "$ANTES/$rel")" = "$viejo" ] || falla "$rel (sha del guardado)"
done < "$DIARIO"
echo "hecho: $n ficheros cambiados; los de antes estan en $ANTES; para volver: --deshacer"
