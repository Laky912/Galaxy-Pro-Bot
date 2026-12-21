# Galaxy Pro Bot

Bot público y multipropósito para Discord, basado en la base funcional de MineDoom y adaptado para que cada servidor tenga su propia configuración.

## Sistemas

- Moderación: warn, warnings, timeout, untimeout, kick, ban, unban, limpiar, lock y unlock.
- AutoMod: filtro configurable de palabras, invitaciones y enlaces.
- Comunidad: bienvenida, despedida, boosts, autorol, invitaciones, sugerencias, encuestas, sorteos y drops.
- Tickets: panel por departamentos, preguntas, reclamar/liberar/cerrar, transferencia, añadir/quitar miembros, transcripciones y valoración.
- Niveles: XP, niveles y ranking por servidor.
- Economía: cartera, banco, daily, trabajo, pagos, tienda, inventario y ranking.
- Minijuegos: cara o cruz, slots, dado y piedra-papel-tijera con monedas virtuales.
- Información: ayuda, estado, perfil de usuario y servidor.
- Configuración independiente para cada servidor, preparada para el dashboard.

No incluye /say, /dm, /dmrespuesta, /mensaje ni las herramientas internas de auditoría de staff de MineDoom.

## Requisitos e instalación

Python 3.10 o superior. Instala dependencias:

```bash
python -m pip install -r requirements.txt
```

Copia .env.example a .env, configura DISCORD_TOKEN y ejecuta:

```bash
python bot.py
```

Para probar los slash commands rápidamente, establece SYNC_GUILD_ID con el ID de tu servidor. En producción déjalo vacío para la sincronización global.

## Variables de entorno

- DISCORD_TOKEN: token privado del bot.
- BOT_PREFIX: prefijo opcional.
- DATABASE_PATH: ruta de SQLite; usa almacenamiento persistente en el hosting.
- SYNC_GUILD_ID: ID opcional del servidor de pruebas.
- DASHBOARD_API_TOKEN: secreto aleatorio largo para llamadas desde el backend del dashboard. Puedes generarlo con `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
- PORT o DASHBOARD_API_PORT: puerto HTTP, por defecto 8080.

## API del dashboard

- GET /health
- GET /api/v1/guilds
- GET /api/v1/guilds/{guild_id}/settings
- PATCH /api/v1/guilds/{guild_id}/settings

Los endpoints de configuración requieren Authorization: Bearer DASHBOARD_API_TOKEN. La API comparte la tabla settings con los comandos del bot y solo acepta claves permitidas.

El secreto debe permanecer en el backend de Next.js y nunca exponerse al navegador. El dashboard debe implementar Discord OAuth2 y comprobar que el usuario tenga Manage Server o Administrator en el servidor antes de reenviar cambios. La clave de API del bot no sustituye esa comprobación.

Esta primera versión utiliza SQLite persistente. Si el bot y la API se alojan en hosts separados, será necesario migrar a PostgreSQL/Supabase para compartir los datos.

## Hosting

Build: pip install -r requirements.txt
Start: python bot.py

Docker:
```bash
docker build -t galaxy-pro .
docker run --env-file .env -p 8080:8080 -v galaxy-data:/app/data galaxy-pro
```

Mantén data/ en un volumen persistente para no perder la economía, tickets, niveles ni configuración.
