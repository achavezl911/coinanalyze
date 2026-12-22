# DECLARADA · `GET /api/scalp/execution-cost`

> **Capa DECLARADA · se escribe A MANO.** El generador la lee, no la escribe.
> La ficha derivada es [`rutas/api-scalp-execution-cost.md`](../rutas/api-scalp-execution-cost.md).
> Cada afirmacion lleva su cita. Lo que no se pueda sostener va PENDIENTE con su motivo.

## PREGUNTA

Contesta **1** de las 66 preguntas de la bateria (`entregas/20260904-2100-bateria-trader.md`), segun la propia bateria:

- **P4.1** — ¿Cuánto me cuesta entrar con MI tamaño?  
  <sub>`entregas/20260904-2100-bateria-trader.md:168`</sub>

## VENTANA

**PENDIENTE de familia.** parametros ['entry', 'exchange', 'fee_bps_per_side', 'funding_bps', 'order_type', 'profile', 'size_usd', 'sizes', 'stop', 'symbol', 'target']: no encaja en 1/2/3 sin leerla

Declara su ventana con estas claves, derivadas de los campos que publica:

- `as_of` — literal en app/scalp_logic.py:5154
- `stale_after_seconds` — literal en app/scalp_logic.py:5155

## PROMESA

### La promesa que comparte casi toda la familia `/api/scalp/*`

**Publica SU EDAD y EL UMBRAL con el que hay que juzgarla, en vez de dejar que el
consumidor lo suponga.** Medido en la foto (`entregas/20260904-foto-prod-1.json`, 2026-09-04T22:34:11Z): las rutas de esta familia traen
`status` junto a alguna forma de `age`/`lag` y su `stale_after_seconds` o
`max_age_seconds`. Es lo que convierte "este numero es viejo" en una comprobacion y no en
una opinion.

*Que significa no cumplirlo:* publicar un valor rancio indistinguible de uno vivo. Es
**P0.9** de la bateria — *"si el proveedor esta caido, ¿me entero o veo el ultimo valor
congelado?"* — y su respuesta solo puede darla la propia ruta, porque nadie de fuera sabe
cuanto es demasiado para ESTE dato.

### Lo propio de esta ruta

**PROMESA · el coste es POR VENUE y la ruta dice explicitamente que no hay uno combinado.**
En la foto: `note = "coste por venue; no existe 'combined'…"`, `venues = [2]` con su
`exchange`, `ts`, `age_seconds` y `status` cada uno, `as_of`,
`stale_after_seconds = 30.0`, `status = "VALID"`.

Es la respuesta directa a la trampa de **P4.1**: dos rutas con dos definiciones de "coste".
Esta lo resuelve **negandose a promediar** y diciendolo en el cuerpo.

*Que significa no cumplirlo:* que apareciera un coste "combinado" sin decir de que libro
sale. Un coste medio de dos libros distintos no es el coste de ninguna operacion real.

**PROMESA · valida el tamaño en vez de recortarlo en silencio.**
`422 · "hasta 8 tamanios, cada uno entre 0 y 5.000.000 USD"` para `sizes`, y para `size_usd`
`422 · "size_usd debe ser un número de USD mayor que 0 y hasta 5.000.000"` (`tamano_pedido`, `app/rutas/scalp.py`).

**PROMESA · `assessment` es el coste de la orden ENTERA, en el mercado pedido y en los dos lados (L33, 2026-12-22).**
Spread y slippage salen de la misma foto de `orderbook_depth` del `exchange` pedido (Z4-01); sin nombrarlo es `bybit`
y `assessment.inputs.exchange` lo dice (L33-R: decision del operador; `/api/hypothesis` hace lo mismo). La ida y
vuelta es: spread una vez + slippage de comprar + slippage de vender el mismo nominal, cada uno en su
lado, + las dos comisiones (Z4-03). La salida se mide sobre el libro de hoy: es un supuesto y `note` lo
dice. `verdict` y las bandas solo salen si el libro cubre todo el nominal en la compra y en la venta; lo
comprueba `execution_assessment` en los propios recorridos, no se fia de quien llama (Z4-02, Z3-15).

Si falta algo es `SIN EVALUAR` y `missing_inputs` dice que: ademas de `entrada`, `objetivo`, `stop`,
`comision` y `tamaño`, puede decir `spread de una foto fresca del
mercado` (no hay foto, es vieja, le falta un lado o esta cruzada) y `profundidad de compra` / `de venta
para todo el tamaño` (con «no cabe en los niveles guardados del libro: N», o sin ello si no hay recorrido, p. ej.
`size_usd` no esta en `sizes`). Que no quepa en los N niveles guardados no dice que el mercado no la tenga. El coste parcial se sigue sirviendo en
`cost_components_bps` y `total_cost_bps`, sin banda.

*Que significa no cumplirlo:* lo que habia. Bybit a 30 pb se cobraba con el spread de 1 pb de Binance, y
una orden cubierta al 1 % salia `aceptable`. Lo clava `tests/test_l33_coste_ejecucion.py`.

Consumidores: `static/js/07-decision-y-ciclos.js:356` (**la llama el panel**, sin mercado ni plan: pinta
`venues` y no lee `assessment`), `K43-foto-unica.sh:165`, K79 (`venues`: que tamaño cabe).


## SUPERFICIE

**Superficie de producto**, medido.

- **panel**: `static/js/07-decision-y-ciclos.js:356`
