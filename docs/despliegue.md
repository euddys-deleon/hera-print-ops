# Despliegue de HERA

Guía paso a paso para que una persona o un agente de IA despliegue HERA desde este repositorio. Hay dos caminos:

- **A. Servidor propio (destino final, recomendado).** Docker Compose en un equipo de la red del departamento. Es el único camino en el que HERA puede llegar a las impresoras de la LAN.
- **B. Nube gratuita (provisional).** Web y API en Vercel, base de datos en Supabase. Sirve para entrar desde cualquier sitio, pero desde la nube no se alcanzan las impresoras.

Nunca se suben secretos al repositorio. Los valores de este documento son ejemplos o marcadores.

## Piezas

| Pieza | Carpeta | Tecnología | Puerto |
| --- | --- | --- | --- |
| API | `backend/` | Python 3.13, FastAPI, SQLAlchemy 2, Alembic | 8000 |
| Web | `web/` | Node 22, Next.js 16 | 3000 |
| Base de datos | — | PostgreSQL 16 | 5432 |
| Programador de sincronización | `docker-compose.yml` (servicio `sync`) o pg_cron | curl cada minuto | — |

La web reenvía `/api/*` y `/mcp` a la API usando `HERA_API_URL`, así que el navegador solo habla con la web.

## Variables de entorno

### API (`backend/`)

| Variable | Obligatoria | Uso |
| --- | --- | --- |
| `HERA_DATABASE_URL` | Sí | `postgresql+psycopg://usuario:clave@host:5432/base` |
| `HERA_SECRET_KEY` | Sí | Clave Fernet que cifra credenciales de impresoras e integraciones. Generar con `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Guardarla en el gestor de contraseñas: si se pierde, hay que volver a introducir esas credenciales |
| `HERA_PUBLIC_URL` | Sí en producción | URL pública de HERA (ej. `https://hera.taller.local`). Anuncia `/mcp` y protege contra DNS rebinding |
| `HERA_ENVIRONMENT` | Recomendada | `production` oculta la documentación interactiva |
| `HERA_COOKIE_SECURE` | Recomendada | `true` cuando se sirve por HTTPS |
| `HERA_OUTBOUND_ALLOW_PRIVATE` | No | `true` permite conexiones salientes a herramientas de la red local |
| `HERA_SYNC_TOKEN` | No | Token largo y aleatorio para `POST /api/sync/run`. Vacío = sincronización de solicitudes desactivada. Generar con `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `HERA_DATABASE_POOLED` | Solo con pooler | `true` si la conexión pasa por un pooler en modo transacción (Supabase puerto 6543) |
| `HERA_ALLOW_SELF_REGISTRATION` | No | `false` cierra el registro abierto de solicitantes |
| `HERA_TRUSTED_PROXY_HOPS` | No | Proxies propios que añaden `X-Forwarded-For`. `0` (por defecto) ignora esa cabecera. Con un valor mayor que cero se activan los topes estrictos por dirección. Comprobar antes cuántos proxies hay: un valor de más permite falsear la dirección |
| `HERA_TIMEZONE` | No | Zona horaria de plazos e informes. Por defecto `America/Santo_Domingo` |
| `HERA_CORS_ORIGINS` | No | Lista JSON de orígenes si la web se sirve desde otro dominio sin el reenvío |

### Web (`web/`)

| Variable | Uso |
| --- | --- |
| `HERA_API_URL` | URL de la API vista desde el servidor de la web (ej. `http://api:8000` en Compose) |
| `HERA_SEASON` | Tema de temporada: `auto` (por defecto), `off` o `navidad` |

### Tema de temporada

Con `auto`, la Navidad se activa sola el 1 de diciembre y se quita sola al terminar el 6 de enero. Para quitarla antes, poner `HERA_SEASON=off` en `.env` y ejecutar `docker compose up -d web` (en Vercel, cambiar la variable y volver a desplegar la web). Vuelven el logotipo, los iconos y los colores base; no hay que tocar código ni datos. Cada persona puede además apagar los adornos en su navegador con el interruptor **Adornos navideños**.

Un icono ya instalado en la pantalla de inicio del teléfono lo guarda el sistema operativo: puede tardar en cambiar o necesitar que se instale de nuevo.

## A. Servidor propio con Docker Compose

Requisitos: Docker Engine con Compose v2, y un proxy inverso con HTTPS (Caddy, Nginx o el de la red).

```bash
git clone https://github.com/euddys-deleon/hera-print-ops.git
cd hera-print-ops
cp .env.example .env
# Completar en .env: POSTGRES_PASSWORD, HERA_SECRET_KEY, HERA_PUBLIC_URL y, si se usará
# la sincronización con herramientas externas, HERA_SYNC_TOKEN.
docker compose up -d --build
```

La API aplica las migraciones al arrancar (`alembic upgrade head`). Después, una sola vez:

```bash
docker compose exec api python -m app.cli seed-materials
docker compose exec api python -m app.cli create-admin --email responsable@sirynix.com --name "Responsable"
```

Publicar el puerto 3000 de la web detrás del proxy HTTPS. La API y la base de datos no exponen puertos al exterior. No abrir las impresoras a Internet: HERA las alcanza desde la LAN.

Comprobaciones:

```bash
docker compose ps                                   # todos "running"
curl -fsS http://localhost:3000/api/health          # {"status":"ok"...}
curl -fsS http://localhost:3000/api/health/db       # base de datos accesible
docker compose logs sync --tail 5                   # {"ran":N,...} cada minuto si hay token
```

Actualizar a una versión nueva:

```bash
git pull
docker compose up -d --build   # las migraciones corren solas al arrancar la API
```

Copia de seguridad de la base:

```bash
docker compose exec db pg_dump -U hera hera > hera-$(date +%F).sql
```

## B. Nube gratuita (Vercel + Supabase)

Así está publicada hoy la versión provisional. Pasos para reproducirla en otra cuenta:

1. **Supabase.** Crear un proyecto. En el editor SQL, crear el esquema y un rol propio para HERA:
   ```sql
   create role hera_app login password '<clave-larga>';
   create schema hera authorization hera_app;
   alter role hera_app set search_path = hera;
   ```
   Usar la cadena de conexión del pooler en modo transacción (puerto 6543) con el usuario `hera_app.<ref-del-proyecto>`.
2. **Migraciones.** Desde un equipo con acceso a la base:
   ```bash
   cd backend && pip install -r requirements.txt
   HERA_DATABASE_URL="postgresql+psycopg://..." HERA_SECRET_KEY=... alembic upgrade head
   python -m app.cli seed-materials
   python -m app.cli create-admin --email ... --name "..."
   ```
   Si el equipo no alcanza la base, generar el SQL con `alembic upgrade <desde>:head --sql` y ejecutarlo en el editor SQL dentro de `begin; set local role hera_app; set local search_path = hera; ... commit;`.
3. **Vercel, API.** Nuevo proyecto desde este repositorio con *Root Directory* = `backend` (Vercel detecta FastAPI en `app/main.py`). Variables: `HERA_DATABASE_URL`, `HERA_DATABASE_POOLED=true`, `HERA_SECRET_KEY`, `HERA_PUBLIC_URL` (URL de la web), `HERA_ENVIRONMENT=production`, `HERA_COOKIE_SECURE=true` y, si se usa, `HERA_SYNC_TOKEN`. Marcar las claves como *Sensitive*.
4. **Vercel, web.** Otro proyecto desde el mismo repositorio con *Root Directory* = `web`. Variable: `HERA_API_URL` = URL de la API del paso 3.
5. **Programador de sincronización.** El cron de Vercel en el plan gratuito solo corre una vez al día, así que se usa pg_cron de Supabase. En el editor SQL:
   ```sql
   create extension if not exists pg_cron;
   create extension if not exists pg_net;
   select vault.create_secret('<el mismo HERA_SYNC_TOKEN>', 'hera_sync_token');
   select cron.schedule('hera-sync-solicitudes', '* * * * *', $$
     select net.http_post(
       url := 'https://<url-de-la-api>/api/sync/run',
       headers := jsonb_build_object('Authorization', 'Bearer ' ||
         (select decrypted_secret from vault.decrypted_secrets where name = 'hera_sync_token')),
       timeout_milliseconds := 25000);
   $$);
   ```
   Verificar con `select status_code, content from net._http_response order by created desc limit 3;` (esperado: 200).

Límites de la nube: adjuntos de hasta 4 MB por archivo (límite de las funciones de Vercel) y sin acceso a las impresoras de la LAN.

## Pruebas antes de desplegar

```bash
cd backend && pip install -r requirements-dev.txt
HERA_DATABASE_URL="postgresql+psycopg://hera@localhost:5432/hera_test" pytest -q   # ¡borra esa base!
cd ../web && npm ci && npx tsc --noEmit && npm run lint && npm run build
```

Usar siempre una base de pruebas dedicada: las pruebas vacían el esquema.

## Problemas frecuentes

- **`HERA_SECRET_KEY` vacía o distinta.** La API no arranca o no puede descifrar credenciales guardadas. Usar la misma clave que cifró los datos.
- **La web dice que la API no está disponible.** Revisar `HERA_API_URL` y que la API responda en `/api/health`.
- **`/api/sync/run` responde 503.** Falta `HERA_SYNC_TOKEN` en la API. Con 401, el token del programador no coincide.
- **Errores de "prepared statement" con Supabase.** Falta `HERA_DATABASE_POOLED=true` al usar el pooler en modo transacción.
