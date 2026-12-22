# F6 · perfil de volumen, y F5 · roturas y figuras

## F6 (Holm «F6»: 3 niveles x 3 periodos x 2 = 18)
- Perfil: volumen del perpetuo de Binance por precio tipico de la vela de 1 min, 50 franjas iguales entre el minimo y el maximo del periodo.
- Periodos: `dia` (el dia UTC anterior, vale 24 h), `semana` (la semana de lunes a domingo anterior, vale 7 dias), `rango` (a las 00:00Z, las 48 h
  previas si ln(max/min) <= 1,2 sigmas de 48 h; vale 48 h y mientras vale no se abre otro). El nivel existe al terminar el periodo.
- Niveles: `poc` (franja con mas volumen, la mas baja si empatan), `borde` (VAH y VAL: 70 % del volumen creciendo desde el POC por el vecino
  mayor, como produccion), `lvn` (dentro del area de valor, la franja con menos volumen medio de 3 franjas, si es < 35 % de la del POC).
- Toque: primer minuto en que el precio cruza el nivel, si al nacer estaba a >= 0,1 sigmas de un dia. Lado del aviso: el rebote (vuelve hacia
  donde estaba al nacer el nivel). Entrada: apertura del minuto siguiente. Horizonte: 4 h (dia), 24 h (semana), 8 h (rango).
- Control A: 5 entradas al azar por toque, misma moneda, trimestre, hora UTC, clase de dia y lado.
- Control B: niveles FALSOS del mismo nacimiento y el mismo lado, a la distancia (en sigmas) de otro nivel del mismo tipo, moneda y ano, 10 por
  nivel, a mas de 0,1 sigmas del verdadero; su toque se busca igual. Estratos: moneda x lado.

## F5 (Holm «F5»: 4 x 9 celdas x 2 = 72; es la que se queda fuera si falta presupuesto)
- `bos`: primer cierre mas alla del ultimo pivote, a favor de la tendencia E de la vela anterior. `choch`: en contra. Aviso: seguir la rotura.
- `doble`: dos maximos consecutivos (5 a 60 velas) a <= 0,5 ATR14 uno de otro, y cierre bajo el minimo de entre medias en las 20 velas tras
  confirmarse el segundo, sin haber cerrado antes por encima. Al reves, doble suelo.
- `hch`: tres maximos consecutivos, el central >= 0,5 ATR mas alto, los hombros a <= 1 ATR entre si; cuello horizontal en el minimo entre hombros.
- Control A: comun. Control B: por cada rotura, 5 niveles FALSOS nacidos en una vela al azar de la misma moneda y trimestre a la misma distancia en
  sigmas y con la misma vida (60 velas en bos/choch, 20 en figuras); cuenta el primer cierre mas alla. Estratos: moneda x lado.
- No se mide lo que exige juicio humano: triangulos, cunas, banderas, lineas de tendencia a mano y conteos de ondas (hay varias rectas
  posibles por cada juego de pivotes y elegir una despues de verla mira al futuro).

Prediccion escrita antes: un nivel verdadero da la misma tasa que uno falso (como en lo medido en #26 y #29).
