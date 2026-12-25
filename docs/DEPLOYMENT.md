# Despliegue a producción

Producción es el **LXC 140 `coinalyze-final`** (`<IP_INTERNA>`). El despliegue es **manual y con
guardas**, disparado desde GitHub Actions (`workflow_dispatch`), y ejecutado a través del wrapper
root que constituye el límite de confianza.

## Modelo de releases

```
/opt/coinalyze/
├── releases/
│   ├── <commit-sha>/           # código + .venv propio, inmutable
│   ├── <commit-sha>/
│   └── legacy-<ts>/            # snapshot de la instalación previa (rollback del 1er deploy)
├── current -> releases/<sha activo>
└── (árbol legacy original, conservado; no se borra)
```

Los servicios systemd usan `WorkingDirectory=/opt/coinalyze/current` y
`ExecStart=/opt/coinalyze/current/.venv/bin/...`. El estado activo se registra en
`/var/lib/coinalyze/deployment.json`:

```json
{ "commit": "...", "branch": "main", "deployed_at": "...",
  "previous_commit": "...", "deployment_source": "github-actions" }
```

## Cómo desplegar

1. Asegúrate de que el cambio está **mergeado a `main`** y CI está verde.
2. En GitHub → Actions → **Deploy production** → *Run workflow* (o CLI):

```bash
gh workflow run "Deploy production" -f action=deploy -f confirm="deploy production" --ref main
gh run watch
```

El workflow (en el runner self-hosted) hace:

1. Guarda: solo `main` + texto de confirmación exacto.
2. Checkout del commit de `main`, y comprueba que lo sigue siendo: un aviso temprano, no la guarda.
3. Construye `coinalyze-<sha>.tar` con `git archive`: lo que hay en ese commit y nada más, con el commit escrito en la cabecera.
4. Calcula **SHA256**.
5. Carga la clave de deploy desde el secret `DEPLOY_SSH_KEY`; host key de prod embebida.
6. `scp` del artefacto a `coinalyze-deploy@<IP_INTERNA>:incoming/`.
7. `ssh ... sudo -n /usr/local/sbin/deploy-coinalyze deploy <artefacto> <sha256> <commit>` (acepta también `deploy <commit>`, que baja él el código; las dos instalan lo mismo).
8. Limpia el artefacto, aquí y en 140, y la clave local.

## Qué hace el wrapper (trust boundary)

`/usr/local/sbin/deploy-coinalyze` (root:root 0750; su fuente es `deploy/140/deploy-coinalyze`, y se instala con `coin-op desplegador-instala`):

1. **Decide él qué entra, y no quien se lo da.** Le pregunta a GitHub qué commit es `main` y qué árbol tiene (rc 16 si el commit no es `main` o
   si GitHub no lo dice). Con lo que va a instalar ya abierto en una carpeta de root, calcula su árbol: nombres, bytes y permiso de ejecución de cada
   fichero. Si no es el mismo, rc 3, no toca nada y dice la primera ruta que cambia. Vale igual para el artefacto del workflow y para el código que
   baja él. El commit que ya corre no se reinstala (rc 17). La regla entera, y qué hacer el día que el repositorio sea privado, en
   [OPERATIONS.md](OPERATIONS.md#qué-código-entra-en-140-y-quién-lo-decide).
2. Extrae a `releases/<sha>` y valida rutas requeridas (pyproject, requirements.lock,
   sql/schema.sql, app, static, scripts/smoke_test.sh).
3. Construye un `.venv` aislado del release.
4. **Backup de BD** (`pg_dump | gzip -1` en `/var/backups/coinalyze`) — dentro del boundary,
   sin ejecutar scripts del repo como root. **Solo si el despliegue va a aplicar el esquema** (el camino
   completo de `plan_restarts`: `sql/schema.sql` distinto, sin `scripts/cierre_imports.py` o este falla) o
   en la primera corrida; el camino se decide antes del volcado y una vez. Si no, el log dice
   `pre-deploy DB backup: skipped (no schema apply: ...)`. La marca final de `pg_dump` se comprueba en el
   mismo flujo (tee → `tail -c`), sin releer el fichero; un volcado fallido es rc 5 sin haber tocado nada.
5. Primer deploy: **snapshot de la instalación previa** como `releases/legacy-<ts>` (rollback).
6. Aplica `schema.sql` (idempotente) como el rol `coinalyze` (no superusuario).
7. Instala de `deploy/140/unidades.txt` las unidades cuyo sha difiere (la vieja a `.prev`, daemon-reload, y la cambiada se reinicia; el rollback devuelve los `.prev`; K125 vigila la deriva) y cambia `current` → `releases/<sha>` de forma atómica.
8. Reinicia por un plan, y no todo a la vez: solo lo que el cambio toca, las capturas de una en una y esperando entre ellas a que la anterior vuelva a oír.
9. **Smoke test propio** (`/api/healthz`, `/api/symbols`, `/api/ai/profiles`).
10. Si el smoke pasa: escribe `deployment.json`, conserva los últimos 5 releases (nunca borra
    `legacy-*`). Si falla: **rollback automático** al release anterior.

Una unidad que un rollback retiró y este despliegue trae otra vez vuelve como estaba, habilitada y en marcha si lo estaba, antes
del smoke. Una que ningún release tenía se instala sin habilitar ni arrancar.

## Reinstalar el wrapper: paso a mano del dueño

Un despliegue no cambia el wrapper que lo ejecuta. Si el cambio toca `deploy/140/deploy-coinalyze`, el orden es este:

1. **Merge** a `main`.
2. **Alinear 143**: su copia del repo, en ese commit. Desde aquí K100 está en ROJO; es lo esperado.
3. **DESPLEGAR**. Lo hace todavía el wrapper que ya estaba instalado.
4. **`coin-op desplegador-instala`**, como root en 140.
5. **K100 en VERDE**: el instalado y el del repo coinciden byte a byte.

`coin-op desplegador-instala` copia el wrapper del release **activo** (`/opt/coinalyze/current/deploy/140/`), no el de `main`:
antes del paso 3 volvería a instalar el viejo. Con un despliegue en marcha contesta `Despliegue en curso` (rc 1) y no toca nada.

**La trampa:** tras volver a un release anterior a L24, reinstalar trae de vuelta el wrapper viejo, por lo mismo. No hace falta
reinstalar para que el rollback valga: el nuevo sabe llevar releases viejos. Si aun así hay que poner el viejo, antes
`sed -i 's/ .*//' /var/lib/coinalyze/unidades-cambiadas.txt`: la lista lleva ahora un estado detrás de cada nombre, y sin
quitarlo el viejo no encuentra las unidades y su rollback dice `ROLLBACK_OK` con las unidades equivocadas.

**El repositorio no se hace privado antes del paso 5.** El wrapper de antes ignora el artefacto y baja el código de GitHub sin credencial: con el
repositorio privado no podría desplegar, ni siquiera el release que trae el nuevo.

## nginx: `coin-op nginx-instala`

Las unidades systemd las instala el despliegue (paso 7). La configuración de nginx no: si un cambio toca
`deploy/nginx/`, como root en 140 y con el release ya activo:

```bash
coin-op nginx-instala            # enseña qué cambiaría; no escribe
coin-op nginx-instala --escribe  # copia, nginx -t, recarga y comprobación; si algo falla, vuelve lo de antes
```

Es el único camino. El fichero vivo (`/etc/nginx/sites-available/coinalyze`) lleva el token interno y queda `0640` de
`root:root`, o más cerrado: ni `install` encima, que lo deja sin token y con otro modo, ni el token en los argumentos de un
`sed`, que ve cualquier usuario de la máquina mientras corre. Las salidas y la vuelta atrás, en `docs/OPERATIONS.md`
(«Poner la configuración de nginx»).

La lista blanca no viaja en el release y sí se edita a mano: una línea `allow <cidr>;` por red y `deny all;` al final.

```bash
editor /etc/nginx/snippets/coinalyze-allowlist.conf
nginx -t && systemctl reload nginx
```

## Seguridad clave

- Los agentes IA pueden editar el repo, **pero no** el wrapper ni el sudoers (root, fuera del repo).
- `coinalyze-deploy` solo puede `sudo` ese wrapper (NOPASSWD, un único binario). Quien tiene su clave puede pedir que se instale lo que es `main` en
  GitHub, o que se vuelva al release anterior; no puede elegir otro código. El sha256 y el commit de la cabecera los da el mismo que entrega,
  así que no prueban nada; el árbol se lo da GitHub a 140.
- Los secretos productivos viven solo en `/etc/coinalyze/coinalyze.env`; el wrapper los lee como
  root únicamente para backup/schema/smoke.
- La clave privada de deploy vive en GitHub Secrets, no en disco de forma persistente.

Ver rollback en [ROLLBACK.md](ROLLBACK.md).
