#!/bin/bash
# Anota un preregistro en PREREGISTROS.tsv ANTES de la primera corrida: fichero, sha256, hora UTC, familia, autor.
# uso: bash registra.sh <fichero de preregistro> <familia> <autor> [PREREGISTROS.tsv]
set -eu
f="$1"; fam="$2"; autor="$3"
raiz="$(cd "$(dirname "$0")/.." && pwd)"
tsv="${4:-$raiz/PREREGISTROS.tsv}"
[ -f "$tsv" ] || printf 'fichero\tsha256\thora_utc\tfamilia\tautor\n' > "$tsv"
sha="$(sha256sum "$f" | cut -d' ' -f1)"
rel="$(realpath --relative-to="$raiz" "$f")"
printf '%s\t%s\t%s\t%s\t%s\n' "$rel" "$sha" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$fam" "$autor" >> "$tsv"
tail -1 "$tsv"
