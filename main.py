# ============================================================
# CART3R SERVER MANAGER — ULTIMATE V1
# Bot Discord public et multi-serveurs
# Roblox réservé à la V2
# ============================================================

import os
import re
import time
import datetime as dt
from collections import defaultdict, deque

import discord
from discord import app_commands
from discord.ext import commands
import aiosqlite
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
DB_PATH = "cart3r_ultimate.db"

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN introuvable !")

PREFIX = "CART3R.JAILBREAK :"
RED = discord.Color.from_rgb(210, 25, 45)


# ============================================================
# BASE DE DONNÉES
# ============================================================

SCHEMA = """
CREATE TABLE IF NOT EXISTS guild_config (
    guild_id INTEGER PRIMARY KEY,
    log_channel_id INTEGER,
    welcome_channel_id INTEGER,
    anti_link INTEGER DEFAULT 0,
    anti_spam INTEGER DEFAULT 1,
    anti_raid INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mod_cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    moderator_id INTEGER NOT NULL,
    action TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.commit()


async def db_execute(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(query, params)
        await db.commit()


async def db_fetchall(query, params=()):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(query, params)
        rows = await cursor.fetchall()
        await cursor.close()
        return rows


async def ensure_guild(guild_id):
    await db_execute(
        "INSERT OR IGNORE INTO guild_config(guild_id) VALUES (?)",
        (guild_id,)
    )


async def get_config(guild_id):
    await ensure_guild(guild_id)

    rows = await db_fetchall(
        """
        SELECT log_channel_id, welcome_channel_id,
               anti_link, anti_spam, anti_raid
        FROM guild_config
        WHERE guild_id = ?
        """,
        (guild_id,)
    )

    row = rows[0]

    return {
        "log_channel_id": row[0],
        "welcome_channel_id": row[1],
        "anti_link": bool(row[2]),
        "anti_spam": bool(row[3]),
        "anti_raid": bool(row[4])
    }


async def set_config(guild_id, column, value):
    allowed = {
        "log_channel_id",
        "welcome_channel_id",
        "anti_link",
        "anti_spam",
        "anti_raid"
    }

    if column not in allowed:
        raise ValueError("Configuration inconnue")

    await ensure_guild(guild_id)

    await db_execute(
        f"UPDATE guild_config SET {column} = ? WHERE guild_id = ?",
        (value, guild_id)
    )


async def add_case(guild_id, user_id, moderator_id, action, reason):
    now = dt.datetime.now(dt.timezone.utc).isoformat()

    await db_execute(
        """
        INSERT INTO mod_cases
        (guild_id, user_id, moderator_id, action, reason, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (guild_id, user_id, moderator_id, action, reason, now)
    )


async def add_warning(guild_id, user_id, moderator_id, reason):
    now = dt.datetime.now(dt.timezone.utc).isoformat()

    await db_execute(
        """
        INSERT INTO warnings
        (guild_id, user_id, moderator_id, reason, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (guild_id, user_id, moderator_id, reason, now)
    )

    await add_case(
        guild_id, user_id, moderator_id, "WARN", reason
    )


# ============================================================
# OUTILS
# ============================================================

def make_embed(title, description=None):
    embed = discord.Embed(
        title=title,
        description=description,
        color=RED
    )

    embed.set_footer(
        text="CART3R SERVER MANAGER • ULTIMATE V1"
    )

    return embed


def is_higher(actor, target):
    if actor.id == actor.guild.owner_id:
        return True

    return (
        target.id != actor.id
        and actor.top_role > target.top_role
    )


async def send_log(guild, embed):
    cfg = await get_config(guild.id)

    channel_id = cfg["log_channel_id"]

    if not channel_id:
        return

    channel = guild.get_channel(channel_id)

    if channel is None:
        return

    try:
        await channel.send(embed=embed)
    except discord.Forbidden:
        pass


# ============================================================
# INITIALISATION DU BOT
# ============================================================

intents = discord.Intents.default()
intents.guilds = True
intents.members = True
intents.message_content = True


class CarterBot(commands.Bot):

    async def setup_hook(self):
        await init_db()

        synced = await self.tree.sync()

        print(
            f"CART3R : {len(synced)} commandes synchronisées."
        )


bot = CarterBot(
    command_prefix=commands.when_mentioned,
    intents=intents,
    help_command=None
)


# ============================================================
# MÉMOIRE ANTI-SPAM ET ANTI-RAID
# ============================================================

spam_cache = defaultdict(deque)
join_cache = defaultdict(deque)

link_pattern = re.compile(
    r"(https?://|www\.|discord\.gg/)",
    re.IGNORECASE
)


# ============================================================
# ÉVÉNEMENTS DU BOT
# ============================================================

@bot.event
async def on_ready():

    print(f"CART3R connecté : {bot.user}")

    print(
        f"Serveurs connectés : {len(bot.guilds)}"
    )

    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.watching,
            name=f"{len(bot.guilds)} serveurs • /aide"
        )
    )


@bot.event
async def on_guild_join(guild):

    await ensure_guild(guild.id)

    print(
        f"Nouveau serveur : {guild.name}"
    )


@bot.event
async def on_member_join(member):

    cfg = await get_config(member.guild.id)

    now = time.monotonic()

    history = join_cache[member.guild.id]

    history.append(now)

    while history and now - history[0] > 15:
        history.popleft()

    if cfg["anti_raid"] and len(history) >= 6:

        embed = make_embed(
            "🚨 ALERTE ANTI-RAID",
            f"{len(history)} arrivées en 15 secondes."
        )

        await send_log(member.guild, embed)

    welcome_id = cfg["welcome_channel_id"]

    if welcome_id:

        channel = member.guild.get_channel(welcome_id)

        if channel:

            try:
                await channel.send(
                    f"Bienvenue {member.mention} "
                    f"sur **{member.guild.name}** !"
                )

            except discord.Forbidden:
                pass


@bot.event
async def on_message(message):

    if not message.guild or message.author.bot:
        return

    cfg = await get_config(message.guild.id)

    member = message.author

    if not isinstance(member, discord.Member):
        return

    if (
        member.guild_permissions.manage_messages
        or member.guild_permissions.administrator
    ):
        return

    # ANTI-LIENS

    if cfg["anti_link"] and link_pattern.search(
        message.content or ""
    ):

        try:
            await message.delete()

            await message.channel.send(
                f"{member.mention}, les liens sont désactivés.",
                delete_after=5
            )

            await send_log(
                message.guild,
                make_embed(
                    "🔗 Lien supprimé",
                    f"Auteur : {member.mention}"
                )
            )

        except discord.Forbidden:
            pass

        return

    # ANTI-SPAM

    if cfg["anti_spam"]:

        key = (message.guild.id, member.id)

        now = time.monotonic()

        history = spam_cache[key]

        history.append(now)

        while history and now - history[0] > 6:
            history.popleft()

        if len(history) >= 7:

            history.clear()

            try:
                await member.timeout(
                    dt.timedelta(seconds=45),
                    reason="CART3R : anti-spam"
                )

                await message.channel.send(
                    f"🛡️ {member.mention} "
                    "mis en timeout pour spam."
                )

                await add_case(
                    message.guild.id,
                    member.id,
                    bot.user.id,
                    "ANTI-SPAM",
                    "7 messages en 6 secondes"
                )

            except (
                discord.Forbidden,
                discord.HTTPException
            ):
                pass
                # ============================================================
# PARTIE 2 — CONFIGURATION ET MODÉRATION
# À COLLER DIRECTEMENT SOUS LA PARTIE 1
# ============================================================


# ============================================================
# CONFIGURATION DU SERVEUR
# ============================================================

@bot.tree.command(
    name="setup",
    description="Initialiser CART3R sur ce serveur"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def setup_cmd(interaction: discord.Interaction):

    await ensure_guild(interaction.guild_id)

    cfg = await get_config(interaction.guild_id)

    embed = make_embed(
        "CART3R — INSTALLATION TERMINÉE",
        "Le système est initialisé sur ce serveur."
    )

    embed.add_field(
        name="Anti-spam",
        value="ACTIVÉ" if cfg["anti_spam"] else "DÉSACTIVÉ"
    )

    embed.add_field(
        name="Anti-raid",
        value="ACTIVÉ" if cfg["anti_raid"] else "DÉSACTIVÉ"
    )

    embed.add_field(
        name="Anti-liens",
        value="ACTIVÉ" if cfg["anti_link"] else "DÉSACTIVÉ"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


@bot.tree.command(
    name="config",
    description="Afficher la configuration CART3R"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def config_cmd(interaction: discord.Interaction):

    cfg = await get_config(interaction.guild_id)

    embed = make_embed("⚙️ CONFIGURATION CART3R")

    embed.add_field(
        name="Anti-liens",
        value="🟢 ON" if cfg["anti_link"] else "🔴 OFF"
    )

    embed.add_field(
        name="Anti-spam",
        value="🟢 ON" if cfg["anti_spam"] else "🔴 OFF"
    )

    embed.add_field(
        name="Anti-raid",
        value="🟢 ON" if cfg["anti_raid"] else "🔴 OFF"
    )

    embed.add_field(
        name="Salon des logs",
        value=f"<#{cfg['log_channel_id']}>"
        if cfg["log_channel_id"] else "Non configuré"
    )

    embed.add_field(
        name="Salon bienvenue",
        value=f"<#{cfg['welcome_channel_id']}>"
        if cfg["welcome_channel_id"] else "Non configuré"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


@bot.tree.command(
    name="logs_config",
    description="Choisir le salon des journaux"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def logs_config(
    interaction: discord.Interaction,
    salon: discord.TextChannel
):

    await set_config(
        interaction.guild_id,
        "log_channel_id",
        salon.id
    )

    await interaction.response.send_message(
        f"✅ Salon des logs configuré : {salon.mention}",
        ephemeral=True
    )


@bot.tree.command(
    name="welcome_config",
    description="Choisir le salon de bienvenue"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def welcome_config(
    interaction: discord.Interaction,
    salon: discord.TextChannel
):

    await set_config(
        interaction.guild_id,
        "welcome_channel_id",
        salon.id
    )

    await interaction.response.send_message(
        f"✅ Salon de bienvenue : {salon.mention}",
        ephemeral=True
    )


@bot.tree.command(
    name="anti_link",
    description="Activer ou désactiver l'anti-liens"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def anti_link(
    interaction: discord.Interaction,
    actif: bool
):

    await set_config(
        interaction.guild_id,
        "anti_link",
        int(actif)
    )

    await interaction.response.send_message(
        f"🔗 Anti-liens : {'ACTIVÉ' if actif else 'DÉSACTIVÉ'}",
        ephemeral=True
    )


@bot.tree.command(
    name="anti_spam",
    description="Activer ou désactiver l'anti-spam"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def anti_spam(
    interaction: discord.Interaction,
    actif: bool
):

    await set_config(
        interaction.guild_id,
        "anti_spam",
        int(actif)
    )

    await interaction.response.send_message(
        f"🛡️ Anti-spam : {'ACTIVÉ' if actif else 'DÉSACTIVÉ'}",
        ephemeral=True
    )


@bot.tree.command(
    name="anti_raid",
    description="Activer ou désactiver l'anti-raid"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_guild=True)
async def anti_raid(
    interaction: discord.Interaction,
    actif: bool
):

    await set_config(
        interaction.guild_id,
        "anti_raid",
        int(actif)
    )

    await interaction.response.send_message(
        f"🚨 Anti-raid : {'ACTIVÉ' if actif else 'DÉSACTIVÉ'}",
        ephemeral=True
    )


# ============================================================
# MODÉRATION — BAN
# ============================================================

@bot.tree.command(
    name="ban",
    description="Bannir un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(ban_members=True)
async def ban(
    interaction: discord.Interaction,
    membre: discord.Member,
    raison: str = "Aucune raison fournie"
):

    if membre.id == interaction.user.id:
        return await interaction.response.send_message(
            "❌ Tu ne peux pas te bannir toi-même.",
            ephemeral=True
        )

    if not is_higher(interaction.user, membre):
        return await interaction.response.send_message(
            "❌ Hiérarchie des rôles insuffisante.",
            ephemeral=True
        )

    if membre.top_role >= interaction.guild.me.top_role:
        return await interaction.response.send_message(
            "❌ Mon rôle doit être au-dessus du membre.",
            ephemeral=True
        )

    await membre.ban(
        reason=f"{interaction.user} : {raison}"
    )

    await add_case(
        interaction.guild_id,
        membre.id,
        interaction.user.id,
        "BAN",
        raison
    )

    await interaction.response.send_message(
        f"🔨 **{membre}** a été banni.\n"
        f"Raison : {raison}"
    )

    await send_log(
        interaction.guild,
        make_embed(
            "🔨 BANNISSEMENT",
            f"Membre : {membre}\n"
            f"Modérateur : {interaction.user.mention}\n"
            f"Raison : {raison}"
        )
    )


# ============================================================
# MODÉRATION — KICK
# ============================================================

@bot.tree.command(
    name="kick",
    description="Expulser un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(kick_members=True)
async def kick(
    interaction: discord.Interaction,
    membre: discord.Member,
    raison: str = "Aucune raison fournie"
):

    if not is_higher(interaction.user, membre):
        return await interaction.response.send_message(
            "❌ Hiérarchie des rôles insuffisante.",
            ephemeral=True
        )

    if membre.top_role >= interaction.guild.me.top_role:
        return await interaction.response.send_message(
            "❌ Mon rôle doit être au-dessus du membre.",
            ephemeral=True
        )

    await membre.kick(
        reason=f"{interaction.user} : {raison}"
    )

    await add_case(
        interaction.guild_id,
        membre.id,
        interaction.user.id,
        "KICK",
        raison
    )

    await interaction.response.send_message(
        f"👢 **{membre}** a été expulsé.\n"
        f"Raison : {raison}"
    )

    await send_log(
        interaction.guild,
        make_embed(
            "👢 EXPULSION",
            f"Membre : {membre}\n"
            f"Modérateur : {interaction.user.mention}\n"
            f"Raison : {raison}"
        )
    )


# ============================================================
# MODÉRATION — TIMEOUT
# ============================================================

@bot.tree.command(
    name="timeout",
    description="Mettre un membre en timeout"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout_cmd(
    interaction: discord.Interaction,
    membre: discord.Member,
    minutes: app_commands.Range[int, 1, 40320],
    raison: str = "Aucune raison fournie"
):

    if not is_higher(interaction.user, membre):
        return await interaction.response.send_message(
            "❌ Hiérarchie insuffisante.",
            ephemeral=True
        )

    if membre.top_role >= interaction.guild.me.top_role:
        return await interaction.response.send_message(
            "❌ Mon rôle doit être au-dessus du membre.",
            ephemeral=True
        )

    await membre.timeout(
        dt.timedelta(minutes=minutes),
        reason=f"{interaction.user} : {raison}"
    )

    await add_case(
        interaction.guild_id,
        membre.id,
        interaction.user.id,
        "TIMEOUT",
        f"{minutes} minutes — {raison}"
    )

    await interaction.response.send_message(
        f"⏱️ {membre.mention} timeout pendant {minutes} minute(s)."
    )

    await send_log(
        interaction.guild,
        make_embed(
            "⏱️ TIMEOUT",
            f"Membre : {membre.mention}\n"
            f"Durée : {minutes} minutes\n"
            f"Raison : {raison}"
        )
    )


@bot.tree.command(
    name="untimeout",
    description="Retirer le timeout d'un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def untimeout(
    interaction: discord.Interaction,
    membre: discord.Member
):

    if not is_higher(interaction.user, membre):
        return await interaction.response.send_message(
            "❌ Hiérarchie insuffisante.",
            ephemeral=True
        )

    await membre.timeout(None)

    await add_case(
        interaction.guild_id,
        membre.id,
        interaction.user.id,
        "UNTIMEOUT",
        "Timeout retiré"
    )

    await interaction.response.send_message(
        f"✅ Timeout retiré pour {membre.mention}."
    )


# ============================================================
# MODÉRATION — WARN
# ============================================================

@bot.tree.command(
    name="warn",
    description="Avertir un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(
    interaction: discord.Interaction,
    membre: discord.Member,
    raison: str
):

    if not is_higher(interaction.user, membre):
        return await interaction.response.send_message(
            "❌ Hiérarchie insuffisante.",
            ephemeral=True
        )

    await add_warning(
        interaction.guild_id,
        membre.id,
        interaction.user.id,
        raison
    )

    try:
        await membre.send(
            f"⚠️ Tu as reçu un avertissement sur "
            f"**{interaction.guild.name}**.\nRaison : {raison}"
        )
    except discord.Forbidden:
        pass

    await interaction.response.send_message(
        f"⚠️ {membre.mention} a reçu un avertissement."
    )

    await send_log(
        interaction.guild,
        make_embed(
            "⚠️ AVERTISSEMENT",
            f"Membre : {membre.mention}\n"
            f"Modérateur : {interaction.user.mention}\n"
            f"Raison : {raison}"
        )
    )


# ============================================================
# HISTORIQUE DES AVERTISSEMENTS
# ============================================================

@bot.tree.command(
    name="warnings",
    description="Voir les avertissements d'un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def warnings(
    interaction: discord.Interaction,
    membre: discord.Member
):

    rows = await db_fetchall(
        """
        SELECT id, moderator_id, reason, created_at
        FROM warnings
        WHERE guild_id = ? AND user_id = ?
        ORDER BY id DESC LIMIT 10
        """,
        (interaction.guild_id, membre.id)
    )

    if not rows:
        return await interaction.response.send_message(
            "Aucun avertissement enregistré.",
            ephemeral=True
        )

    embed = make_embed(
        f"📁 DOSSIER — {membre}"
    )

    for case_id, moderator_id, reason, created_at in rows:

        embed.add_field(
            name=f"Avertissement #{case_id}",
            value=(
                f"Modérateur : <@{moderator_id}>\n"
                f"Raison : {reason}\n"
                f"Date : {created_at}"
            ),
            inline=False
        )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ============================================================
# HISTORIQUE COMPLET DES SANCTIONS
# ============================================================

@bot.tree.command(
    name="historique",
    description="Voir les sanctions d'un membre"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(moderate_members=True)
async def historique(
    interaction: discord.Interaction,
    membre: discord.Member
):

    rows = await db_fetchall(
        """
        SELECT id, action, moderator_id, reason, created_at
        FROM mod_cases
        WHERE guild_id = ? AND user_id = ?
        ORDER BY id DESC LIMIT 10
        """,
        (interaction.guild_id, membre.id)
    )

    if not rows:
        return await interaction.response.send_message(
            "Aucune sanction enregistrée.",
            ephemeral=True
        )

    embed = make_embed(
        f"📂 HISTORIQUE — {membre}"
    )

    for case_id, action, moderator_id, reason, created_at in rows:

        embed.add_field(
            name=f"Dossier #{case_id} — {action}",
            value=(
                f"Modérateur : <@{moderator_id}>\n"
                f"Raison : {reason}\n"
                f"Date : {created_at}"
            ),
            inline=False
        )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ============================================================
# FIN DE LA PARTIE 2
# ============================================================
# ============================================================
# CART3R SERVER MANAGER — PARTIE 3/3
# COMMUNAUTE • STAFF • CONFIGURATION • OUTILS
# ============================================================

import asyncio
import json
from discord.ext import tasks


# ------------------------------------------------------------
# BASE DE DONNEES SUPPLEMENTAIRE
# ------------------------------------------------------------

async def init_extra_db():
    async with aiosqlite.connect(DB_PATH) as db:

        await db.executescript("""
        CREATE TABLE IF NOT EXISTS extra_config (
            guild_id INTEGER PRIMARY KEY,
            language TEXT DEFAULT 'fr',
            temp_voice_channel INTEGER,
            temp_voice_category INTEGER,
            support_voice INTEGER,
            staff_log INTEGER,
            suggestion_channel INTEGER,
            stats_category INTEGER,
            recurring_channel INTEGER
        );

        CREATE TABLE IF NOT EXISTS levels (
            guild_id INTEGER,
            user_id INTEGER,
            xp INTEGER DEFAULT 0,
            level INTEGER DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        );

        CREATE TABLE IF NOT EXISTS suggestions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER,
            user_id INTEGER,
            content TEXT,
            status TEXT DEFAULT 'En attente',
            created_at TEXT
        );

        CREATE TABLE IF NOT EXISTS custom_commands (
            guild_id INTEGER,
            name TEXT,
            response TEXT,
            PRIMARY KEY (guild_id, name)
        );

        CREATE TABLE IF NOT EXISTS reaction_roles (
            guild_id INTEGER,
            message_id INTEGER,
            emoji TEXT,
            role_id INTEGER,
            PRIMARY KEY (guild_id, message_id, emoji)
        );

        CREATE TABLE IF NOT EXISTS recurring_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER,
            channel_id INTEGER,
            content TEXT,
            interval_minutes INTEGER,
            last_sent REAL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS staff_reviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER,
            author_id INTEGER,
            staff_id INTEGER,
            rating INTEGER,
            comment TEXT,
            created_at TEXT
        );

        CREATE TABLE IF NOT EXISTS forms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER,
            user_id INTEGER,
            subject TEXT,
            answer TEXT,
            created_at TEXT
        );
        """)

        await db.commit()


async def get_extra_config(guild_id):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT * FROM extra_config WHERE guild_id = ?",
            (guild_id,)
        )
        row = await cursor.fetchone()

        if row:
            return row

        await db.execute(
            "INSERT OR IGNORE INTO extra_config (guild_id) VALUES (?)",
            (guild_id,)
        )
        await db.commit()

        return (
            guild_id, "fr", None, None, None,
            None, None, None, None
        )


async def set_extra_config(guild_id, column, value):
    allowed = {
        "language",
        "temp_voice_channel",
        "temp_voice_category",
        "support_voice",
        "staff_log",
        "suggestion_channel",
        "stats_category",
        "recurring_channel"
    }

    if column not in allowed:
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO extra_config (guild_id) VALUES (?)",
            (guild_id,)
        )
        await db.execute(
            f"UPDATE extra_config SET {column} = ? WHERE guild_id = ?",
            (value, guild_id)
        )
        await db.commit()


# ------------------------------------------------------------
# OUTILS EMBEDS ET PERMISSIONS
# ------------------------------------------------------------

RED = discord.Color.from_rgb(190, 0, 0)
DARK = discord.Color.from_rgb(25, 25, 25)


def cart3r_embed(title, description=None):
    embed = discord.Embed(
        title=f"🔴 {title}",
        description=description or "",
        color=RED,
        timestamp=dt.datetime.now(dt.timezone.utc)
    )
    embed.set_footer(text="CART3R SERVER MANAGER")
    return embed


def is_admin(member):
    return member.guild_permissions.administrator


async def send_log(guild, title, description):
    config = await get_config(guild.id)
    channel_id = config[0]

    if not channel_id:
        extra = await get_extra_config(guild.id)
        channel_id = extra[5]

    if channel_id:
        channel = guild.get_channel(channel_id)

        if channel:
            try:
                await channel.send(
                    embed=cart3r_embed(title, description)
                )
            except discord.HTTPException:
                pass


# Initialise les tables supplementaires au demarrage.
@bot.listen("on_ready")
async def cart3r_extra_ready():
    await init_extra_db()


# ------------------------------------------------------------
# CONFIGURATION GENERALE
# ------------------------------------------------------------

@bot.tree.command(
    name="langue",
    description="Configurer la langue du serveur"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
@app_commands.choices(langue=[
    app_commands.Choice(name="Français", value="fr"),
    app_commands.Choice(name="English", value="en")
])
async def langue(interaction: discord.Interaction, langue: str):
    await set_extra_config(
        interaction.guild.id,
        "language",
        langue
    )

    await interaction.response.send_message(
        embed=cart3r_embed(
            "Langue configurée",
            f"Langue du serveur : **{langue}**"
        ),
        ephemeral=True
    )


@bot.tree.command(
    name="configuration",
    description="Afficher les configurations CART3R"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def configuration(interaction: discord.Interaction):
    basic = await get_config(interaction.guild.id)
    extra = await get_extra_config(interaction.guild.id)

    embed = cart3r_embed(
        "Configuration du serveur",
        "Voici les paramètres enregistrés pour ce serveur."
    )

    embed.add_field(
        name="Protection",
        value=(
            f"Anti-lien : {'Activé' if basic[2] else 'Désactivé'}\n"
            f"Anti-spam : {'Activé' if basic[3] else 'Désactivé'}\n"
            f"Anti-raid : {'Activé' if basic[4] else 'Désactivé'}"
        ),
        inline=False
    )

    embed.add_field(
        name="Communauté",
        value=(
            f"Langue : {extra[1]}\n"
            f"Salon suggestions : {extra[6] or 'Non configuré'}\n"
            f"Salon vocaux temporaires : {extra[2] or 'Non configuré'}\n"
            f"Salon support vocal : {extra[4] or 'Non configuré'}"
        ),
        inline=False
    )

    embed.add_field(
        name="Staff",
        value=f"Salon staff : {extra[5] or 'Non configuré'}",
        inline=False
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


@bot.tree.command(
    name="staff_logs",
    description="Configurer le salon des journaux staff"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def staff_logs(
    interaction: discord.Interaction,
    salon: discord.TextChannel
):
    await set_extra_config(
        interaction.guild.id,
        "staff_log",
        salon.id
    )

    await interaction.response.send_message(
        embed=cart3r_embed(
            "Logs staff configurés",
            f"Les journaux staff seront envoyés dans {salon.mention}."
        ),
        ephemeral=True
    )


# ------------------------------------------------------------
# SYSTEME DE NIVEAUX ET EXPERIENCE
# ------------------------------------------------------------

@bot.listen("on_message")
async def cart3r_level_system(message):
    if message.author.bot or not message.guild:
        return

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT xp, level FROM levels
            WHERE guild_id = ? AND user_id = ?
            """,
            (message.guild.id, message.author.id)
        )
        row = await cursor.fetchone()

        if row:
            xp, level = row
        else:
            xp, level = 0, 0

        xp += 10

        new_level = int((xp / 100) ** 0.5)

        await db.execute(
            """
            INSERT OR REPLACE INTO levels
            (guild_id, user_id, xp, level)
            VALUES (?, ?, ?, ?)
            """,
            (message.guild.id, message.author.id, xp, new_level)
        )

        await db.commit()

    if new_level > level:
        try:
            await message.channel.send(
                embed=cart3r_embed(
                    "Nouveau niveau !",
                    f"{message.author.mention} passe au niveau **{new_level}** !"
                )
            )
        except discord.HTTPException:
            pass


@bot.tree.command(
    name="niveau",
    description="Afficher son niveau ou celui d'un membre"
)
@app_commands.guild_only()
async def niveau(
    interaction: discord.Interaction,
    membre: discord.Member = None
):
    membre = membre or interaction.user

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT xp, level FROM levels
            WHERE guild_id = ? AND user_id = ?
            """,
            (interaction.guild.id, membre.id)
        )
        row = await cursor.fetchone()

    xp, level = row if row else (0, 0)

    await interaction.response.send_message(
        embed=cart3r_embed(
            f"Niveau de {membre.display_name}",
            f"**Niveau :** {level}\n"
            f"**XP :** {xp}\n"
            f"**Prochain niveau :** {(level + 1) ** 2 * 100} XP"
        )
    )


@bot.tree.command(
    name="classement",
    description="Afficher le classement des niveaux"
)
@app_commands.guild_only()
async def classement(interaction: discord.Interaction):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT user_id, xp, level FROM levels
            WHERE guild_id = ?
            ORDER BY xp DESC LIMIT 10
            """,
            (interaction.guild.id,)
        )
        rows = await cursor.fetchall()

    description = ""

    for index, row in enumerate(rows, start=1):
        user_id, xp, level = row
        description += (
            f"**{index}.** <@{user_id}> — "
            f"Niveau {level} ({xp} XP)\n"
        )

    await interaction.response.send_message(
        embed=cart3r_embed(
            "Classement du serveur",
            description or "Aucun classement pour le moment."
        )
    )


# ------------------------------------------------------------
# SUGGESTIONS
# ------------------------------------------------------------

@bot.tree.command(
    name="suggestion",
    description="Envoyer une suggestion au serveur"
)
@app_commands.guild_only()
async def suggestion(
    interaction: discord.Interaction,
    texte: str
):
    extra = await get_extra_config(interaction.guild.id)
    channel_id = extra[6]

    if not channel_id:
        await interaction.response.send_message(
            "Le salon des suggestions n'est pas configuré.",
            ephemeral=True
        )
        return

    channel = interaction.guild.get_channel(channel_id)

    if not channel:
        await interaction.response.send_message(
            "Le salon configuré est introuvable.",
            ephemeral=True
        )
        return

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT INTO suggestions
            (guild_id, user_id, content, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                interaction.guild.id,
                interaction.user.id,
                texte,
                dt.datetime.now(dt.timezone.utc).isoformat()
            )
        )
        suggestion_id = cursor.lastrowid
        await db.commit()

    embed = cart3r_embed(
        f"Suggestion #{suggestion_id}",
        texte
    )
    embed.add_field(
        name="Auteur",
        value=interaction.user.mention
    )
    embed.add_field(
        name="Statut",
        value="En attente"
    )

    msg = await channel.send(embed=embed)
    await msg.add_reaction("👍")
    await msg.add_reaction("👎")

    await interaction.response.send_message(
        "Ta suggestion a été envoyée.",
        ephemeral=True
    )


@bot.tree.command(
    name="suggestions_config",
    description="Configurer le salon des suggestions"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def suggestions_config(
    interaction: discord.Interaction,
    salon: discord.TextChannel
):
    await set_extra_config(
        interaction.guild.id,
        "suggestion_channel",
        salon.id
    )

    await interaction.response.send_message(
        f"Salon des suggestions configuré : {salon.mention}",
        ephemeral=True
    )


# ------------------------------------------------------------
# COMMANDES PERSONNALISEES
# ------------------------------------------------------------

@bot.tree.command(
    name="commande_creer",
    description="Créer une commande personnalisée"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def commande_creer(
    interaction: discord.Interaction,
    nom: str,
    reponse: str
):
    nom = nom.lower().strip()

    if not re.fullmatch(r"[a-z0-9_-]{1,32}", nom):
        await interaction.response.send_message(
            "Nom invalide. Utilise des lettres, chiffres, - ou _.",
            ephemeral=True
        )
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO custom_commands
            (guild_id, name, response)
            VALUES (?, ?, ?)
            """,
            (interaction.guild.id, nom, reponse)
        )
        await db.commit()

    await interaction.response.send_message(
        f"Commande personnalisée **/{nom}** enregistrée.",
        ephemeral=True
    )


@bot.tree.command(
    name="commande_supprimer",
    description="Supprimer une commande personnalisée"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def commande_supprimer(
    interaction: discord.Interaction,
    nom: str
):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            DELETE FROM custom_commands
            WHERE guild_id = ? AND name = ?
            """,
            (interaction.guild.id, nom.lower())
        )
        await db.commit()

    await interaction.response.send_message(
        f"Commande **{nom}** supprimée si elle existait.",
        ephemeral=True
    )


@bot.tree.command(
    name="commande",
    description="Exécuter une commande personnalisée"
)
@app_commands.guild_only()
async def commande(
    interaction: discord.Interaction,
    nom: str
):
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT response FROM custom_commands
            WHERE guild_id = ? AND name = ?
            """,
            (interaction.guild.id, nom.lower())
        )
        row = await cursor.fetchone()

    if not row:
        await interaction.response.send_message(
            "Cette commande personnalisée n'existe pas.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        row[0][:2000]
    )


# ------------------------------------------------------------
# VOCAUX TEMPORAIRES
# ------------------------------------------------------------

@bot.tree.command(
    name="vocal_temp_config",
    description="Configurer le salon de création des vocaux temporaires"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def vocal_temp_config(
    interaction: discord.Interaction,
    salon: discord.VoiceChannel
):
    await set_extra_config(
        interaction.guild.id,
        "temp_voice_channel",
        salon.id
    )

    await interaction.response.send_message(
        f"Les membres pourront créer leur vocal depuis {salon.mention}.",
        ephemeral=True
    )


@bot.listen("on_voice_state_update")
async def cart3r_temp_voice(member, before, after):
    if member.bot:
        return

    extra = await get_extra_config(member.guild.id)
    create_channel_id = extra[2]

    if not create_channel_id:
        return

    if after.channel and after.channel.id == create_channel_id:
        category = after.channel.category

        try:
            channel = await member.guild.create_voice_channel(
                name=f"🔴・{member.display_name}",
                category=category,
                overwrites={
                    member.guild.default_role: discord.PermissionOverwrite(
                        view_channel=True,
                        connect=True
                    ),
                    member: discord.PermissionOverwrite(
                        manage_channels=True,
                        move_members=True
                    )
                },
                reason="CART3R : création d'un vocal temporaire"
            )

            await member.move_to(channel)

        except discord.HTTPException:
            return

    if before.channel:
        if before.channel.id == create_channel_id:
            return

        if before.channel.name.startswith("🔴・"):
            if len(before.channel.members) == 0:
                try:
                    await before.channel.delete(
                        reason="CART3R : vocal temporaire vide"
                    )
                except discord.HTTPException:
                    pass


# ------------------------------------------------------------
# SUPPORT VOCAL
# ------------------------------------------------------------

@bot.tree.command(
    name="support_vocal_config",
    description="Configurer le salon vocal support"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def support_vocal_config(
    interaction: discord.Interaction,
    salon: discord.VoiceChannel
):
    await set_extra_config(
        interaction.guild.id,
        "support_voice",
        salon.id
    )

    await interaction.response.send_message(
        f"Salon support configuré : {salon.mention}",
        ephemeral=True
    )


# ------------------------------------------------------------
# ROLES REACTIONS
# ------------------------------------------------------------

@bot.tree.command(
    name="role_reaction",
    description="Associer une réaction à un rôle"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def role_reaction(
    interaction: discord.Interaction,
    message_id: str,
    emoji: str,
    role: discord.Role
):
    try:
        message_id_int = int(message_id)
    except ValueError:
        await interaction.response.send_message(
            "ID de message invalide.",
            ephemeral=True
        )
        return

    bot_member = interaction.guild.get_member(bot.user.id)

    if not bot_member or role >= bot_member.top_role:
        await interaction.response.send_message(
            "Je ne peux pas attribuer ce rôle : il est trop élevé.",
            ephemeral=True
        )
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT OR REPLACE INTO reaction_roles
            (guild_id, message_id, emoji, role_id)
            VALUES (?, ?, ?, ?)
            """,
            (
                interaction.guild.id,
                message_id_int,
                emoji,
                role.id
            )
        )
        await db.commit()

    channel = interaction.channel

    try:
        message = await channel.fetch_message(message_id_int)
        await message.add_reaction(emoji)
    except discord.HTTPException:
        await interaction.response.send_message(
            "Règle enregistrée, mais je n'ai pas pu ajouter la réaction.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        f"Réaction {emoji} associée au rôle {role.mention}.",
        ephemeral=True
    )


async def handle_reaction_role(payload, add):
    if payload.guild_id is None:
        return

    if bot.user and payload.user_id == bot.user.id:
        return

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT role_id FROM reaction_roles
            WHERE guild_id = ? AND message_id = ? AND emoji = ?
            """,
            (
                payload.guild_id,
                payload.message_id,
                str(payload.emoji)
            )
        )
        row = await cursor.fetchone()

    if not row:
        return

    guild = bot.get_guild(payload.guild_id)

    if not guild:
        return

    member = guild.get_member(payload.user_id)
    role = guild.get_role(row[0])

    if not member or not role:
        return

    try:
        if add:
            await member.add_roles(role, reason="CART3R rôle réaction")
        else:
            await member.remove_roles(role, reason="CART3R rôle réaction")
    except discord.HTTPException:
        pass


@bot.listen("on_raw_reaction_add")
async def cart3r_reaction_add(payload):
    await handle_reaction_role(payload, True)


@bot.listen("on_raw_reaction_remove")
async def cart3r_reaction_remove(payload):
    await handle_reaction_role(payload, False)


# ------------------------------------------------------------
# MESSAGES RECURRENTS
# ------------------------------------------------------------

@bot.tree.command(
    name="message_recurrent",
    description="Programmer un message automatique récurrent"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def message_recurrent(
    interaction: discord.Interaction,
    salon: discord.TextChannel,
    minutes: app_commands.Range[int, 5, 10080],
    message: str
):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO recurring_messages
            (guild_id, channel_id, content, interval_minutes)
            VALUES (?, ?, ?, ?)
            """,
            (
                interaction.guild.id,
                salon.id,
                message,
                minutes
            )
        )
        await db.commit()

    await interaction.response.send_message(
        f"Message récurrent configuré dans {salon.mention}, "
        f"toutes les {minutes} minutes.",
        ephemeral=True
    )


@tasks.loop(minutes=1)
async def cart3r_recurring_loop():
    now = time.time()

    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            SELECT id, guild_id, channel_id, content,
                   interval_minutes, last_sent
            FROM recurring_messages
            """
        )
        rows = await cursor.fetchall()

    for row in rows:
        item_id, guild_id, channel_id, content, interval, last_sent = row

        if now - last_sent < interval * 60:
            continue

        guild = bot.get_guild(guild_id)

        if not guild:
            continue

        channel = guild.get_channel(channel_id)

        if not channel:
            continue

        try:
            await channel.send(content[:2000])

            async with aiosqlite.connect(DB_PATH) as db:
                await db.execute(
                    "UPDATE recurring_messages SET last_sent = ? WHERE id = ?",
                    (now, item_id)
                )
                await db.commit()

        except discord.HTTPException:
            pass


@cart3r_recurring_loop.before_loop
async def before_recurring_loop():
    await bot.wait_until_ready()


@bot.listen("on_ready")
async def start_cart3r_recurring():
    if not cart3r_recurring_loop.is_running():
        cart3r_recurring_loop.start()


# ------------------------------------------------------------
# SALONS STATISTIQUES
# ------------------------------------------------------------

@bot.tree.command(
    name="stats_config",
    description="Créer un salon statistique pour le serveur"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(administrator=True)
async def stats_config(interaction: discord.Interaction):
    guild = interaction.guild

    try:
        category = await guild.create_category(
            "🔴 CART3R STATISTIQUES"
        )

        members_channel = await guild.create_voice_channel(
            f"Membres : {guild.member_count}",
            category=category
        )

        bots_channel = await guild.create_voice_channel(
            f"Bots : {sum(1 for m in guild.members if m.bot)}",
            category=category
        )

        await set_extra_config(
            guild.id,
            "stats_category",
            category.id
        )

        await interaction.response.send_message(
            embed=cart3r_embed(
                "Statistiques créées",
                f"{members_channel.mention}\n{bots_channel.mention}"
            ),
            ephemeral=True
        )

    except discord.HTTPException:
        await interaction.response.send_message(
            "Impossible de créer les salons. Vérifie mes permissions.",
            ephemeral=True
        )


@tasks.loop(minutes=10)
async def cart3r_stats_loop():
    for guild in bot.guilds:
        extra = await get_extra_config(guild.id)
        category_id = extra[7]

        if not category_id:
            continue

        category = guild.get_channel(category_id)

        if not category:
            continue

        member_count = guild.member_count or 0
        bot_count = sum(1 for member in guild.members if member.bot)

        for channel in category.voice_channels:
            if channel.name.startswith("Membres :"):
                try:
                    await channel.edit(name=f"Membres : {member_count}")
                except discord.HTTPException:
                    pass

            elif channel.name.startswith("Bots :"):
                try:
                    await channel.edit(name=f"Bots : {bot_count}")
                except discord.HTTPException:
                    pass


@bot.listen("on_ready")
async def start_cart3r_stats():
    if not cart3r_stats_loop.is_running():
        cart3r_stats_loop.start()


# ------------------------------------------------------------
# FORMULAIRES STAFF
# ------------------------------------------------------------

class Cart3rForm(discord.ui.Modal, title="Formulaire CART3R"):
    sujet = discord.ui.TextInput(
        label="Sujet",
        placeholder="Exemple : candidature staff",
        max_length=100
    )

    reponse = discord.ui.TextInput(
        label="Ta réponse",
        style=discord.TextStyle.paragraph,
        placeholder="Explique ta demande...",
        max_length=1500
    )

    async def on_submit(self, interaction: discord.Interaction):
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute(
                """
                INSERT INTO forms
                (guild_id, user_id, subject, answer, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    interaction.guild.id,
                    interaction.user.id,
                    str(self.sujet),
                    str(self.reponse),
                    dt.datetime.now(dt.timezone.utc).isoformat()
                )
            )
            await db.commit()

        extra = await get_extra_config(interaction.guild.id)
        log_id = extra[5]

        if log_id:
            channel = interaction.guild.get_channel(log_id)

            if channel:
                await channel.send(
                    embed=cart3r_embed(
                        "Nouveau formulaire",
                        f"**Auteur :** {interaction.user.mention}\n"
                        f"**Sujet :** {self.sujet}\n"
                        f"**Réponse :** {self.reponse}"
                    )
                )

        await interaction.response.send_message(
            "Ton formulaire a été envoyé.",
            ephemeral=True
        )


@bot.tree.command(
    name="formulaire",
    description="Remplir un formulaire staff"
)
@app_commands.guild_only()
async def formulaire(interaction: discord.Interaction):
    await interaction.response.send_modal(Cart3rForm())


# ------------------------------------------------------------
# AVIS STAFF
# ------------------------------------------------------------

@bot.tree.command(
    name="avis_staff",
    description="Donner un avis sur un membre du staff"
)
@app_commands.guild_only()
async def avis_staff(
    interaction: discord.Interaction,
    membre: discord.Member,
    note: app_commands.Range[int, 1, 5],
    commentaire: str
):
    if membre.bot or membre.id == interaction.user.id:
        await interaction.response.send_message(
            "Membre invalide.",
            ephemeral=True
        )
        return

    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO staff_reviews
            (guild_id, author_id, staff_id, rating, comment, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                interaction.guild.id,
                interaction.user.id,
                membre.id,
                note,
                commentaire,
                dt.datetime.now(dt.timezone.utc).isoformat()
            )
        )
        await db.commit()

    await send_log(
        interaction.guild,
        "Nouvel avis staff",
        f"**Auteur :** {interaction.user.mention}\n"
        f"**Staff :** {membre.mention}\n"
        f"**Note :** {note}/5\n"
        f"**Commentaire :** {commentaire}"
    )

    await interaction.response.send_message(
        "Ton avis a été enregistré.",
        ephemeral=True
    )


# ------------------------------------------------------------
# MODERATION DES SALONS
# ------------------------------------------------------------

@bot.tree.command(
    name="lock",
    description="Verrouiller un salon"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def lock(
    interaction: discord.Interaction,
    salon: discord.TextChannel = None
):
    salon = salon or interaction.channel
    overwrite = salon.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = False

    await salon.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite,
        reason=f"Verrouillé par {interaction.user}"
    )

    await interaction.response.send_message(
        f"🔒 {salon.mention} est verrouillé."
    )


@bot.tree.command(
    name="unlock",
    description="Déverrouiller un salon"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def unlock(
    interaction: discord.Interaction,
    salon: discord.TextChannel = None
):
    salon = salon or interaction.channel
    overwrite = salon.overwrites_for(interaction.guild.default_role)
    overwrite.send_messages = None

    await salon.set_permissions(
        interaction.guild.default_role,
        overwrite=overwrite,
        reason=f"Déverrouillé par {interaction.user}"
    )

    await interaction.response.send_message(
        f"🔓 {salon.mention} est déverrouillé."
    )


@bot.tree.command(
    name="purge",
    description="Supprimer plusieurs messages"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_messages=True)
async def purge(
    interaction: discord.Interaction,
    nombre: app_commands.Range[int, 1, 100]
):
    await interaction.response.defer(ephemeral=True)

    deleted = await interaction.channel.purge(
        limit=nombre,
        reason=f"Purge par {interaction.user}"
    )

    await interaction.followup.send(
        f"{len(deleted)} message(s) supprimé(s).",
        ephemeral=True
    )


@bot.tree.command(
    name="slowmode",
    description="Configurer le mode lent d'un salon"
)
@app_commands.guild_only()
@app_commands.checks.has_permissions(manage_channels=True)
async def slowmode(
    interaction: discord.Interaction,
    secondes: app_commands.Range[int, 0, 21600]
):
    await interaction.channel.edit(
        slowmode_delay=secondes,
        reason=f"Slowmode configuré par {interaction.user}"
    )

    await interaction.response.send_message(
        f"Mode lent réglé sur **{secondes} seconde(s)**."
    )


# ------------------------------------------------------------
# INFORMATIONS ET PROFILS
# ------------------------------------------------------------

@bot.tree.command(
    name="userinfo",
    description="Afficher les informations d'un membre"
)
@app_commands.guild_only()
async def userinfo(
    interaction: discord.Interaction,
    membre: discord.Member = None
):
    membre = membre or interaction.user

    embed = cart3r_embed(
        f"Profil de {membre.display_name}"
    )

    embed.set_thumbnail(url=membre.display_avatar.url)

    embed.add_field(
        name="Identifiant",
        value=str(membre.id)
    )
    embed.add_field(
        name="Compte créé",
        value=discord.utils.format_dt(membre.created_at, "D")
    )
    embed.add_field(
        name="Arrivée",
        value=discord.utils.format_dt(membre.joined_at, "D")
        if membre.joined_at else "Inconnue"
    )
    embed.add_field(
        name="Rôles",
        value=str(max(0, len(membre.roles) - 1))
    )

    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="avatar",
    description="Afficher l'avatar d'un membre"
)
@app_commands.guild_only()
async def avatar(
    interaction: discord.Interaction,
    membre: discord.Member = None
):
    membre = membre or interaction.user

    embed = cart3r_embed(
        f"Avatar de {membre.display_name}"
    )
    embed.set_image(url=membre.display_avatar.url)

    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="serveur",
    description="Afficher les informations du serveur"
)
@app_commands.guild_only()
async def serveur(interaction: discord.Interaction):
    guild = interaction.guild

    embed = cart3r_embed(
        f"Informations : {guild.name}"
    )

    if guild.icon:
        embed.set_thumbnail(url=guild.icon.url)

    embed.add_field(
        name="Membres",
        value=str(guild.member_count)
    )
    embed.add_field(
        name="Salons",
        value=str(len(guild.channels))
    )
    embed.add_field(
        name="Rôles",
        value=str(len(guild.roles))
    )
    embed.add_field(
        name="Création",
        value=discord.utils.format_dt(guild.created_at, "D")
    )

    await interaction.response.send_message(embed=embed)


@bot.tree.command(
    name="botinfo",
    description="Afficher les informations de CART3R"
)
async def botinfo(interaction: discord.Interaction):
    embed = cart3r_embed(
        "CART3R SERVER MANAGER",
        "Bot Discord multi-serveurs de gestion et de modération."
    )

    embed.add_field(
        name="Version",
        value="V1"
    )
    embed.add_field(
        name="Serveurs",
        value=str(len(bot.guilds))
    )
    embed.add_field(
        name="Latence",
        value=f"{round(bot.latency * 1000)} ms"
    )
    embed.add_field(
        name="Développé pour",
        value="Gestion communautaire et modération Discord"
    )

    await interaction.response.send_message(embed=embed)


# ------------------------------------------------------------
# AIDE
# ------------------------------------------------------------

@bot.tree.command(
    name="aide",
    description="Afficher toutes les commandes CART3R"
)
async def aide(interaction: discord.Interaction):
    embed = cart3r_embed(
        "Centre d'aide CART3R",
        "Voici les principales commandes disponibles."
    )

    embed.add_field(
        name="Configuration",
        value=(
            "`/setup` `/config` `/configuration`\n"
            "`/logs_config` `/staff_logs` `/langue`\n"
            "`/anti_link` `/anti_spam` `/anti_raid`"
        ),
        inline=False
    )

    embed.add_field(
        name="Modération",
        value=(
            "`/ban` `/kick` `/timeout` `/untimeout`\n"
            "`/warn` `/warnings` `/historique`\n"
            "`/purge` `/lock` `/unlock` `/slowmode`"
        ),
        inline=False
    )

    embed.add_field(
        name="Communauté",
        value=(
            "`/niveau` `/classement` `/suggestion`\n"
            "`/commande_creer` `/commande`\n"
            "`/role_reaction` `/message_recurrent`"
        ),
        inline=False
    )

    embed.add_field(
        name="Staff",
        value=(
            "`/formulaire` `/avis_staff`\n"
            "`/vocal_temp_config` `/support_vocal_config`"
        ),
        inline=False
    )

    embed.add_field(
        name="Informations",
        value=(
            "`/userinfo` `/avatar` `/serveur` `/botinfo`"
        ),
        inline=False
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ------------------------------------------------------------
# GESTION DES ERREURS DES COMMANDES
# ------------------------------------------------------------

@bot.tree.error
async def cart3r_error_handler(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):
    if isinstance(error, app_commands.MissingPermissions):
        message = "Tu n'as pas les permissions nécessaires."

    elif isinstance(error, app_commands.BotMissingPermissions):
        message = "Je n'ai pas les permissions nécessaires."

    elif isinstance(error, app_commands.CommandOnCooldown):
        message = "Attends avant de réutiliser cette commande."

    elif isinstance(error, app_commands.CheckFailure):
        message = "Tu ne peux pas utiliser cette commande ici."

    else:
        message = "Une erreur est survenue pendant l'exécution."

    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True
            )
    except discord.HTTPException:
        pass


# ------------------------------------------------------------
# DEMARRAGE FINAL
# ------------------------------------------------------------

if not TOKEN:
    raise RuntimeError(
        "DISCORD_TOKEN est absent. Configure le secret avant de lancer CART3R."
    )

bot.run(TOKEN)
# 
# ============================================================
# FIN CART3R SERVER MANAGER — V1
# ============================================================