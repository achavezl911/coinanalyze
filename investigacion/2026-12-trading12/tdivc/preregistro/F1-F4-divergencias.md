# F1 a F4 · divergencias entre dos pivotes consecutivos

Pareja: dos maximos (o dos minimos) confirmados CONSECUTIVOS del mismo marco, a 60 velas como mucho.
- **Regular:** maximo mas alto que el indicador no confirma (aviso bajista) o minimo mas bajo que no confirma (aviso alcista).
- **Oculta:** maximo mas bajo con indicador mas alto (bajista) o minimo mas alto con indicador mas bajo (alcista).
- Sin tamano minimo: cualquier diferencia cuenta, como la veria quien une los dos extremos. La frecuencia se publica.
- Control B: las parejas con el mismo patron de precio cuyo indicador SI confirma (moneda x lado x quintil de distancia en sigmas).

## F1 volumen (Holm «F1»: 9 + 6 celdas x 2 = 30)
- `vol3`: volumen medio de las tres velas centradas en el pivote, menor en el segundo extremo (en los dos lados).
- `volhora`: lo mismo con el volumen dividido entre la media de su franja UTC en los 30 dias previos (solo hasta 8h).

## F2 CVD (Holm «F2»: 3 x 9 celdas x 2 = 54)
CVD en monedas = suma de compra menos venta agresiva; se compara su valor al cierre de las dos velas pivote.
- `perp`: Binance perpetuo. `spot`: Binance contado. `ambas`: la misma pareja diverge en los dos (su control B: las que no divergen en ninguno).
- No se mide el NIVEL de la diferencia contado-perpetuo: ya fallo a 4 h (#39). Aqui solo el patron.
- Descriptivo: `solo_perp` y `solo_spot`; EXPLORATORIO: las tres bolsas juntas desde 2022-12.

## F3 OI en contratos (Holm «F3»: 2 x 7 celdas x 2 = 28; 3m y 9m no se miden: el OI llega cada 5 min)
- `oi`: el OI es menor en el segundo extremo (el precio marca extremo mientras se cierran posiciones), en los dos lados.
- `doi3`: los contratos que entran en las tres velas centradas en el pivote son menos en el segundo extremo.
- EXPLORATORIO: `oi_bybit`.

## F4 RSI de 14 velas, Wilder, sobre cierres (Holm «F4»: 3 x 9 celdas x 2 = 54)
- `regular`, `oculta` y la unica variante, `zona`: regular con RSI >= 70 (o <= 30) en el PRIMER extremo.

Prediccion escrita antes: DIR no se distingue de 0 frente a los dos controles; MAG puede salir en F1 (menos volumen = menos recorrido);
ninguna paga costes.
