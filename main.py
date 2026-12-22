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