from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import hashlib
import random
import re
import secrets
import sqlite3
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands, tasks

# WatherMc está construido sobre discord.py. El resto utiliza la biblioteca estándar
# de Python (SQLite, JSON, expresiones regulares y asyncio).

def load_env_file() -> None:
    path = Path(".env")
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_env_file()
TOKEN = os.getenv("DISCORD_TOKEN", "").strip()
PREFIX = os.getenv("BOT_PREFIX", "!")
DB_PATH = Path(os.getenv("DATABASE_PATH", "data/wathermc.sqlite3"))
SYNC_GUILD_ID = os.getenv("SYNC_GUILD_ID", "").strip()
PURPLE = discord.Color.from_rgb(139, 92, 246)
DARK_PURPLE = discord.Color.from_rgb(76, 29, 149)
DEFAULT_TICKET_CATEGORY_ID = 0

# Emojis personalizados de WatherMc
EMOJI = {
    "bienvenida": "<:bienvenida:1583945463407845517>",
    "tienda": "<:tienda:1583945814970212422>",
    "horario": "<:horario:1583946144180994240>",
    "ojos": "<:ojos:1583946276695973959>",
    "bedrock": "<:Bedrock:1583946330873790567>",
    "articulos": "<a:articulos_spookmc:1583946419151183885>",
    "ping_bajo": "<:Ping_Bajo:1583946484250972262>",
    "ping_medio": "<:Ping_Medio:1583946555441021000>",
    "ping_on": "<:Ping_on:1583946620905594922>",
    "top1": "<:top1:1583946707790471249>",
    "alerta": "<:Alerta:1583946766934610011>",
    "twitch": "<:Twitch:1583946847636955318>",
    "topn1": "<:topn1:1583946953484541994>",
    "topn2": "<:topn2:1583947015707037876>",
    "topn3": "<:topn3:1583947083554226299>",
    "topn4": "<:topn4:1583947137115230340>",
    "topn5": "<:topn5:1583947211736088756>",
    "boost": "<a:Boost:1583947311632097371>",
    "tiktok": "<:TIKTOK:1583947420537196786>",
    "ban": "<:ban_1:1583947628243325080>",
    "exclam": "<a:exclam:1583947722254319647>",
    "avisos": "<:avisos:1583947791808598056>",
    "media": "<:media:1583947900705181726>",
    "discord": "<:Discord:1583947961174466580>",
    "ohyea": "<a:OhYea:1584038720401702942>",
    "cohete": "<:cohete_2:1584038781437214761>",
    "minecraft": "<:minecraft:1584038867055673344>",
    "fire": "<a:Fire:1584038972911263754>",
    "mario": "<a:mario:1584039072257806346>",
    "eri": "<:eri:1584039132492210217>",
    "xd": "<a:821_xd:1584039335219568852>",
    "perro": "<:perro_galan:1584039394879471747>",
    "gato": "<:Gato_XD30:1584039439406207137>",
    "dance": "<a:EskMC_Dance:1584039503113363528>",
    "payaso": "<:payaso:1584039627067752468>",
    "worldbox": "<:worldbox:1584039700304363643>",
    "clock": "<a:Clock_lyra:1584039827727458478>",
    "food": "<:foodbox:1584039989711208591>",
    "electro": "<:Electro_boost:1586748580306362549>",
    "emoji42": "<:emoji_42:1587289156663382229>",
    "emoji41": "<:emoji_41:1587289295759220828>",
    "legacy_cherry": "<:latambox_cherrybox:1485977945452581015>",
    "legacy_verified": "<:verificated:1496927874781941911>",
    "legacy_bedrock": "<:bedrock:1582418415841185893>",
    "legacy_aldeano": "<:aldeano:1467261515160879306>",
    "legacy_clock": "<:Zreloj:1467261539751956601>",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("WatherMc")

DEFAULT_WORDS = [
    "puta", "puto", "mierda", "pendejo", "pendeja", "cabron",
    "cabrona", "chingar", "chingada", "joder", "gilipollas",
]

TICKET_CATEGORIES = [
    ("soporte", "Soporte general", "Dudas, problemas o ayuda.", "<:bienvenida:1583945463407845517>", "Cuéntanos qué necesitas."),
    ("reporte", "Reportar bug / usuario", "Errores, trampas o conductas indebidas.", "<:ban_1:1583947628243325080>", "Describe el error o la conducta e incluye pruebas."),
    ("media", "Media", "Creadores, contenido y colaboraciones.", "<:media:1583947900705181726>", "Incluye tus redes, estadísticas o propuesta."),
    ("staff", "Contactar con Staff", "Hablar directamente con administración.", "<:ban_1:1583947628243325080>", "Explica el motivo de tu solicitud."),
    ("tienda", "Tienda y compras", "Pagos, rangos y productos.", "<:tienda:1583945814970212422>", "Indica qué compraste y cuándo."),
    ("apelacion", "Apelación", "Solicitudes para revisar una sanción.", "<:ban_1:1583947628243325080>", "Indica tu sanción y explica por qué solicitas revisarla."),
    ("alianza", "Alianzas", "Propuestas de colaboración.", "<:Bedrock:1583946330873790567>", "Presenta tu servidor o proyecto."),
    ("otro", "Otro asunto", "Cualquier otra consulta.", "<:ojos:1583946276695973959>", "Describe brevemente tu consulta."),
]

db: sqlite3.Connection | None = None


def database() -> sqlite3.Connection:
    global db
    if db is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings(
                guild_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
                PRIMARY KEY(guild_id,key)
            );
            CREATE TABLE IF NOT EXISTS warnings(
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(guild_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS invites(
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, count INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(guild_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS tickets(
                channel_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                category TEXT NOT NULL, claimed_by INTEGER, status TEXT NOT NULL DEFAULT 'open',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_ratings(
                message_id INTEGER PRIMARY KEY, ticket_channel_id INTEGER NOT NULL,
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, ticket_name TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_feedback(
                ticket_channel_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL, rating INTEGER NOT NULL, created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS ticket_requests(
                message_id INTEGER PRIMARY KEY, channel_id INTEGER NOT NULL,
                target_user_id INTEGER NOT NULL, requester_id INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS giveaways(
                message_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, channel_id INTEGER NOT NULL,
                prize TEXT NOT NULL, winners INTEGER NOT NULL DEFAULT 1,
                ends_at INTEGER NOT NULL, ended INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS giveaway_entries(
                message_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                PRIMARY KEY(message_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS suggestions(
                message_id INTEGER PRIMARY KEY, guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                text TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS suggestion_votes(
                message_id INTEGER NOT NULL, user_id INTEGER NOT NULL, vote INTEGER NOT NULL,
                PRIMARY KEY(message_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS levels(
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL, xp INTEGER NOT NULL DEFAULT 0,
                level INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(guild_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS reminders(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                message TEXT NOT NULL, due_at INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending'
            );
            """
        )
        # Migraciones compatibles con bases de datos ya existentes.
        ticket_columns = {row["name"] for row in db.execute("PRAGMA table_info(tickets)").fetchall()}
        if "priority" not in ticket_columns:
            db.execute("ALTER TABLE tickets ADD COLUMN priority TEXT NOT NULL DEFAULT 'normal'")
        db.commit()
    return db


def get_setting(guild_id: int, key: str, default=None):
    row = database().execute(
        "SELECT value FROM settings WHERE guild_id=? AND key=?", (guild_id, key)
    ).fetchone()
    if row is None:
        return default
    try:
        return json.loads(row["value"])
    except (TypeError, json.JSONDecodeError):
        return default


def set_setting(guild_id: int, key: str, value) -> None:
    database().execute(
        """INSERT INTO settings(guild_id,key,value) VALUES(?,?,?)
           ON CONFLICT(guild_id,key) DO UPDATE SET value=excluded.value""",
        (guild_id, key, json.dumps(value, ensure_ascii=False)),
    )
    database().commit()


def embed(
    title: str,
    description: str = "",
    color: discord.Color | None = None,
    guild_id: int | None = None,
) -> discord.Embed:
    if color is None and guild_id is not None:
        configured = get_setting(guild_id, "embed_color", "#8B5CF6")
        try:
            color = discord.Color(int(str(configured).lstrip("#"), 16))
        except (TypeError, ValueError):
            color = PURPLE
    color = color or PURPLE
    result = discord.Embed(title=title[:256], description=description[:4000], color=color)
    result.set_footer(text="WatherMc")
    return result


def render_text(template: str, member: discord.Member, inviter: discord.User | None = None, invite_code: str | None = None) -> str:
    joined = member.joined_at
    created = member.created_at
    replacements = {
        "{user}": member.mention,
        "{username}": discord.utils.escape_markdown(member.display_name),
        "{server}": member.guild.name,
        "{member_count}": str(member.guild.member_count or 0),
        "{user_id}": str(member.id),
        "{created_at}": f"<t:{int(created.timestamp())}:D>",
        "{created_relative}": f"<t:{int(created.timestamp())}:R>",
        "{joined_at}": f"<t:{int(joined.timestamp())}:F>" if joined else "Desconocido",
        "{inviter}": inviter.mention if inviter else "Invitación desconocida",
        "{invite_code}": invite_code or "Desconocido",
    }
    for key, value in replacements.items():
        template = template.replace(key, value)
    return template


def staff_role(guild: discord.Guild) -> discord.Role | None:
    role_id = get_setting(guild.id, "staff_role_id")
    if role_id:
        return guild.get_role(int(role_id))
    return discord.utils.find(
        lambda role: role.name.lower() in ("staff team", "staff", "moderacion", "moderación"),
        guild.roles,
    )


def is_staff(member: discord.Member) -> bool:
    role = staff_role(member.guild)
    return (
        member.guild_permissions.administrator
        or member.guild_permissions.manage_guild
        or bool(role and role in member.roles)
    )


async def deny(interaction: discord.Interaction, message: str = "No tienes permisos para utilizar esto.") -> None:
    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


async def staff_only(interaction: discord.Interaction) -> bool:
    if not interaction.guild or not isinstance(interaction.user, discord.Member):
        await deny(interaction, "Este comando solo se puede usar dentro de un servidor.")
        return False
    if not is_staff(interaction.user):
        await deny(interaction)
        return False
    return True


async def send_log(
    guild: discord.Guild,
    title: str,
    description: str,
    *,
    color: discord.Color | None = None,
    actor: discord.abc.User | None = None,
    target: discord.abc.User | None = None,
) -> None:
    """Envía un registro uniforme, legible y con contexto al canal configurado."""
    channel_id = get_setting(guild.id, "logs_channel_id")
    channel = guild.get_channel(int(channel_id)) if channel_id else None
    if not isinstance(channel, discord.TextChannel):
        return
    lowered = title.casefold()
    if color is None:
        if any(word in lowered for word in ("baneado", "expulsado", "eliminado", "bloqueado", "timeout", "automod")):
            color = discord.Color.orange()
        elif any(word in lowered for word in ("error", "fall", "rechaz")):
            color = discord.Color.red()
        elif any(word in lowered for word in ("abierto", "nuevo", "unido", "asignado", "creado")):
            color = discord.Color.green()
        else:
            color = PURPLE
    icon = (
        EMOJI["ban"] if any(word in lowered for word in ("baneado", "expulsado", "timeout", "sancion"))
        else EMOJI["alerta"] if any(word in lowered for word in ("automod", "eliminado", "bloqueado", "error"))
        else EMOJI["bienvenida"] if any(word in lowered for word in ("miembro", "unido", "salió", "entrada"))
        else EMOJI["tienda"] if "tienda" in lowered or "compra" in lowered
        else EMOJI["minecraft"] if "minecraft" in lowered
        else EMOJI["ojos"]
    )
    card = discord.Embed(
        title=f"{icon} {title}"[:256],
        description=(description or "Sin detalles adicionales.")[:3800],
        color=color,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        card.set_author(name=f"Registro · {guild.name}", icon_url=guild.icon.url)
    else:
        card.set_author(name=f"Registro · {guild.name}")
    if actor is not None:
        card.add_field(name="Responsable", value=f"{actor.mention}\n{actor} · ID: {actor.id}", inline=True)
    if target is not None:
        card.add_field(name="Usuario afectado", value=f"{target.mention}\n{target} · ID: {target.id}", inline=True)
    if guild.me:
        card.set_footer(text="WatherMc · Sistema de registros", icon_url=guild.me.display_avatar.url)
    else:
        card.set_footer(text="WatherMc · Sistema de registros")
    try:
        await channel.send(embed=card, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        log.exception("No se pudo enviar un registro al canal de logs")


def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.lower())
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.translate(str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t"}))
    value = re.sub(r"(?<=\w)[^\w\s](?=\w)", "", value)
    return re.sub(r"\s+", " ", value).strip()


def filtered_word(content: str, guild_id: int) -> str | None:
    words = get_setting(guild_id, "automod_words", DEFAULT_WORDS)
    text = normalize_text(content)
    for word in words:
        clean = normalize_text(str(word))
        if clean and re.search(r"(?<![a-z0-9])" + re.escape(clean) + r"(?![a-z0-9])", text):
            return clean
    return None


def ticket_info(channel_id: int):
    return database().execute(
        "SELECT * FROM tickets WHERE channel_id=? AND status='open'", (channel_id,)
    ).fetchone()


async def build_transcript(channel: discord.TextChannel) -> str:
    lines = [
        f"WatherMc | Transcripción de {channel.name}",
        f"Servidor: {channel.guild.name} ({channel.guild.id})",
        f"Canal: {channel.id}",
        "=" * 72,
    ]
    async for message in channel.history(limit=None, oldest_first=True):
        stamp = message.created_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        text = message.clean_content or ""
        if message.attachments:
            text += " " + " ".join(item.url for item in message.attachments)
        if message.embeds:
            text += " [embed]"
        lines.append(f"[{stamp}] {message.author} ({message.author.id}): {text}")
    return "\n".join(lines)


def get_ticket_categories(guild_id: int | None = None) -> dict[str, tuple[str, str, str, str]]:
    categories = {}
    for key, default_label, default_description, default_emoji, default_question in TICKET_CATEGORIES:
        custom = get_setting(guild_id, f"ticket_type_{key}", {}) if guild_id else {}
        if custom.get("enabled", True) is False:
            continue
        categories[key] = (
            custom.get("name", default_label),
            custom.get("description", default_description),
            custom.get("emoji", default_emoji),
            custom.get("question", default_question),
        )
    if guild_id is not None:
        custom_keys = get_setting(guild_id, "ticket_custom_categories", [])
        for key in custom_keys:
            custom = get_setting(guild_id, f"ticket_type_{key}", {})
            if custom.get("enabled", True) is False:
                continue
            categories[key] = (
                custom.get("name", key.replace("-", " ").title()),
                custom.get("description", "Solicitudes y consultas."),
                custom.get("emoji", "<:ojos:1583946276695973959>"),
                custom.get("question", "Describe tu solicitud."),
            )
    return categories


class TicketModal(discord.ui.Modal):
    def __init__(self, category_key: str, guild_id: int):
        categories = get_ticket_categories(guild_id)
        label, _description, _emoji, question = categories[category_key]
        super().__init__(title=("WatherMc | " + label)[:45], timeout=300)
        self.category_key = category_key
        self.guild_id = guild_id
        nick_label = get_setting(guild_id, "ticket_nick_label", "Nick / nombre de usuario")
        self.nick = discord.ui.TextInput(
            label=nick_label[:45],
            placeholder="Escribe tu nick o nombre",
            max_length=50,
            required=True,
        )
        self.details = discord.ui.TextInput(
            label=question[:45],
            placeholder="Aporta todos los detalles que puedan ayudar al equipo",
            style=discord.TextStyle.paragraph,
            min_length=3,
            max_length=1500,
            required=True,
        )
        self.add_item(self.nick)
        self.add_item(self.details)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None or not isinstance(interaction.user, discord.Member):
            return await interaction.response.send_message("Abre el formulario desde un servidor.", ephemeral=True)

        existing_rows = database().execute(
            "SELECT channel_id FROM tickets WHERE guild_id=? AND user_id=? AND status='open' ORDER BY created_at",
            (guild.id, interaction.user.id),
        ).fetchall()
        open_channels = [
            guild.get_channel(int(row["channel_id"]))
            for row in existing_rows
            if guild.get_channel(int(row["channel_id"])) is not None
        ]
        stale_ids = [
            int(row["channel_id"])
            for row in existing_rows
            if guild.get_channel(int(row["channel_id"])) is None
        ]
        if stale_ids:
            database().executemany("DELETE FROM tickets WHERE channel_id=?", [(item,) for item in stale_ids])
            database().commit()
        max_open = max(1, min(10, int(get_setting(guild.id, "ticket_max_open", 1))))
        if len(open_channels) >= max_open:
            mentions = ", ".join(channel.mention for channel in open_channels[:5])
            return await interaction.response.send_message(
                f"Has alcanzado el límite de **{max_open}** ticket(s) abierto(s): {mentions}",
                ephemeral=True,
            )

        await interaction.response.defer(ephemeral=True, thinking=True)
        category_id = get_setting(guild.id, "ticket_category_id", DEFAULT_TICKET_CATEGORY_ID)
        category = guild.get_channel(int(category_id)) if category_id else None
        if not isinstance(category, discord.CategoryChannel):
            category = discord.utils.get(guild.categories, name="Tickets")
            if category is None:
                try:
                    category = await guild.create_category("Tickets", reason="Configuración de WatherMc")
                except discord.Forbidden:
                    return await interaction.followup.send(
                        "No puedo crear la categoría. Necesito Gestionar canales.",
                        ephemeral=True,
                    )

        role = staff_role(guild)
        safe_name = re.sub(r"[^a-z0-9-]", "-", interaction.user.name.lower()).strip("-")[:22]
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                attach_files=True, embed_links=True,
            ),
        }
        if guild.me:
            overwrites[guild.me] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                manage_channels=True, attach_files=True, embed_links=True,
            )
        if role:
            overwrites[role] = discord.PermissionOverwrite(
                view_channel=True, send_messages=True, read_message_history=True,
                manage_messages=True, attach_files=True,
            )
        try:
            prefix = get_setting(guild.id, "ticket_channel_prefix", "ticket")
            prefix = re.sub(r"[^a-z0-9-]", "-", str(prefix).lower()).strip("-")[:20] or "ticket"
            channel = await guild.create_text_channel(
                f"{prefix}-{self.category_key}-{safe_name or interaction.user.id}"[:95],
                category=category,
                overwrites=overwrites,
                topic=f"WatherMc ticket | owner={interaction.user.id} | type={self.category_key}",
                reason=f"Ticket abierto por {interaction.user}",
            )
        except discord.Forbidden:
            return await interaction.followup.send(
                "No tengo permiso para crear canales privados. Revisa Gestionar canales.",
                ephemeral=True,
            )

        database().execute(
            """INSERT INTO tickets(channel_id,guild_id,user_id,category,created_at)
               VALUES(?,?,?,?,?)""",
            (channel.id, guild.id, interaction.user.id, self.category_key, int(time.time())),
        )
        database().commit()

        label, description, emoji, _question = get_ticket_categories(guild.id)[self.category_key]
        ticket_color = get_setting(guild.id, "embed_color", "#8B5CF6")
        try:
            card_color = discord.Color(int(str(ticket_color).lstrip("#"), 16))
        except (TypeError, ValueError):
            card_color = PURPLE
        ticket_embed = embed(
            f"{emoji} {label}",
            f"{description}\n\n"
            f"**Usuario:** {interaction.user.mention}\n"
            f"**Nick / nombre:** {discord.utils.escape_markdown(str(self.nick.value))}\n"
            f"**Prioridad:** Normal\n"
            f"**Estado:** Abierto · Sin asignar\n\n"
            f"**Información:**\n{discord.utils.escape_markdown(str(self.details.value))}",
            color=card_color,
        )
        ticket_embed.set_thumbnail(url=interaction.user.display_avatar.url)
        mention_staff = get_setting(guild.id, "ticket_ping_staff", True)
        ping = f"{interaction.user.mention} {role.mention if role and mention_staff else ''}".strip()
        await channel.send(
            content=ping or None,
            embed=ticket_embed,
            view=TicketControlView(),
            allowed_mentions=discord.AllowedMentions(users=True, roles=True, everyone=False),
        )
        await interaction.followup.send(f"Tu ticket está listo: {channel.mention}", ephemeral=True)
        await send_log(guild, "Ticket abierto", f"**Canal:** {channel.mention}\n**Usuario:** {interaction.user.mention}\n**Categoría:** {label}")


class TicketCategorySelect(discord.ui.Select):
    def __init__(self, guild_id: int | None = None):
        categories = get_ticket_categories(guild_id)
        options = [
            discord.SelectOption(label=label[:100], value=key, description=description[:100], emoji=emoji)
            for key, (label, description, emoji, _question) in categories.items()
        ]
        if not options:
            options = [discord.SelectOption(label="Soporte general", value="soporte", emoji="<:bienvenida:1583945463407845517>")]
        super().__init__(
            placeholder="Selecciona el departamento que necesitas",
            min_values=1,
            max_values=1,
            options=options[:25],
            custom_id="wathermc:ticket-category",
        )

    async def callback(self, interaction: discord.Interaction) -> None:
        if not interaction.guild:
            return await interaction.response.send_message("Abre este panel desde un servidor.", ephemeral=True)
        try:
            modal = TicketModal(self.values[0], interaction.guild.id)
        except KeyError:
            return await interaction.response.send_message(
                "Esta categoría ya no está disponible. Pide al Staff que actualice el panel.",
                ephemeral=True,
            )
        await interaction.response.send_modal(modal)


class TicketPanelView(discord.ui.View):
    def __init__(self, guild_id: int | None = None):
        super().__init__(timeout=None)
        self.add_item(TicketCategorySelect(guild_id))


class TicketControlView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def check_staff(self, interaction: discord.Interaction) -> bool:
        if not interaction.guild or not isinstance(interaction.user, discord.Member):
            await deny(interaction, "Este control solo funciona dentro de un servidor.")
            return False
        if not is_staff(interaction.user):
            await deny(interaction, "Solo el equipo de Staff puede utilizar estos controles.")
            return False
        if ticket_info(interaction.channel_id) is None:
            await deny(interaction, "Este canal ya no figura como un ticket abierto.")
            return False
        return True

    @discord.ui.button(label="Reclamar", style=discord.ButtonStyle.success, emoji="<:bienvenida:1583945463407845517>", custom_id="wathermc:ticket-claim")
    async def claim(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.check_staff(interaction):
            return
        row = ticket_info(interaction.channel_id)
        if row["claimed_by"] and int(row["claimed_by"]) != interaction.user.id:
            return await interaction.response.send_message(
                f"Este ticket ya está reclamado por <@{row['claimed_by']}>.",
                ephemeral=True,
            )
        database().execute(
            "UPDATE tickets SET claimed_by=? WHERE channel_id=?",
            (interaction.user.id, interaction.channel_id),
        )
        database().commit()
        await interaction.response.send_message(f"Ticket reclamado por {interaction.user.mention}.")
        await send_log(interaction.guild, "Ticket reclamado", f"{interaction.channel.mention} · {interaction.user.mention}")

    @discord.ui.button(label="Liberar", style=discord.ButtonStyle.secondary, emoji="<:Bedrock:1583946330873790567>", custom_id="wathermc:ticket-release")
    async def release(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.check_staff(interaction):
            return
        row = ticket_info(interaction.channel_id)
        if row["claimed_by"] and int(row["claimed_by"]) != interaction.user.id and not interaction.user.guild_permissions.administrator:
            return await interaction.response.send_message(
                "Solo quien reclamó el ticket o un administrador puede liberarlo.",
                ephemeral=True,
            )
        database().execute(
            "UPDATE tickets SET claimed_by=NULL WHERE channel_id=?",
            (interaction.channel_id,),
        )
        database().commit()
        await interaction.response.send_message("Ticket liberado. Otro miembro del equipo puede reclamarlo.")
        await send_log(interaction.guild, "Ticket liberado", f"{interaction.channel.mention} · {interaction.user.mention}")

    @discord.ui.button(label="Cerrar", style=discord.ButtonStyle.danger, emoji="<:ban_1:1583947628243325080>", custom_id="wathermc:ticket-close")
    async def close(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        if not await self.check_staff(interaction):
            return
        channel = interaction.channel
        row = ticket_info(interaction.channel_id)
        await interaction.response.defer(ephemeral=True, thinking=True)
        transcript_text = await build_transcript(channel)
        transcript_id = get_setting(interaction.guild.id, "transcript_channel_id")
        transcript_channel = interaction.guild.get_channel(int(transcript_id)) if transcript_id else None
        if isinstance(transcript_channel, discord.TextChannel):
            file = discord.File(
                io.BytesIO(transcript_text.encode("utf-8")),
                filename=f"{channel.name}-transcript.txt",
            )
            await transcript_channel.send(
                content=f"Transcripción de {channel.name} · Cerrado por {interaction.user.mention}",
                file=file,
            )

        owner_id = int(row["user_id"])
        owner = interaction.guild.get_member(owner_id)
        if owner is None:
            try:
                owner = await interaction.guild.fetch_member(owner_id)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                owner = None
        if owner:
            try:
                message = await owner.send(
                    embed=embed("Ticket cerrado", f"Tu ticket **{channel.name}** ha sido cerrado. ¿Cómo fue la atención?", guild_id=interaction.guild.id),
                    view=TicketRatingView(),
                )
                database().execute(
                    "INSERT OR REPLACE INTO ticket_ratings(message_id,ticket_channel_id,guild_id,user_id,ticket_name) VALUES(?,?,?,?,?)",
                    (message.id, channel.id, interaction.guild.id, owner.id, channel.name),
                )
                database().commit()
            except discord.Forbidden:
                pass

        database().execute(
            "UPDATE tickets SET status='closed' WHERE channel_id=?",
            (channel.id,),
        )
        database().commit()
        await channel.send(f"Ticket cerrado por {interaction.user.mention}. La transcripción se ha guardado.")
        await interaction.followup.send("Ticket cerrado y transcripción procesada.", ephemeral=True)
        await send_log(interaction.guild, "Ticket cerrado", f"**Canal:** {channel.name}\n**Usuario:** <@{owner_id}>\n**Staff:** {interaction.user.mention}")
        await asyncio.sleep(4)
        try:
            await channel.delete(reason=f"Ticket cerrado por {interaction.user}")
        except discord.HTTPException:
            log.exception("No se pudo borrar el canal del ticket")


class TicketRatingView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def rate(self, interaction: discord.Interaction, score: int) -> None:
        row = database().execute(
            "SELECT * FROM ticket_ratings WHERE message_id=?", (interaction.message.id,)
        ).fetchone()
        if row is None or int(row["user_id"]) != interaction.user.id:
            return await deny(interaction, "Esta valoración no te pertenece o ya ha caducado.")
        database().execute(
            "INSERT OR REPLACE INTO ticket_feedback(ticket_channel_id,guild_id,user_id,rating,created_at) VALUES(?,?,?,?,?)",
            (row["ticket_channel_id"], row["guild_id"], row["user_id"], score, int(time.time())),
        )
        database().execute("DELETE FROM ticket_ratings WHERE message_id=?", (interaction.message.id,))
        database().commit()
        await interaction.response.edit_message(
            content=f"Gracias por valorar la atención con {score}/5.",
            embed=None,
            view=None,
        )
        guild = interaction.client.get_guild(int(row["guild_id"]))
        if guild:
            destination_id = get_setting(guild.id, "ratings_channel_id")
            destination = guild.get_channel(int(destination_id)) if destination_id else None
            if isinstance(destination, discord.TextChannel):
                await destination.send(
                    embed=embed("Nueva valoración", f"**Ticket:** {row['ticket_name']}\n**Usuario:** <@{row['user_id']}>\n**Calificación:** {'' * score} ({score}/5)", guild_id=guild.id)
                )

    @discord.ui.button(label="1", style=discord.ButtonStyle.secondary, custom_id="wathermc:rate:1")
    async def one(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 1)

    @discord.ui.button(label="2", style=discord.ButtonStyle.secondary, custom_id="wathermc:rate:2")
    async def two(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 2)

    @discord.ui.button(label="3", style=discord.ButtonStyle.secondary, custom_id="wathermc:rate:3")
    async def three(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 3)

    @discord.ui.button(label="4", style=discord.ButtonStyle.primary, custom_id="wathermc:rate:4")
    async def four(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 4)

    @discord.ui.button(label="5", style=discord.ButtonStyle.success, custom_id="wathermc:rate:5")
    async def five(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 5)


class TicketRequestView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def resolve(self, interaction: discord.Interaction, approved: bool) -> None:
        row = database().execute(
            "SELECT * FROM ticket_requests WHERE message_id=?", (interaction.message.id,)
        ).fetchone()
        if row is None:
            return await deny(interaction, "Esta solicitud ya se ha resuelto.")
        ticket = ticket_info(int(row["channel_id"]))
        if not ticket or ticket["claimed_by"] != interaction.user.id:
            return await deny(interaction, "Solo el miembro del Staff que ha reclamado el ticket puede responder.")
        channel = interaction.guild.get_channel(int(row["channel_id"]))
        target = interaction.guild.get_member(int(row["target_user_id"]))
        if approved and channel and target:
            await channel.set_permissions(
                target, view_channel=True, send_messages=True, read_message_history=True
            )
        database().execute("DELETE FROM ticket_requests WHERE message_id=?", (interaction.message.id,))
        database().commit()
        result = "Permiso concedido" if approved else "Solicitud rechazada"
        await interaction.response.edit_message(
            embed=embed(result, f"Resuelto por {interaction.user.mention}.", guild_id=interaction.guild.id),
            view=None,
        )
        if channel:
            await channel.send(
                f"{'' if approved else ''} <@{row['target_user_id']}>, tu solicitud ha sido "
                f"{'aceptada' if approved else 'rechazada'} por {interaction.user.mention}."
            )

    @discord.ui.button(label="Permitir hablar", style=discord.ButtonStyle.success, emoji="", custom_id="wathermc:request-approve")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.resolve(interaction, True)

    @discord.ui.button(label="Rechazar", style=discord.ButtonStyle.danger, emoji="", custom_id="wathermc:request-reject")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.resolve(interaction, False)


class GiveawayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Participar", style=discord.ButtonStyle.success, emoji="<:tienda:1583945814970212422>", custom_id="wathermc:giveaway-enter")
    async def enter(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        giveaway = database().execute(
            "SELECT * FROM giveaways WHERE message_id=?", (interaction.message.id,)
        ).fetchone()
        if giveaway is None or giveaway["ended"]:
            return await deny(interaction, "Este sorteo ya ha terminado.")
        cursor = database().execute(
            "INSERT OR IGNORE INTO giveaway_entries(message_id,user_id) VALUES(?,?)",
            (interaction.message.id, interaction.user.id),
        )
        database().commit()
        if cursor.rowcount:
            await interaction.response.send_message("Te has apuntado al sorteo correctamente.", ephemeral=True)
        else:
            await interaction.response.send_message("Ya estabas apuntado a este sorteo.", ephemeral=True)


class SuggestionView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def vote(self, interaction: discord.Interaction, value: int) -> None:
        suggestion = database().execute(
            "SELECT * FROM suggestions WHERE message_id=?", (interaction.message.id,)
        ).fetchone()
        if suggestion is None:
            return await deny(interaction, "No se encuentra esta sugerencia.")
        database().execute(
            """INSERT INTO suggestion_votes(message_id,user_id,vote) VALUES(?,?,?)
               ON CONFLICT(message_id,user_id) DO UPDATE SET vote=excluded.vote""",
            (interaction.message.id, interaction.user.id, value),
        )
        database().commit()
        yes = database().execute(
            "SELECT COUNT(*) FROM suggestion_votes WHERE message_id=? AND vote=1",
            (interaction.message.id,),
        ).fetchone()[0]
        no = database().execute(
            "SELECT COUNT(*) FROM suggestion_votes WHERE message_id=? AND vote=-1",
            (interaction.message.id,),
        ).fetchone()[0]
        card = interaction.message.embeds[0] if interaction.message.embeds else embed("Sugerencia", guild_id=interaction.guild.id)
        card.set_field_at(0, name="Votos", value=f" {yes}  ·   {no}", inline=False) if card.fields else card.add_field(name="Votos", value=f" {yes}  ·   {no}", inline=False)
        await interaction.response.edit_message(embed=card, view=self)

    @discord.ui.button(label="A favor", style=discord.ButtonStyle.success, emoji="<:ban_1:1583947628243325080>", custom_id="wathermc:suggest-yes")
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.vote(interaction, 1)

    @discord.ui.button(label="En contra", style=discord.ButtonStyle.danger, emoji="<:ojos:1583946276695973959>", custom_id="wathermc:suggest-no")
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.vote(interaction, -1)



intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.invites = True

class WatherMcBot(commands.Bot):
    async def setup_hook(self) -> None:
        database()
        self.add_view(TicketPanelView())
        self.add_view(TicketControlView())
        self.add_view(TicketRatingView())
        self.add_view(TicketRequestView())
        self.add_view(GiveawayView())
        self.add_view(SuggestionView())
        if SYNC_GUILD_ID:
            guild = discord.Object(id=int(SYNC_GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("Sincronizados %s comandos en el servidor %s", len(synced), SYNC_GUILD_ID)
        else:
            synced = await self.tree.sync()
            log.info("Sincronizados %s comandos globales", len(synced))


bot = WatherMcBot(
    command_prefix=commands.when_mentioned_or(PREFIX),
    intents=intents,
    case_insensitive=True,
    help_command=None,
    allowed_mentions=discord.AllowedMentions(
        everyone=False, roles=True, users=True, replied_user=False
    ),
)
bot.invite_cache: dict[int, dict[str, int]] = {}
xp_cooldowns: dict[tuple[int, int], float] = {}


@bot.event
async def on_ready() -> None:
    log.info("WatherMc conectado como %s (%s)", bot.user, bot.user.id if bot.user else "?")
    if not giveaway_checker.is_running():
        giveaway_checker.start()
    if not reminder_checker.is_running():
        reminder_checker.start()
    for guild in bot.guilds:
        try:
            invites = await guild.invites()
            bot.invite_cache[guild.id] = {invite.code: invite.uses or 0 for invite in invites}
        except (discord.Forbidden, discord.HTTPException):
            bot.invite_cache[guild.id] = {}
    activity = discord.Activity(type=discord.ActivityType.watching, name=f"{len(bot.guilds)} servidores")
    await bot.change_presence(activity=activity)


@bot.event
async def on_member_join(member: discord.Member) -> None:
    guild = member.guild
    used_invite = None
    try:
        invites = await guild.invites()
        previous = bot.invite_cache.get(guild.id, {})
        for invite in invites:
            if (invite.uses or 0) > previous.get(invite.code, 0):
                used_invite = invite
                break
        bot.invite_cache[guild.id] = {invite.code: invite.uses or 0 for invite in invites}
    except (discord.Forbidden, discord.HTTPException):
        pass

    if used_invite and used_invite.inviter and get_setting(guild.id, "invites_enabled", True):
        database().execute(
            """INSERT INTO invites(guild_id,user_id,count) VALUES(?,?,1)
               ON CONFLICT(guild_id,user_id) DO UPDATE SET count=count+1""",
            (guild.id, used_invite.inviter.id),
        )
        database().commit()

    welcome_id = get_setting(guild.id, "welcome_channel_id")
    welcome_channel = guild.get_channel(int(welcome_id)) if welcome_id else None
    if isinstance(welcome_channel, discord.TextChannel):
        message = get_setting(
            guild.id, "welcome_text",
            "¡Bienvenido {user} a **{server}**!\n\nEres nuestro miembro **#{member_count}**. "
            "Esperamos que disfrutes tu estancia. Tu cuenta fue creada {created_relative}.",
        )
        card = embed("Bienvenido a la comunidad", render_text(message, member, used_invite.inviter if used_invite else None, used_invite.code if used_invite else None), guild_id=guild.id)
        card.set_thumbnail(url=member.display_avatar.url)
        card.add_field(name="Miembros", value=str(guild.member_count or 0), inline=True)
        card.add_field(name="Cuenta creada", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        if used_invite and used_invite.inviter:
            card.add_field(name="Invitado por", value=used_invite.inviter.mention, inline=True)
        card.set_footer(text=f"ID: {member.id} · WatherMc")
        await welcome_channel.send(embed=card)
    role_id = get_setting(guild.id, "autorole_id")
    role = guild.get_role(int(role_id)) if role_id else None
    if role and role < guild.me.top_role:
        try:
            await member.add_roles(role, reason="Autorol de WatherMc")
        except discord.Forbidden:
            log.warning("No se pudo asignar el autorol en %s", guild.name)
    details = f"**Miembro:** {member.mention} ({member.id})"
    if used_invite and used_invite.inviter:
        details += f"\n**Invitado por:** {used_invite.inviter.mention}"
    await send_log(guild, "Nuevo miembro", details)


@bot.event
async def on_member_remove(member: discord.Member) -> None:
    goodbye_id = get_setting(member.guild.id, "goodbye_channel_id")
    channel = member.guild.get_channel(int(goodbye_id)) if goodbye_id else None
    if isinstance(channel, discord.TextChannel):
        message = get_setting(
            member.guild.id, "goodbye_text",
            "{username} ha salido de **{server}**. Ahora somos {member_count} miembros.",
        )
        card = embed("Un miembro se ha marchado", render_text(message, member), guild_id=member.guild.id)
        card.set_thumbnail(url=member.display_avatar.url)
        card.add_field(name="Cuenta creada", value=f"<t:{int(member.created_at.timestamp())}:R>", inline=True)
        if member.joined_at:
            card.add_field(name="Se unió", value=f"<t:{int(member.joined_at.timestamp())}:R>", inline=True)
        card.set_footer(text=f"ID: {member.id} · WatherMc")
        await channel.send(embed=card)
    await send_log(member.guild, "Miembro salió", f"**Usuario:** {member} ({member.id})")


@bot.event
async def on_message_delete(message: discord.Message) -> None:
    if message.guild and not message.author.bot:
        await send_log(
            message.guild,
            "Mensaje eliminado",
            f"**Autor:** {message.author.mention}\n**Canal:** {message.channel.mention}\n"
            f"**Contenido:** {(message.content or '[sin texto]')[:1500]}",
        )


@bot.event
async def on_message_edit(before: discord.Message, after: discord.Message) -> None:
    if after.guild and not after.author.bot and before.content != after.content:
        await send_log(
            after.guild,
            "Mensaje editado",
            f"**Autor:** {after.author.mention}\n**Canal:** {after.channel.mention}\n"
            f"**Antes:** {(before.content or '[vacío]')[:700]}\n"
            f"**Después:** {(after.content or '[vacío]')[:700]}",
        )


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.guild and not message.author.bot and isinstance(message.author, discord.Member):
        member = message.author
        if not (member.guild_permissions.manage_messages or member.guild_permissions.administrator):
            if get_setting(message.guild.id, "automod_enabled", False):
                bad_word = filtered_word(message.content, message.guild.id) if get_setting(message.guild.id, "automod_words_enabled", True) else None
                invite_block = get_setting(message.guild.id, "automod_invites", False) and bool(
                    re.search(r"(discord\.gg/|discord(?:app)?\.com/invite/)", message.content, re.I)
                )
                links_block = get_setting(message.guild.id, "automod_links", False) and bool(
                    re.search(r"https?://", message.content, re.I)
                )
                if bad_word or invite_block or links_block:
                    try:
                        await message.delete()
                    except discord.Forbidden:
                        pass
                    count = 0
                    if bad_word:
                        database().execute(
                            """INSERT INTO warnings(guild_id,user_id,count) VALUES(?,?,1)
                               ON CONFLICT(guild_id,user_id) DO UPDATE SET count=count+1""",
                            (message.guild.id, member.id),
                        )
                        count = database().execute(
                            "SELECT count FROM warnings WHERE guild_id=? AND user_id=?",
                            (message.guild.id, member.id),
                        ).fetchone()["count"]
                        database().commit()
                    if count >= 2:
                        try:
                            await member.timeout(timedelta(minutes=5), reason="Reincidencia en AutoMod de WatherMc")
                            database().execute(
                                "DELETE FROM warnings WHERE guild_id=? AND user_id=?",
                                (message.guild.id, member.id),
                            )
                            database().commit()
                            notice = f"{member.mention} ha recibido un timeout de 5 minutos por reincidir en AutoMod."
                        except discord.Forbidden:
                            notice = f"{member.mention}, se ha detectado una infracción repetida, pero no pude aplicar el timeout."
                    else:
                        notice = f"{member.mention}, tu mensaje ha sido eliminado por incumplir las normas automáticas."
                    destination_id = get_setting(message.guild.id, "automod_channel_id")
                    destination = message.guild.get_channel(int(destination_id)) if destination_id else message.channel
                    if isinstance(destination, discord.TextChannel):
                        await destination.send(notice, delete_after=15)

        key = (message.guild.id, member.id)
        now = time.monotonic()
        if get_setting(message.guild.id, "levels_enabled", False) and now - xp_cooldowns.get(key, 0) >= 60:
            xp_cooldowns[key] = now
            gained = random.randint(8, 15)
            database().execute(
                """INSERT INTO levels(guild_id,user_id,xp,level) VALUES(?,?,?,0)
                   ON CONFLICT(guild_id,user_id) DO UPDATE SET xp=xp+excluded.xp""",
                (message.guild.id, member.id, gained),
            )
            row = database().execute(
                "SELECT xp,level FROM levels WHERE guild_id=? AND user_id=?",
                (message.guild.id, member.id),
            ).fetchone()
            new_level = int(row["xp"]) // 100
            if new_level > int(row["level"]):
                database().execute(
                    "UPDATE levels SET level=? WHERE guild_id=? AND user_id=?",
                    (new_level, message.guild.id, member.id),
                )
                database().commit()
                await message.channel.send(f"¡Enhorabuena {member.mention}! Has alcanzado el nivel **{new_level}**.")
            else:
                database().commit()

    await bot.process_commands(message)


@bot.event
async def on_guild_channel_create(channel: discord.abc.GuildChannel) -> None:
    await send_log(
        channel.guild,
        "Canal creado",
        f"**Canal:** {channel.mention if hasattr(channel, 'mention') else channel.name}\n**Tipo:** {type(channel).__name__}\n**ID:** {channel.id}",
        color=discord.Color.green(),
    )


@bot.event
async def on_guild_channel_delete(channel: discord.abc.GuildChannel) -> None:
    await send_log(
        channel.guild,
        "Canal eliminado",
        f"**Canal:** #{channel.name}\n**Tipo:** {type(channel).__name__}\n**ID:** {channel.id}",
        color=discord.Color.orange(),
    )


@bot.event
async def on_guild_role_create(role: discord.Role) -> None:
    await send_log(
        role.guild,
        "Rol creado",
        f"**Rol:** {role.name}\n**ID:** {role.id}\n**Color:** {role.color}",
        color=discord.Color.green(),
    )


@bot.event
async def on_guild_role_delete(role: discord.Role) -> None:
    await send_log(
        role.guild,
        "Rol eliminado",
        f"**Rol:** {role.name}\n**ID:** {role.id}",
        color=discord.Color.orange(),
    )


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member) -> None:
    if before.nick != after.nick:
        await send_log(
            after.guild,
            "Apodo modificado",
            f"**Antes:** {before.nick or before.name}\n**Después:** {after.nick or after.name}\n**Miembro:** {after.mention}",
            color=PURPLE,
            target=after,
        )
    before_roles = {role.id: role for role in before.roles if role != before.guild.default_role}
    after_roles = {role.id: role for role in after.roles if role != after.guild.default_role}
    added = [role.mention for role_id, role in after_roles.items() if role_id not in before_roles]
    removed = [role.mention for role_id, role in before_roles.items() if role_id not in after_roles]
    if added or removed:
        details = []
        if added:
            details.append("**Roles añadidos:** " + ", ".join(added))
        if removed:
            details.append("**Roles retirados:** " + ", ".join(removed))
        await send_log(after.guild, "Roles de miembro actualizados", "\n".join(details), target=after)


@bot.event
async def on_voice_state_update(member: discord.Member, before: discord.VoiceState, after: discord.VoiceState) -> None:
    if before.channel == after.channel:
        return
    if before.channel is None and after.channel is not None:
        title = "Entrada en canal de voz"
        details = f"**Miembro:** {member.mention}\n**Canal:** {after.channel.mention}"
    elif after.channel is None and before.channel is not None:
        title = "Salida de canal de voz"
        details = f"**Miembro:** {member.mention}\n**Canal:** {before.channel.mention}"
    else:
        title = "Cambio de canal de voz"
        details = f"**Miembro:** {member.mention}\n**Origen:** {before.channel.mention}\n**Destino:** {after.channel.mention}"
    await send_log(member.guild, title, details, target=member)


@bot.event
async def on_guild_join(guild: discord.Guild) -> None:
    try:
        invites = await guild.invites()
        bot.invite_cache[guild.id] = {invite.code: invite.uses or 0 for invite in invites}
    except (discord.Forbidden, discord.HTTPException):
        bot.invite_cache[guild.id] = {}


@bot.event
async def on_guild_remove(guild: discord.Guild) -> None:
    bot.invite_cache.pop(guild.id, None)


# ---------------------------------------------------------------------------
# CONFIGURACIÓN: /setup ...
# ---------------------------------------------------------------------------

setup_group = app_commands.Group(name="setup", description="Configura los sistemas de WatherMc")


@setup_group.command(name="tickets", description="Configura categoría, rol de Staff y canales de tickets.")
@app_commands.describe(rol_staff="Rol que recibirá las menciones y podrá gestionar tickets", categoria="Categoría donde se crearán los tickets", transcripciones="Canal donde se guardarán los historiales", valoraciones="Canal donde se publicarán las valoraciones")
async def setup_tickets(
    interaction: discord.Interaction,
    rol_staff: discord.Role = None,
    categoria: discord.CategoryChannel = None,
    transcripciones: discord.TextChannel = None,
    valoraciones: discord.TextChannel = None,
) -> None:
    if not await staff_only(interaction):
        return
    guild = interaction.guild
    await interaction.response.defer(ephemeral=True, thinking=True)
    if categoria is None:
        cat_id = get_setting(guild.id, "ticket_category_id", DEFAULT_TICKET_CATEGORY_ID)
        categoria = guild.get_channel(int(cat_id)) if cat_id else None
        if not isinstance(categoria, discord.CategoryChannel):
            categoria = discord.utils.get(guild.categories, name="Tickets")
        if categoria is None:
            try:
                categoria = await guild.create_category("Tickets", reason="Configuración de WatherMc")
            except discord.Forbidden:
                return await interaction.followup.send("No puedo crear la categoría. Necesito Gestionar canales.", ephemeral=True)
    if rol_staff is None:
        rol_staff = staff_role(guild)
    set_setting(guild.id, "ticket_category_id", categoria.id)
    if rol_staff:
        set_setting(guild.id, "staff_role_id", rol_staff.id)
    if transcripciones:
        set_setting(guild.id, "transcript_channel_id", transcripciones.id)
    if valoraciones:
        set_setting(guild.id, "ratings_channel_id", valoraciones.id)
    details = [
        f"Categoría: {categoria.mention}",
        f"Rol de Staff: {rol_staff.mention if rol_staff else 'No configurado; usa permisos de Gestionar servidor'}",
        f"Transcripciones: {transcripciones.mention if transcripciones else 'Sin configurar'}",
        f"Valoraciones: {valoraciones.mention if valoraciones else 'Sin configurar'}",
        "Ahora publica el panel con /ticket-panel.",
    ]
    await interaction.followup.send("Configuración de tickets guardada.\n" + "\n".join(details), ephemeral=True)


@setup_group.command(name="bienvenidas", description="Configura el canal y el mensaje de bienvenida.")
async def setup_welcome(interaction: discord.Interaction, canal: discord.TextChannel, mensaje: str = "¡Bienvenido {user} a **{server}**!") -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "welcome_channel_id", canal.id)
    set_setting(interaction.guild.id, "welcome_text", mensaje[:1500])
    await interaction.response.send_message(f"Bienvenidas configuradas en {canal.mention}. Puedes usar {{user}}, {{username}}, {{server}} y {{member_count}}.", ephemeral=True)


@setup_group.command(name="despedidas", description="Configura el canal y el mensaje de despedida.")
async def setup_goodbye(interaction: discord.Interaction, canal: discord.TextChannel, mensaje: str = "{username} ha salido de {server}.") -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "goodbye_channel_id", canal.id)
    set_setting(interaction.guild.id, "goodbye_text", mensaje[:1500])
    await interaction.response.send_message(f"Despedidas configuradas en {canal.mention}.", ephemeral=True)


@setup_group.command(name="logs", description="Configura el canal de registros del servidor.")
async def setup_logs(interaction: discord.Interaction, canal: discord.TextChannel) -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "logs_channel_id", canal.id)
    guild = interaction.guild
    preview = discord.Embed(
        title=f"{EMOJI['avisos']} Sistema de registros activado",
        description=(
            "Este canal recibirá los eventos importantes del servidor con un formato uniforme.\n\n"
            "**Eventos registrados**\n"
            "• Entradas y salidas de miembros\n"
            "• Mensajes editados y eliminados\n"
            "• Tickets: apertura, reclamación, liberación y cierre\n"
            "• Acciones de moderación y cambios de configuración\n"
            "• AutoMod y actividad administrativa"
        ),
        color=PURPLE,
        timestamp=datetime.now(timezone.utc),
    )
    if guild.icon:
        preview.set_author(name=f"WatherMc · {guild.name}", icon_url=guild.icon.url)
    else:
        preview.set_author(name=f"WatherMc · {guild.name}")
    preview.set_footer(text="WatherMc · Sistema de registros")
    await canal.send(embed=preview)
    await interaction.response.send_message(
        f"Canal de registros configurado: {canal.mention}. He enviado una vista previa del formato.",
        ephemeral=True,
    )

@setup_group.command(name="automod", description="Activa AutoMod y elige qué filtros utilizar.")
@app_commands.describe(canal_avisos="Canal para las advertencias", palabras="Filtrar insultos y palabras configuradas", invitaciones="Bloquear invitaciones de Discord", enlaces="Bloquear enlaces externos")
async def setup_automod(
    interaction: discord.Interaction,
    canal_avisos: discord.TextChannel = None,
    palabras: bool = False,
    invitaciones: bool = False,
    enlaces: bool = False,
) -> None:
    if not await staff_only(interaction):
        return
    channel = canal_avisos or interaction.channel
    set_setting(interaction.guild.id, "automod_enabled", True)
    set_setting(interaction.guild.id, "automod_channel_id", channel.id)
    set_setting(interaction.guild.id, "automod_words_enabled", palabras)
    set_setting(interaction.guild.id, "automod_invites", invitaciones)
    set_setting(interaction.guild.id, "automod_links", enlaces)
    if get_setting(interaction.guild.id, "automod_words") is None:
        set_setting(interaction.guild.id, "automod_words", DEFAULT_WORDS)
    await interaction.response.send_message(
        f"AutoMod activado en {channel.mention}. Palabras: {'sí' if palabras else 'no'} · "
        f"Invitaciones: {'sí' if invitaciones else 'no'} · Enlaces: {'sí' if enlaces else 'no'}.",
        ephemeral=True,
    )


@setup_group.command(name="staff", description="Configura el rol que gestionará los sistemas de Staff.")
async def setup_staff(interaction: discord.Interaction, rol: discord.Role) -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "staff_role_id", rol.id)
    await interaction.response.send_message(f"Rol de Staff configurado: {rol.mention}.", ephemeral=True)


@setup_group.command(name="invitaciones", description="Activa el seguimiento de invitaciones.")
async def setup_invites(interaction: discord.Interaction, activado: bool = True) -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "invites_enabled", activado)
    await interaction.response.send_message(
        "Seguimiento de invitaciones activado." if activado else "Seguimiento de invitaciones desactivado.",
        ephemeral=True,
    )


@setup_group.command(name="niveles", description="Activa o desactiva XP y niveles por actividad.")
async def setup_levels(interaction: discord.Interaction, activado: bool = True) -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "levels_enabled", activado)
    await interaction.response.send_message(
        "Sistema de niveles activado." if activado else "Sistema de niveles desactivado.",
        ephemeral=True,
    )


bot.tree.add_command(setup_group)


# ---------------------------------------------------------------------------
# CONFIGURACIÓN COMPLETA DESDE DISCORD
# ---------------------------------------------------------------------------

CONFIG_OPTIONS = {
    "rol_staff": ("staff_role_id", "role"),
    "mencionar_staff_tickets": ("ticket_ping_staff", "bool"),
    "prefijo_ticket": ("ticket_channel_prefix", "text"),
    "pie_panel_tickets": ("ticket_panel_footer", "text"),
    "categoria_tickets": ("ticket_category_id", "category"),
    "canal_panel_tickets": ("ticket_panel_channel_id", "text_channel"),
    "canal_transcripciones": ("transcript_channel_id", "text_channel"),
    "canal_valoraciones": ("ratings_channel_id", "text_channel"),
    "canal_bienvenidas": ("welcome_channel_id", "text_channel"),
    "texto_bienvenida": ("welcome_text", "text"),
    "canal_despedidas": ("goodbye_channel_id", "text_channel"),
    "texto_despedida": ("goodbye_text", "text"),
    "canal_logs": ("logs_channel_id", "text_channel"),
    "canal_sugerencias": ("suggestions_channel_id", "text_channel"),
    "canal_automod": ("automod_channel_id", "text_channel"),
    "automod_activado": ("automod_enabled", "bool"),
    "filtrar_palabras": ("automod_words_enabled", "bool"),
    "bloquear_invitaciones": ("automod_invites", "bool"),
    "bloquear_enlaces": ("automod_links", "bool"),
    "invitaciones_activadas": ("invites_enabled", "bool"),
    "niveles_activados": ("levels_enabled", "bool"),
    "titulo_panel_tickets": ("ticket_panel_title", "text"),
    "descripcion_panel_tickets": ("ticket_panel_description", "text"),
    "campo_nick_ticket": ("ticket_nick_label", "text"),
    "max_tickets_abiertos": ("ticket_max_open", "int"),
    "color_embeds": ("embed_color", "color"),
    "color_paneles": ("embed_color", "color"),
}


@bot.tree.command(name="configurar", description="Cambia los ajustes de WatherMc desde Discord.")
@app_commands.describe(
    clave="Clave del ajuste (consulta /config-lista)",
    valor="Mención, ID, texto, true/false, número o color hexadecimal",
)
async def configurar(interaction: discord.Interaction, clave: str, valor: str) -> None:
    if not await staff_only(interaction):
        return
    key = clave.strip().lower()
    if key not in CONFIG_OPTIONS:
        return await interaction.response.send_message(
            "Ajuste no reconocido. Claves disponibles:\n" + ", ".join(f"\x60{item}\x60" for item in CONFIG_OPTIONS),
            ephemeral=True,
        )
    setting_key, kind = CONFIG_OPTIONS[key]
    raw = valor.strip()

    if kind in ("role", "category", "text_channel"):
        numeric = re.sub(r"[^0-9]", "", raw)
        if not numeric:
            return await interaction.response.send_message("Indica una mención o ID válido.", ephemeral=True)
        obj = interaction.guild.get_role(int(numeric)) if kind == "role" else interaction.guild.get_channel(int(numeric))
        if obj is None:
            return await interaction.response.send_message("No encuentro ese rol o canal en este servidor.", ephemeral=True)
        if kind == "role" and not isinstance(obj, discord.Role):
            return await interaction.response.send_message("Ese ID no corresponde a un rol.", ephemeral=True)
        if kind == "category" and not isinstance(obj, discord.CategoryChannel):
            return await interaction.response.send_message("Ese ID no corresponde a una categoría.", ephemeral=True)
        if kind == "text_channel" and not isinstance(obj, discord.TextChannel):
            return await interaction.response.send_message("Ese ID no corresponde a un canal de texto.", ephemeral=True)
        stored_value = obj.id
        display_value = obj.mention
    elif kind == "bool":
        truthy = {"true", "1", "si", "sí", "on", "activar", "activado", "yes"}
        falsy = {"false", "0", "no", "off", "desactivar", "desactivado"}
        normalized = raw.lower()
        if normalized not in truthy | falsy:
            return await interaction.response.send_message("Para este ajuste usa true o false.", ephemeral=True)
        stored_value = normalized in truthy
        display_value = "Activado" if stored_value else "Desactivado"
    elif kind == "int":
        try:
            stored_value = int(raw)
        except ValueError:
            return await interaction.response.send_message("Este ajuste requiere un número entero.", ephemeral=True)
        if not 1 <= stored_value <= 10:
            return await interaction.response.send_message("El límite debe estar entre 1 y 10.", ephemeral=True)
        display_value = str(stored_value)
    elif kind == "color":
        clean = raw.lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
            return await interaction.response.send_message("Usa un color hexadecimal de seis caracteres, por ejemplo 8B5CF6.", ephemeral=True)
        stored_value = "#" + clean.upper()
        display_value = stored_value
    else:
        limit = 3500 if setting_key == "ticket_panel_description" else 1500
        if not raw or len(raw) > limit:
            return await interaction.response.send_message(f"El texto debe tener entre 1 y {limit} caracteres.", ephemeral=True)
        stored_value = raw
        display_value = raw[:120]

    set_setting(interaction.guild.id, setting_key, stored_value)

    if setting_key in {"ticket_panel_title", "ticket_panel_description", "embed_color"}:
        channel_id = get_setting(interaction.guild.id, "ticket_panel_channel_id")
        message_id = get_setting(interaction.guild.id, "ticket_panel_message_id")
        channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
        if isinstance(channel, discord.TextChannel) and message_id:
            try:
                message = await channel.fetch_message(int(message_id))
                title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | WatherMc")
                description = get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento.")
                chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
                card = embed(title, description, discord.Color(int(chosen_color.lstrip("#"), 16)))
                card.add_field(
                    name="Departamentos disponibles",
                    value="\n".join(f"{emoji} **{label}** — {desc}" for label, desc, emoji, _q in get_ticket_categories(interaction.guild.id).values()) or "No hay categorías activas. Activa alguna con /ticket-personalizar.",
                    inline=False,
                )
                card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "WatherMc | Centro de soporte")[:2048])
                await message.edit(embed=card, view=TicketPanelView(interaction.guild.id))
            except (discord.HTTPException, ValueError):
                pass

    await interaction.response.send_message(f"Configuración guardada: {key} → {display_value}", ephemeral=True)


@bot.tree.command(name="config-lista", description="Muestra la configuración actual de WatherMc.")
async def config_lista(interaction: discord.Interaction) -> None:
    if not await staff_only(interaction):
        return
    guild_id = interaction.guild.id
    lines = []
    for label, key in [
        ("Rol Staff", "staff_role_id"),
        ("Categoría de tickets", "ticket_category_id"),
        ("Panel de tickets", "ticket_panel_channel_id"),
        ("Transcripciones", "transcript_channel_id"),
        ("Valoraciones", "ratings_channel_id"),
        ("Bienvenidas", "welcome_channel_id"),
        ("Despedidas", "goodbye_channel_id"),
        ("Logs", "logs_channel_id"),
        ("Sugerencias", "suggestions_channel_id"),
        ("Avisos AutoMod", "automod_channel_id"),
    ]:
        value = get_setting(guild_id, key, DEFAULT_TICKET_CATEGORY_ID if key == "ticket_category_id" else None)
        if value and key == "staff_role_id":
            rendered = f"<@&{value}>"
        elif value and key != "ticket_category_id":
            rendered = f"<#{value}>"
        elif value:
            rendered = f"ID {value}"
        else:
            rendered = "Sin configurar"
        lines.append(f"**{label}:** {rendered}")
    lines.extend([
        f"**AutoMod:** {'Activado' if get_setting(guild_id, 'automod_enabled', False) else 'Desactivado'}",
        f"**Invitaciones:** {'Activadas' if get_setting(guild_id, 'invites_enabled', True) else 'Desactivadas'}",
        f"**Niveles:** {'Activados' if get_setting(guild_id, 'levels_enabled', False) else 'Desactivados'}",
        f"**Palabras AutoMod:** {'Activadas' if get_setting(guild_id, 'automod_words_enabled', False) else 'Desactivadas'}",
        f"**Bloqueo de invitaciones:** {'Activado' if get_setting(guild_id, 'automod_invites', False) else 'Desactivado'}",
        f"**Bloqueo de enlaces:** {'Activado' if get_setting(guild_id, 'automod_links', False) else 'Desactivado'}",
        f"**Máximo de tickets abiertos:** {get_setting(guild_id, 'ticket_max_open', 1)}",
        f"**Color de paneles:** {get_setting(guild_id, 'embed_color', '#8B5CF6')}",
        f"**Mención de Staff en tickets:** {'Activada' if get_setting(guild_id, 'ticket_ping_staff', True) else 'Desactivada'}",
        f"**Prefijo de canales de ticket:** {get_setting(guild_id, 'ticket_channel_prefix', 'ticket')}",
        f"**Pie del panel:** {get_setting(guild_id, 'ticket_panel_footer', 'WatherMc | Centro de soporte')}",
    ])
    await interaction.response.send_message(embed=embed("WatherMc | Configuración", "\n".join(lines), guild_id=guild_id), ephemeral=True)



CONFIG_GROUPS = {
    "tickets": {
        "emoji": EMOJI["ojos"],
        "label": "Tickets",
        "description": "Panel, categorías, roles y transcripciones.",
        "keys": ["rol_staff", "mencionar_staff_tickets", "prefijo_ticket", "pie_panel_tickets", "categoria_tickets", "canal_panel_tickets", "canal_transcripciones", "canal_valoraciones", "titulo_panel_tickets", "descripcion_panel_tickets", "campo_nick_ticket", "max_tickets_abiertos", "color_paneles"],
    },
    "bienvenidas": {
        "emoji": EMOJI["bienvenida"],
        "label": "Bienvenidas y despedidas",
        "description": "Canales y mensajes automáticos.",
        "keys": ["canal_bienvenidas", "texto_bienvenida", "canal_despedidas", "texto_despedida"],
    },
    "seguridad": {
        "emoji": EMOJI["alerta"],
        "label": "Seguridad y AutoMod",
        "description": "Filtros, enlaces e invitaciones.",
        "keys": ["canal_automod", "automod_activado", "filtrar_palabras", "bloquear_invitaciones", "bloquear_enlaces"],
    },
    "comunidad": {
        "emoji": EMOJI["discord"],
        "label": "Comunidad",
        "description": "Invitaciones, niveles, sugerencias y encuestas.",
        "keys": ["canal_sugerencias", "invitaciones_activadas", "niveles_activados"],
    },
    "general": {
        "emoji": EMOJI["horario"],
        "label": "General",
        "description": "Registros y apariencia.",
        "keys": ["canal_logs", "color_embeds"],
    },
}

CONFIG_LABELS = {
    "rol_staff": "Rol de Staff",
    "mencionar_staff_tickets": "Mencionar Staff en tickets",
    "prefijo_ticket": "Prefijo de tickets",
    "pie_panel_tickets": "Pie del panel de tickets",
    "categoria_tickets": "Categoría de tickets",
    "canal_panel_tickets": "Canal del panel de tickets",
    "canal_transcripciones": "Canal de transcripciones",
    "canal_valoraciones": "Canal de valoraciones",
    "canal_bienvenidas": "Canal de bienvenidas",
    "texto_bienvenida": "Mensaje de bienvenida",
    "canal_despedidas": "Canal de despedidas",
    "texto_despedida": "Mensaje de despedida",
    "canal_logs": "Canal de registros",
    "canal_sugerencias": "Canal de sugerencias",
    "canal_automod": "Canal de avisos AutoMod",
    "automod_activado": "Activar AutoMod",
    "filtrar_palabras": "Filtrar palabras",
    "bloquear_invitaciones": "Bloquear invitaciones",
    "bloquear_enlaces": "Bloquear enlaces",
    "invitaciones_activadas": "Seguimiento de invitaciones",
    "niveles_activados": "Sistema de niveles",
    "titulo_panel_tickets": "Título del panel de tickets",
    "descripcion_panel_tickets": "Descripción del panel de tickets",
    "campo_nick_ticket": "Etiqueta del campo de usuario",
    "max_tickets_abiertos": "Máximo de tickets abiertos",
    "color_embeds": "Color de embeds",
    "color_paneles": "Color del panel",
}

def config_current_value(guild: discord.Guild, key: str) -> str:
    setting_key, kind = CONFIG_OPTIONS[key]
    value = get_setting(guild.id, setting_key)
    if value is None:
        return ""
    if kind == "role":
        obj = guild.get_role(int(value))
        return obj.mention if obj else str(value)
    if kind in ("category", "text_channel"):
        obj = guild.get_channel(int(value))
        return obj.mention if obj else str(value)
    if kind == "bool":
        return "true" if value else "false"
    return str(value)

def save_config_value(guild: discord.Guild, key: str, raw: str) -> str:
    setting_key, kind = CONFIG_OPTIONS[key]
    raw = raw.strip()
    if kind in ("role", "category", "text_channel"):
        numeric = re.sub(r"[^0-9]", "", raw)
        if not numeric:
            raise ValueError("Indica una mención o ID válido.")
        obj = guild.get_role(int(numeric)) if kind == "role" else guild.get_channel(int(numeric))
        if obj is None:
            raise ValueError("No encuentro ese rol o canal en este servidor.")
        if kind == "role" and not isinstance(obj, discord.Role):
            raise ValueError("Ese ID no corresponde a un rol.")
        if kind == "category" and not isinstance(obj, discord.CategoryChannel):
            raise ValueError("Ese ID no corresponde a una categoría.")
        if kind == "text_channel" and not isinstance(obj, discord.TextChannel):
            raise ValueError("Ese ID no corresponde a un canal de texto.")
        stored, shown = obj.id, obj.mention
    elif kind == "bool":
        truthy = {"true", "1", "si", "sí", "on", "activar", "activado", "yes"}
        falsy = {"false", "0", "no", "off", "desactivar", "desactivado"}
        normalized = raw.lower()
        if normalized not in truthy | falsy:
            raise ValueError("Usa true o false.")
        stored = normalized in truthy
        shown = "Activado" if stored else "Desactivado"
    elif kind == "int":
        try:
            stored = int(raw)
        except ValueError:
            raise ValueError("Este ajuste requiere un número entero.")
        if not 1 <= stored <= 10:
            raise ValueError("El límite debe estar entre 1 y 10.")
        shown = str(stored)
    elif kind == "color":
        clean = raw.lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
            raise ValueError("Usa un color hexadecimal de seis caracteres, por ejemplo 8B5CF6.")
        stored = "#" + clean.upper()
        shown = stored
    else:
        limit = 3500 if setting_key == "ticket_panel_description" else 1500
        if not raw or len(raw) > limit:
            raise ValueError(f"El texto debe tener entre 1 y {limit} caracteres.")
        stored, shown = raw, raw[:120]
    set_setting(guild.id, setting_key, stored)
    return shown

class ConfigValueModal(discord.ui.Modal):
    def __init__(self, key: str, guild: discord.Guild):
        self.key = key
        self.guild = guild
        label = CONFIG_LABELS.get(key, key.replace("_", " ").title())
        setting_key, kind = CONFIG_OPTIONS[key]
        current = config_current_value(guild, key)
        style = discord.TextStyle.paragraph if kind == "text" else discord.TextStyle.short
        limit = 3500 if setting_key == "ticket_panel_description" else (1500 if kind == "text" else 100)
        super().__init__(title=f"Editar: {label}"[:45], timeout=300)
        self.value_input = discord.ui.TextInput(
            label=label[:45],
            placeholder="Escribe un valor; para activar/desactivar usa true o false.",
            default=current[:limit] if current else None,
            style=style,
            max_length=limit,
            required=True,
        )
        self.add_item(self.value_input)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not await staff_only(interaction):
            return
        try:
            shown = save_config_value(self.guild, self.key, self.value_input.value)
        except ValueError as exc:
            return await interaction.response.send_message(str(exc), ephemeral=True)
        await interaction.response.send_message(
            f"**{CONFIG_LABELS.get(self.key, self.key)}** se guardó correctamente.\nValor: {shown}\n\nSi cambiaste el diseño del panel de tickets, vuelve a publicarlo con /ticket-panel.",
            ephemeral=True,
        )

class ConfigSettingSelect(discord.ui.Select):
    def __init__(self, category: str, guild: discord.Guild):
        group = CONFIG_GROUPS[category]
        options = [
            discord.SelectOption(
                label=CONFIG_LABELS.get(key, key.replace("_", " ").title())[:100],
                value=key,
                description=f"Actual: {config_current_value(guild, key).replace(chr(10), ' ')[:90] or 'Sin configurar'}",
            )
            for key in group["keys"]
        ]
        super().__init__(placeholder="Elige qué ajuste quieres editar…", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(ConfigValueModal(self.values[0], interaction.guild))

class ConfigCategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=data["label"], value=key, description=data["description"], emoji=data.get("emoji"))
            for key, data in CONFIG_GROUPS.items()
        ]
        super().__init__(placeholder="Selecciona una sección…", min_values=1, max_values=1, options=options)

    async def callback(self, interaction: discord.Interaction) -> None:
        category = self.values[0]
        await interaction.response.edit_message(
            embed=embed(
                f"{CONFIG_GROUPS[category].get('emoji', '')} WatherMc | {CONFIG_GROUPS[category]['label']}",
                "Selecciona el ajuste que quieres modificar. Se abrirá un formulario y el cambio se guardará en este servidor.",
                guild_id=interaction.guild.id,
            ),
            view=ConfigSettingsView(interaction.guild, category),
        )

class ConfigBackButton(discord.ui.Button):
    def __init__(self):
        super().__init__(label="Volver a secciones", style=discord.ButtonStyle.secondary, emoji="")

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(
            embed=embed(
                "WatherMc | Personalización",
                "Elige qué parte del bot quieres configurar. Todos los ajustes se guardan por servidor.",
                guild_id=interaction.guild.id,
            ),
            view=PersonalizarView(interaction.guild),
        )

class PersonalizarView(discord.ui.View):
    def __init__(self, guild: discord.Guild):
        super().__init__(timeout=300)
        self.guild = guild
        self.add_item(ConfigCategorySelect())

class ConfigSettingsView(discord.ui.View):
    def __init__(self, guild: discord.Guild, category: str):
        super().__init__(timeout=300)
        self.guild = guild
        self.add_item(ConfigSettingSelect(category, guild))
        self.add_item(ConfigBackButton())

@bot.tree.command(name="personalizar", description="Abre el panel interactivo para configurar WatherMc.")
async def personalizar(interaction: discord.Interaction) -> None:
    if not await staff_only(interaction):
        return
    await interaction.response.send_message(
        embed=embed(
            "WatherMc | Panel de personalización",
            "Configura todos los sistemas desde este panel.\n\n"
            "Selecciona una sección y después el ajuste que quieras cambiar. "
            "Se abrirá un formulario para guardar el nuevo valor. Los cambios son independientes en cada servidor.",
            guild_id=interaction.guild.id,
        ),
        view=PersonalizarView(interaction.guild),
        ephemeral=True,
    )


@bot.tree.command(name="ticket-personalizar", description="Personaliza nombre, emoji, descripción o formulario de un departamento.")
@app_commands.describe(
    categoria="Clave del departamento, por ejemplo soporte, reporte o colaboraciones",
    nombre="Nombre que aparecerá en el panel",
    descripcion="Descripción que verá el usuario",
    emoji="Emoji Unicode para el panel, por ejemplo  o ",
    pregunta="Pregunta principal que aparecerá en el formulario",
    activada="Indica si esta categoría aparecerá en el panel",
)
async def ticket_personalizar(
    interaction: discord.Interaction,
    categoria: str,
    nombre: str = None,
    descripcion: str = None,
    emoji: str = None,
    pregunta: str = None,
    activada: bool = None,
) -> None:
    if not await staff_only(interaction):
        return
    key = normalize_text(categoria).replace(" ", "-")
    valid_keys = {item[0] for item in TICKET_CATEGORIES}
    valid_keys.update(get_setting(interaction.guild.id, "ticket_custom_categories", []))
    if key not in valid_keys:
        return await interaction.response.send_message("No existe esa categoría. Consulta /ticket-personalizar con una clave válida o crea una con /ticket-categoria.", ephemeral=True)
    current = get_setting(interaction.guild.id, f"ticket_type_{key}", {})
    if nombre is not None:
        current["name"] = nombre[:100]
    if descripcion is not None:
        current["description"] = descripcion[:100]
    if emoji is not None:
        clean_emoji = emoji.strip()
        custom_match = re.fullmatch(r"<a?:[A-Za-z0-9_]+:[0-9]{15,22}>", clean_emoji)
        if not clean_emoji or (("<" in clean_emoji or ">" in clean_emoji) and not custom_match):
            return await interaction.response.send_message("Indica un emoji Unicode o una mención válida de emoji personalizado de Discord.", ephemeral=True)
        current["emoji"] = clean_emoji[:100]
    if pregunta is not None:
        current["question"] = pregunta[:45]
    if activada is not None:
        current["enabled"] = activada
    if not any(value is not None for value in (nombre, descripcion, emoji, pregunta, activada)):
        return await interaction.response.send_message("Indica al menos un campo que quieras cambiar.", ephemeral=True)
    set_setting(interaction.guild.id, f"ticket_type_{key}", current)

    channel_id = get_setting(interaction.guild.id, "ticket_panel_channel_id")
    message_id = get_setting(interaction.guild.id, "ticket_panel_message_id")
    channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
    if isinstance(channel, discord.TextChannel) and message_id:
        try:
            message = await channel.fetch_message(int(message_id))
            title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | WatherMc")
            description = get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento.")
            chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
            card = embed(title, description, discord.Color(int(chosen_color.lstrip("#"), 16)))
            card.add_field(
                name="Departamentos disponibles",
                value="\n".join(f"{item_emoji} **{item_label}** — {item_desc}" for item_label, item_desc, item_emoji, _q in get_ticket_categories(interaction.guild.id).values()),
                inline=False,
            )
            await message.edit(embed=card, view=TicketPanelView(interaction.guild.id))
        except (discord.HTTPException, ValueError):
            pass

    await interaction.response.send_message(f"Categoría {key} actualizada. El panel se ha refrescado si estaba publicado.", ephemeral=True)


# ---------------------------------------------------------------------------
# TICKETS: panel, edición, pruebas, añadir usuarios y solicitudes
# ---------------------------------------------------------------------------

@bot.tree.command(name="ticket-categoria", description="Crea o elimina departamentos personalizados del panel de tickets.")
@app_commands.choices(accion=[
    app_commands.Choice(name="Crear departamento", value="crear"),
    app_commands.Choice(name="Eliminar departamento personalizado", value="eliminar"),
])
@app_commands.describe(
    accion="Qué quieres hacer",
    clave="Identificador corto sin espacios, por ejemplo colaboraciones",
    nombre="Nombre que verá el usuario",
    descripcion="Descripción del departamento",
    emoji="Emoji Unicode normal",
    pregunta="Pregunta principal del formulario",
)
async def ticket_categoria(
    interaction: discord.Interaction,
    accion: app_commands.Choice[str],
    clave: str,
    nombre: str = None,
    descripcion: str = None,
    emoji: str = "",
    pregunta: str = "Describe tu solicitud.",
) -> None:
    if not await staff_only(interaction):
        return
    key = normalize_text(clave).replace(" ", "-")
    key = re.sub(r"[^a-z0-9_-]", "", key)[:24]
    if not key:
        return await interaction.response.send_message("La clave debe contener letras o números.", ephemeral=True)

    built_in = {item[0] for item in TICKET_CATEGORIES}
    custom_keys = list(get_setting(interaction.guild.id, "ticket_custom_categories", []))
    if accion.value == "crear":
        if key in built_in or key in custom_keys:
            return await interaction.response.send_message("Ya existe un departamento con esa clave.", ephemeral=True)
        if len(get_ticket_categories(interaction.guild.id)) >= 25:
            return await interaction.response.send_message("Discord permite un máximo de 25 opciones en este panel. Elimina alguna antes de crear otra.", ephemeral=True)
        if not nombre or not descripcion or not pregunta:
            return await interaction.response.send_message("Para crear un departamento, indica nombre, descripción y pregunta.", ephemeral=True)
        clean_emoji = emoji.strip()
        if not clean_emoji or "<" in clean_emoji or ">" in clean_emoji:
            return await interaction.response.send_message("Usa un emoji Unicode normal, no una mención de emoji personalizado.", ephemeral=True)
        custom_keys.append(key)
        set_setting(interaction.guild.id, "ticket_custom_categories", custom_keys)
        set_setting(interaction.guild.id, f"ticket_type_{key}", {
            "name": nombre[:100],
            "description": descripcion[:100],
            "emoji": clean_emoji[:8],
            "question": pregunta[:45],
            "enabled": True,
        })
        result_text = f"Departamento **{nombre[:100]}** creado."
    else:
        if key in built_in:
            return await interaction.response.send_message("Las categorías predeterminadas no se eliminan; puedes desactivarlas con /ticket-personalizar.", ephemeral=True)
        if key not in custom_keys:
            return await interaction.response.send_message("No existe un departamento personalizado con esa clave.", ephemeral=True)
        custom_keys.remove(key)
        set_setting(interaction.guild.id, "ticket_custom_categories", custom_keys)
        result_text = f"Departamento **{key}** eliminado."

    channel_id = get_setting(interaction.guild.id, "ticket_panel_channel_id")
    message_id = get_setting(interaction.guild.id, "ticket_panel_message_id")
    channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
    if isinstance(channel, discord.TextChannel) and message_id:
        try:
            message = await channel.fetch_message(int(message_id))
            title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | WatherMc")
            description = get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento.")
            chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
            card = embed(title, description, discord.Color(int(chosen_color.lstrip("#"), 16)))
            active_categories = get_ticket_categories(interaction.guild.id)
            card.add_field(
                name="Departamentos disponibles",
                value="\n".join(
                    f"{item_emoji} **{item_label}** — {item_desc}"
                    for item_label, item_desc, item_emoji, _q in active_categories.values()
                ) or "No hay categorías activas.",
                inline=False,
            )
            card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "WatherMc | Centro de soporte")[:2048])
            await message.edit(embed=card, view=TicketPanelView(interaction.guild.id))
        except (discord.HTTPException, ValueError):
            pass

    await interaction.response.send_message(result_text + " El panel se ha actualizado si ya estaba publicado.", ephemeral=True)


@bot.tree.command(name="ticket-panel", description="Publica el panel de departamentos de tickets.")
@app_commands.describe(canal="Canal donde se publicará el panel")
async def ticket_panel(interaction: discord.Interaction, canal: discord.TextChannel = None) -> None:
    if not await staff_only(interaction):
        return
    target = canal or interaction.channel
    title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | WatherMc")
    description = get_setting(
        interaction.guild.id,
        "ticket_panel_description",
        "Selecciona el departamento que mejor describa tu solicitud. Se abrirá un canal privado y el equipo de Staff te atenderá lo antes posible.\n\nEvita abrir tickets duplicados y aporta toda la información necesaria.",
    )
    chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
    card = embed(title, description, discord.Color(int(chosen_color.lstrip("#"), 16)))
    card.add_field(
        name="Departamentos disponibles",
        value="\n".join(f"{emoji} **{label}** — {desc}" for label, desc, emoji, _q in get_ticket_categories(interaction.guild.id).values()) or "No hay categorías activas. Activa alguna con /ticket-personalizar.",
        inline=False,
    )
    card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "WatherMc | Centro de soporte")[:2048])
    try:
        message = await target.send(embed=card, view=TicketPanelView(interaction.guild.id))
    except discord.Forbidden:
        return await interaction.response.send_message("No puedo publicar en ese canal. Revisa Enviar mensajes e Insertar enlaces.", ephemeral=True)
    set_setting(interaction.guild.id, "ticket_panel_channel_id", target.id)
    set_setting(interaction.guild.id, "ticket_panel_message_id", message.id)
    await interaction.response.send_message(f"Panel publicado en {target.mention}.", ephemeral=True)


@bot.tree.command(name="ticket-edit", description="Edita el título y descripción del panel de tickets.")
async def ticket_edit(interaction: discord.Interaction, titulo: str = None, descripcion: str = None) -> None:
    if not await staff_only(interaction):
        return
    if not titulo and not descripcion:
        return await interaction.response.send_message("Indica el título o la descripción que quieres cambiar.", ephemeral=True)
    if titulo:
        set_setting(interaction.guild.id, "ticket_panel_title", titulo[:256])
    if descripcion:
        set_setting(interaction.guild.id, "ticket_panel_description", descripcion[:3500])
    channel_id = get_setting(interaction.guild.id, "ticket_panel_channel_id")
    message_id = get_setting(interaction.guild.id, "ticket_panel_message_id")
    channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
    if isinstance(channel, discord.TextChannel) and message_id:
        try:
            message = await channel.fetch_message(int(message_id))
            chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
            card = embed(
                get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | WatherMc"),
                get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento."),
                discord.Color(int(chosen_color.lstrip("#"), 16)),
            )
            card.add_field(name="Departamentos disponibles", value="\n".join(
                f"{emoji} **{label}** — {desc}" for label, desc, emoji, _q in get_ticket_categories(interaction.guild.id).values()
            ), inline=False)
            card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "WatherMc | Centro de soporte")[:2048])
            await message.edit(embed=card, view=TicketPanelView(interaction.guild.id))
            return await interaction.response.send_message("Panel actualizado.", ephemeral=True)
        except discord.HTTPException:
            pass
    await interaction.response.send_message("Cambios guardados. Vuelve a publicar el panel con /ticket-panel.", ephemeral=True)


@bot.tree.command(name="ticket-test", description="Comprueba los permisos y la configuración de tickets.")
async def ticket_test(interaction: discord.Interaction) -> None:
    if not await staff_only(interaction):
        return
    guild = interaction.guild
    me = guild.me
    perms = me.guild_permissions if me else None
    category_id = get_setting(guild.id, "ticket_category_id", DEFAULT_TICKET_CATEGORY_ID)
    transcript_id = get_setting(guild.id, "transcript_channel_id")
    checks = [
        ("Rol de Staff configurado", staff_role(guild) is not None),
        ("Categoría de tickets", bool(category_id and isinstance(guild.get_channel(int(category_id)), discord.CategoryChannel))),
        ("Canal de transcripciones", bool(transcript_id and isinstance(guild.get_channel(int(transcript_id)), discord.TextChannel))),
        ("Gestionar canales", bool(perms and perms.manage_channels)),
        ("Ver canales", bool(perms and perms.view_channel)),
        ("Enviar mensajes", bool(perms and perms.send_messages)),
        ("Insertar enlaces", bool(perms and perms.embed_links)),
        ("Adjuntar archivos", bool(perms and perms.attach_files)),
    ]
    card = embed("Diagnóstico de tickets", "\n".join((" " if ok else " ") + name for name, ok in checks), discord.Color.green() if all(ok for _, ok in checks) else discord.Color.orange())
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="ticket-add", description="Añade a un miembro al ticket actual.")
async def ticket_add(interaction: discord.Interaction, miembro: discord.Member) -> None:
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este comando solo funciona dentro de un ticket abierto.", ephemeral=True)
    if not is_staff(interaction.user) and int(row["user_id"]) != interaction.user.id:
        return await deny(interaction)
    await interaction.channel.set_permissions(miembro, view_channel=True, send_messages=True, read_message_history=True, attach_files=True)
    await interaction.response.send_message(f"{miembro.mention} ya puede participar en este ticket.")


@bot.tree.command(name="ticket-remove", description="Retira a un miembro del ticket actual.")
async def ticket_remove(interaction: discord.Interaction, miembro: discord.Member) -> None:
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este comando solo funciona dentro de un ticket abierto.", ephemeral=True)
    if not is_staff(interaction.user) and int(row["user_id"]) != interaction.user.id:
        return await deny(interaction)
    if miembro.id == int(row["user_id"]):
        return await interaction.response.send_message("No puedes retirar al propietario del ticket.", ephemeral=True)
    await interaction.channel.set_permissions(miembro, overwrite=None)
    await interaction.response.send_message(f"Se retiró el acceso de {miembro.mention}.")


@bot.tree.command(name="p-pedir", description="Solicita que te permitan participar en un ticket reclamado.")
async def ticket_request_permission(interaction: discord.Interaction, miembro: discord.Member) -> None:
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este comando solo funciona dentro de un ticket abierto.", ephemeral=True)
    if int(row["user_id"]) != interaction.user.id and not is_staff(interaction.user):
        return await deny(interaction)
    if not row["claimed_by"]:
        return await interaction.response.send_message("Primero debe reclamar el ticket un miembro del Staff.", ephemeral=True)
    request_embed = embed(
        "Solicitud para participar en el ticket",
        f"{interaction.user.mention} solicita permitir que {miembro.mention} pueda hablar en este ticket.\n"
        f"Solo el Staff que lo ha reclamado puede aprobar o rechazar la solicitud.",
    )
    message = await interaction.channel.send(embed=request_embed, view=TicketRequestView())
    database().execute(
        "INSERT INTO ticket_requests(message_id,channel_id,target_user_id,requester_id) VALUES(?,?,?,?)",
        (message.id, interaction.channel_id, miembro.id, interaction.user.id),
    )
    database().commit()
    await interaction.response.send_message("Solicitud enviada al miembro del Staff que ha reclamado el ticket.", ephemeral=True)


@bot.tree.command(name="ticket-transfer", description="Transfiere un ticket a otro miembro del Staff.")
async def ticket_transfer(interaction: discord.Interaction, miembro: discord.Member) -> None:
    if not await staff_only(interaction):
        return
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este canal no es un ticket abierto.", ephemeral=True)
    role = staff_role(interaction.guild)
    if role and role not in miembro.roles and not miembro.guild_permissions.manage_guild:
        return await interaction.response.send_message("El miembro seleccionado no pertenece al rol de Staff configurado.", ephemeral=True)
    database().execute("UPDATE tickets SET claimed_by=? WHERE channel_id=?", (miembro.id, interaction.channel_id))
    database().commit()
    await interaction.response.send_message(f"Ticket transferido a {miembro.mention}.")
    await send_log(interaction.guild, "Ticket transferido", f"**Canal:** {interaction.channel.mention}\n**Nuevo responsable:** {miembro.mention}\n**Por:** {interaction.user.mention}")


@bot.tree.command(name="ticket-prioridad", description="Cambia la prioridad del ticket actual.")
@app_commands.choices(prioridad=[
    app_commands.Choice(name="Baja", value="baja"),
    app_commands.Choice(name="Normal", value="normal"),
    app_commands.Choice(name="Alta", value="alta"),
    app_commands.Choice(name="Urgente", value="urgente"),
])
async def ticket_prioridad(interaction: discord.Interaction, prioridad: app_commands.Choice[str], motivo: str = None) -> None:
    if not await staff_only(interaction):
        return
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este canal no es un ticket abierto.", ephemeral=True)
    channel = interaction.channel
    database().execute("UPDATE tickets SET priority=? WHERE channel_id=?", (prioridad.value, channel.id))
    database().commit()
    labels = {"baja": "Baja", "normal": "Normal", "alta": "Alta", "urgente": "Urgente"}
    prefixes = ("baja-", "normal-", "alta-", "urgente-")
    clean_name = channel.name
    for prefix in prefixes:
        if clean_name.startswith(prefix):
            clean_name = clean_name[len(prefix):]
            break
    if prioridad.value in ("alta", "urgente"):
        clean_name = f"{prioridad.value}-{clean_name}"[:95]
    try:
        await channel.edit(name=clean_name, reason=f"Prioridad cambiada por {interaction.user}")
        await channel.edit(topic=f"WatherMc ticket | owner={row['user_id']} | type={row['category']} | priority={prioridad.value}")
    except discord.Forbidden:
        return await interaction.response.send_message("Guardé la prioridad, pero necesito Gestionar canales para actualizar el nombre.", ephemeral=True)
    note = f"\n**Motivo:** {discord.utils.escape_markdown(motivo[:500])}" if motivo else ""
    await interaction.response.send_message(f"Prioridad actualizada a **{labels[prioridad.value]}**.{note}")
    role = staff_role(interaction.guild)
    if prioridad.value == "urgente" and role:
        await channel.send(f"{role.mention} Se ha marcado este ticket como **URGENTE**.", allowed_mentions=discord.AllowedMentions(roles=True))
    await send_log(interaction.guild, "Prioridad de ticket modificada", f"**Canal:** {channel.mention}\n**Prioridad:** {labels[prioridad.value]}\n**Por:** {interaction.user.mention}{note}")


@bot.tree.command(name="ticket-mover", description="Mueve el ticket a otra categoría del servidor.")
async def ticket_mover(interaction: discord.Interaction, categoria: discord.CategoryChannel) -> None:
    if not await staff_only(interaction):
        return
    row = ticket_info(interaction.channel_id)
    if not row:
        return await interaction.response.send_message("Este canal no es un ticket abierto.", ephemeral=True)
    try:
        await interaction.channel.edit(category=categoria, reason=f"Ticket movido por {interaction.user}")
    except discord.Forbidden:
        return await interaction.response.send_message("No puedo mover el ticket. Revisa Gestionar canales.", ephemeral=True)
    await interaction.response.send_message(f"Ticket movido a la categoría **{categoria.name}**.")
    await send_log(interaction.guild, "Ticket movido", f"**Canal:** {interaction.channel.mention}\n**Nueva categoría:** {categoria.name}\n**Por:** {interaction.user.mention}")


@bot.tree.command(name="ticket-renombrar", description="Cambia el nombre del ticket actual.")
async def ticket_renombrar(interaction: discord.Interaction, nombre: str) -> None:
    if not await staff_only(interaction):
        return
    if len(nombre.strip()) < 2 or len(nombre.strip()) > 80:
        return await interaction.response.send_message("El nombre debe tener entre 2 y 80 caracteres.", ephemeral=True)
    if not ticket_info(interaction.channel_id):
        return await interaction.response.send_message("Este canal no es un ticket abierto.", ephemeral=True)
    safe_name = re.sub(r"[^a-z0-9-]", "-", nombre.lower()).strip("-")[:80]
    if not safe_name:
        return await interaction.response.send_message("El nombre no contiene caracteres válidos.", ephemeral=True)
    await interaction.channel.edit(name=safe_name, reason=f"Ticket renombrado por {interaction.user}")
    await interaction.response.send_message(f"Ticket renombrado a **{safe_name}**.")


# ---------------------------------------------------------------------------
# MODERACIÓN
# ---------------------------------------------------------------------------

@bot.tree.command(name="warn", description="Advierte a un miembro y guarda el registro.")
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(interaction: discord.Interaction, miembro: discord.Member, motivo: str) -> None:
    database().execute(
        """INSERT INTO warnings(guild_id,user_id,count) VALUES(?,?,1)
           ON CONFLICT(guild_id,user_id) DO UPDATE SET count=count+1""",
        (interaction.guild.id, miembro.id),
    )
    count = database().execute(
        "SELECT count FROM warnings WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, miembro.id),
    ).fetchone()["count"]
    database().commit()
    try:
        await miembro.send(embed=embed("Advertencia", f"Has recibido una advertencia en **{interaction.guild.name}**.\nMotivo: {motivo}", guild_id=interaction.guild.id))
    except discord.Forbidden:
        pass
    await interaction.response.send_message(f"{miembro.mention} ha recibido una advertencia. Total actual: **{count}**.")
    await send_log(interaction.guild, "Advertencia", f"**Miembro:** {miembro.mention}\n**Moderador:** {interaction.user.mention}\n**Motivo:** {motivo}")


@bot.tree.command(name="warnings", description="Consulta las advertencias de un miembro.")
@app_commands.checks.has_permissions(moderate_members=True)
async def warnings(interaction: discord.Interaction, miembro: discord.Member) -> None:
    row = database().execute(
        "SELECT count FROM warnings WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, miembro.id),
    ).fetchone()
    count = int(row["count"]) if row else 0
    await interaction.response.send_message(f"{miembro.mention} tiene **{count}** advertencia(s).", ephemeral=True)


@bot.tree.command(name="warnings-reset", description="Elimina las advertencias de un miembro.")
@app_commands.checks.has_permissions(moderate_members=True)
async def warnings_reset(interaction: discord.Interaction, miembro: discord.Member) -> None:
    database().execute("DELETE FROM warnings WHERE guild_id=? AND user_id=?", (interaction.guild.id, miembro.id))
    database().commit()
    await interaction.response.send_message(f"Advertencias eliminadas para {miembro.mention}.", ephemeral=True)


@bot.tree.command(name="timeout", description="Aplica silencio temporal a un miembro.")
@app_commands.checks.has_permissions(moderate_members=True)
@app_commands.describe(minutos="Duración entre 1 y 40320 minutos", motivo="Motivo de la sanción")
async def timeout_member(interaction: discord.Interaction, miembro: discord.Member, minutos: app_commands.Range[int, 1, 40320], motivo: str = "Sin motivo indicado") -> None:
    if miembro.top_role >= interaction.user.top_role and interaction.user.id != interaction.guild.owner_id:
        return await deny(interaction, "No puedes sancionar a alguien con un rol igual o superior al tuyo.")
    await miembro.timeout(timedelta(minutes=minutos), reason=motivo)
    await interaction.response.send_message(f"{miembro.mention} recibió timeout durante **{minutos} minutos**.")
    await send_log(interaction.guild, "Timeout aplicado", f"**Miembro:** {miembro.mention}\n**Duración:** {minutos} minutos\n**Motivo:** {motivo}")


@bot.tree.command(name="untimeout", description="Retira el timeout de un miembro.")
@app_commands.checks.has_permissions(moderate_members=True)
async def untimeout(interaction: discord.Interaction, miembro: discord.Member, motivo: str = "Sin motivo indicado") -> None:
    await miembro.timeout(None, reason=motivo)
    await interaction.response.send_message(f"Se retiró el timeout de {miembro.mention}.")


@bot.tree.command(name="kick", description="Expulsa a un miembro del servidor.")
@app_commands.checks.has_permissions(kick_members=True)
async def kick(interaction: discord.Interaction, miembro: discord.Member, motivo: str = "Sin motivo indicado") -> None:
    await miembro.kick(reason=f"{motivo} | Por {interaction.user}")
    await interaction.response.send_message(f"{miembro} ha sido expulsado.")
    await send_log(interaction.guild, "Miembro expulsado", f"**Miembro:** {miembro}\n**Moderador:** {interaction.user.mention}\n**Motivo:** {motivo}")


@bot.tree.command(name="ban", description="Banea a un miembro del servidor.")
@app_commands.checks.has_permissions(ban_members=True)
async def ban(interaction: discord.Interaction, miembro: discord.Member, motivo: str = "Sin motivo indicado") -> None:
    await interaction.guild.ban(miembro, reason=f"{motivo} | Por {interaction.user}")
    await interaction.response.send_message(f"{miembro} ha sido baneado.")
    await send_log(interaction.guild, "Miembro baneado", f"**Miembro:** {miembro}\n**Moderador:** {interaction.user.mention}\n**Motivo:** {motivo}")


@bot.tree.command(name="unban", description="Desbanea a una cuenta usando su ID.")
@app_commands.checks.has_permissions(ban_members=True)
async def unban(interaction: discord.Interaction, usuario_id: str, motivo: str = "Sin motivo indicado") -> None:
    try:
        user = await bot.fetch_user(int(usuario_id))
        await interaction.guild.unban(user, reason=f"{motivo} | Por {interaction.user}")
    except (ValueError, discord.NotFound):
        return await interaction.response.send_message("No encuentro ese usuario en la lista de baneados.", ephemeral=True)
    await interaction.response.send_message(f"Se ha retirado el ban de {user}.")


@bot.tree.command(name="limpiar", description="Elimina entre 1 y 100 mensajes del canal.")
@app_commands.checks.has_permissions(manage_messages=True)
async def limpiar(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 100]) -> None:
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=cantidad)
    await interaction.followup.send(f"Se han eliminado **{len(deleted)}** mensajes.", ephemeral=True)


@bot.tree.command(name="lock", description="Bloquea el canal para los miembros.")
@app_commands.checks.has_permissions(manage_channels=True)
async def lock(interaction: discord.Interaction, motivo: str = "Canal cerrado temporalmente") -> None:
    if not interaction.guild or not isinstance(interaction.channel, (discord.TextChannel, discord.NewsChannel, discord.ForumChannel)):
        return await interaction.response.send_message(
            "Este comando solo funciona en canales de texto, anuncios o foros de un servidor.",
            ephemeral=True,
        )

    await interaction.response.defer()
    # Bloquear @everyone y todos los roles asignados del servidor.
    # Así se eliminan los permisos de escritura concedidos directamente a roles.
    roles_to_lock = [interaction.guild.default_role, *[
        role for role in interaction.guild.roles
        if role != interaction.guild.default_role and not role.managed
    ]]
    try:
        for role in roles_to_lock:
            overwrite = interaction.channel.overwrites_for(role)
            overwrite.send_messages = False
            overwrite.send_messages_in_threads = False
            overwrite.create_public_threads = False
            overwrite.create_private_threads = False
            await interaction.channel.set_permissions(
                role, overwrite=overwrite, reason=f"WatherMc: {motivo}"[:500]
            )
    except discord.Forbidden:
        return await interaction.followup.send(
            "No pude bloquear el canal. Necesito el permiso **Gestionar permisos** o **Gestionar canales**, y mi rol debe estar por encima de los roles afectados.",
            ephemeral=True,
        )
    except discord.HTTPException:
        return await interaction.followup.send(
            "Discord no pudo aplicar el bloqueo. Comprueba mis permisos e inténtalo de nuevo.",
            ephemeral=True,
        )

    await interaction.followup.send(
        f" **Canal bloqueado** por {interaction.user.mention}.\n"
        f"**Motivo:** {discord.utils.escape_markdown(motivo)}\n"
        f"Se restringieron los mensajes y la creación de hilos para @everyone y los roles configurados ({len(roles_to_lock)} roles).\n"
        "Los administradores de Discord siguen pudiendo escribir por diseño."
    )


@bot.tree.command(name="unlock", description="Vuelve a permitir mensajes en el canal.")
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock(interaction: discord.Interaction) -> None:
    if not interaction.guild or not isinstance(interaction.channel, (discord.TextChannel, discord.NewsChannel, discord.ForumChannel)):
        return await interaction.response.send_message(
            "Este comando solo funciona en canales de texto, anuncios o foros de un servidor.",
            ephemeral=True,
        )

    await interaction.response.defer()
    # Restaurar la herencia de permisos para @everyone y todos los roles.
    roles_to_unlock = [interaction.guild.default_role, *[
        role for role in interaction.guild.roles
        if role != interaction.guild.default_role and not role.managed
    ]]
    try:
        for role in roles_to_unlock:
            overwrite = interaction.channel.overwrites_for(role)
            overwrite.send_messages = None
            overwrite.send_messages_in_threads = None
            overwrite.create_public_threads = None
            overwrite.create_private_threads = None
            await interaction.channel.set_permissions(
                role, overwrite=overwrite, reason="WatherMc: canal desbloqueado"
            )
    except discord.Forbidden:
        return await interaction.followup.send(
            "No pude desbloquear el canal. Comprueba que tengo permiso para gestionar los permisos del canal.",
            ephemeral=True,
        )
    except discord.HTTPException:
        return await interaction.followup.send(
            "Discord no pudo aplicar el desbloqueo. Inténtalo de nuevo.",
            ephemeral=True,
        )

    await interaction.followup.send(" **Canal desbloqueado.** Se restauró la herencia de permisos para @everyone y los roles del servidor.")


@bot.tree.command(name="automod-palabras", description="Consulta, añade o elimina términos del filtro.")
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.choices(accion=[
    app_commands.Choice(name="Ver lista", value="ver"),
    app_commands.Choice(name="Añadir", value="añadir"),
    app_commands.Choice(name="Eliminar", value="eliminar"),
])
async def automod_words(interaction: discord.Interaction, accion: app_commands.Choice[str], palabra: str = None) -> None:
    words = list(get_setting(interaction.guild.id, "automod_words", DEFAULT_WORDS))
    if accion.value == "ver":
        return await interaction.response.send_message("**Palabras filtradas:**\n" + (", ".join(words[:80]) or "Lista vacía."), ephemeral=True)
    if not palabra or len(palabra.strip()) < 2:
        return await interaction.response.send_message("Escribe una palabra o expresión de al menos dos caracteres.", ephemeral=True)
    clean = normalize_text(palabra)
    if accion.value == "añadir":
        if clean not in words:
            words.append(clean)
    else:
        words = [word for word in words if normalize_text(word) != clean]
    set_setting(interaction.guild.id, "automod_words", words)
    await interaction.response.send_message("Filtro actualizado.", ephemeral=True)


# ---------------------------------------------------------------------------
# COMUNIDAD, INVITACIONES, ANUNCIOS, SORTEOS, ENCUESTAS Y SUGERENCIAS
# ---------------------------------------------------------------------------

@bot.tree.command(name="invites", description="Consulta cuántas invitaciones tienes.")
async def invites(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    target = miembro or interaction.user
    row = database().execute(
        "SELECT count FROM invites WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, target.id),
    ).fetchone()
    count = int(row["count"]) if row else 0
    await interaction.response.send_message(embed=embed("Invitaciones", f"{target.mention} tiene **{count}** invitación(es).", guild_id=interaction.guild.id))


@bot.tree.command(name="sugerencia", description="Publica una sugerencia para la comunidad.")
@app_commands.describe(idea="Describe tu propuesta")
async def sugerencia(interaction: discord.Interaction, idea: str) -> None:
    destination_id = get_setting(interaction.guild.id, "suggestions_channel_id")
    destination = interaction.guild.get_channel(int(destination_id)) if destination_id else interaction.channel
    card = embed("Nueva sugerencia", f"**Propuesta de:** {interaction.user.mention}\n\n{idea[:3000]}", guild_id=interaction.guild.id)
    card.add_field(name="Votos", value=" 0  ·   0", inline=False)
    message = await destination.send(embed=card, view=SuggestionView())
    database().execute(
        "INSERT INTO suggestions(message_id,guild_id,user_id,text) VALUES(?,?,?,?)",
        (message.id, interaction.guild.id, interaction.user.id, idea[:3000]),
    )
    database().commit()
    await interaction.response.send_message(f"Tu sugerencia se ha publicado en {destination.mention}.", ephemeral=True)


@bot.tree.command(name="encuesta", description="Publica una encuesta con entre 2 y 5 opciones.")
@app_commands.describe(opciones="Separa las opciones con |. Ejemplo: Sí | No | Tal vez")
async def encuesta(interaction: discord.Interaction, pregunta: str, opciones: str) -> None:
    if not await staff_only(interaction):
        return
    choices = [item.strip() for item in opciones.split("|") if item.strip()][:5]
    if len(choices) < 2:
        return await interaction.response.send_message("Necesitas al menos dos opciones separadas por |.", ephemeral=True)
    number_emojis = ["1⃣", "2⃣", "3⃣", "4⃣", "5⃣"]
    card = embed("Encuesta | " + pregunta, "\n".join(f"{number_emojis[index]} {choice}" for index, choice in enumerate(choices)), guild_id=interaction.guild.id)
    message = await interaction.channel.send(embed=card)
    for emoji in number_emojis[:len(choices)]:
        await message.add_reaction(emoji)
    await interaction.response.send_message("Encuesta publicada.", ephemeral=True)


@bot.tree.command(name="sorteo", description="Crea un sorteo con participación mediante botón.")
@app_commands.describe(duracion_minutos="Duración entre 1 y 10080 minutos", ganadores="Cantidad de ganadores")
async def sorteo(
    interaction: discord.Interaction,
    premio: str,
    duracion_minutos: app_commands.Range[int, 1, 10080],
    ganadores: app_commands.Range[int, 1, 10] = 1,
    canal: discord.TextChannel = None,
) -> None:
    if not await staff_only(interaction):
        return
    destination = canal or interaction.channel
    ends_at = int(time.time()) + duracion_minutos * 60
    card = embed(
        " Sorteo | " + premio,
        f"**Premio:** {premio}\n**Ganadores:** {ganadores}\n"
        f"**Termina:** <t:{ends_at}:R>\n\nPulsa el botón para participar.",
    )
    message = await destination.send(embed=card, view=GiveawayView())
    database().execute(
        "INSERT INTO giveaways(message_id,guild_id,channel_id,prize,winners,ends_at) VALUES(?,?,?,?,?,?)",
        (message.id, interaction.guild.id, destination.id, premio[:200], ganadores, ends_at),
    )
    database().commit()
    await interaction.response.send_message(f"Sorteo publicado en {destination.mention}.", ephemeral=True)


async def finish_giveaway(row: sqlite3.Row) -> None:
    message_id = int(row["message_id"])
    database().execute("UPDATE giveaways SET ended=1 WHERE message_id=?", (message_id,))
    database().commit()
    guild = bot.get_guild(int(row["guild_id"]))
    channel = guild.get_channel(int(row["channel_id"])) if guild else None
    if not isinstance(channel, discord.TextChannel):
        return
    try:
        message = await channel.fetch_message(message_id)
    except discord.NotFound:
        return
    entrants = database().execute(
        "SELECT user_id FROM giveaway_entries WHERE message_id=?", (message_id,)
    ).fetchall()
    candidates = [int(item["user_id"]) for item in entrants]
    winners = random.sample(candidates, min(int(row["winners"]), len(candidates))) if candidates else []
    if winners:
        winner_text = ", ".join(f"<@{user_id}>" for user_id in winners)
        result_text = f"Ganador(es): {winner_text}"
    else:
        result_text = "No hubo participantes en este sorteo."
    card = embed("Sorteo finalizado | " + row["prize"], result_text, discord.Color.green())
    await message.edit(embed=card, view=None)
    await channel.send(result_text)


@tasks.loop(seconds=20)
async def giveaway_checker() -> None:
    due = database().execute(
        "SELECT * FROM giveaways WHERE ended=0 AND ends_at<=?",
        (int(time.time()),),
    ).fetchall()
    for row in due:
        try:
            await finish_giveaway(row)
        except discord.HTTPException:
            log.exception("No se pudo finalizar el sorteo %s", row["message_id"])


@giveaway_checker.before_loop
async def before_giveaway_checker() -> None:
    await bot.wait_until_ready()


@tasks.loop(seconds=20)
async def reminder_checker() -> None:
    now = int(time.time())
    due = database().execute(
        "SELECT * FROM reminders WHERE status='pending' AND due_at<=? ORDER BY due_at LIMIT 50",
        (now,),
    ).fetchall()
    for row in due:
        try:
            user = bot.get_user(int(row["user_id"])) or await bot.fetch_user(int(row["user_id"]))
            card = embed("Recordatorio de WatherMc", str(row["message"]), color=discord.Color.blurple())
            card.add_field(name="Programado", value=f"<t:{int(row['due_at'])}:F>", inline=False)
            await user.send(embed=card)
        except discord.Forbidden:
            log.info("No se pudo entregar el recordatorio %s: mensajes directos cerrados.", row["id"])
            database().execute("UPDATE reminders SET status='failed' WHERE id=? AND status='pending'", (row["id"],))
            database().commit()
        except (discord.NotFound, discord.HTTPException):
            log.exception("No se pudo entregar el recordatorio %s", row["id"])
            database().execute("UPDATE reminders SET status='failed' WHERE id=? AND status='pending'", (row["id"],))
            database().commit()
        else:
            database().execute("UPDATE reminders SET status='sent' WHERE id=? AND status='pending'", (row["id"],))
            database().commit()


@reminder_checker.before_loop
async def before_reminder_checker() -> None:
    await bot.wait_until_ready()


@bot.tree.command(name="nivel", description="Consulta el nivel y la experiencia de un miembro.")
async def nivel(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    target = miembro or interaction.user
    row = database().execute(
        "SELECT xp,level FROM levels WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, target.id),
    ).fetchone()
    xp = int(row["xp"]) if row else 0
    level = int(row["level"]) if row else 0
    await interaction.response.send_message(embed=embed("Nivel", f"{target.mention}\n**Nivel:** {level}\n**XP:** {xp}", guild_id=interaction.guild.id))


@bot.tree.command(name="anuncio", description="Publica un anuncio en un canal.")
async def anuncio(interaction: discord.Interaction, titulo: str, mensaje: str, canal: discord.TextChannel = None) -> None:
    if not await staff_only(interaction):
        return
    destination = canal or interaction.channel
    card = embed(titulo, mensaje, guild_id=interaction.guild.id)
    if interaction.guild.icon:
        card.set_author(name=interaction.guild.name, icon_url=interaction.guild.icon.url)
    else:
        card.set_author(name=interaction.guild.name)
    card.set_footer(text=f"Publicado por {interaction.user.display_name} · WatherMc")
    await destination.send(embed=card)
    await interaction.response.send_message(f"Anuncio publicado en {destination.mention}.", ephemeral=True)



@bot.tree.command(name="autorol", description="Configura o desactiva el rol automático para nuevos miembros.")
async def autorol(interaction: discord.Interaction, rol: discord.Role = None) -> None:
    if not await staff_only(interaction):
        return
    if rol is None:
        set_setting(interaction.guild.id, "autorole_id", None)
        return await interaction.response.send_message("Autorol desactivado.", ephemeral=True)
    if rol >= interaction.guild.me.top_role:
        return await interaction.response.send_message("El rol del bot debe estar por encima del rol que quieres asignar.", ephemeral=True)
    set_setting(interaction.guild.id, "autorole_id", rol.id)
    await interaction.response.send_message(f"Los nuevos miembros recibirán {rol.mention}.", ephemeral=True)



@bot.tree.command(name="userinfo", description="Muestra información de un usuario.")
async def userinfo(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    member = miembro or interaction.user
    card = embed(
        f"Información de {member}",
        f"**ID:** {member.id}\n"
        f"**Cuenta creada:** <t:{int(member.created_at.timestamp())}:R>\n"
        f"**Entrada al servidor:** {f'<t:{int(member.joined_at.timestamp())}:R>' if member.joined_at else 'No disponible'}\n"
        f"**Roles:** {len(member.roles) - 1}",
        guild_id=member.guild.id,
    )
    card.set_thumbnail(url=member.display_avatar.url)
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="serverinfo", description="Muestra información del servidor.")
async def serverinfo(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    card = embed(
        guild.name,
        f"**ID:** {guild.id}\n**Miembros:** {guild.member_count}\n"
        f"**Canales:** {len(guild.channels)}\n**Roles:** {len(guild.roles)}\n"
        f"**Creado:** <t:{int(guild.created_at.timestamp())}:D>",
        guild_id=guild.id,
    )
    if guild.icon:
        card.set_thumbnail(url=guild.icon.url)
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="tienda-panel", description="Publica el panel de la tienda oficial de Minecraft.")
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(canal="Canal donde se publicará el panel", enlace="URL de tu tienda oficial", descripcion="Texto que aparecerá en el panel")
async def tienda_panel(
    interaction: discord.Interaction,
    canal: discord.TextChannel,
    enlace: str,
    descripcion: str = "Consulta los rangos y productos disponibles en nuestra tienda oficial.",
) -> None:
    if not enlace.startswith(("https://", "http://")):
        return await deny(interaction, "Introduce un enlace válido que comience por https://.")
    card = embed(
        "<:tienda:1583945814970212422> Tienda WatherMc",
        descripcion[:3500] + "\\n\\nSelecciona el botón para visitar la tienda.",
        guild_id=interaction.guild.id,
    )
    view = discord.ui.View(timeout=None)
    view.add_item(discord.ui.Button(label="Abrir tienda", url=enlace, style=discord.ButtonStyle.link))
    await canal.send(embed=card, view=view)
    await interaction.response.send_message("Panel de tienda publicado en " + canal.mention + ".", ephemeral=True)


@bot.tree.command(name="ayuda", description="Muestra los sistemas y comandos de WatherMc.")
async def ayuda(interaction: discord.Interaction) -> None:
    card = embed(
        "WatherMc | Centro de ayuda",
        "**Configuración:** /personalizar, /setup tickets, /setup bienvenidas, /setup despedidas, /setup logs, /setup automod, /setup staff, /setup invitaciones, /setup niveles, /config-lista\n"
        "**Tickets:** /ticket-panel, /ticket-edit, /ticket-test, /ticket-add, /ticket-remove, /ticket-transfer, /ticket-prioridad, /ticket-mover, /ticket-renombrar\n"
        "**Moderación:** /warn, /warnings, /warnings-reset, /timeout, /untimeout, /kick, /ban, /unban, /unban-list, /limpiar, /purge-user, /purge-bots, /purge-links, /lock, /unlock, /slowmode, /nick, /role-add, /role-remove, /voice-move, /voice-disconnect, /automod-palabras\n"
        "**Comunidad:** /invites, /sugerencia, /encuesta, /sorteo, /nivel, /reportar\n"
        "**Minecraft:** plugin WatherMcBridge para enviar eventos del servidor a Discord.\n"
        "**Utilidades:** /ping, /botinfo, /membercount, /avatar, /canalinfo, /roleinfo, /recordatorio, /mis-recordatorios, /cancelar-recordatorio\n"
        "**Administración:** /anuncio, /autorol, /userinfo, /serverinfo, /ayuda\n\n"
        "Usa /personalizar para abrir el panel de configuración y /setup para los ajustes rápidos.",
        guild_id=interaction.guild.id,
    )
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.command(name="help")
async def prefix_help(ctx: commands.Context) -> None:
    await ctx.send(embed=embed("WatherMc | Ayuda", "Usa /ayuda para ver los sistemas y comandos. Comandos de prefijo: !help y !status.", guild_id=ctx.guild.id if ctx.guild else None))



@bot.command(name="status")
async def prefix_status(ctx: commands.Context) -> None:
    await ctx.send(embed=embed("Estado de WatherMc", f"En línea en **{len(bot.guilds)}** servidor(es). Latencia: **{round(bot.latency * 1000)} ms**.", guild_id=ctx.guild.id if ctx.guild else None))



# ---------------------------------------------------------------------------
# MODERACIÓN AVANZADA, ADMINISTRACIÓN Y UTILIDADES
# ---------------------------------------------------------------------------

BOT_STARTED_AT = time.time()


def member_hierarchy_error(interaction: discord.Interaction, target: discord.Member) -> str | None:
    guild = interaction.guild
    if guild is None or guild.me is None:
        return "No he podido verificar la jerarquía de roles del servidor."
    if target.id == guild.owner_id:
        return "No se puede modificar al propietario del servidor."
    if target.top_role >= guild.me.top_role:
        return "Mi rol más alto debe estar por encima del rol más alto de ese miembro."
    if interaction.user.id != guild.owner_id and target.top_role >= interaction.user.top_role:
        return "No puedes modificar a alguien con un rol igual o superior al tuyo."
    return None


def role_hierarchy_error(interaction: discord.Interaction, role: discord.Role) -> str | None:
    guild = interaction.guild
    if guild is None or guild.me is None:
        return "No he podido verificar los permisos del servidor."
    if role.is_default() or role.managed:
        return "Ese rol es administrado por Discord o es @everyone y no se puede asignar."
    if role >= guild.me.top_role:
        return "Mi rol más alto debe estar por encima del rol que quieres gestionar."
    if interaction.user.id != guild.owner_id and role >= interaction.user.top_role:
        return "No puedes gestionar un rol igual o superior al tuyo."
    return None


@bot.tree.command(name="ping", description="Muestra la latencia de WatherMc.")
async def ping(interaction: discord.Interaction) -> None:
    latency = round(bot.latency * 1000)
    card = embed(
        "Conexión de WatherMc",
        f"**Latencia de Discord:** {latency} ms\n**Estado:** {'Óptimo' if latency < 150 else 'Conectado'}",
        guild_id=interaction.guild.id if interaction.guild else None,
    )
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="botinfo", description="Muestra información técnica y tiempo activo del bot.")
async def botinfo(interaction: discord.Interaction) -> None:
    uptime = max(0, int(time.time() - BOT_STARTED_AT))
    days, remainder = divmod(uptime, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, seconds = divmod(remainder, 60)
    card = embed(
        "WatherMc · Información",
        f"**Versión de discord.py:** {discord.__version__}\n"
        f"**Servidores:** {len(bot.guilds):,}\n"
        f"**Usuarios aproximados:** {sum(g.member_count or 0 for g in bot.guilds):,}\n"
        f"**Comandos slash:** {len(bot.tree.get_commands())}\n"
        f"**Latencia:** {round(bot.latency * 1000)} ms\n"
        f"**Tiempo activo:** {days} d {hours} h {minutes} min {seconds} s\n"
        f"**Python:** {os.sys.version.split()[0]}",
        guild_id=interaction.guild.id if interaction.guild else None,
    )
    if bot.user:
        card.set_thumbnail(url=bot.user.display_avatar.url)
        card.add_field(name="Cuenta", value=f"{bot.user} · ID {bot.user.id}", inline=False)
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="membercount", description="Muestra el número de miembros, personas y bots.")
async def membercount(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None:
        return await deny(interaction, "Este comando solo está disponible en un servidor.")
    total = guild.member_count or len(guild.members)
    bots_count = sum(1 for member in guild.members if member.bot)
    humans = max(0, total - bots_count)
    card = embed(
        f"Comunidad de {guild.name}",
        f"**Miembros totales:** {total:,}\n**Personas:** {humans:,}\n**Bots:** {bots_count:,}\n"
        f"**Canales:** {len(guild.channels):,}\n**Roles:** {max(0, len(guild.roles) - 1):,}",
        guild_id=guild.id,
    )
    await interaction.response.send_message(embed=card)


@bot.tree.command(name="avatar", description="Muestra el avatar de un miembro en tamaño grande.")
async def avatar(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    target = miembro or interaction.user
    card = embed(
        f"Avatar de {target}",
        f"[Abrir imagen original]({target.display_avatar.url})",
        guild_id=interaction.guild.id if interaction.guild else None,
    )
    card.set_image(url=target.display_avatar.url)
    await interaction.response.send_message(embed=card)


@bot.tree.command(name="canalinfo", description="Muestra los detalles de un canal de texto.")
async def canalinfo(interaction: discord.Interaction, canal: discord.TextChannel = None) -> None:
    channel = canal or interaction.channel
    if not isinstance(channel, discord.TextChannel):
        return await deny(interaction, "Selecciona un canal de texto válido.")
    category = channel.category.name if channel.category else "Sin categoría"
    card = embed(
        f"Canal · #{channel.name}",
        f"**ID:** {channel.id}\n**Categoría:** {category}\n"
        f"**Tema:** {(channel.topic or 'Sin descripción')[:700]}\n"
        f"**Creado:** <t:{int(channel.created_at.timestamp())}:F>\n"
        f"**Slowmode:** {channel.slowmode_delay} s\n"
        f"**NSFW:** {'Sí' if channel.nsfw else 'No'}",
        guild_id=channel.guild.id,
    )
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="roleinfo", description="Muestra los permisos y datos de un rol.")
async def roleinfo(interaction: discord.Interaction, rol: discord.Role) -> None:
    permission_labels = {
        "administrator": "Administrador",
        "manage_guild": "Gestionar servidor",
        "manage_roles": "Gestionar roles",
        "manage_channels": "Gestionar canales",
        "manage_messages": "Gestionar mensajes",
        "moderate_members": "Moderar miembros",
        "ban_members": "Banear miembros",
        "kick_members": "Expulsar miembros",
        "manage_webhooks": "Gestionar webhooks",
        "view_audit_log": "Ver auditoría",
        "mention_everyone": "Mencionar a todos",
        "manage_nicknames": "Gestionar apodos",
        "move_members": "Mover miembros",
    }
    active = [label for key, label in permission_labels.items() if getattr(rol.permissions, key, False)]
    card = embed(
        f"Rol · {rol.name}",
        f"**ID:** {rol.id}\n**Color:** {rol.color}\n**Posición:** {rol.position}\n"
        f"**Miembros:** {len(rol.members)}\n**Visible separado:** {'Sí' if rol.hoist else 'No'}\n"
        f"**Mencionable:** {'Sí' if rol.mentionable else 'No'}\n"
        f"**Gestionado por integración:** {'Sí' if rol.managed else 'No'}\n"
        f"**Permisos destacados:** {', '.join(active) if active else 'Ninguno'}",
        guild_id=interaction.guild.id,
    )
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.tree.command(name="slowmode", description="Configura el modo lento de un canal.")
@app_commands.checks.has_permissions(manage_channels=True)
@app_commands.describe(segundos="0 desactiva el modo lento; máximo 21600 segundos", canal="Canal de texto; por defecto, el actual")
async def slowmode(
    interaction: discord.Interaction,
    segundos: app_commands.Range[int, 0, 21600],
    canal: discord.TextChannel = None,
) -> None:
    channel = canal or interaction.channel
    if not isinstance(channel, discord.TextChannel):
        return await deny(interaction, "Selecciona un canal de texto.")
    await channel.edit(slowmode_delay=segundos, reason=f"Slowmode configurado por {interaction.user}")
    state = "desactivado" if segundos == 0 else f"configurado a {segundos} segundos"
    await interaction.response.send_message(f"El modo lento de {channel.mention} se ha {state}.")
    await send_log(interaction.guild, "Modo lento actualizado", f"**Canal:** {channel.mention}\n**Valor:** {segundos} s\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="nick", description="Cambia o restablece el apodo de un miembro.")
@app_commands.checks.has_permissions(manage_nicknames=True)
@app_commands.describe(apodo="Nuevo apodo; déjalo vacío para restablecerlo")
async def nick(interaction: discord.Interaction, miembro: discord.Member, apodo: str = None) -> None:
    error = member_hierarchy_error(interaction, miembro)
    if error:
        return await deny(interaction, error)
    safe_nick = apodo.strip() if apodo and apodo.strip() else None
    if apodo is not None and safe_nick is None:
        return await deny(interaction, "El apodo no puede contener solo espacios.")
    if safe_nick and len(safe_nick) > 32:
        return await deny(interaction, "El apodo no puede superar los 32 caracteres.")
    await miembro.edit(nick=safe_nick, reason=f"Apodo cambiado por {interaction.user}")
    result = f"**{safe_nick}**" if safe_nick else "restablecido al nombre de usuario"
    await interaction.response.send_message(f"El apodo de {miembro.mention} se ha {result}.")
    await send_log(interaction.guild, "Apodo actualizado", f"**Miembro:** {miembro.mention}\n**Nuevo apodo:** {result}\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="role-add", description="Asigna un rol a un miembro.")
@app_commands.checks.has_permissions(manage_roles=True)
async def role_add(interaction: discord.Interaction, miembro: discord.Member, rol: discord.Role) -> None:
    member_error = member_hierarchy_error(interaction, miembro)
    role_error = role_hierarchy_error(interaction, rol)
    if member_error or role_error:
        return await deny(interaction, member_error or role_error)
    if rol in miembro.roles:
        return await deny(interaction, f"{miembro.mention} ya tiene el rol {rol.mention}.")
    await miembro.add_roles(rol, reason=f"Rol asignado por {interaction.user}")
    await interaction.response.send_message(f"Se ha asignado {rol.mention} a {miembro.mention}.")
    await send_log(interaction.guild, "Rol asignado", f"**Miembro:** {miembro.mention}\n**Rol:** {rol.mention}\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="role-remove", description="Retira un rol de un miembro.")
@app_commands.checks.has_permissions(manage_roles=True)
async def role_remove(interaction: discord.Interaction, miembro: discord.Member, rol: discord.Role) -> None:
    member_error = member_hierarchy_error(interaction, miembro)
    role_error = role_hierarchy_error(interaction, rol)
    if member_error or role_error:
        return await deny(interaction, member_error or role_error)
    if rol not in miembro.roles:
        return await deny(interaction, f"{miembro.mention} no tiene el rol {rol.mention}.")
    await miembro.remove_roles(rol, reason=f"Rol retirado por {interaction.user}")
    await interaction.response.send_message(f"Se ha retirado {rol.mention} de {miembro.mention}.")
    await send_log(interaction.guild, "Rol retirado", f"**Miembro:** {miembro.mention}\n**Rol:** {rol.mention}\n**Moderador:** {interaction.user.mention}")


async def purge_messages(interaction: discord.Interaction, cantidad: int, predicate, summary: str) -> None:
    channel = interaction.channel
    if not isinstance(channel, discord.TextChannel):
        return await deny(interaction, "Este comando solo funciona en canales de texto.")
    await interaction.response.defer(ephemeral=True)
    deleted = await channel.purge(
        limit=cantidad,
        check=predicate,
        reason=f"Limpieza solicitada por {interaction.user}",
    )
    await interaction.followup.send(f"Se han eliminado {len(deleted)} mensajes {summary}.", ephemeral=True)
    await send_log(interaction.guild, "Limpieza de mensajes", f"**Canal:** {channel.mention}\n**Mensajes eliminados:** {len(deleted)}\n**Filtro:** {summary}\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="purge-user", description="Elimina mensajes recientes de un miembro en este canal.")
@app_commands.checks.has_permissions(manage_messages=True)
async def purge_user(
    interaction: discord.Interaction,
    miembro: discord.Member,
    cantidad: app_commands.Range[int, 1, 500] = 100,
) -> None:
    await purge_messages(interaction, cantidad, lambda message: message.author.id == miembro.id, f"de {miembro.mention}")


@bot.tree.command(name="purge-bots", description="Elimina mensajes recientes enviados por bots.")
@app_commands.checks.has_permissions(manage_messages=True)
async def purge_bots(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 500] = 100) -> None:
    await purge_messages(interaction, cantidad, lambda message: message.author.bot, "de bots")


@bot.tree.command(name="purge-links", description="Elimina mensajes recientes que contienen enlaces.")
@app_commands.checks.has_permissions(manage_messages=True)
async def purge_links(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 500] = 100) -> None:
    link_pattern = re.compile(r"(?:https?://|discord\.gg/|www\.)\S+", re.IGNORECASE)
    await purge_messages(interaction, cantidad, lambda message: bool(link_pattern.search(message.content)), "con enlaces")


@bot.tree.command(name="unban-list", description="Muestra las cuentas baneadas del servidor.")
@app_commands.checks.has_permissions(ban_members=True)
async def unban_list(interaction: discord.Interaction) -> None:
    await interaction.response.defer(ephemeral=True)
    entries = [entry async for entry in interaction.guild.bans(limit=100)]
    if not entries:
        return await interaction.followup.send("No hay cuentas baneadas en el servidor.", ephemeral=True)
    lines = [
        f"**{index}.** {entry.user} (ID {entry.user.id})"
        + (f" · {discord.utils.escape_markdown(entry.reason)[:120]}" if entry.reason else "")
        for index, entry in enumerate(entries[:25], 1)
    ]
    suffix = f"\n\nMostrando 25 de {len(entries)}." if len(entries) > 25 else ""
    await interaction.followup.send(
        embed=embed("Lista de baneos", "\n".join(lines) + suffix, guild_id=interaction.guild.id),
        ephemeral=True,
    )


@bot.tree.command(name="reportar", description="Envía un informe privado al equipo de moderación.")
@app_commands.describe(motivo="Explica qué ha ocurrido y aporta contexto")
async def reportar(interaction: discord.Interaction, miembro: discord.Member, motivo: str) -> None:
    if miembro.bot or miembro.id == interaction.user.id:
        return await deny(interaction, "Selecciona a otro miembro real del servidor.")
    if not 10 <= len(motivo.strip()) <= 1000:
        return await deny(interaction, "El motivo debe tener entre 10 y 1000 caracteres.")
    channel_id = get_setting(interaction.guild.id, "logs_channel_id")
    channel = interaction.guild.get_channel(int(channel_id)) if channel_id else None
    if not isinstance(channel, discord.TextChannel):
        return await deny(interaction, "El servidor todavía no tiene configurado un canal de registros. Contacta con el Staff.")
    channel_name = getattr(interaction.channel, "mention", "Canal desconocido")
    card = embed(
        "Nuevo informe de miembro",
        f"**Persona señalada:** {miembro.mention} (ID {miembro.id})\n"
        f"**Informe enviado por:** {interaction.user.mention} (ID {interaction.user.id})\n"
        f"**Canal:** {channel_name}\n\n**Motivo:**\n{discord.utils.escape_mentions(motivo)}",
        color=discord.Color.orange(),
        guild_id=interaction.guild.id,
    )
    staff = staff_role(interaction.guild)
    await channel.send(
        content=staff.mention if staff else None,
        embed=card,
        allowed_mentions=discord.AllowedMentions(roles=True, users=False, everyone=False),
    )
    await interaction.response.send_message("Tu informe se ha enviado al equipo de moderación.", ephemeral=True)


@bot.tree.command(name="voice-move", description="Mueve a un miembro a otro canal de voz.")
@app_commands.checks.has_permissions(move_members=True)
async def voice_move(interaction: discord.Interaction, miembro: discord.Member, canal: discord.VoiceChannel) -> None:
    if miembro.voice is None or miembro.voice.channel is None:
        return await deny(interaction, "Ese miembro no está conectado a un canal de voz.")
    error = member_hierarchy_error(interaction, miembro)
    if error:
        return await deny(interaction, error)
    await miembro.move_to(canal, reason=f"Movido por {interaction.user}")
    await interaction.response.send_message(f"{miembro.mention} ha sido movido a {canal.mention}.")
    await send_log(interaction.guild, "Miembro movido en voz", f"**Miembro:** {miembro.mention}\n**Destino:** {canal.mention}\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="voice-disconnect", description="Desconecta a un miembro de su canal de voz.")
@app_commands.checks.has_permissions(move_members=True)
async def voice_disconnect(interaction: discord.Interaction, miembro: discord.Member) -> None:
    if miembro.voice is None or miembro.voice.channel is None:
        return await deny(interaction, "Ese miembro no está conectado a un canal de voz.")
    error = member_hierarchy_error(interaction, miembro)
    if error:
        return await deny(interaction, error)
    old_channel = miembro.voice.channel
    await miembro.move_to(None, reason=f"Desconectado por {interaction.user}")
    await interaction.response.send_message(f"{miembro.mention} ha sido desconectado de {old_channel.mention}.")
    await send_log(interaction.guild, "Miembro desconectado de voz", f"**Miembro:** {miembro.mention}\n**Canal:** {old_channel.mention}\n**Moderador:** {interaction.user.mention}")


@bot.tree.command(name="recordatorio", description="Programa un recordatorio privado por mensaje directo.")
@app_commands.describe(minutos="Tiempo hasta el recordatorio, entre 1 y 10080 minutos", mensaje="Qué quieres que te recuerde")
async def recordatorio(interaction: discord.Interaction, minutos: app_commands.Range[int, 1, 10080], mensaje: str) -> None:
    if interaction.guild is None:
        return await deny(interaction, "Programa recordatorios desde un servidor.")
    text_value = mensaje.strip()
    if not text_value or len(text_value) > 500:
        return await deny(interaction, "El mensaje debe tener entre 1 y 500 caracteres.")
    now = int(time.time())
    due_at = now + minutos * 60
    cursor = database().execute(
        "INSERT INTO reminders(guild_id,user_id,message,due_at,created_at,status) VALUES(?,?,?,?,?,'pending')",
        (interaction.guild.id, interaction.user.id, text_value, due_at, now),
    )
    database().commit()
    reminder_id = cursor.lastrowid
    await interaction.response.send_message(
        f"Recordatorio #{reminder_id} programado para <t:{due_at}:F>. Te llegará por mensaje directo.",
        ephemeral=True,
    )


@bot.tree.command(name="mis-recordatorios", description="Consulta tus próximos recordatorios.")
async def mis_recordatorios(interaction: discord.Interaction) -> None:
    if interaction.guild is None:
        return await deny(interaction, "Consulta tus recordatorios desde el servidor donde los creaste.")
    rows = database().execute(
        "SELECT id,message,due_at FROM reminders WHERE guild_id=? AND user_id=? AND status='pending' ORDER BY due_at LIMIT 15",
        (interaction.guild.id, interaction.user.id),
    ).fetchall()
    if not rows:
        return await interaction.response.send_message("No tienes recordatorios pendientes.", ephemeral=True)
    lines = [
        f"**#{row['id']}** · <t:{int(row['due_at'])}:R>\n{discord.utils.escape_markdown(row['message'])[:120]}"
        for row in rows
    ]
    await interaction.response.send_message(
        embed=embed("Tus recordatorios", "\n\n".join(lines), guild_id=interaction.guild.id),
        ephemeral=True,
    )


@bot.tree.command(name="cancelar-recordatorio", description="Cancela uno de tus recordatorios pendientes.")
async def cancelar_recordatorio(interaction: discord.Interaction, id_recordatorio: app_commands.Range[int, 1, 2147483647]) -> None:
    if interaction.guild is None:
        return await deny(interaction, "Cancela recordatorios desde el servidor donde los creaste.")
    cursor = database().execute(
        "DELETE FROM reminders WHERE id=? AND guild_id=? AND user_id=? AND status='pending'",
        (id_recordatorio, interaction.guild.id, interaction.user.id),
    )
    database().commit()
    if cursor.rowcount != 1:
        return await deny(interaction, "No existe un recordatorio pendiente con ese ID que te pertenezca.")
    await interaction.response.send_message(f"Recordatorio #{id_recordatorio} cancelado.", ephemeral=True)


# ---------------------------------------------------------------------------
# ERRORES, ARRANQUE Y SINCRONIZACIÓN
# ---------------------------------------------------------------------------

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError) -> None:
    original = getattr(error, "original", error)
    if isinstance(error, app_commands.MissingPermissions):
        message = "No tienes los permisos necesarios para ese comando."
    elif isinstance(original, discord.Forbidden):
        message = "Discord ha rechazado la acción. Revisa los permisos y la jerarquía de roles del bot."
    else:
        log.exception("Error en comando de aplicación", exc_info=original)
        message = "Ha ocurrido un error. Revisa la configuración y los permisos del bot."
    await deny(interaction, message)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Falta DISCORD_TOKEN. Copia .env.example a .env y pega el token del bot.")
    bot.run(TOKEN)
