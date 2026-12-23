# Impacto · `app/volatilidad_pasada.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

3 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_pronostica`](#-pronostica) | 40 | 0 | **3** | 3 | **3** |
| [`_recupera_dias`](#-recupera-dias) | 31 | 0 | **3** | 3 | **3** |
| [`pasada`](#pasada) | 64 | 0 | **0** | 3 ↑ | **0** |

## _pronostica

`app/volatilidad_pasada.py:40` · clave completa `app.volatilidad_pasada._pronostica`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 3 rutas · **exacto**

Escribe **ella misma**: `volatilidad_pronostico`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k<=2 — 3 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.datos.volatilidad.guarda_pronostico`, `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## _recupera_dias

`app/volatilidad_pasada.py:31` · clave completa `app.volatilidad_pasada._recupera_dias`

**Radio exacto: 3 rutas** de 108 · **cota superior: 3** (igual al exacto)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 3 rutas · **exacto**

Escribe **ella misma**: `volatilidad_dia`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

### Por tabla · k<=2 — 3 rutas · **cota superior**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.datos.volatilidad.guarda_dias`, `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## pasada

`app/volatilidad_pasada.py:64` · clave completa `app.volatilidad_pasada.pasada`

**Radio exacto: 0 rutas** de 108 · **cota superior: 3** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 3 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (3 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `volatilidad_dia` — la escribe `app.volatilidad_pasada._recupera_dias`
- `volatilidad_pronostico` — la escribe `app.volatilidad_pasada._pronostica`

Y esas tablas las leen:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

**3 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/colas`](../rutas/api-colas.md)
- [`/api/excursion`](../rutas/api-excursion.md)
- [`/api/volatilidad`](../rutas/api-volatilidad.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

