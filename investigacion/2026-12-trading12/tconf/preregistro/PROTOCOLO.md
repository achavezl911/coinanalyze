# Protocolo del envoltorio de la lectura futura de tfluc

Escrito antes de programar y antes de medir nada, con el estudio congelado en `ffa48067` (2026-12-22T21:40Z, antes del primer día futuro). No hay hipótesis de mercado nuevas: aquí solo se
decide CÓMO se quita un dato malo y CUÁNDO se puede leer. Quien manda, en este orden: el preregistro de tfluc (`00-comun`, `E`, `F`, `G`, `R`, `Z-confirmacion`), la regla del dato
futuro del operador (`REGLA-DATO-FUTURO.md`, versión 4, commit `99efb327`) y el encargo.

## Qué es un hueco
Una lista (`huecos/<lectura>.tsv`) con su fuente en cada fila, hecha mirando la cinta, las velas y el OI, nunca un resultado. Tipos: `cinta` (compra, venta y volumen de un mercado), `precio`,
`oi` y `libro` (profundidad pública). La lista dice también hasta dónde se ha revisado cada tipo; sin esa declaración para toda la ventana y su mirada atrás no se lee. Un minuto que `base.py` deja sin
dato es un hueco aunque no esté en la lista. Hueco = NaN, nunca 0.

## Los cuatro puntos
- **(a)** Los huecos se ponen en una copia de lo que deja `base.py` y antes de medir. La base entera no se toca. La cinta del contado de Binance lleva también su precio (`sc` sale de ella).
- **(b)** OI: tras una racha de lecturas que faltan, las de los 30 minutos siguientes que se separan más de un 10 % de la última buena anterior a la racha se quitan. `base.py` ya ha convertido los ceros en
  «no hay», así que cuenta como racha cualquier lectura que falta (más estricto que la regla, nunca menos). Solo desde la mirada atrás de la ventana: lo anterior se ajusta como está congelado.
- **(c)** T58 (C35, C36): fuera toda ventana `[T − 1 min, T + 3 días + 60 min)` con un minuto sin precio. Es la ventana que el propio código congelado exige al final del dato, y es FIJA: acortarla cuando el toque
  llega pronto sería elegir por lo que pasó. R2 mira además 7 días atrás cuándo se visitó el nivel y lee un minuto sin precio como «no se visitó»: para C36 la ventana empieza en `T − 168 h`. Se marca con
  la señal que ya usa el código congelado para «ventana sin dato» (`t1 = −2`), a la zona y a su placebo por igual, y se cuentan.
- **(d)** Segundos (C18, C19): si a un día le falta un solo minuto de cinta o de precio de Binance BTC, en futuros o en contado, el día entero queda sin dato en los dos.

## Cuándo se lee
- Fecha, umbrales, Holm, semilla y cobertura (95 % por serie, medida DESPUÉS de poner los huecos): los de tfluc. Mínimo por celda: `n >= 30` y `n_ef >= 30` (00-comun, «SIN CALIBRAR»). `n_ef` cuenta solo casos con dato.
- **Las reglas congeladas no admiten leer por partes**: la lectura es una («cada una UNA vez»), Holm va sobre todas sus celdas, una celda sin dato cuenta con p = 1 y sale NO CONFIRMADA, y el sello es por lectura.
  Por eso, si UNA celda no llega a su mínimo, espera la lectura entera y no se gasta nada.
- Decide el resultado con los huecos puestos. Al lado, sin decidir, el de todos los días (regla del dato, sección 4).

## Dos órdenes
- `mira`: días que hay, huecos y su porqué, `n` y `n_ef` de cada celda, y desde cuándo se podría leer. No calcula ningún efecto: cuenta casos con las piezas congeladas que los definen.
- `lee`: una vez. Sella antes de medir (lista, estudio, código, insumos y base con huecos) y también en el `LEIDO.tsv` del estudio, para que `confirma.py` solo se niegue. Si se corta, solo se puede terminar esa misma
  lectura con los mismos bytes. Dos a la vez: la segunda se niega.

## Cómo se prueba
Futuro inventado: los días 2023-11-24..2026-01-04 movidos 1.085 días (155 semanas) hasta 2026-11-13..2028-12-24. Ningún día real posterior al 2026-11-12. Limpio: las 32 celdas (y las 4 de 2028) iguales a
`confirma.py` solo. Con cada tipo de hueco y con todos: seis celdas (C2, C18, C19, C20, C26, C35) contra una cuenta aparte. Los casos (a)-(d) en rojo con `confirma.py` solo y en verde con el envoltorio. Lo que
imprime y deja `mira`, buscado contra todas las cifras de la lectura. Dos lecturas a la vez, un corte a la mitad y al menos 8 fallos plantados.
Las cifras de ese futuro inventado son de datos de selección ya gastados: comprueban la máquina, no confirman nada.

## Enmienda 1 (2026-12-23, antes de leer ningún día de la ventana)
- El estudio se repitió sobre la cinta reparada y salieron del congelado C11 y C12: donde arriba pone «las 32 celdas» son **30**, y con las 4 de 2028, 34. La lista de celdas y huellas sigue siendo un solo fichero, `estudio/tfluc.json`.
- El estudio tiene dos reglas nuevas para el dato que falta (`../tfluc/preregistro/ENMIENDA-1.md`): un mes con menos de la mitad de sus velas sale entero de su celda, y el OI se lee de su propia fila. El envoltorio no las repite: cuenta las
  velas con la misma función congelada. Lo único que cambia aquí es esa cuenta (`scripts/cuentas.py`, `_velas`), que antes daba 0 a la celda entera si un mes se quedaba con una sola vela.
- Una celda por debajo de su mínimo sigue parando la lectura entera. La regla nueva dice que esa celda no se lee; no dice que las otras se puedan leer sin ella, y las reglas congeladas no lo permiten.
