# Galaxy Pro Bot

Bot multipropósito para Discord. **Toda la configuración se realiza desde comandos dentro de Discord**; no utiliza dashboard, página web, OAuth ni API HTTP.

## Sistemas

- **Moderación:** advertencias, historial, timeout, expulsiones, baneos, limpieza y bloqueo de canales.
- **AutoMod:** filtros configurables de palabras, invitaciones y enlaces.
- **Tickets:** panel por departamentos, preguntas, personalización, transcripciones, valoraciones y herramientas de Staff.
- **Comunidad:** bienvenidas, despedidas, boosts, invitaciones, sugerencias, encuestas, sorteos y drops.
- **Progresión:** niveles, economía y minijuegos.
- **Administración:** ajustes independientes para cada servidor.

## Comandos de configuración

- `/setup tickets`
- `/setup bienvenidas`
- `/setup despedidas`
- `/setup boost`
- `/setup logs`
- `/setup automod`
- `/setup staff`
- `/setup invitaciones`
- `/setup niveles`
- `/configurar` para modificar ajustes individuales.
- `/config-lista` para consultar la configuración guardada.
- `/ticket-personalizar` y `/ticket-categoria` para gestionar departamentos.
- `/ticket-panel` para publicar el panel de tickets.

Usa `/ayuda` dentro de Discord para consultar los comandos disponibles.

## Instalación y hosting

Requiere Python 3.10 o superior.

Build:
```bash
pip install -r requirements.txt
```

Start:
```bash
python bot.py
```

## Variables necesarias

- `DISCORD_TOKEN`: token privado del bot.
- `BOT_PREFIX`: prefijo opcional para comandos clásicos; por defecto `!`.
- `SYNC_GUILD_ID`: ID opcional del servidor para sincronizar comandos de prueba.
- `DATABASE_PATH`: ruta de SQLite persistente.

Mantén `DATABASE_PATH` en almacenamiento persistente para conservar ajustes, tickets, niveles y economía entre reinicios.

## Base de datos

Galaxy Pro crea y administra automáticamente sus tablas SQLite. Cada servidor mantiene su propia configuración.
