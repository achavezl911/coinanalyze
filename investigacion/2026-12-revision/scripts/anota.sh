set -eu
f=preregistro/$1.md
if grep -Fq "$f" PREREGISTROS.tsv; then exit 1; fi
hora=$(date -u +%FT%TZ)
printf '%s\t%s\t%s\n' "$hora" "$f" "$(sha256sum "$f"|cut -d' ' -f1)" >> PREREGISTROS.tsv
echo "# $hora" >> COMANDOS.sh
echo "verifica $f" >> COMANDOS.sh
