# WatherMc

Bot de Discord para administrar y conectar una comunidad de Minecraft. Proyecto basado en Python, discord.py y SQLite.

## Módulos activos

- Moderación: advertencias, timeout, expulsiones, baneos, limpieza, bloqueos, modo lento y gestión de roles.
- Tickets: soporte, reportes, apelaciones, tienda/compras, contacto con Staff, transcripciones, valoraciones, reclamar, transferir y prioridad.
- AutoMod: filtros configurables y protección básica.
- Sorteos: creación, participación y selección de ganadores.
- Niveles: experiencia y niveles de actividad de Discord.
- Comunidad: sugerencias, encuestas, anuncios, bienvenidas y despedidas.
- Logs: acciones de moderación y eventos de Discord.
- Tienda: atención de compras y rangos mediante tickets; sin economía virtual.
- Minecraft Bridge: plugin opcional para Paper/Spigot que envía eventos del servidor a Discord.

## Eliminado

Economía virtual, monedas, trabajos, minijuegos de apuestas, rankings de jugadores, rankings económicos, boosters y postulaciones.

## Instalación del bot

Requiere Python 3.10+.

```bash
pip install -r requirements.txt
python bot.py
```

Configura `.env` a partir de `.env.example`:

```env
DISCORD_TOKEN=PEGA_AQUI_EL_TOKEN
BOT_PREFIX=!
DATABASE_PATH=data/wathermc.sqlite3
SYNC_GUILD_ID=
```

No publiques el token ni subas `.env` al repositorio.

## Plugin Minecraft

El proyecto opcional `minecraft-plugin/` está preparado para Paper/Spigot 1.20.4+ y Java 17.

```bash
cd minecraft-plugin
mvn package
```

Copia `target/WatherMcBridge-1.0.0.jar` a la carpeta `plugins` del servidor y reinícialo. Configura `plugins/WatherMcBridge/config.yml` con un webhook privado del canal de registros.

El plugin publica eventos de inicio/parada, entradas, salidas, chat y muertes. El webhook solo envía mensajes al canal configurado; no permite ejecutar comandos ni acceder a la consola.

## Seguridad

- Mantén privado el token de Discord y la URL del webhook.
- No expongas RCON a Internet.
- Configura permisos y jerarquía de roles del bot.
- Usa un canal privado para los registros administrativos.
