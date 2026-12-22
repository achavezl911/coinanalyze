"""Un `sync` de mentira para los bancos de tools/archivo/archiva.sh (LR4 punto 2).

`sync -f` espera a TODO lo pendiente del sistema de ficheros, tambien a lo que escriben otros: con el disco del servidor
saturado las pruebas morian a los 120 s sin que el guion tuviera nada mal. El doble no espera a nadie y apunta cada llamada;
`revisa` exige que siga siendo una por fichero, sobre su nombre definitivo y ANTES de su linea del manifiesto.
"""

from __future__ import annotations

from pathlib import Path

# cuantos argumentos | cuales | como estaba el fichero al llamar | lineas del manifiesto en ese momento
_GUION = r"""#!/bin/bash
f=${!#}; como=falta
[ -f "$f" ] && como=entero && { gzip -t "$f" 2>/dev/null || como=roto; }
printf '%s|%s|%s|%s\n' "$#" "$*" "$como" "$(wc -l < "$SYNC_MANIFIESTO")" >> "$SYNC_APUNTES"
exit "${SYNC_RC:-0}"
"""


class DobleSync:
    def __init__(self, falsos: Path, manifiesto: Path) -> None:
        """`falsos` va delante en el PATH del guion."""
        self.apuntes = falsos.parent / "sync.apuntes"
        self.apuntes.write_text("")
        (falsos / "sync").write_text(_GUION)
        (falsos / "sync").chmod(0o755)
        self.env = {"SYNC_APUNTES": str(self.apuntes), "SYNC_MANIFIESTO": str(manifiesto)}
        self.manifiesto, self.vistas = manifiesto, 0

    def nuevas(self) -> list[str]:
        """Las llamadas desde la ultima vez que se pregunto."""
        todas = self.apuntes.read_text().splitlines()
        salida, self.vistas = todas[self.vistas:], len(todas)
        return salida

    def revisa(self, salida: str) -> None:
        """Una llamada por cada «ok» de la salida del guion, en su orden, y cada una con el manifiesto aun sin su linea."""
        hechas = [li.split()[1] for li in salida.splitlines() if li.startswith("ok ")]
        llamadas = [c.split("|") for c in self.nuevas()]
        assert len(llamadas) == len(hechas), (llamadas, hechas)
        antes = len(self.manifiesto.read_text().splitlines()) - len(hechas) if hechas else 0
        for i, ((n, args, como, lineas), tabla) in enumerate(zip(llamadas, hechas, strict=True)):
            opcion, _, ruta = args.partition(" ")
            f = Path(ruta)
            assert (n, opcion, como) == ("2", "-f", "entero"), args
            assert f.is_relative_to(self.manifiesto.parent) and f.name.startswith(f"{tabla}-") and f.name.endswith(".tsv.gz"), args
            assert int(lineas) == antes + i, f"{f.name}: su linea del manifiesto no va despues del sync"
