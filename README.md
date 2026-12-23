# Galaxy Pro Bot

Bot multipropósito para Discord. La configuración se administra desde Discord mediante comandos. El bot utiliza `discord.py` y SQLite; no necesita un dashboard para funcionar.

## Sistemas

- **Moderación:** advertencias, historial, timeout, expulsiones, baneos, lista de baneos, limpieza selectiva, bloqueo, modo lento, gestión de apodos y roles, y moderación de canales de voz.
- **AutoMod:** filtros configurables de palabras, invitaciones y enlaces.
- **Tickets:** panel por departamentos, formularios, personalización, transcripciones, valoraciones y herramientas de Staff.
- **Comunidad:** bienvenidas, despedidas, boosts, invitaciones, sugerencias, encuestas, sorteos, drops e informes privados al Staff.
- **Economía:** cartera, banco, transferencias, recompensas diarias/semanales/mensuales, intereses, tienda, inventario, venta e intercambio de objetos, cofres y ajustes por servidor.
- **Profesiones:** 10 trabajos, sueldos por profesión, experiencia, niveles y ascensos.
- **Actividades:** pesca, minería y caza con herramientas que mejoran las recompensas.
- **Minijuegos:** cara o cruz, slots, dados, piedra-papel-tijera, ruleta, adivina el número, trivia, carreras y blackjack interactivo.
- **Utilidades:** latencia, estado del bot, contador de miembros, avatares e información de canales y roles; recordatorios persistentes por mensaje directo.
- **Administración:** ajustes independientes por servidor y gestión del saldo con permisos.

## Comandos principales

Consulta `/ayuda` dentro de Discord para ver el listado completo.

### Economía y profesiones

- `/balance`, `/perfil-economia`, `/historial-economia`, `/topcoins`
- `/daily`, `/weekly`, `/monthly`, `/interes`
- `/work`, `/trabajos`, `/elegir-trabajo`, `/ascenso`
- `/pay`, `/deposit`, `/withdraw`, `/beg`, `/crime`, `/rob`
- `/shop`, `/buy`, `/inventory`, `/vender`, `/abrir-cofre`, `/usar-pocion`, `/regalar-item`
- `/pescar`, `/minar`, `/cazar`

### Minijuegos

- `/coinflip`, `/slots`, `/dice`, `/rps`
- `/ruleta`, `/adivina`, `/trivia`, `/carrera`, `/blackjack`

### Configuración económica

- `/economia-ajustes`: recompensa diaria, espera de trabajo, apuesta máxima y activación de módulos.
- `/monedas-admin`: añadir, retirar o fijar el saldo de cartera o banco.

Los comandos de administración económica requieren el permiso **Gestionar servidor**. Las apuestas tienen un límite configurable por servidor y las actividades utilizan tiempos de espera para reducir el abuso.

## Instalación y hosting

Requiere Python 3.10 o superior.

Instalación:

```bash
pip install -r requirements.txt
```

Arranque:

```bash
python bot.py
```

## Variables necesarias

- `DISCORD_TOKEN`: token privado del bot.
- `BOT_PREFIX`: prefijo opcional para comandos clásicos; por defecto `!`.
- `SYNC_GUILD_ID`: ID opcional del servidor para sincronizar comandos de prueba.
- `DATABASE_PATH`: ruta de SQLite persistente.

Mantén `DATABASE_PATH` en almacenamiento persistente para conservar ajustes, tickets, niveles, cuentas, trabajos, inventario e historial económico entre reinicios.

## Base de datos

Galaxy Pro crea automáticamente sus tablas SQLite y aplica las nuevas tablas de economía al iniciar. Las cuentas y configuraciones están aisladas por servidor. No borres el archivo SQLite al actualizar el bot.


## Moderación avanzada y utilidades

- **/slowmode:** configura o desactiva el modo lento de un canal.
- **/nick:** cambia o restablece el apodo de un miembro.
- **/role-add** y **/role-remove:** asigna o retira roles respetando la jerarquía de Discord.
- **/purge-user**, **/purge-bots** y **/purge-links:** limpia mensajes por filtro.
- **/unban-list:** consulta cuentas baneadas.
- **/voice-move** y **/voice-disconnect:** gestiona conexiones de voz con permisos.
- **/reportar:** envía un informe al canal de registros configurado.
- **/ping**, **/botinfo**, **/membercount**, **/avatar**, **/canalinfo** y **/roleinfo:** utilidades e información del servidor.
- **/recordatorio**, **/mis-recordatorios** y **/cancelar-recordatorio:** programa recordatorios privados que sobreviven a reinicios.

Las acciones administrativas requieren permisos nativos de Discord. Los cambios de apodos y roles comprueban además la jerarquía del moderador y del bot.
