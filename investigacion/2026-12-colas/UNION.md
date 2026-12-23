# Cómo tomará /api/calculadora el pronóstico cuando las dos ramas estén juntas (escrito, no hecho)

La calculadora vive en `limpieza/trading/t53-calculadora-r` (75978e9f); la σ, en esta. Hoy la calculadora recibe `sigma_d=None` y contesta
`SIN_PREVISION` (`app/rutas/calculadora.py:87`).

## El cambio, solo en app/rutas/calculadora.py
1. `from app.rutas import volatilidad as pronostico`, y fuera `SIN_PREVISION`.
2. Dentro del `async with` que ya lee el funding, con la misma `ahora`:
   `p = await pronostico._activo(conn, canonico, ahora)`. `canonico` es el símbolo largo (`BTCUSDT_PERP.A`, `SIMBOLO_POR_NOMBRE[symbol]`):
   la calculadora trabaja con el activo (`BTC`) y las tablas del pronóstico van por símbolo.
3. A `calc.calcula(...)` (`app/calculadora.py:373`): `sigma_d=None if p["sigma_pct"] is None else p["sigma_pct"]["1d"] / 100` y
   `sigma_motivo=p["motivo"]`. En fracción, no en %: `_sigmas` ya multiplica por 100. Acepta float.
4. En su propio `try`: si la base no contesta, `sigma_motivo="la base no contestó a tiempo"` y el tamaño se sirve igual. Que falle el
   pronóstico no puede dejar sin funding, ni al revés.
5. La respuesta debe llevar la versión y la hora de la σ (`p["version"]`, `p["escrito"]`), que `sigmas` hoy no tiene.

## Lo que hay que decidir al hacerlo
- **Dos σ de una hora.** `_sigmas` (`app/calculadora.py:346`) lleva la σ del día a 1 y 4 h solo con la raíz del tiempo; `/api/colas`, además,
  con el perfil horario. A las 14:00Z de un laborable no son la misma. O la calculadora toma `colas.factor`, o dice «sin perfil horario».
- La distancia de la calculadora es simple (distancia / entrada) y los movimientos de `/api/colas` también: ahí no hay diferencia.

## Los dos conflictos de código de esa unión
Medidos con `git merge-tree` sobre 66024490 y 75978e9f; los dos se resuelven dejando lo de las dos ramas.
- `app/api.py`: el `include_router` del final. Quedan los tres: volatilidad, colas y calculadora.
- `tests/test_rutas_mercado.py`: la lista de ficheros de `app/rutas`. Queda con `volatilidad.py`, `colas.py` y `calculadora.py`.

`tests/contrato_rutas.json` y `tests/formas_rutas.json` se unen solos, pero hay que regenerarlos (`tools/contrato_rutas.py --escribe` y
`tests/rutas_banco.py --escribe`) y ARQUITECTURA/ con su generador, nunca a mano.
