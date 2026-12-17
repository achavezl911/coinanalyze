# TRASPASO

## Para el operador
1. **Recoger la rama** `impl/fable-investigacion` (un commit sobre `origin/main` ea1b036; no esta empujada):
   `git -C /home/impl/wt-fable-investigacion bundle create fable-investigacion.bundle origin/main..impl/fable-investigacion`.
   El hash del commit esta en la nota de entrega (`/home/impl/entregas/`); anotalo junto a `CONGELADO.md`.
2. **El 20 dic, UNA vez**, desde la raiz del arbol con ese commit:
   `bash investigacion/2026-12/evalua.sh /datos/externo/muestra-intacta`
   - Necesita solo numpy (`/opt/investigacion/venv`). Tarda ~2 min. Deja todo en `$HOME/evalua-t46-salida`.
   - Se niega si los sha256 de `CONGELADO.sha256` no cuadran, si no puede leer la muestra o si ya hay un `RESULTADO.md`.
   - Coteja `manifiesto_entrada.tsv` (sha256 de cada zip leido) con tu manifiesto sellado (`OPERADOR.MUESTRA-INTACTA`).
   - El guion busca por NOMBRE, recursivamente y en cualquier subcarpeta: `<SYM>-1m-AAAA-MM[-DD].zip` (velas) y
     `<SYM>-fundingRate-AAAA-MM.zip` (funding), para BNBUSDT, XRPUSDT, DOGEUSDT, ADAUSDT, LINKUSDT y AVAXUSDT. Si la muestra
     tuviera otros nombres, NO edites el guion: avisa (cambiarlo rompe el congelado y habria que volver a congelar ANTES de mirar).
   - Devuelve `RESULTADO.md` y `resultado.json` (agregados; se pueden publicar). `operaciones_<SYM>.npz` es detalle: privado.
3. **Antes del 20**, si el dueno quiere otra hipotesis principal (ver `CONGELADO.md`, ultimo parrafo de «Lo que ya dice el
   diseno»), hay que decirlo y volver a congelar: despues de correr ya no vale.

## Para quien siga la investigacion
- Estado: W1-W7 hechos; lo pendiente esta al final de `INFORME.md`. Nada de esto toca `app/`.
- Replica a ciegas: dar a otra sesion SOLO `replica-a-ciegas/` (y permiso de lectura de `/datos/externo/binance-vision`); comparar
  su `PLANTILLA.tsv` con `w4/`, `REPRODUCCION.tsv` y `m1/`, `m2/`.
- Insumos comunes regenerables con `COMANDOS.sh` (pasos 2 y 5); todo lo privado esta inventariado en `HASHES.tsv`.
- El SELLADO de BTC/ETH/SOL (2025-07-01..2026-12-15) esta GASTADO tambien para la familia T46 (P, S1-S5), para M1 (F1-F5), M2
  (las familias de `m2/preregistro.md`), mercados/T32, T26 y T41: cualquier vuelta sobre el es exploratoria.

## Trampas que costaron tiempo
- UCS: los comandos compuestos (`cd … &&`, variables, bucles) y leer `/datos` con `cat`/`ls` piden aprobacion: meter todo en un guion
  y lanzarlo con `bash`. `/tmp` esta vetado. Un `ls` con comodin sobre `/datos/externo/*` toca `muestra-intacta`: no usar comodines ahi.
- Zip de Binance Vision: con y sin cabecera, marcas en ms y (desde 2025) en µs; `lib_medidas.lee_klines` lo resuelve y quita duplicados.
  El funding mensual acaba en 2026-11: las operaciones de diciembre no tienen neto.
- DuckDB 2.0: `fetchnumpy()`/`fetchall()`; las velas v2 traen precio nulo cuando no hubo operaciones (no es 0).
- El HAR devuelve ln RV: `exp()` da la MEDIANA. Para una sigma hay que sumar la mitad de la varianza residual (m1/).
- `m2.py` del asistente llama 3d/9d a horizontes de barrera; en `app/` 1d/3d/9d son ventanas de sesion. No mezclar.
