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
