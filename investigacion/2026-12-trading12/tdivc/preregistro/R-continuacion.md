# Preregistro de la continuacion (tdivc)

Escrito tras leer todo lo medido por la primera sesion y ANTES de calcular nada de lo que sigue. Los avisos, los tramos, los controles, el
remuestreo, el coste y las clases son los del documento comun, sin tocar. El tramo ya usado no se abre.

## B24 · las mismas entradas con las barreras al pie de la letra (familia de Holm propia)
- **Por que.** El encargo dice «1:1 y 2:1 en unidades de la sigma DIARIA de M1». La primera sesion llevo esa sigma al plazo de cada marco con la raiz
  del tiempo (10 velas), que es lo que hace la tabla de T46 (a 4 h, 0,95 % de mediana en BTC; a 24 h, 2,33 %). Falta la otra lectura.
- **Medida.** Mismos avisos. Objetivo a 1 o 2 sigmas de UN dia, stop a 1 sigma de un dia, 24 h de plazo (el principal de T46) en todos los marcos.
- **Celdas.** F1 `vol3` y `volhora`; F2 `perp`, `spot` y `ambas`; F3 `oi` y `doi3`; F4 `regular`, `oculta` y `zona`; F5 `bos`, `choch`, `doble` y `hch`; giros
  E y D de F7. Marcos de 3m a 1d (los que caben: `volhora` hasta 8h, F3 desde 15m). 3d y 9d no: ya se sabe que no llegan a 30.
- **Hipotesis.** Una por celda: `DIR` = retorno a 24 h desde el lado del aviso, en sigmas, contra A y contra B a la vez (los giros de F7, solo contra A).
- **Control A.** Entrar al cierre de cada vela de 15m, misma moneda, trimestre, hora UTC, clase de dia y lado, con las mismas barreras. Vale para todos los marcos.
- **Control B.** El de cada familia: parejas que el indicador confirma (F1 a F4) y niveles falsos (F5).
- n efectivo: avisos que no se pisan en 24 h, las tres monedas juntas.
- **Prediccion:** ninguna CANDIDATA; el neto queda entre -20 y 0 pb y el intervalo es mucho mas ancho que con el plazo corto.

## Sensibilidades (EXPLORATORIAS, no deciden)
- **Q1, control literal.** El banco pide «pivotes al azar». La primera sesion uso parejas de BTC con el mismo patron de precio que NO divergen. Se anade: todos los
  pivotes confirmados de BTC del mismo lado, sea cual sea su patron; fraccion con divergencia del mismo lado en ETH o SOL a +-1 vela.
- **Q4, control por patron.** Cerrar el largo en una divergencia bajista contra cerrarlo en un maximo mas alto que el CVD SI confirma (misma moneda y
  trimestre). Separa lo que pone la divergencia de lo que pone vender en un maximo.
- **F5, pivote vivo mas reciente.** El preregistro decia «el ultimo pivote» y el codigo registrado acepta cualquier pivote de menos de 60 velas. Se repite `bos` y
  `choch` solo con las roturas del ultimo pivote confirmado de ese lado.
- **Recorridos por separado.** Maximo a favor y maximo en contra (el preregistro solo llevaba el mayor de los dos), menos los de la tasa base. Descriptivo.

## Comprobaciones (sin hipotesis)
- **Desde cero.** Base, universo y tablas rehechos desde los crudos tras el corte de luz, comparados byte a byte con los de la primera sesion.
- **Replica.** `replica.py`, escrito a partir de los preregistros sin importar nada de `lib.py`, `familias.py` ni `mide*.py`: recalcula desde los crudos una cifra
  principal de cada familia. Tolerancia escrita antes: los conteos, identicos; las medias, a menos de 0,001 sigmas o 0,1 pb.
- **R1 en el banco.** El corte de datos de R1 tambien sobre los avisos de Q1 (companeras) y Q5 (subidas), que no tenian prueba.
