from __future__ import annotations

import asyncio
import io
import json
import hmac
import logging
import os
import hashlib
import random
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks
from aiohttp import web

# Galaxy Pro está construido sobre discord.py. El resto utiliza la biblioteca estándar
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
DB_PATH = Path(os.getenv("DATABASE_PATH", "data/galaxypro.sqlite3"))
SYNC_GUILD_ID = os.getenv("SYNC_GUILD_ID", "").strip()
DASHBOARD_API_TOKEN = os.getenv("DASHBOARD_API_TOKEN", "").strip()
DASHBOARD_API_PORT = int(os.getenv("PORT", os.getenv("DASHBOARD_API_PORT", "8080")))
PURPLE = discord.Color.from_rgb(139, 92, 246)
DARK_PURPLE = discord.Color.from_rgb(76, 29, 149)
DEFAULT_TICKET_CATEGORY_ID = 0

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("Galaxy Pro")

DEFAULT_WORDS = [
    "puta", "puto", "mierda", "pendejo", "pendeja", "cabron",
    "cabrona", "chingar", "chingada", "joder", "gilipollas",
]

TICKET_CATEGORIES = [
    ("soporte", "Soporte general", "Dudas, problemas o ayuda.", "❓", "Cuéntanos qué necesitas."),
    ("reporte", "Reportar bug / usuario", "Errores, trampas o conductas indebidas.", "🚨", "Describe el error o la conducta e incluye pruebas."),
    ("postulacion", "Postulación", "Solicitudes para formar parte del equipo.", "📝", "Cuéntanos por qué quieres formar parte del equipo."),
    ("media", "Media", "Creadores, contenido y colaboraciones.", "🎥", "Incluye tus redes, estadísticas o propuesta."),
    ("staff", "Contactar con Staff", "Hablar directamente con administración.", "🛡️", "Explica el motivo de tu solicitud."),
    ("tienda", "Tienda y compras", "Pagos, rangos y productos.", "🛒", "Indica qué compraste y cuándo."),
    ("apelacion", "Apelación", "Solicitudes para revisar una sanción.", "⚖️", "Indica tu sanción y explica por qué solicitas revisarla."),
    ("alianza", "Alianzas", "Propuestas de colaboración.", "🤝", "Presenta tu servidor o proyecto."),
    ("otro", "Otro asunto", "Cualquier otra consulta.", "📩", "Describe brevemente tu consulta."),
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
            CREATE TABLE IF NOT EXISTS economy(
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                wallet INTEGER NOT NULL DEFAULT 500, bank INTEGER NOT NULL DEFAULT 0,
                last_daily INTEGER NOT NULL DEFAULT 0, last_work INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(guild_id,user_id)
            );
            CREATE TABLE IF NOT EXISTS economy_inventory(
                guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,
                item_key TEXT NOT NULL, quantity INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY(guild_id,user_id,item_key)
            );
            """
        )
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
    result.set_footer(text="Galaxy Pro")
    return result


def render_text(template: str, member: discord.Member) -> str:
    replacements = {
        "{user}": member.mention,
        "{username}": discord.utils.escape_markdown(member.display_name),
        "{server}": member.guild.name,
        "{member_count}": str(member.guild.member_count or 0),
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


async def send_log(guild: discord.Guild, title: str, description: str) -> None:
    channel_id = get_setting(guild.id, "logs_channel_id")
    channel = guild.get_channel(int(channel_id)) if channel_id else None
    if isinstance(channel, discord.TextChannel):
        try:
            await channel.send(embed=embed(title, description, guild_id=guild.id))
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
        f"Galaxy Pro | Transcripción de {channel.name}",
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
                custom.get("emoji", "📁"),
                custom.get("question", "Describe tu solicitud."),
            )
    return categories


class TicketModal(discord.ui.Modal):
    def __init__(self, category_key: str, guild_id: int):
        categories = get_ticket_categories(guild_id)
        label, _description, _emoji, question = categories[category_key]
        super().__init__(title=("Galaxy Pro | " + label)[:45], timeout=300)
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
                    category = await guild.create_category("Tickets", reason="Configuración de Galaxy Pro")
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
                topic=f"Galaxy Pro ticket | owner={interaction.user.id} | type={self.category_key}",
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
            f"**Nick / nombre:** {discord.utils.escape_markdown(str(self.nick.value))}\n\n"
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
            options = [discord.SelectOption(label="Soporte general", value="soporte", emoji="❓")]
        super().__init__(
            placeholder="Selecciona el departamento que necesitas",
            min_values=1,
            max_values=1,
            options=options[:25],
            custom_id="galaxypro:ticket-category",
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

    @discord.ui.button(label="Reclamar", style=discord.ButtonStyle.success, emoji="🙋", custom_id="galaxypro:ticket-claim")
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

    @discord.ui.button(label="Liberar", style=discord.ButtonStyle.secondary, emoji="🔓", custom_id="galaxypro:ticket-release")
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

    @discord.ui.button(label="Cerrar", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="galaxypro:ticket-close")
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
                    embed=embed("Nueva valoración", f"**Ticket:** {row['ticket_name']}\n**Usuario:** <@{row['user_id']}>\n**Calificación:** {'⭐' * score} ({score}/5)", guild_id=guild.id)
                )

    @discord.ui.button(label="1", style=discord.ButtonStyle.secondary, custom_id="galaxypro:rate:1")
    async def one(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 1)

    @discord.ui.button(label="2", style=discord.ButtonStyle.secondary, custom_id="galaxypro:rate:2")
    async def two(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 2)

    @discord.ui.button(label="3", style=discord.ButtonStyle.secondary, custom_id="galaxypro:rate:3")
    async def three(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 3)

    @discord.ui.button(label="4", style=discord.ButtonStyle.primary, custom_id="galaxypro:rate:4")
    async def four(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.rate(interaction, 4)

    @discord.ui.button(label="5", style=discord.ButtonStyle.success, custom_id="galaxypro:rate:5")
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
                f"{'✅' if approved else '❌'} <@{row['target_user_id']}>, tu solicitud ha sido "
                f"{'aceptada' if approved else 'rechazada'} por {interaction.user.mention}."
            )

    @discord.ui.button(label="Permitir hablar", style=discord.ButtonStyle.success, emoji="✅", custom_id="galaxypro:request-approve")
    async def approve(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.resolve(interaction, True)

    @discord.ui.button(label="Rechazar", style=discord.ButtonStyle.danger, emoji="❌", custom_id="galaxypro:request-reject")
    async def reject(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.resolve(interaction, False)


class GiveawayView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Participar", style=discord.ButtonStyle.success, emoji="🎉", custom_id="galaxypro:giveaway-enter")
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
        card.set_field_at(0, name="Votos", value=f"👍 {yes}  ·  👎 {no}", inline=False) if card.fields else card.add_field(name="Votos", value=f"👍 {yes}  ·  👎 {no}", inline=False)
        await interaction.response.edit_message(embed=card, view=self)

    @discord.ui.button(label="A favor", style=discord.ButtonStyle.success, emoji="👍", custom_id="galaxypro:suggest-yes")
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.vote(interaction, 1)

    @discord.ui.button(label="En contra", style=discord.ButtonStyle.danger, emoji="👎", custom_id="galaxypro:suggest-no")
    async def no(self, interaction: discord.Interaction, button: discord.ui.Button) -> None:
        await self.vote(interaction, -1)



# ---------------------------------------------------------------------------
# DASHBOARD API + AUTENTICACIÓN DISCORD PARA GITHUB PAGES
# ---------------------------------------------------------------------------

DASHBOARD_SETTING_KEYS = {
    "embed_color", "welcome_channel_id", "welcome_text",
    "goodbye_channel_id", "goodbye_text", "boost_channel_id", "boost_text",
    "logs_channel_id", "suggestions_channel_id", "automod_channel_id",
    "automod_enabled", "automod_words", "automod_invites", "automod_links",
    "invites_enabled", "levels_enabled", "autorole_id", "staff_role_id",
    "ticket_category_id", "ticket_panel_channel_id", "ticket_panel_title", "ticket_panel_description",
    "ticket_channel_prefix", "ticket_max_open", "ticket_ping_staff", "ticket_custom_categories",
    "transcript_channel_id", "ratings_channel_id", "automod_words_enabled",
    "economy_enabled", "games_enabled", "ticket_panel_footer", "ticket_nick_label",
}

PREMIUM_FEATURES = {
    "automod_plus": "AutoMod avanzado",
    "tickets_plus": "Tickets Pro",
    "community_plus": "Comunidad Plus",
    "appearance_plus": "Branding avanzado",
}
PREMIUM_SETTING_FEATURES = {
    "automod_words": "automod_plus",
    "automod_words_enabled": "automod_plus",
    "automod_invites": "automod_plus",
    "automod_links": "automod_plus",
    "ticket_custom_categories": "tickets_plus",
    "ticket_max_open": "tickets_plus",
    "ticket_nick_label": "tickets_plus",
    "levels_enabled": "community_plus",
    "invites_enabled": "community_plus",
    "economy_enabled": "community_plus",
    "games_enabled": "community_plus",
    "ticket_panel_title": "appearance_plus",
    "ticket_panel_description": "appearance_plus",
    "ticket_panel_footer": "appearance_plus",
}

DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "").strip()
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "").strip()
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", "").strip()
DASHBOARD_FRONTEND_URL = os.getenv(
    "DASHBOARD_FRONTEND_URL",
    "https://laky912.github.io/Galaxy-Pro-Web/dashboard.html",
).strip()
DASHBOARD_FRONTEND_ORIGIN = os.getenv(
    "DASHBOARD_FRONTEND_ORIGIN", "https://laky912.github.io"
).strip().rstrip("/")
DASHBOARD_SESSION_TTL = 7 * 24 * 60 * 60
DISCORD_API_BASE = "https://discord.com/api/v10"


def ensure_dashboard_tables() -> None:
    database().executescript(
        """
        CREATE TABLE IF NOT EXISTS dashboard_oauth_states(
            state TEXT PRIMARY KEY, expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dashboard_sessions(
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL,
            avatar TEXT,
            access_token TEXT NOT NULL,
            refresh_token TEXT,
            access_expires_at INTEGER NOT NULL,
            session_expires_at INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_dashboard_sessions_expiry
            ON dashboard_sessions(session_expires_at);
        CREATE TABLE IF NOT EXISTS dashboard_codes(
            code_hash TEXT PRIMARY KEY,
            code_preview TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            features TEXT NOT NULL,
            max_uses INTEGER NOT NULL DEFAULT 1,
            uses INTEGER NOT NULL DEFAULT 0,
            expires_at INTEGER,
            created_at INTEGER NOT NULL,
            created_by TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS dashboard_entitlements(
            guild_id INTEGER NOT NULL,
            feature TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            redeemed_by TEXT NOT NULL,
            redeemed_at INTEGER NOT NULL,
            PRIMARY KEY(guild_id,feature)
        );
        CREATE TABLE IF NOT EXISTS dashboard_code_redemptions(
            code_hash TEXT NOT NULL,
            guild_id INTEGER NOT NULL,
            redeemed_by TEXT NOT NULL,
            redeemed_at INTEGER NOT NULL,
            PRIMARY KEY(code_hash,guild_id)
        );
        CREATE INDEX IF NOT EXISTS idx_dashboard_entitlements_guild
            ON dashboard_entitlements(guild_id);
        """
    )


def api_authorized(request: web.Request) -> bool:
    expected = DASHBOARD_API_TOKEN
    supplied = request.headers.get("Authorization", "")
    return bool(expected) and hmac.compare_digest(supplied, f"Bearer {expected}")


@web.middleware
async def dashboard_cors(request: web.Request, handler):
    if request.method == "OPTIONS":
        response = web.Response(status=204)
    else:
        try:
            response = await handler(request)
        except web.HTTPException as exc:
            response = exc
    origin = request.headers.get("Origin", "")
    if origin and origin == DASHBOARD_FRONTEND_ORIGIN:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Methods"] = "GET,POST,PATCH,OPTIONS"
        response.headers["Access-Control-Allow-Headers"] = "Authorization,Content-Type"
        response.headers["Access-Control-Max-Age"] = "600"
        response.headers["Vary"] = "Origin"
    return response


def dashboard_frontend_redirect(*, token: str | None = None, error: str | None = None) -> web.HTTPFound:
    fragment = urlencode({"auth_token": token}) if token else urlencode({"auth_error": error or "oauth"})
    return web.HTTPFound(f"{DASHBOARD_FRONTEND_URL}#{fragment}")


def dashboard_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def api_auth_login(request: web.Request) -> web.StreamResponse:
    if not (DISCORD_CLIENT_ID and DISCORD_CLIENT_SECRET and DISCORD_REDIRECT_URI):
        return web.json_response(
            {"error": "oauth_not_configured", "message": "Faltan DISCORD_CLIENT_ID, DISCORD_CLIENT_SECRET o DISCORD_REDIRECT_URI en el hosting del bot."},
            status=503,
        )
    state = secrets.token_urlsafe(32)
    now = int(time.time())
    database().execute("DELETE FROM dashboard_oauth_states WHERE expires_at < ?", (now,))
    database().execute(
        "INSERT INTO dashboard_oauth_states(state,expires_at) VALUES(?,?)",
        (state, now + 600),
    )
    database().commit()
    params = {
        "client_id": DISCORD_CLIENT_ID,
        "response_type": "code",
        "redirect_uri": DISCORD_REDIRECT_URI,
        "scope": "identify guilds",
        "state": state,
    }
    return web.HTTPFound(f"https://discord.com/oauth2/authorize?{urlencode(params)}")


async def api_auth_callback(request: web.Request) -> web.StreamResponse:
    code = request.query.get("code", "")
    state = request.query.get("state", "")
    if request.query.get("error"):
        return dashboard_frontend_redirect(error="oauth_denied")
    if not code or not state:
        return dashboard_frontend_redirect(error="oauth_state")

    row = database().execute(
        "SELECT state,expires_at FROM dashboard_oauth_states WHERE state=?",
        (state,),
    ).fetchone()
    database().execute("DELETE FROM dashboard_oauth_states WHERE state=?", (state,))
    database().commit()
    if not row or int(row["expires_at"]) < int(time.time()):
        return dashboard_frontend_redirect(error="oauth_state")

    try:
        async with aiohttp.ClientSession() as http:
            async with http.post(
                f"{DISCORD_API_BASE}/oauth2/token",
                data={
                    "client_id": DISCORD_CLIENT_ID,
                    "client_secret": DISCORD_CLIENT_SECRET,
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": DISCORD_REDIRECT_URI,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ) as response:
                token_data = await response.json(content_type=None)
                if response.status != 200:
                    log.warning("Discord OAuth token exchange rejected with HTTP %s", response.status)
                    return dashboard_frontend_redirect(error="oauth_token")

            access_token = str(token_data.get("access_token", ""))
            if not access_token:
                return dashboard_frontend_redirect(error="oauth_token")

            async with http.get(
                f"{DISCORD_API_BASE}/users/@me",
                headers={"Authorization": f"Bearer {access_token}"},
            ) as response:
                user = await response.json(content_type=None)
                if response.status != 200 or not user.get("id"):
                    log.warning("Discord OAuth user lookup failed with HTTP %s", response.status)
                    return dashboard_frontend_redirect(error="oauth_user")

        session_token = secrets.token_urlsafe(48)
        now = int(time.time())
        expires_in = max(60, int(token_data.get("expires_in", 604800)))
        database().execute(
            """
            INSERT INTO dashboard_sessions(
                token_hash,user_id,username,avatar,access_token,refresh_token,
                access_expires_at,session_expires_at
            ) VALUES(?,?,?,?,?,?,?,?)
            """,
            (
                dashboard_token_hash(session_token),
                str(user["id"]),
                str(user.get("username", "Discord")),
                user.get("avatar"),
                access_token,
                token_data.get("refresh_token"),
                now + expires_in,
                now + DASHBOARD_SESSION_TTL,
            ),
        )
        database().commit()
        return dashboard_frontend_redirect(token=session_token)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
        log.exception("Error durante Discord OAuth")
        return dashboard_frontend_redirect(error="oauth_network")


def dashboard_session(request: web.Request):
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        return None, None
    token = authorization[7:].strip()
    if len(token) < 40:
        return None, None
    token_hash = dashboard_token_hash(token)
    row = database().execute(
        "SELECT * FROM dashboard_sessions WHERE token_hash=?",
        (token_hash,),
    ).fetchone()
    if not row:
        return None, None
    if int(row["session_expires_at"]) <= int(time.time()):
        database().execute("DELETE FROM dashboard_sessions WHERE token_hash=?", (token_hash,))
        database().commit()
        return None, None
    return row, token_hash


async def dashboard_access_token(session_row, token_hash: str) -> str | None:
    now = int(time.time())
    current = str(session_row["access_token"])
    if int(session_row["access_expires_at"]) > now + 60:
        return current
    refresh_token = session_row["refresh_token"]
    if not refresh_token:
        return None
    try:
        async with aiohttp.ClientSession() as http:
            async with http.post(
                f"{DISCORD_API_BASE}/oauth2/token",
                data={
                    "client_id": DISCORD_CLIENT_ID,
                    "client_secret": DISCORD_CLIENT_SECRET,
                    "grant_type": "refresh_token",
                    "refresh_token": str(refresh_token),
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            ) as response:
                data = await response.json(content_type=None)
                if response.status != 200 or not data.get("access_token"):
                    log.warning("Discord OAuth refresh rejected with HTTP %s", response.status)
                    return None
        new_access = str(data["access_token"])
        new_refresh = str(data.get("refresh_token") or refresh_token)
        expires_at = now + max(60, int(data.get("expires_in", 604800)))
        database().execute(
            """UPDATE dashboard_sessions SET access_token=?,refresh_token=?,access_expires_at=?
               WHERE token_hash=?""",
            (new_access, new_refresh, expires_at, token_hash),
        )
        database().commit()
        return new_access
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        log.exception("No se pudo renovar la sesión OAuth de Discord")
        return None


async def dashboard_user_guilds(request: web.Request):
    session_row, token_hash = dashboard_session(request)
    if not session_row:
        return None, None, web.json_response({"error": "unauthorized"}, status=401)
    access_token = await dashboard_access_token(session_row, token_hash)
    if not access_token:
        return None, None, web.json_response(
            {"error": "session_expired", "message": "Vuelve a iniciar sesión con Discord."},
            status=401,
        )
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(
                f"{DISCORD_API_BASE}/users/@me/guilds",
                headers={"Authorization": f"Bearer {access_token}"},
            ) as response:
                guilds = await response.json(content_type=None)
                if response.status != 200 or not isinstance(guilds, list):
                    return None, None, web.json_response(
                        {"error": "discord_guild_lookup_failed"},
                        status=502,
                    )
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        log.exception("No se pudieron consultar los servidores del usuario")
        return None, None, web.json_response({"error": "discord_unavailable"}, status=503)
    return session_row, guilds, None


def discord_can_manage_guild(guild: dict) -> bool:
    try:
        permissions = int(guild.get("permissions", "0"))
    except (TypeError, ValueError):
        permissions = 0
    return bool(guild.get("owner")) or bool(permissions & (1 << 3)) or bool(permissions & (1 << 5))


async def api_auth_me(request: web.Request) -> web.Response:
    session_row, token_hash = dashboard_session(request)
    if not session_row:
        return web.json_response({"error": "unauthorized"}, status=401)
    return web.json_response({
        "user": {
            "id": str(session_row["user_id"]),
            "username": str(session_row["username"]),
            "avatar": session_row["avatar"],
        }
    })


async def api_auth_logout(request: web.Request) -> web.Response:
    session_row, token_hash = dashboard_session(request)
    if token_hash:
        database().execute("DELETE FROM dashboard_sessions WHERE token_hash=?", (token_hash,))
        database().commit()
    return web.json_response({"ok": True})


async def api_dashboard_guilds(request: web.Request) -> web.Response:
    session_row, guilds, error = await dashboard_user_guilds(request)
    if error:
        return error
    bot_ids = {str(guild.id) for guild in bot.guilds}
    manageable = [
        {
            "id": str(guild.get("id", "")),
            "name": str(guild.get("name", "Servidor")),
            "icon": guild.get("icon"),
            "owner": bool(guild.get("owner")),
            "botInstalled": str(guild.get("id", "")) in bot_ids,
        }
        for guild in guilds
        if guild.get("id") and discord_can_manage_guild(guild)
    ]
    manageable.sort(key=lambda item: (not item["botInstalled"], item["name"].lower()))
    return web.json_response({"guilds": manageable, "bot_client_id": DISCORD_CLIENT_ID})


async def dashboard_authorize_guild(request: web.Request):
    guild_id = request.match_info.get("guild_id", "")
    if not guild_id.isdigit():
        return None, web.json_response({"error": "invalid_guild_id"}, status=400)
    _, guilds, error = await dashboard_user_guilds(request)
    if error:
        return None, error
    selected = next((g for g in guilds if str(g.get("id")) == guild_id), None)
    if not selected or not discord_can_manage_guild(selected):
        return None, web.json_response(
            {"error": "forbidden", "message": "No tienes permiso para administrar este servidor."},
            status=403,
        )
    if bot.get_guild(int(guild_id)) is None:
        return None, web.json_response(
            {"error": "bot_not_in_guild", "message": "Galaxy Pro todavía no está añadido a este servidor."},
            status=404,
        )
    return int(guild_id), None


def read_dashboard_settings(guild_id: int) -> dict:
    rows = database().execute(
        "SELECT key,value FROM settings WHERE guild_id=?",
        (guild_id,),
    ).fetchall()
    values = {}
    for row in rows:
        try:
            values[row["key"]] = json.loads(row["value"])
        except (TypeError, json.JSONDecodeError):
            continue
    return values


def guild_has_premium_feature(guild_id: int, feature: str) -> bool:
    row = database().execute(
        "SELECT 1 FROM dashboard_entitlements WHERE guild_id=? AND feature=?",
        (guild_id, feature),
    ).fetchone()
    return row is not None


async def require_premium(interaction: discord.Interaction, feature: str) -> bool:
    if not interaction.guild or not guild_has_premium_feature(interaction.guild.id, feature):
        feature_name = PREMIUM_FEATURES.get(feature, "esta función Premium")
        await interaction.response.send_message(
            f"🔒 **{feature_name}** está bloqueado. Canjea un código en la sección Codes del dashboard.",
            ephemeral=True,
        )
        return False
    return True


def validate_dashboard_settings(values, guild_id: int | None = None):
    if not isinstance(values, dict) or len(values) > 40:
        return web.json_response({"error": "settings_object_required"}, status=400)
    unknown = [
        key for key in values
        if key not in DASHBOARD_SETTING_KEYS
        and not re.fullmatch(r"ticket_type_[a-z0-9_-]{1,32}", key)
    ]
    if unknown:
        return web.json_response({"error": "unsupported_settings", "keys": unknown}, status=400)
    if guild_id is not None:
        for key in values:
            feature = PREMIUM_SETTING_FEATURES.get(key)
            if feature is None and key.startswith("ticket_type_"):
                feature = "tickets_plus"
            if feature and not guild_has_premium_feature(guild_id, feature):
                return web.json_response({
                    "error": "premium_required",
                    "feature": feature,
                    "message": f"Esta opción requiere {PREMIUM_FEATURES[feature]}. Canjea un código en la sección Codes."
                }, status=403)
    for key, value in values.items():
        if isinstance(value, str) and len(value) > 3500:
            return web.json_response({"error": f"value_too_long:{key}"}, status=400)
        try:
            json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            return web.json_response({"error": f"invalid_value:{key}"}, status=400)
    return None


async def api_dashboard_guild_settings(request: web.Request) -> web.Response:
    guild_id, error = await dashboard_authorize_guild(request)
    if error:
        return error
    return web.json_response({"guild_id": str(guild_id), "settings": read_dashboard_settings(guild_id)})


async def api_dashboard_update_guild_settings(request: web.Request) -> web.Response:
    guild_id, error = await dashboard_authorize_guild(request)
    if error:
        return error
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    values = payload.get("settings") if isinstance(payload, dict) and "settings" in payload else payload
    validation_error = validate_dashboard_settings(values, guild_id)
    if validation_error:
        return validation_error
    for key, value in values.items():
        set_setting(guild_id, key, value)
    return web.json_response({"ok": True, "updated": list(values.keys())})


async def dashboard_bot_owner(request: web.Request):
    session_row, _ = dashboard_session(request)
    if not session_row:
        return None, web.json_response({"error": "unauthorized"}, status=401)
    try:
        allowed = await bot.is_owner(discord.Object(id=int(session_row["user_id"])))
    except (discord.HTTPException, TypeError, ValueError):
        log.exception("No se pudo verificar el propietario de Galaxy Pro")
        allowed = False
    if not allowed:
        return None, web.json_response({
            "error": "owner_only",
            "message": "Solo el propietario de Galaxy Pro puede administrar códigos."
        }, status=403)
    return session_row, None


async def api_dashboard_codes(request: web.Request) -> web.Response:
    _, error = await dashboard_bot_owner(request)
    if error:
        return error
    rows = database().execute(
        """SELECT code_preview,label,features,max_uses,uses,expires_at,created_at
           FROM dashboard_codes ORDER BY created_at DESC LIMIT 100"""
    ).fetchall()
    codes = []
    for row in rows:
        try:
            features = json.loads(row["features"])
        except (TypeError, json.JSONDecodeError):
            features = []
        codes.append({
            "code_preview": row["code_preview"],
            "label": row["label"],
            "features": features,
            "max_uses": int(row["max_uses"]),
            "uses": int(row["uses"]),
            "expires_at": row["expires_at"],
            "created_at": int(row["created_at"]),
        })
    return web.json_response({"codes": codes, "features": PREMIUM_FEATURES})


async def api_dashboard_create_code(request: web.Request) -> web.Response:
    session_row, error = await dashboard_bot_owner(request)
    if error:
        return error
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    if not isinstance(payload, dict):
        return web.json_response({"error": "invalid_payload"}, status=400)
    features = payload.get("features")
    if not isinstance(features, list):
        return web.json_response({"error": "features_required"}, status=400)
    features = sorted(set(str(item) for item in features))
    if not features or any(item not in PREMIUM_FEATURES for item in features):
        return web.json_response({"error": "invalid_features"}, status=400)
    try:
        max_uses = int(payload.get("max_uses", 1))
        days_valid = int(payload.get("days_valid", 0))
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_limits"}, status=400)
    if not 1 <= max_uses <= 1000 or not 0 <= days_valid <= 3650:
        return web.json_response({"error": "invalid_limits"}, status=400)
    label = str(payload.get("label", "")).strip()[:80]
    code = f"GALAXY-{secrets.token_hex(4).upper()}-{secrets.token_hex(4).upper()}"
    code_hash = dashboard_token_hash(code)
    now = int(time.time())
    expires_at = now + days_valid * 86400 if days_valid else None
    database().execute(
        """INSERT INTO dashboard_codes(
             code_hash,code_preview,label,features,max_uses,uses,expires_at,created_at,created_by
           ) VALUES(?,?,?,?,?,0,?,?,?)""",
        (
            code_hash, code[-4:], label, json.dumps(features),
            max_uses, expires_at, now, str(session_row["user_id"]),
        ),
    )
    database().commit()
    return web.json_response({
        "ok": True,
        "code": code,
        "code_preview": code[-4:],
        "label": label,
        "features": features,
        "max_uses": max_uses,
        "expires_at": expires_at,
    })


async def api_dashboard_guild_entitlements(request: web.Request) -> web.Response:
    guild_id, error = await dashboard_authorize_guild(request)
    if error:
        return error
    rows = database().execute(
        "SELECT feature FROM dashboard_entitlements WHERE guild_id=? ORDER BY feature",
        (guild_id,),
    ).fetchall()
    return web.json_response({
        "guild_id": str(guild_id),
        "features": [str(row["feature"]) for row in rows],
        "feature_labels": PREMIUM_FEATURES,
    })


async def api_dashboard_redeem_code(request: web.Request) -> web.Response:
    guild_id, error = await dashboard_authorize_guild(request)
    if error:
        return error
    session_row, _ = dashboard_session(request)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    code = str(payload.get("code", "") if isinstance(payload, dict) else "").strip().upper()
    if code == "THEFREE":
        connection = database()
        now = int(time.time())
        code_hash = dashboard_token_hash("THEFREE")
        granted = []
        try:
            connection.execute("BEGIN IMMEDIATE")
            for feature in PREMIUM_FEATURES:
                cursor = connection.execute(
                    """INSERT OR IGNORE INTO dashboard_entitlements(
                         guild_id,feature,code_hash,redeemed_by,redeemed_at
                       ) VALUES(?,?,?,?,?)""",
                    (guild_id, feature, code_hash, str(session_row["user_id"]), now),
                )
                if cursor.rowcount:
                    granted.append(feature)
            connection.commit()
        except sqlite3.Error:
            connection.rollback()
            log.exception("No se pudo aplicar el código especial THEFREE")
            return web.json_response({
                "error": "redemption_failed",
                "message": "No se pudo desbloquear Premium en este momento."
            }, status=500)
        current = database().execute(
            "SELECT feature FROM dashboard_entitlements WHERE guild_id=? ORDER BY feature",
            (guild_id,),
        ).fetchall()
        return web.json_response({
            "ok": True,
            "special": True,
            "unlocked": granted,
            "features": [str(item["feature"]) for item in current],
            "message": "THEFREE ha activado todas las funciones Premium para este servidor."
        })
    if not re.fullmatch(r"GALAXY-[A-F0-9]{8}-[A-F0-9]{8}", code):
        return web.json_response({"error": "invalid_code", "message": "El formato del código no es válido."}, status=400)
    code_hash = dashboard_token_hash(code)
    now = int(time.time())
    connection = database()
    try:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT * FROM dashboard_codes WHERE code_hash=?", (code_hash,)
        ).fetchone()
        if row is None:
            connection.rollback()
            return web.json_response({"error": "invalid_code", "message": "El código no existe."}, status=404)
        if row["expires_at"] is not None and int(row["expires_at"]) <= now:
            connection.rollback()
            return web.json_response({"error": "expired_code", "message": "Este código ya ha caducado."}, status=410)
        if int(row["uses"]) >= int(row["max_uses"]):
            connection.rollback()
            return web.json_response({"error": "code_exhausted", "message": "Este código ya alcanzó su límite de canjes."}, status=409)
        previous = connection.execute(
            "SELECT 1 FROM dashboard_code_redemptions WHERE code_hash=? AND guild_id=?",
            (code_hash, guild_id),
        ).fetchone()
        if previous:
            connection.rollback()
            return web.json_response({"error": "already_redeemed", "message": "Este código ya fue canjeado en este servidor."}, status=409)
        features = json.loads(row["features"])
        granted = []
        for feature in features:
            cursor = connection.execute(
                """INSERT OR IGNORE INTO dashboard_entitlements(
                     guild_id,feature,code_hash,redeemed_by,redeemed_at
                   ) VALUES(?,?,?,?,?)""",
                (guild_id, feature, code_hash, str(session_row["user_id"]), now),
            )
            if cursor.rowcount:
                granted.append(feature)
        connection.execute(
            "INSERT INTO dashboard_code_redemptions(code_hash,guild_id,redeemed_by,redeemed_at) VALUES(?,?,?,?)",
            (code_hash, guild_id, str(session_row["user_id"]), now),
        )
        connection.execute(
            "UPDATE dashboard_codes SET uses=uses+1 WHERE code_hash=?", (code_hash,)
        )
        connection.commit()
    except (sqlite3.Error, ValueError, TypeError):
        connection.rollback()
        log.exception("No se pudo canjear un código Premium")
        return web.json_response({"error": "redemption_failed", "message": "No se pudo canjear el código. Inténtalo de nuevo."}, status=500)
    current = database().execute(
        "SELECT feature FROM dashboard_entitlements WHERE guild_id=? ORDER BY feature",
        (guild_id,),
    ).fetchall()
    return web.json_response({
        "ok": True,
        "unlocked": granted,
        "features": [str(item["feature"]) for item in current],
    })


async def api_health(request: web.Request) -> web.Response:
    return web.json_response({"name": "Galaxy Pro", "status": "online", "guilds": len(bot.guilds)})


async def api_guilds(request: web.Request) -> web.Response:
    if not api_authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    return web.json_response({
        "guilds": [
            {"id": str(guild.id), "name": guild.name,
             "icon": guild.icon.url if guild.icon else None,
             "member_count": guild.member_count}
            for guild in bot.guilds
        ]
    })


async def api_guild_settings(request: web.Request) -> web.Response:
    if not api_authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_guild_id"}, status=400)
    if bot.get_guild(guild_id) is None:
        return web.json_response({"error": "bot_not_in_guild"}, status=404)
    return web.json_response({"guild_id": str(guild_id), "settings": read_dashboard_settings(guild_id)})


async def api_update_guild_settings(request: web.Request) -> web.Response:
    if not api_authorized(request):
        return web.json_response({"error": "unauthorized"}, status=401)
    try:
        guild_id = int(request.match_info["guild_id"])
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid_guild_id"}, status=400)
    if bot.get_guild(guild_id) is None:
        return web.json_response({"error": "bot_not_in_guild"}, status=404)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"error": "invalid_json"}, status=400)
    values = payload.get("settings") if isinstance(payload, dict) else None
    validation_error = validate_dashboard_settings(values, guild_id)
    if validation_error:
        return validation_error
    for key, value in values.items():
        set_setting(guild_id, key, value)
    return web.json_response({"ok": True, "updated": list(values.keys())})


async def api_options(request: web.Request) -> web.Response:
    return web.Response(status=204)


async def start_dashboard_api(bot_instance: commands.Bot) -> None:
    ensure_dashboard_tables()
    app = web.Application(client_max_size=32 * 1024, middlewares=[dashboard_cors])
    app.router.add_route("OPTIONS", "/{tail:.*}", api_options)
    app.router.add_get("/health", api_health)
    app.router.add_get("/api/auth/login", api_auth_login)
    app.router.add_get("/api/auth/callback", api_auth_callback)
    app.router.add_get("/api/auth/me", api_auth_me)
    app.router.add_post("/api/auth/logout", api_auth_logout)
    app.router.add_get("/api/dashboard/guilds", api_dashboard_guilds)
    app.router.add_get("/api/dashboard/guilds/{guild_id}/settings", api_dashboard_guild_settings)
    app.router.add_patch("/api/dashboard/guilds/{guild_id}/settings", api_dashboard_update_guild_settings)
    app.router.add_get("/api/dashboard/guilds/{guild_id}/entitlements", api_dashboard_guild_entitlements)
    app.router.add_post("/api/dashboard/guilds/{guild_id}/codes/redeem", api_dashboard_redeem_code)
    app.router.add_get("/api/dashboard/codes", api_dashboard_codes)
    app.router.add_post("/api/dashboard/codes", api_dashboard_create_code)
    # Endpoints privados heredados para integraciones servidor-a-servidor.
    app.router.add_get("/api/v1/guilds", api_guilds)
    app.router.add_get("/api/v1/guilds/{guild_id}/settings", api_guild_settings)
    app.router.add_patch("/api/v1/guilds/{guild_id}/settings", api_update_guild_settings)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=DASHBOARD_API_PORT)
    await site.start()
    bot_instance.dashboard_api_runner = runner
    log.info("Dashboard API iniciada en puerto %s", DASHBOARD_API_PORT)


intents = discord.Intents.default()
intents.members = True
intents.message_content = True
intents.invites = True

class GalaxyProBot(commands.Bot):
    async def close(self) -> None:
        runner = getattr(self, "dashboard_api_runner", None)
        if runner is not None:
            await runner.cleanup()
        await super().close()

    async def setup_hook(self) -> None:
        database()
        try:
            await start_dashboard_api(self)
        except OSError:
            log.exception("No se pudo iniciar la API del dashboard")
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


bot = GalaxyProBot(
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
    log.info("Galaxy Pro conectado como %s (%s)", bot.user, bot.user.id if bot.user else "?")
    if not giveaway_checker.is_running():
        giveaway_checker.start()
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

    if used_invite and used_invite.inviter and get_setting(guild.id, "invites_enabled", True) and guild_has_premium_feature(guild.id, "community_plus"):
        database().execute(
            """INSERT INTO invites(guild_id,user_id,count) VALUES(?,?,1)
               ON CONFLICT(guild_id,user_id) DO UPDATE SET count=count+1""",
            (guild.id, used_invite.inviter.id),
        )
        database().commit()

    welcome_id = get_setting(guild.id, "welcome_channel_id")
    welcome_channel = guild.get_channel(int(welcome_id)) if welcome_id else None
    if isinstance(welcome_channel, discord.TextChannel):
        message = get_setting(guild.id, "welcome_text", "¡Bienvenido {user} a **{server}**!")
        await welcome_channel.send(embed=embed("Bienvenido", render_text(message, member), guild_id=guild.id))
    role_id = get_setting(guild.id, "autorole_id")
    role = guild.get_role(int(role_id)) if role_id else None
    if role and role < guild.me.top_role:
        try:
            await member.add_roles(role, reason="Autorol de Galaxy Pro")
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
        message = get_setting(member.guild.id, "goodbye_text", "{username} ha salido de {server}.")
        await channel.send(embed=embed("Hasta pronto", render_text(message, member), guild_id=member.guild.id))
    await send_log(member.guild, "Miembro salió", f"**Usuario:** {member} ({member.id})")


@bot.event
async def on_member_update(before: discord.Member, after: discord.Member) -> None:
    if before.premium_since is None and after.premium_since is not None:
        channel_id = get_setting(after.guild.id, "boost_channel_id")
        channel = after.guild.get_channel(int(channel_id)) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            message = get_setting(
                after.guild.id,
                "boost_text",
                "Gracias {user} por impulsar **{server}**. ¡Se agradece muchísimo!",
            )
            await channel.send(embed=embed("Nuevo impulso", render_text(message, after), guild_id=after.guild.id))
        await send_log(after.guild, "Nuevo boost", after.mention)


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
                automod_plus = guild_has_premium_feature(message.guild.id, "automod_plus")
                bad_word = filtered_word(message.content, message.guild.id) if automod_plus and get_setting(message.guild.id, "automod_words_enabled", True) else None
                invite_block = automod_plus and get_setting(message.guild.id, "automod_invites", False) and bool(
                    re.search(r"(discord\.gg/|discord(?:app)?\.com/invite/)", message.content, re.I)
                )
                links_block = automod_plus and get_setting(message.guild.id, "automod_links", False) and bool(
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
                            await member.timeout(timedelta(minutes=5), reason="Reincidencia en AutoMod de Galaxy Pro")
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
        if get_setting(message.guild.id, "levels_enabled", False) and guild_has_premium_feature(message.guild.id, "community_plus") and now - xp_cooldowns.get(key, 0) >= 60:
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

setup_group = app_commands.Group(name="setup", description="Configura los sistemas de Galaxy Pro")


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
                categoria = await guild.create_category("Tickets", reason="Configuración de Galaxy Pro")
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


@setup_group.command(name="boost", description="Configura los agradecimientos por boosts.")
async def setup_boost(interaction: discord.Interaction, canal: discord.TextChannel, mensaje: str = "Gracias {user} por impulsar **{server}**. ¡Se agradece muchísimo!") -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "boost_channel_id", canal.id)
    set_setting(interaction.guild.id, "boost_text", mensaje[:1500])
    await interaction.response.send_message(f"Anuncios de boosts configurados en {canal.mention}.", ephemeral=True)


@setup_group.command(name="logs", description="Configura el canal de registros del servidor.")
async def setup_logs(interaction: discord.Interaction, canal: discord.TextChannel) -> None:
    if not await staff_only(interaction):
        return
    set_setting(interaction.guild.id, "logs_channel_id", canal.id)
    await interaction.response.send_message(f"Los registros se enviarán a {canal.mention}.", ephemeral=True)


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
    if (palabras or invitaciones or enlaces) and not await require_premium(interaction, "automod_plus"):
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
    if activado and not await require_premium(interaction, "community_plus"):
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
    if activado and not await require_premium(interaction, "community_plus"):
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
    "canal_transcripciones": ("transcript_channel_id", "text_channel"),
    "canal_valoraciones": ("ratings_channel_id", "text_channel"),
    "canal_bienvenidas": ("welcome_channel_id", "text_channel"),
    "texto_bienvenida": ("welcome_text", "text"),
    "canal_despedidas": ("goodbye_channel_id", "text_channel"),
    "texto_despedida": ("goodbye_text", "text"),
    "canal_boost": ("boost_channel_id", "text_channel"),
    "texto_boost": ("boost_text", "text"),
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


@bot.tree.command(name="configurar", description="Cambia los ajustes de Galaxy Pro desde Discord.")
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
    required_feature = PREMIUM_SETTING_FEATURES.get(setting_key)
    if required_feature and not await require_premium(interaction, required_feature):
        return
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
                title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | Galaxy Pro")
                description = get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento.")
                chosen_color = get_setting(interaction.guild.id, "embed_color", "#8B5CF6")
                card = embed(title, description, discord.Color(int(chosen_color.lstrip("#"), 16)))
                card.add_field(
                    name="Departamentos disponibles",
                    value="\n".join(f"{emoji} **{label}** — {desc}" for label, desc, emoji, _q in get_ticket_categories(interaction.guild.id).values()) or "No hay categorías activas. Activa alguna con /ticket-personalizar.",
                    inline=False,
                )
                card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "Galaxy Pro | Centro de soporte")[:2048])
                await message.edit(embed=card, view=TicketPanelView(interaction.guild.id))
            except (discord.HTTPException, ValueError):
                pass

    await interaction.response.send_message(f"Configuración guardada: {key} → {display_value}", ephemeral=True)


@bot.tree.command(name="config-lista", description="Muestra la configuración actual de Galaxy Pro.")
async def config_lista(interaction: discord.Interaction) -> None:
    if not await staff_only(interaction):
        return
    guild_id = interaction.guild.id
    lines = []
    for label, key in [
        ("Rol Staff", "staff_role_id"),
        ("Categoría de tickets", "ticket_category_id"),
        ("Transcripciones", "transcript_channel_id"),
        ("Valoraciones", "ratings_channel_id"),
        ("Bienvenidas", "welcome_channel_id"),
        ("Despedidas", "goodbye_channel_id"),
        ("Boosts", "boost_channel_id"),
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
        f"**Máximo de tickets abiertos:** {get_setting(guild_id, 'ticket_max_open', 1)}",
        f"**Color de paneles:** {get_setting(guild_id, 'embed_color', '#8B5CF6')}",
        f"**Mención de Staff en tickets:** {'Activada' if get_setting(guild_id, 'ticket_ping_staff', True) else 'Desactivada'}",
        f"**Prefijo de canales de ticket:** {get_setting(guild_id, 'ticket_channel_prefix', 'ticket')}",
        f"**Pie del panel:** {get_setting(guild_id, 'ticket_panel_footer', 'Galaxy Pro | Centro de soporte')}",
    ])
    await interaction.response.send_message(embed=embed("Galaxy Pro | Configuración", "\n".join(lines), guild_id=guild_id), ephemeral=True)


@bot.tree.command(name="ticket-personalizar", description="Personaliza nombre, emoji, descripción o formulario de un departamento.")
@app_commands.describe(
    categoria="Clave del departamento, por ejemplo soporte, reporte o colaboraciones",
    nombre="Nombre que aparecerá en el panel",
    descripcion="Descripción que verá el usuario",
    emoji="Emoji Unicode para el panel, por ejemplo 🎫 o 🛒",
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
    if not await require_premium(interaction, "tickets_plus"):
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
        if not clean_emoji or "<" in clean_emoji or ">" in clean_emoji:
            return await interaction.response.send_message("Usa un emoji Unicode normal, no una mención de emoji personalizado.", ephemeral=True)
        current["emoji"] = clean_emoji[:8]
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
            title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | Galaxy Pro")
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
    emoji: str = "📁",
    pregunta: str = "Describe tu solicitud.",
) -> None:
    if not await staff_only(interaction):
        return
    if not await require_premium(interaction, "tickets_plus"):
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
            title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | Galaxy Pro")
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
            card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "Galaxy Pro | Centro de soporte")[:2048])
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
    title = get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | Galaxy Pro")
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
    card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "Galaxy Pro | Centro de soporte")[:2048])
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
    if not await require_premium(interaction, "appearance_plus"):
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
                get_setting(interaction.guild.id, "ticket_panel_title", "Centro de soporte | Galaxy Pro"),
                get_setting(interaction.guild.id, "ticket_panel_description", "Selecciona un departamento."),
                discord.Color(int(chosen_color.lstrip("#"), 16)),
            )
            card.add_field(name="Departamentos disponibles", value="\n".join(
                f"{emoji} **{label}** — {desc}" for label, desc, emoji, _q in get_ticket_categories(interaction.guild.id).values()
            ), inline=False)
            card.set_footer(text=get_setting(interaction.guild.id, "ticket_panel_footer", "Galaxy Pro | Centro de soporte")[:2048])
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
    card = embed("Diagnóstico de tickets", "\n".join(("✅ " if ok else "❌ ") + name for name, ok in checks), discord.Color.green() if all(ok for _, ok in checks) else discord.Color.orange())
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


@bot.tree.command(name="lock", description="Bloquea el canal para @everyone.")
@app_commands.checks.has_permissions(manage_channels=True)
async def lock(interaction: discord.Interaction, motivo: str = "Canal cerrado temporalmente") -> None:
    overwrite = interaction.channel.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = False
    await interaction.channel.set_permissions(interaction.guild.default_role, overwrite=overwrite, reason=motivo)
    await interaction.response.send_message(f"🔒 Canal bloqueado por {interaction.user.mention}. Motivo: {motivo}")


@bot.tree.command(name="unlock", description="Vuelve a permitir mensajes en el canal.")
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock(interaction: discord.Interaction) -> None:
    overwrite = interaction.channel.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = None
    await interaction.channel.set_permissions(interaction.guild.default_role, overwrite=overwrite)
    await interaction.response.send_message("🔓 Canal desbloqueado.")


@bot.tree.command(name="automod-palabras", description="Consulta, añade o elimina términos del filtro.")
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.choices(accion=[
    app_commands.Choice(name="Ver lista", value="ver"),
    app_commands.Choice(name="Añadir", value="añadir"),
    app_commands.Choice(name="Eliminar", value="eliminar"),
])
async def automod_words(interaction: discord.Interaction, accion: app_commands.Choice[str], palabra: str = None) -> None:
    if not await require_premium(interaction, "automod_plus"):
        return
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
    if not await require_premium(interaction, "community_plus"):
        return
    target = miembro or interaction.user
    row = database().execute(
        "SELECT count FROM invites WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, target.id),
    ).fetchone()
    count = int(row["count"]) if row else 0
    await interaction.response.send_message(embed=embed("Invitaciones", f"{target.mention} tiene **{count}** invitación(es).", guild_id=interaction.guild.id))


@bot.tree.command(name="topinvites", description="Muestra el ranking de invitaciones.")
async def topinvites(interaction: discord.Interaction) -> None:
    if not await require_premium(interaction, "community_plus"):
        return
    rows = database().execute(
        "SELECT user_id,count FROM invites WHERE guild_id=? ORDER BY count DESC LIMIT 10",
        (interaction.guild.id,),
    ).fetchall()
    text = "\n".join(f"**{index}.** <@{row['user_id']}> — {row['count']} invitaciones" for index, row in enumerate(rows, 1))
    await interaction.response.send_message(embed=embed("Top invitaciones", text or "Todavía no hay invitaciones registradas.", guild_id=interaction.guild.id))


@bot.tree.command(name="sugerencia", description="Publica una sugerencia para la comunidad.")
@app_commands.describe(idea="Describe tu propuesta")
async def sugerencia(interaction: discord.Interaction, idea: str) -> None:
    destination_id = get_setting(interaction.guild.id, "suggestions_channel_id")
    destination = interaction.guild.get_channel(int(destination_id)) if destination_id else interaction.channel
    card = embed("Nueva sugerencia", f"**Propuesta de:** {interaction.user.mention}\n\n{idea[:3000]}", guild_id=interaction.guild.id)
    card.add_field(name="Votos", value="👍 0  ·  👎 0", inline=False)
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
    number_emojis = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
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
        "🎉 Sorteo | " + premio,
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


@bot.tree.command(name="drop", description="Publica un premio limitado para que alguien lo reclame.")
async def drop(interaction: discord.Interaction, premio: str, cantidad: app_commands.Range[int, 1, 100] = 1) -> None:
    if not await staff_only(interaction):
        return
    card = embed("Drop disponible", f"**Premio:** {premio}\n**Unidades:** {cantidad}\nContacta con el Staff para reclamarlo.", guild_id=interaction.guild.id)
    await interaction.channel.send(embed=card)
    await interaction.response.send_message("Drop publicado.", ephemeral=True)


@bot.tree.command(name="nivel", description="Consulta el nivel y la experiencia de un miembro.")
async def nivel(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    if not await require_premium(interaction, "community_plus"):
        return
    target = miembro or interaction.user
    row = database().execute(
        "SELECT xp,level FROM levels WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, target.id),
    ).fetchone()
    xp = int(row["xp"]) if row else 0
    level = int(row["level"]) if row else 0
    await interaction.response.send_message(embed=embed("Nivel", f"{target.mention}\n**Nivel:** {level}\n**XP:** {xp}", guild_id=interaction.guild.id))


@bot.tree.command(name="topniveles", description="Muestra el ranking de experiencia.")
async def topniveles(interaction: discord.Interaction) -> None:
    if not await require_premium(interaction, "community_plus"):
        return
    rows = database().execute(
        "SELECT user_id,xp,level FROM levels WHERE guild_id=? ORDER BY xp DESC LIMIT 10",
        (interaction.guild.id,),
    ).fetchall()
    text = "\n".join(
        f"**{index}.** <@{row['user_id']}> — nivel {row['level']} ({row['xp']} XP)"
        for index, row in enumerate(rows, 1)
    )
    await interaction.response.send_message(embed=embed("Top niveles", text or "Aún no hay datos.", guild_id=interaction.guild.id))


# ---------------------------------------------------------------------------
# ECONOMÍA Y MINIJUEGOS — moneda virtual independiente por servidor.
# ---------------------------------------------------------------------------

CURRENCY = "Galaxy Coins"
STARTING_BALANCE = 500
DAILY_REWARD = 250
WORK_COOLDOWN = 1800
SHOP_ITEMS = {
    "cofre": ("Cofre estelar", 450, "Un cofre coleccionable."),
    "pocion": ("Poción energética", 250, "Una poción para tu colección."),
    "gema": ("Gema galáctica", 1200, "Una gema rara de la galaxia."),
}

def economy_account(guild_id: int, user_id: int):
    connection = database()
    connection.execute(
        "INSERT OR IGNORE INTO economy(guild_id,user_id,wallet,bank) VALUES(?,?,?,0)",
        (guild_id, user_id, STARTING_BALANCE),
    )
    connection.commit()
    return connection.execute(
        "SELECT * FROM economy WHERE guild_id=? AND user_id=?", (guild_id, user_id)
    ).fetchone()

def economy_add(guild_id: int, user_id: int, wallet: int = 0, bank: int = 0) -> None:
    economy_account(guild_id, user_id)
    database().execute(
        "UPDATE economy SET wallet=wallet+?, bank=bank+? WHERE guild_id=? AND user_id=?",
        (wallet, bank, guild_id, user_id),
    )
    database().commit()

def economy_charge(guild_id: int, user_id: int, amount: int) -> bool:
    row = economy_account(guild_id, user_id)
    if int(row["wallet"]) < amount:
        return False
    database().execute(
        "UPDATE economy SET wallet=wallet-? WHERE guild_id=? AND user_id=?",
        (amount, guild_id, user_id),
    )
    database().commit()
    return True

def economy_embed(title: str, description: str, guild_id: int) -> discord.Embed:
    card = embed(title, description, guild_id=guild_id)
    card.set_footer(text=f"Galaxy Pro • {CURRENCY}")
    return card

async def require_economy(interaction: discord.Interaction, games: bool = False) -> bool:
    if not interaction.guild:
        await interaction.response.send_message("Este comando solo está disponible en un servidor.", ephemeral=True)
        return False
    if not await require_premium(interaction, "community_plus"):
        return False
    setting = "games_enabled" if games else "economy_enabled"
    if get_setting(interaction.guild.id, setting, True) is False:
        await interaction.response.send_message("Este módulo está desactivado desde el dashboard.", ephemeral=True)
        return False
    return True

@bot.tree.command(name="balance", description="Consulta tu saldo o el de otro miembro.")
async def balance(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    if not await require_economy(interaction):
        return
    target = miembro or interaction.user
    row = economy_account(interaction.guild.id, target.id)
    card = economy_embed(
        f"Saldo de {target.display_name}",
        f"**Cartera:** {int(row['wallet']):,} {CURRENCY}\n"
        f"**Banco:** {int(row['bank']):,} {CURRENCY}\n"
        f"**Total:** {int(row['wallet']) + int(row['bank']):,} {CURRENCY}",
        interaction.guild.id,
    )
    card.set_thumbnail(url=target.display_avatar.url)
    await interaction.response.send_message(embed=card)

@bot.tree.command(name="daily", description="Reclama tu recompensa diaria.")
async def daily(interaction: discord.Interaction) -> None:
    if not await require_economy(interaction):
        return
    row = economy_account(interaction.guild.id, interaction.user.id)
    now = int(time.time())
    remaining = 86400 - (now - int(row["last_daily"]))
    if remaining > 0:
        hours, remainder = divmod(remaining, 3600)
        return await interaction.response.send_message(
            f"Ya reclamaste tu recompensa. Vuelve en **{hours} h {remainder // 60} min**.",
            ephemeral=True,
        )
    database().execute(
        "UPDATE economy SET wallet=wallet+?, last_daily=? WHERE guild_id=? AND user_id=?",
        (DAILY_REWARD, now, interaction.guild.id, interaction.user.id),
    )
    database().commit()
    await interaction.response.send_message(
        embed=economy_embed("Recompensa diaria", f"Has recibido **{DAILY_REWARD:,} {CURRENCY}**.", interaction.guild.id)
    )

@bot.tree.command(name="work", description="Trabaja para ganar monedas.")
async def work(interaction: discord.Interaction) -> None:
    if not await require_economy(interaction):
        return
    row = economy_account(interaction.guild.id, interaction.user.id)
    now = int(time.time())
    remaining = WORK_COOLDOWN - (now - int(row["last_work"]))
    if remaining > 0:
        minutes, seconds = divmod(remaining, 60)
        return await interaction.response.send_message(
            f"Necesitas descansar **{minutes} min {seconds} s** antes de volver a trabajar.",
            ephemeral=True,
        )
    reward = random.randint(75, 180)
    database().execute(
        "UPDATE economy SET wallet=wallet+?, last_work=? WHERE guild_id=? AND user_id=?",
        (reward, now, interaction.guild.id, interaction.user.id),
    )
    database().commit()
    await interaction.response.send_message(
        embed=economy_embed("Jornada completada", f"Has ganado **{reward:,} {CURRENCY}**.", interaction.guild.id)
    )

@bot.tree.command(name="pay", description="Envía monedas a otro miembro.")
async def pay(interaction: discord.Interaction, miembro: discord.Member, cantidad: app_commands.Range[int, 1, 1000000]) -> None:
    if not await require_economy(interaction):
        return
    if miembro.bot or miembro.id == interaction.user.id:
        return await interaction.response.send_message("Elige a otro miembro que no sea un bot.", ephemeral=True)
    economy_account(interaction.guild.id, interaction.user.id)
    economy_account(interaction.guild.id, miembro.id)
    connection = database()
    connection.execute("BEGIN IMMEDIATE")
    sender = connection.execute(
        "SELECT wallet FROM economy WHERE guild_id=? AND user_id=?",
        (interaction.guild.id, interaction.user.id),
    ).fetchone()
    if not sender or int(sender["wallet"]) < cantidad:
        connection.rollback()
        return await interaction.response.send_message("No tienes suficientes monedas en la cartera.", ephemeral=True)
    connection.execute(
        "UPDATE economy SET wallet=wallet-? WHERE guild_id=? AND user_id=?",
        (cantidad, interaction.guild.id, interaction.user.id),
    )
    connection.execute(
        "UPDATE economy SET wallet=wallet+? WHERE guild_id=? AND user_id=?",
        (cantidad, interaction.guild.id, miembro.id),
    )
    connection.commit()
    await interaction.response.send_message(
        embed=economy_embed("Transferencia realizada", f"{interaction.user.mention} envió **{cantidad:,} {CURRENCY}** a {miembro.mention}.", interaction.guild.id)
    )

@bot.tree.command(name="deposit", description="Guarda monedas de tu cartera en el banco.")
async def deposit(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 1000000]) -> None:
    if not await require_economy(interaction):
        return
    row = economy_account(interaction.guild.id, interaction.user.id)
    if int(row["wallet"]) < cantidad:
        return await interaction.response.send_message("No tienes esa cantidad en tu cartera.", ephemeral=True)
    database().execute(
        "UPDATE economy SET wallet=wallet-?, bank=bank+? WHERE guild_id=? AND user_id=?",
        (cantidad, cantidad, interaction.guild.id, interaction.user.id),
    )
    database().commit()
    await interaction.response.send_message(f"Has depositado **{cantidad:,} {CURRENCY}** en el banco.")

@bot.tree.command(name="withdraw", description="Retira monedas del banco a tu cartera.")
async def withdraw(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 1000000]) -> None:
    if not await require_economy(interaction):
        return
    row = economy_account(interaction.guild.id, interaction.user.id)
    if int(row["bank"]) < cantidad:
        return await interaction.response.send_message("No tienes esa cantidad en el banco.", ephemeral=True)
    database().execute(
        "UPDATE economy SET bank=bank-?, wallet=wallet+? WHERE guild_id=? AND user_id=?",
        (cantidad, cantidad, interaction.guild.id, interaction.user.id),
    )
    database().commit()
    await interaction.response.send_message(f"Has retirado **{cantidad:,} {CURRENCY}** del banco.")

@bot.tree.command(name="topcoins", description="Muestra el ranking de riqueza del servidor.")
async def topcoins(interaction: discord.Interaction) -> None:
    if not await require_economy(interaction):
        return
    rows = database().execute(
        "SELECT user_id, wallet+bank AS total FROM economy WHERE guild_id=? ORDER BY total DESC LIMIT 10",
        (interaction.guild.id,),
    ).fetchall()
    lines = [
        f"**{index}.** <@{row['user_id']}> — **{int(row['total']):,}** {CURRENCY}"
        for index, row in enumerate(rows, 1)
    ]
    await interaction.response.send_message(
        embed=economy_embed("Top Galaxy Coins", "\n".join(lines) or "Todavía no hay cuentas.", interaction.guild.id)
    )

@bot.tree.command(name="shop", description="Consulta la tienda de objetos virtuales.")
async def shop(interaction: discord.Interaction) -> None:
    if not await require_economy(interaction):
        return
    lines = [
        f"**{name}** — {key} — **{price:,} {CURRENCY}**\n{description}"
        for key, (name, price, description) in SHOP_ITEMS.items()
    ]
    await interaction.response.send_message(
        embed=economy_embed("Tienda galáctica", "\n\n".join(lines) + "\n\nUsa /buy para comprar.", interaction.guild.id)
    )

@bot.tree.command(name="buy", description="Compra un objeto de la tienda.")
@app_commands.choices(item=[
    app_commands.Choice(name="Cofre estelar", value="cofre"),
    app_commands.Choice(name="Poción energética", value="pocion"),
    app_commands.Choice(name="Gema galáctica", value="gema"),
])
async def buy(interaction: discord.Interaction, item: app_commands.Choice[str], cantidad: app_commands.Range[int, 1, 10] = 1) -> None:
    if not await require_economy(interaction):
        return
    name, price, description = SHOP_ITEMS[item.value]
    total = price * cantidad
    if not economy_charge(interaction.guild.id, interaction.user.id, total):
        return await interaction.response.send_message("No tienes suficientes monedas para esa compra.", ephemeral=True)
    database().execute(
        """INSERT INTO economy_inventory(guild_id,user_id,item_key,quantity) VALUES(?,?,?,?)
           ON CONFLICT(guild_id,user_id,item_key) DO UPDATE SET quantity=quantity+excluded.quantity""",
        (interaction.guild.id, interaction.user.id, item.value, cantidad),
    )
    database().commit()
    await interaction.response.send_message(f"Has comprado **{cantidad} × {name}** por **{total:,} {CURRENCY}**.")

@bot.tree.command(name="inventory", description="Muestra los objetos que has comprado.")
async def inventory(interaction: discord.Interaction, miembro: discord.Member = None) -> None:
    if not await require_economy(interaction):
        return
    target = miembro or interaction.user
    rows = database().execute(
        "SELECT item_key,quantity FROM economy_inventory WHERE guild_id=? AND user_id=? AND quantity>0",
        (interaction.guild.id, target.id),
    ).fetchall()
    lines = [
        f"**{SHOP_ITEMS[row['item_key']][0]}** × {row['quantity']}"
        for row in rows if row["item_key"] in SHOP_ITEMS
    ]
    await interaction.response.send_message(
        embed=economy_embed(f"Inventario de {target.display_name}", "\n".join(lines) or "No hay objetos todavía.", interaction.guild.id)
    )

def start_game_bet(guild_id: int, user_id: int, amount: int) -> bool:
    economy_account(guild_id, user_id)
    connection = database()
    connection.execute("BEGIN IMMEDIATE")
    row = connection.execute(
        "SELECT wallet FROM economy WHERE guild_id=? AND user_id=?",
        (guild_id, user_id),
    ).fetchone()
    if not row or int(row["wallet"]) < amount:
        connection.rollback()
        return False
    connection.execute(
        "UPDATE economy SET wallet=wallet-? WHERE guild_id=? AND user_id=?",
        (amount, guild_id, user_id),
    )
    connection.commit()
    return True

@bot.tree.command(name="coinflip", description="Apuesta monedas a cara o cruz.")
@app_commands.choices(eleccion=[
    app_commands.Choice(name="Cara", value="cara"),
    app_commands.Choice(name="Cruz", value="cruz"),
])
async def coinflip(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 10000], eleccion: app_commands.Choice[str]) -> None:
    if not await require_economy(interaction, games=True):
        return
    if not start_game_bet(interaction.guild.id, interaction.user.id, cantidad):
        return await interaction.response.send_message("No tienes suficientes monedas.", ephemeral=True)
    result = random.choice(["cara", "cruz"])
    won = result == eleccion.value
    payout = cantidad * 2 if won else 0
    if payout:
        economy_add(interaction.guild.id, interaction.user.id, wallet=payout)
    detail = f"Salió **{result.title()}**.\n" + (f"¡Ganaste **{payout:,} {CURRENCY}**!" if won else f"Perdiste **{cantidad:,} {CURRENCY}**.")
    await interaction.response.send_message(embed=economy_embed("Cara o cruz", detail, interaction.guild.id))

@bot.tree.command(name="slots", description="Prueba suerte en la máquina de símbolos.")
async def slots(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 10000]) -> None:
    if not await require_economy(interaction, games=True):
        return
    if not start_game_bet(interaction.guild.id, interaction.user.id, cantidad):
        return await interaction.response.send_message("No tienes suficientes monedas.", ephemeral=True)
    reels = random.choices(["⭐", "🍀", "💎", "🌙"], k=3)
    if reels[0] == reels[1] == reels[2]:
        multiplier = 5
    elif len(set(reels)) == 2:
        multiplier = 1.5
    else:
        multiplier = 0
    payout = int(cantidad * multiplier)
    if payout:
        economy_add(interaction.guild.id, interaction.user.id, wallet=payout)
    detail = " ".join(reels) + "\n"
    detail += f"¡Premio: **{payout:,} {CURRENCY}**!" if payout else f"No hubo premio. Perdiste **{cantidad:,} {CURRENCY}**."
    await interaction.response.send_message(embed=economy_embed("Máquina de símbolos", detail, interaction.guild.id))

@bot.tree.command(name="dice", description="Apuesta a un número del dado.")
async def dice(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 10000], numero: app_commands.Range[int, 1, 6]) -> None:
    if not await require_economy(interaction, games=True):
        return
    if not start_game_bet(interaction.guild.id, interaction.user.id, cantidad):
        return await interaction.response.send_message("No tienes suficientes monedas.", ephemeral=True)
    result = random.randint(1, 6)
    won = result == numero
    payout = cantidad * 5 if won else 0
    if payout:
        economy_add(interaction.guild.id, interaction.user.id, wallet=payout)
    detail = f"El dado cayó en **{result}**. "
    detail += f"¡Ganaste **{payout:,} {CURRENCY}**!" if won else f"Perdiste **{cantidad:,} {CURRENCY}**."
    await interaction.response.send_message(embed=economy_embed("Dado", detail, interaction.guild.id))

@bot.tree.command(name="rps", description="Juega piedra, papel o tijera por monedas.")
@app_commands.choices(eleccion=[
    app_commands.Choice(name="Piedra", value="piedra"),
    app_commands.Choice(name="Papel", value="papel"),
    app_commands.Choice(name="Tijera", value="tijera"),
])
async def rps(interaction: discord.Interaction, cantidad: app_commands.Range[int, 1, 10000], eleccion: app_commands.Choice[str]) -> None:
    if not await require_economy(interaction, games=True):
        return
    if not start_game_bet(interaction.guild.id, interaction.user.id, cantidad):
        return await interaction.response.send_message("No tienes suficientes monedas.", ephemeral=True)
    bot_choice = random.choice(["piedra", "papel", "tijera"])
    if eleccion.value == bot_choice:
        economy_add(interaction.guild.id, interaction.user.id, wallet=cantidad)
        detail = f"Empate: **{bot_choice}**. Se te devolvió la apuesta."
    elif (eleccion.value, bot_choice) in {("piedra", "tijera"), ("papel", "piedra"), ("tijera", "papel")}:
        payout = cantidad * 2
        economy_add(interaction.guild.id, interaction.user.id, wallet=payout)
        detail = f"El bot eligió **{bot_choice}**. ¡Ganaste **{payout:,} {CURRENCY}**!"
    else:
        detail = f"El bot eligió **{bot_choice}**. Perdiste **{cantidad:,} {CURRENCY}**."
    await interaction.response.send_message(embed=economy_embed("Piedra, papel o tijera", detail, interaction.guild.id))


# ---------------------------------------------------------------------------
# ADMINISTRACIÓN
# ---------------------------------------------------------------------------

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
    card.set_footer(text=f"Publicado por {interaction.user.display_name} · Galaxy Pro")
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
        f"**Entrada al servidor:** <t:{int(member.joined_at.timestamp())}:R>\n"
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


@bot.tree.command(name="ayuda", description="Muestra todos los sistemas principales de Galaxy Pro.")
async def ayuda(interaction: discord.Interaction) -> None:
    card = embed(
        "Galaxy Pro | Centro de ayuda",
        "**Configuración:** /setup tickets, /setup bienvenidas, /setup despedidas, /setup boost, /setup logs, /setup automod, /setup staff, /setup invitaciones, /setup niveles\n"
        "**Tickets:** /ticket-panel, /ticket-edit, /ticket-test, /ticket-add, /ticket-remove, /ticket-transfer, /p-pedir\n"
        "**Moderación:** /warn, /warnings, /warnings-reset, /timeout, /untimeout, /kick, /ban, /unban, /limpiar, /lock, /unlock, /automod-palabras\n"
        "**Comunidad:** /invites, /topinvites, /sugerencia, /encuesta, /sorteo, /drop, /nivel, /topniveles\n"
        "**Economía:** /balance, /daily, /work, /pay, /deposit, /withdraw, /topcoins, /shop, /buy, /inventory\n"
        "**Minijuegos:** /coinflip, /slots, /dice, /rps\n"
        "**Administración:** /anuncio, /autorol\n"
        "**Información:** /userinfo, /serverinfo, /ayuda\n\n"
        "Comandos de prefijo: !help y !status.",
        guild_id=interaction.guild.id,
    )
    await interaction.response.send_message(embed=card, ephemeral=True)


@bot.command(name="help")
async def prefix_help(ctx: commands.Context) -> None:
    await ctx.send(embed=embed("Galaxy Pro | Ayuda", "Usa /ayuda para ver los sistemas y comandos. Comandos de prefijo: !help y !status.", guild_id=ctx.guild.id if ctx.guild else None))



@bot.command(name="status")
async def prefix_status(ctx: commands.Context) -> None:
    await ctx.send(embed=embed("Estado de Galaxy Pro", f"En línea en **{len(bot.guilds)}** servidor(es). Latencia: **{round(bot.latency * 1000)} ms**.", guild_id=ctx.guild.id if ctx.guild else None))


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
