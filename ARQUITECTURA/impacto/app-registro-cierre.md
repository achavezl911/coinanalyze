# Impacto · `app/registro/cierre.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

7 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`_control`](#-control) | 94 | 0 | **0** | 2 ↑ | **0** |
| [`calcula`](#calcula) | 104 | 0 | **0** | 2 ↑ | **0** |
| [`como_salio`](#como-salio) | 80 | 0 | **0** | 2 ↑ | **0** |
| [`dura`](#dura) | 51 | 1 | **0** | 2 ↑ | **1** |
| [`enteros`](#enteros) | 65 | 1 | **0** | 2 ↑ | **1** |
| [`lista_en`](#lista-en) | 57 | 1 | **0** | 2 ↑ | **1** |
| [`recorrido`](#recorrido) | 73 | 0 | **0** | 2 ↑ | **0** |

## _control

`app/registro/cierre.py:94` · clave completa `app.registro.cierre._control`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## calcula

`app/registro/cierre.py:104` · clave completa `app.registro.cierre.calcula`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## como_salio

`app/registro/cierre.py:80` · clave completa `app.registro.cierre.como_salio`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## dura

`app/registro/cierre.py:51` · clave completa `app.registro.cierre.dura`

**Radio exacto: 1 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/registro`](../rutas/api-registro.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## enteros

`app/registro/cierre.py:65` · clave completa `app.registro.cierre.enteros`

**Radio exacto: 1 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/registro`](../rutas/api-registro.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## lista_en

`app/registro/cierre.py:57` · clave completa `app.registro.cierre.lista_en`

**Radio exacto: 1 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 1 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/registro`](../rutas/api-registro.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**1 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## recorrido

`app/registro/cierre.py:73` · clave completa `app.registro.cierre.recorrido`

**Radio exacto: 0 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 0 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

_ninguna ruta la ejecuta._

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_cierre` — la escribe `app.registro.escritor.Registro._cierre`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

