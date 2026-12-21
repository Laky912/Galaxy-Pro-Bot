# Galaxy Pro Bot

Bot público y multipropósito para Discord, basado en discord.py y adaptado para que cada servidor tenga su propia configuración.

## Sistemas

- Moderación: warn, warnings, timeout, untimeout, kick, ban, unban, limpiar, lock y unlock.
- AutoMod: filtro configurable de palabras, invitaciones y enlaces.
- Comunidad: bienvenida, despedida, boosts, autorol, invitaciones, sugerencias, encuestas, sorteos y drops.
- Tickets: panel por departamentos, preguntas, reclamar/liberar/cerrar, transferencia, añadir/quitar miembros, transcripciones y valoración.
- Niveles, economía, minijuegos e información del servidor.
- Configuración independiente por servidor.

## Instalación y hosting

Requiere Python 3.10 o superior.

Build: `pip install -r requirements.txt`

Start: `python bot.py`

Mantén `DATABASE_PATH` en un disco persistente para no perder configuraciones, tickets, niveles ni economía.

## Variables necesarias

- `DISCORD_TOKEN`: token privado del bot.
- `DISCORD_CLIENT_ID`: Application ID de la aplicación de Discord.
- `DISCORD_CLIENT_SECRET`: OAuth2 Client Secret de esa misma aplicación.
- `DISCORD_REDIRECT_URI`: `https://galaxy-pro.apps.bot-hosting.cloud/api/auth/callback`
- `DASHBOARD_FRONTEND_URL`: `https://laky912.github.io/Galaxy-Pro-Web/dashboard.html`
- `DASHBOARD_FRONTEND_ORIGIN`: `https://laky912.github.io` (sin la ruta del repositorio).
- `DASHBOARD_API_TOKEN`: secreto aleatorio largo para integraciones privadas servidor-a-servidor; nunca se expone en el frontend.
- `PORT` o `DASHBOARD_API_PORT`: puerto HTTP, por defecto 8080.
- `DATABASE_PATH`: ruta de SQLite persistente.

## Discord Developer Portal

En la aplicación del bot, abre OAuth2 y añade exactamente esta Redirect URL:

`https://galaxy-pro.apps.bot-hosting.cloud/api/auth/callback`

El dashboard solicita únicamente los scopes `identify` y `guilds`. No requiere iniciar sesión con permisos de bot para consultar los servidores; la invitación del bot se ofrece aparte cuando no está instalado.

## Dashboard estático

La web se publica en GitHub Pages desde la carpeta `site/` de la rama `github-pages`. El navegador llama a la API de este bot mediante sesiones opacas de corta duración; el `DASHBOARD_API_TOKEN` permanece privado y no se copia a la web.

Rutas públicas:
- `GET /health`
- `GET /api/auth/login`
- `GET /api/auth/callback`
- `GET /api/auth/me`
- `POST /api/auth/logout`
- `GET /api/dashboard/guilds`
- `GET /api/dashboard/guilds/{guild_id}/settings`
- `PATCH /api/dashboard/guilds/{guild_id}/settings`

Las rutas del dashboard validan el usuario mediante OAuth2 de Discord y comprueban que tenga Administrador o Gestionar servidor. También comprueban que Galaxy Pro esté instalado antes de permitir leer o cambiar ajustes. Las rutas heredadas `/api/v1/*` siguen protegidas por `DASHBOARD_API_TOKEN`.

## Base de datos

El bot crea automáticamente las tablas de sesiones y estados OAuth del dashboard en la misma base SQLite. Usa almacenamiento persistente en Bot-Hosting; si el host borra el disco al reiniciar, se perderán sesiones y datos guardados.
