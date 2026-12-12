# Despliegue de Nekoor en Easypanel (VPS)

Guía para publicar Nekoor y para mantener separados **desarrollo** y **producción**. Lo que sigue se probó
en una base temporal (crear, cargar, iniciar sesión, crear una segunda empresa). **Lo que no se pudo probar
sin Docker local** son los dos `Dockerfile`: se verán en el primer despliegue (ver «Si algo falla»).

## 1. Entornos

| | Desarrollo | Producción |
|---|---|---|
| Dónde corre | Tu PC | VPS con Easypanel |
| Base de datos | PostgreSQL de tu PC | Servicio PostgreSQL de Easypanel (otra base, otra clave) |
| Variables | Archivo `.env` (no se sube a Git) | Easypanel, en cada servicio (no hay archivo) |
| `ENTORNO` | `desarrollo` (o sin definir) | `produccion` |
| Documentación `/docs` | Visible | Oculta |
| Pantallas permitidas (CORS) | `localhost` y red local, puerto 4200 | Solo las de `CORS_ORIGINS` |
| Dirección de la API | `localhost:8000` | `https://api.nekoor.com` (variable `API_URL` de las pantallas) |
| Rama de Git | `desarrollo` | `main` |

Reglas:

1. **El mismo código en los dos entornos; solo cambian las variables.** Nunca se escribe una clave, una dirección ni un
   dominio dentro del código.
2. **Claves distintas en cada entorno** (`SECRET_KEY`, `ADMIN_KEY`, `SECRETS_KEY`). Se generan con
   `venv\Scripts\python.exe -m scripts.generar_claves` y se copian a Easypanel. No pasan por Git ni por el chat.
3. **Desarrollo nunca se conecta a la base de producción**, ni siquiera «para mirar».
4. **Flujo de ramas:** se trabaja en `desarrollo` (o en ramas cortas que salen de ella) → se prueba (`pytest`,
   `npm run build`) → se une a `main` → Easypanel publica `main`. Un arreglo urgente sale de `main` y se une a las dos.
5. **Un entorno de pruebas (opcional, recomendado antes del primer cliente):** un segundo proyecto en Easypanel con su
   propia base y la rama `desarrollo`, en `pruebas.nekoor.com` / `api-pruebas.nekoor.com`. Se cambia solo la rama y las variables.

## 2. Qué se crea en Easypanel

Un proyecto (por ejemplo `nekoor`) con tres servicios:

| Servicio | Tipo | Dominio | Puerto |
|---|---|---|---|
| `db` | PostgreSQL (versión 15 o superior) | ninguno: solo interno | 5432 |
| `api` | App desde GitHub, repositorio del backend, Dockerfile | `api.nekoor.com` | 8000 |
| `app` | App desde GitHub, repositorio de las pantallas, Dockerfile | `app.nekoor.com` | 80 |

Más adelante, si se usa facturación electrónica, un cuarto servicio `worker`: el mismo repositorio y Dockerfile del
backend con el comando `python -m app.core.Facturaelectronica.worker`.

## 3. Primer despliegue, paso a paso

### 3.1 DNS (Hostinger ▸ Dominios ▸ DNS)
Dos registros de tipo **A** que apuntan a la IP del VPS (la muestra el panel del VPS):
`app` → IP y `api` → IP. Tarda de minutos a unas horas en propagarse.

### 3.2 Base de datos
1. En Easypanel: servicio **PostgreSQL** `db`. Elige una clave larga y anótala.
2. Crea la base `nekoor` (o usa la que trae). Easypanel muestra la **dirección interna de conexión**; con ella se arma
   `DATABASE_URL=postgresql://usuario:clave@host_interno:5432/nekoor`.

### 3.3 Cargar la estructura y los datos base
Las migraciones de Alembic **no pueden crear la base desde cero**. La base de producción se crea desde un archivo que
se genera de tu base de desarrollo (estructura + menús, permisos, módulos, catálogos DIAN, tipos de documento…; sin empresas ni usuarios).

En tu PC, con la base de desarrollo al día:
```powershell
cd C:\Data\Backend\data-fastApi
venv\Scripts\python.exe -m scripts.generar_base_produccion
```
Crea `deploy\base_produccion.sql` (no se sube a Git). Cárgalo en el servidor sin abrir la base a internet:
```powershell
scp deploy\base_produccion.sql root@IP_DEL_VPS:/root/
ssh root@IP_DEL_VPS
```
Ya dentro del VPS:
```bash
CONTENEDOR=$(docker ps -q -f name=nekoor_db | head -n 1)
docker cp /root/base_produccion.sql $CONTENEDOR:/tmp/
docker exec -it $CONTENEDOR psql -U postgres -d nekoor -v ON_ERROR_STOP=1 -f /tmp/base_produccion.sql
docker exec $CONTENEDOR rm /tmp/base_produccion.sql && rm /root/base_produccion.sql
```
Si `psql` termina sin errores, la base queda en la última migración y `alembic upgrade head` no tendrá nada que hacer.

> Si el usuario o el nombre del contenedor son otros, `docker ps` los muestra.

### 3.4 API
En el servicio `api`:
- **Origen:** GitHub, repositorio del backend, rama `main`, método **Dockerfile**.
- **Variables de entorno** (generadas con `scripts.generar_claves`, que no pasan por Git):
  `ENTORNO=produccion`, `DATABASE_URL=…`, `SECRET_KEY=…`, `ADMIN_KEY=…`, `SECRETS_KEY=…`,
  `CORS_ORIGINS=https://app.nekoor.com`, `SOFTWARE_NIT=…`.
- **Dominio:** `api.nekoor.com`, puerto **8000**, con HTTPS automático.
- Al arrancar, el contenedor aplica las migraciones pendientes y levanta la API. Prueba `https://api.nekoor.com/`: debe responder `{"status":"ok"}`.

### 3.5 Primera empresa y propietario
La base nueva está vacía. En el servicio `api` abre la **consola** de Easypanel y ejecuta:
```bash
python -m scripts.crear_plataforma
```
Pide los datos de la empresa y del propietario (usuario, documento, clave sin mostrarla). Crea la empresa 1 con su
superadministrador. A partir de ahí, las empresas de los clientes se crean con `POST /core/empresas/save`
(Postman, cabecera `x-admin-key` con la `ADMIN_KEY` de producción).

### 3.6 Pantallas
En el servicio `app`:
- **Origen:** GitHub, repositorio de las pantallas, rama, método **Dockerfile**.
- **Variable:** `API_URL=https://api.nekoor.com`.
- **Dominio:** `app.nekoor.com`, puerto **80**, con HTTPS automático.
- La compilación de Angular necesita memoria (unos 2 GB libres); si el VPS es pequeño, agrega espacio de intercambio.

## 4. Copias de seguridad (antes del primer cliente)
- En el servicio `db`, activa las copias programadas de Easypanel (el destino puede ser un almacenamiento compatible con S3).
- Activa también las copias automáticas del VPS en Hostinger.
- **Antes de cada despliegue que traiga migraciones**, una copia manual:
  `docker exec $CONTENEDOR pg_dump -U postgres nekoor > respaldo.sql`.
- Una copia que nunca se restauró no es una copia: prueba restaurarla una vez en una base temporal.

## 5. Publicar una versión nueva
1. En `desarrollo`: `pytest` y `npm run build` sin errores.
2. Si hay migraciones, copia de la base (punto 4).
3. Une a `main` y sube. Easypanel reconstruye y reinicia; las migraciones se aplican al arrancar la API.
4. Revisa `https://api.nekoor.com/` y entra a la aplicación.

Los cambios de base de datos **siempre por migración de Alembic**, nunca directamente en el servidor. Los cambios
en procedimientos que antes se hacían en vivo se hacen con una migración que reemplaza solo el fragmento.

## 6. Pendientes conocidos
- **Ciudades:** el catálogo `m_ciudades` de desarrollo tiene solo 3 ciudades (Cali, Buenaventura y Yumbo). Antes de
  atender clientes de otras ciudades hay que cargar los municipios completos (códigos DANE).
- La clave `ADMIN_KEY` anterior estuvo escrita en el código y en GitHub: **no la reutilices en ningún entorno**.
- Las migraciones no crean la base desde cero (ver 3.3). Para un entorno nuevo se genera el archivo desde desarrollo.
- Cambiar una contraseña no cierra las otras sesiones abiertas, y el ingreso no limita los intentos.

## 7. Si algo falla
- **La API no arranca:** el registro del servicio dice qué variable falta (`ADMIN_KEY`, `CORS_ORIGINS`, `DATABASE_URL`…).
- **El navegador dice «CORS» o no llega a la API:** `CORS_ORIGINS` debe ser exactamente `https://app.nekoor.com` (sin `/` final) y `API_URL` de las pantallas `https://api.nekoor.com`.
- **Falla la construcción de la imagen:** copia el final del registro del servicio; son dos archivos cortos (`Dockerfile`) y se ajustan.
- **Las migraciones fallan al arrancar:** la base no se cargó con el archivo del punto 3.3, o se cambió a mano.

## 8. Lecciones del primer despliegue (2026-12-06)
Cosas que fallaron la primera vez y cómo evitarlas:

| Qué pasó | Causa | Cómo evitarlo |
|---|---|---|
| Las claves de la API aparecieron en el registro de construcción de las pantallas | Las variables se cargaron en el **proyecto**, y las del proyecto las reciben **todos** los servicios. Easypanel las imprime al construir | Las variables van **solo en el servicio** que las usa (`nekoor_api ▸ Environment`). El recuadro de variables del proyecto queda vacío. El `front` solo lleva `API_URL`. Nunca se muestran capturas con valores |
| «Service is not reachable» en `api.nekoor.com` | El destino del dominio estaba en **HTTPS** y puerto **8080** | En **Domains ▸ Destination**: protocolo **HTTP** y el puerto interno del servicio (API **8000**, pantallas **80**). El HTTPS lo pone Easypanel por fuera |
| La construcción de las pantallas falló en `npm run build` | Dos importaciones escribían la carpeta `Core` como `core`. Windows no distingue mayúsculas; Linux sí | Si una compilación en el servidor falla con «Could not resolve», sospechar de mayúsculas y minúsculas en rutas |
| Primer arranque de la API con «Falta la variable DATABASE_URL» | Se desplegó antes de guardar las variables | Guardar cada pestaña (**Save**) antes de **Deploy** |
| El repositorio no se podía leer | Pestaña **Github** (pide un token) en lugar de **Git** | Pestaña **Git** con la dirección SSH (`git@github.com:…`), **Build Path** `/` y la llave de despliegue **de cada servicio** agregada al repositorio correspondiente |
| `DATABASE_URL` no funcionaba | Easypanel la muestra como `postgres://…` | Debe empezar por `postgresql://` |
| Una venta hecha de noche (después de las 7 pm) quedó con la fecha del día siguiente (2026-12-11) | El Postgres de Docker arranca en **UTC** y todo el sistema da por hecho **America/Bogota** (`current_date`, fechas de documentos, vigencia de resoluciones) | La API y el worker fijan `America/Bogota` en cada conexión (`app/database.py`; se puede cambiar con la variable `DB_TIMEZONE`). Verificar con `select current_setting('TimeZone'), now(), current_date;` |

**Cambiar la contraseña de la base** sin verla ni teclearla: el servidor la genera, la prueba y muestra la línea
`DATABASE_URL` completa, para copiarla desde la terminal (nunca al chat) a la API:
```bash
C=$(docker ps -q -f name=nekoor_db | head -n 1); NUEVA=$(openssl rand -hex 16); docker exec $C psql -U postgres -c "ALTER USER postgres PASSWORD '$NUEVA'" && docker exec -e PGPASSWORD=$NUEVA $C psql -h nekoor_db -U postgres -d nekoor -c "select 1" && echo "DATABASE_URL=postgresql://postgres:$NUEVA@nekoor_db:5432/nekoor"
```
Después `unset NUEVA; clear`.

## 9. Mirar la base de producción con pgAdmin (túnel SSH, solo lectura)
La base no está abierta a internet. Se llega por un túnel SSH y con un usuario que **solo puede leer**.

1. **Firewall del VPS (Hostinger ▸ Seguridad ▸ Firewall):** reglas de aceptación TCP solo para **22, 80, 443 y 3000**. **No** se abre el puerto de la base.
2. **Usuario de solo lectura** (por `ssh`; la clave aparece una sola vez en la terminal):
   ```bash
   C=$(docker ps -q -f name=nekoor_db | head -n 1); CLAVE=$(openssl rand -hex 12); docker exec $C psql -U postgres -d nekoor -v ON_ERROR_STOP=1 -c "CREATE ROLE nekoor_lectura LOGIN PASSWORD '$CLAVE'" -c "ALTER ROLE nekoor_lectura SET default_transaction_read_only = on" -c "GRANT CONNECT ON DATABASE nekoor TO nekoor_lectura" -c "GRANT USAGE ON SCHEMA public TO nekoor_lectura" -c "GRANT SELECT ON ALL TABLES IN SCHEMA public TO nekoor_lectura" -c "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO nekoor_lectura" && echo "Usuario: nekoor_lectura   Clave: $CLAVE"
   ```
   Después `unset CLAVE; clear`.
3. **Easypanel ▸ db ▸ Expose:** puerto `15432`. Queda publicado en el servidor, pero el firewall lo bloquea desde fuera.
4. **Comprobar que está cerrado** (PowerShell): `Test-NetConnection IP_DEL_VPS -Port 15432` debe dar `TcpTestSucceeded : False`. Si da `True`, poner `0` en Expose.
5. **pgAdmin ▸ Register ▸ Server:** *Connection*: host `localhost`, puerto `15432`, base `nekoor`, usuario `nekoor_lectura`. *SSH Tunnel*: usar túnel, host = IP del VPS, puerto 22, usuario `root` y su contraseña. «localhost» es el del servidor, no el de tu PC.

Reglas: lo que se valida aquí se **lee**; las funciones y los procedimientos se cambian en desarrollo y llegan por migración. Una escritura directa en producción se hace por `ssh`, a propósito y con una copia de seguridad antes.

## 10. Cómo trabajar: ajustes en producción sin perder el desarrollo
Regla de oro: **`main` es producción y `desarrollo` es el trabajo en curso. Un ajuste urgente sale de `main`, nunca de `desarrollo`**, para no llevar a producción trabajo a medias. Después, el ajuste se trae de vuelta a `desarrollo`.

Los comandos se ejecutan dentro de la carpeta del proyecto (backend o pantallas); si el ajuste toca los dos, se repite en cada uno.
Para saber dónde estás: `git branch --show-current` y `git status`.

### A. Un ajuste en producción cuando `desarrollo` tiene trabajo a medias
1. **Guardar lo que tienes a medias:** `git stash push -u -m "WIP: lo que estaba haciendo"`
   (alternativa: `git add -A` y `git commit -m "WIP"`; el stash no deja commits sueltos).
2. **Ir a producción y actualizarla:** `git switch main` y `git pull`
3. **Crear una rama corta para el ajuste:** `git switch -c arreglo-descripcion-corta`
4. **Hacer el ajuste y probarlo:** backend `pytest`; pantallas `npm run build`.
5. **Guardarlo:** `git add -A` y `git commit -m "Corrige ..."`
6. **Llevarlo a producción:** `git switch main`, `git merge arreglo-descripcion-corta`, `git push origin main`
7. **Desplegar en Easypanel:** pulsar **Deploy** en `nekoor_api` (backend) y/o `nekoor_app` (pantallas). Si cambió la API y las pantallas, primero la API. Revisar `https://api.nekoor.com/` y entrar a la aplicación.
8. **Marcar la versión:** `git tag v1.0.1` y `git push origin v1.0.1` (se incrementa el último número en cada ajuste).
9. **Traer el ajuste a desarrollo:** `git switch desarrollo`, `git merge main` y `git push origin desarrollo`
10. **Recuperar lo que tenías a medias:** `git stash pop`
11. **Borrar la rama corta:** `git branch -d arreglo-descripcion-corta`

### B. Publicar trabajo terminado de `desarrollo`
`pytest` / `npm run build` sin errores → `git switch main` → `git merge desarrollo` → `git push origin main` → Deploy → etiqueta de versión (`git tag v1.1.0`, `git push origin v1.1.0`) → `git switch desarrollo`.
Si hay migraciones de base de datos, **primero una copia de seguridad** (sección 4).

### C. Deshacer un despliegue que salió mal
- Rápido: en Easypanel, servicio ▸ **Deployments**, volver a desplegar el anterior.
- En el código: `git switch main`, `git revert COMMIT`, `git push origin main`, y Deploy.
  Una migración de base de datos ya aplicada **no se deshace sola** (por eso la copia previa).

### Cuidados
- **Un ajuste de producción se hace sobre `main`** (nunca desde `desarrollo`, que arrastraría el trabajo a medias), y solo se lleva el ajuste. La rama corta de los pasos 3 y 6 es opcional: para un cambio pequeño se puede corregir directamente sobre `main`.
- **Lo que no se hace es editar archivos en el servidor**: se perderían en el siguiente despliegue y no quedarían en Git.
- **Siempre traer el ajuste a `desarrollo`** (`git merge main`), para que no desaparezca ni reaparezca el error.
- **Nunca `git push --force`.**
- **Migraciones:** un ajuste urgente debería evitarlas. Si es inevitable, la migración parte de la última de `main`; al unir `main` en `desarrollo` puede haber dos cabezas: `alembic heads` y `alembic merge`.
- La base de datos de tu PC puede tener cambios del trabajo a medias; una prueba que dependa de la base puede no ser exacta para el ajuste.
- `git stash list` muestra lo guardado: no olvides recuperarlo.
- Las ramas `jhonatan` y `juandavid` no se usan.
