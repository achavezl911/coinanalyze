# Impacto · `app/registro/contexto.py`

> Generado por `harness/bin/arquitectura`. No editar a mano.

14 funciones de este fichero alcanzan alguna ruta. **Tocar cualquiera de ellas puede cambiar las rutas que se listan.**

El radio POR TABLA va con **dos numeros**: `k=0` es lo que la funcion escribe ella misma (**exacto**), y `k<=2` sube por los llamadores (**cota superior declarada**). Nunca uno solo.

| funcion | linea | por llamada | tabla k=0 | tabla k<=2 (cota) | total exacto |
|---|---|---|---|---|---|
| [`avisos`](#avisos) | 328 | 0 | **0** | 2 ↑ | **0** |
| [`contexto`](#contexto) | 381 | 0 | **0** | 2 ↑ | **0** |
| [`faltas`](#faltas) | 417 | 0 | **0** | 2 ↑ | **0** |
| [`finito`](#finito) | 172 | 0 | **0** | 2 ↑ | **0** |
| [`horas`](#horas) | 412 | 0 | **0** | 2 ↑ | **0** |
| [`instante`](#instante) | 129 | 0 | **0** | 2 ↑ | **0** |
| [`iso`](#iso) | 125 | 2 | **0** | 2 ↑ | **2** |
| [`moneda`](#moneda) | 146 | 0 | **0** | 2 ↑ | **0** |
| [`partes`](#partes) | 137 | 0 | **0** | 2 ↑ | **0** |
| [`plan`](#plan) | 349 | 0 | **0** | 2 ↑ | **0** |
| [`sesion`](#sesion) | 340 | 0 | **0** | 2 ↑ | **0** |
| [`sin_calcular`](#sin-calcular) | 157 | 0 | **0** | 2 ↑ | **0** |
| [`sin_dato`](#sin-dato) | 152 | 0 | **0** | 2 ↑ | **0** |
| [`utc`](#utc) | 121 | 0 | **0** | 2 ↑ | **0** |

## avisos

`app/registro/contexto.py:328` · clave completa `app.registro.contexto.avisos`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## contexto

`app/registro/contexto.py:381` · clave completa `app.registro.contexto.contexto`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## faltas

`app/registro/contexto.py:417` · clave completa `app.registro.contexto.faltas`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 1 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## finito

`app/registro/contexto.py:172` · clave completa `app.registro.contexto.finito`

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
- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 7 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## horas

`app/registro/contexto.py:412` · clave completa `app.registro.contexto.horas`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## instante

`app/registro/contexto.py:129` · clave completa `app.registro.contexto.instante`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## iso

`app/registro/contexto.py:125` · clave completa `app.registro.contexto.iso`

**Radio exacto: 2 rutas** de 107 · **cota superior: 2** (mas ancha)

### Por llamada — 2 rutas

La ruta **ejecuta** esta funcion. Es exacto: o esta en su cierre o no esta.

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

### Por tabla · k=0 — 0 rutas · **exacto**

_no escribe ninguna tabla ella misma._ Si es una funcion pura, su
impacto por dato viaja por quien la llama: mira la cota de abajo.

### Por tabla · k<=2 — 2 rutas · **cota superior**

**Esta cota es MAS ANCHA que el dato exacto** (2 contra 0). Parte de la diferencia puede entrar por un bucle
de colector que solo comparte llamador, no dato. **Es un techo, no una lista**
**de afectadas.**

Ella o alguien que la llama hasta k=2 escribe:

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 21 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## moneda

`app/registro/contexto.py:146` · clave completa `app.registro.contexto.moneda`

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
- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 4 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## partes

`app/registro/contexto.py:137` · clave completa `app.registro.contexto.partes`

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
- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## plan

`app/registro/contexto.py:349` · clave completa `app.registro.contexto.plan`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sesion

`app/registro/contexto.py:340` · clave completa `app.registro.contexto.sesion`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sin_calcular

`app/registro/contexto.py:157` · clave completa `app.registro.contexto.sin_calcular`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 2 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## sin_dato

`app/registro/contexto.py:152` · clave completa `app.registro.contexto.sin_dato`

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

- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 12 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

## utc

`app/registro/contexto.py:121` · clave completa `app.registro.contexto.utc`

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
- `operacion_contexto` — la escribe `app.registro.escritor.Registro._contexto`

Y esas tablas las leen:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

**2 rutas se enteran SOLO por el dato**, sin
ejecutar nada de esta funcion. Son las que un grafo de llamadas no ve:

- [`/api/registro`](../rutas/api-registro.md)
- [`/api/registro/analitica`](../rutas/api-registro-analitica.md)

<sub>k=0 es exacto. La cota k<=2 sube por 5 llamadores y **no es una lista de afectadas**: es un techo. Lo que este mas arriba de k=2 no se afirma en ninguno de los dos.</sub>

