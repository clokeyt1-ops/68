import discord
from discord.ext import commands
from discord import app_commands
import sqlite3, os, asyncio
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

# ── Database setup ─────────────────────────────────────────────────────────────
con = sqlite3.connect("donut.db")
cur = con.cursor()
cur.executescript("""
CREATE TABLE IF NOT EXISTS tickets (
    channel_id TEXT PRIMARY KEY,
    user_id    TEXT,
    kind       TEXT,
    status     TEXT DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS applications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT,
    role        TEXT,
    answers     TEXT,
    status      TEXT DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS ratings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    from_id     TEXT,
    to_id       TEXT,
    stars       INTEGER,
    comment     TEXT,
    amount      TEXT,
    created_at  TEXT DEFAULT (datetime('now'))
);
""")
con.commit()

# ── Bot setup ──────────────────────────────────────────────────────────────────
intents = discord.Intents.default()
intents.members = True
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)

# ── Helpers ────────────────────────────────────────────────────────────────────
DONUT = 0xF4A460
GREEN = 0x57F287
RED   = 0xED4245
GOLD  = 0xFEE75C

def stars(n): return "⭐" * n + "☆" * (5 - n)

def e(title, desc, color=DONUT):
    return discord.Embed(title=title, description=desc, color=color).set_footer(text="Donut SMP Market")

def env(key): return os.getenv(key)

# ══════════════════════════════════════════════════════════════════════════════
# TICKET VIEWS
# ══════════════════════════════════════════════════════════════════════════════

TICKET_TYPES = {
    "builder":     ("🔨", "Builder Issue"),
    "trade":       ("📦", "Trade Dispute"),
    "payment":     ("💰", "Payment Issue"),
    "partnership": ("🤝", "Partnership"),
    "general":     ("⚙️",  "General Support"),
}

class TicketTypeSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=label, value=key, emoji=emoji)
            for key, (emoji, label) in TICKET_TYPES.items()
        ]
        super().__init__(placeholder="📂 Select a ticket type…", options=options)

    async def callback(self, interaction: discord.Interaction):
        kind = self.values[0]
        emoji, label = TICKET_TYPES[kind]
        guild = interaction.guild
        user  = interaction.user

        # Check existing open ticket
        row = cur.execute("SELECT channel_id FROM tickets WHERE user_id=? AND status='open'", (str(user.id),)).fetchone()
        if row:
            ch = guild.get_channel(int(row[0]))
            if ch:
                return await interaction.response.send_message(f"❌ You already have an open ticket: {ch.mention}", ephemeral=True)

        # Build permissions
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        }
        admin_role_id = env("ADMIN_ROLE_ID")
        if admin_role_id:
            role = guild.get_role(int(admin_role_id))
            if role:
                overwrites[role] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)

        cat_id = env("TICKET_CATEGORY_ID")
        category = guild.get_channel(int(cat_id)) if cat_id else None
        channel = await guild.create_text_channel(
            f"ticket-{user.name[:16]}", overwrites=overwrites, category=category
        )

        cur.execute("INSERT INTO tickets VALUES (?,?,?,'open')", (str(channel.id), str(user.id), kind))
        con.commit()

        ping = f"<@&{admin_role_id}>" if admin_role_id else "@Admin"
        embed = discord.Embed(title=f"{emoji} {label} — Ticket", color=DONUT,
            description=f"Welcome {user.mention}! Staff will assist you shortly.\n\n"
                        f"> 📌 Describe your issue and include your IGN + screenshots.")
        embed.add_field(name="Type", value=label, inline=True)
        embed.add_field(name="Opened by", value=user.mention, inline=True)

        await channel.send(content=f"{user.mention} | {ping}", embed=embed, view=TicketActionsView())
        await interaction.response.send_message(f"✅ Ticket created: {channel.mention}", ephemeral=True)

class TicketActionsView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)

    @discord.ui.button(label="Claim", style=discord.ButtonStyle.success, emoji="✋", custom_id="claim_ticket")
    async def claim(self, interaction: discord.Interaction, _):
        await interaction.response.send_message(f"✋ Claimed by {interaction.user.mention}")

    @discord.ui.button(label="Close", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="close_ticket")
    async def close(self, interaction: discord.Interaction, _):
        row = cur.execute("SELECT * FROM tickets WHERE channel_id=?", (str(interaction.channel.id),)).fetchone()
        if not row:
            return await interaction.response.send_message("❌ Not a ticket channel.", ephemeral=True)
        cur.execute("UPDATE tickets SET status='closed' WHERE channel_id=?", (str(interaction.channel.id),))
        con.commit()
        await interaction.response.send_message(embed=e("🔒 Ticket Closed", f"Closed by {interaction.user.mention}. Deleting in 5s…", RED))
        await asyncio.sleep(5)
        await interaction.channel.delete()

class TicketPanelView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None)
    def _add(self): self.add_item(TicketTypeSelect()); return self

# ══════════════════════════════════════════════════════════════════════════════
# APPLICATION SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

APP_ROLES = {
    "builder":  ("🔨", "Builder",  ["What is your IGN?", "How long have you been building?", "Describe your build style:", "Share portfolio links (or N/A):", "What's your commission price range?"]),
    "trader":   ("📦", "Trader",   ["What is your IGN?", "What do you trade?", "How long on Donut SMP?", "How often do you restock?", "How do you handle disputes?"]),
    "buyer":    ("💰", "Buyer",    ["What is your IGN?", "What do you frequently buy?", "Any past bans or disputes?", "Do you agree to pay promptly? (yes/no)", "How did you find Donut SMP?"]),
    "partner":  ("🤝", "Partner",  ["Your name/org:", "What partnership are you proposing?", "What do you offer?", "Links to your platform:", "What do you expect from us?"]),
    "dealer":   ("🏪", "Dealer",   ["What is your IGN?", "What do you deal in?", "Do you have an in-game shop? Where?", "Transactions per week (approx)?", "Why should you get Dealer over Trader?"]),
}

def make_app_modal(role_key: str):
    emoji, label, questions = APP_ROLES[role_key]

    class AppModal(discord.ui.Modal, title=f"{emoji} {label} Application"):
        q0 = discord.ui.TextInput(label=questions[0][:45], max_length=200)
        q1 = discord.ui.TextInput(label=questions[1][:45], max_length=200)
        q2 = discord.ui.TextInput(label=questions[2][:45], style=discord.TextStyle.paragraph, max_length=400)
        q3 = discord.ui.TextInput(label=questions[3][:45], style=discord.TextStyle.paragraph, max_length=400)
        q4 = discord.ui.TextInput(label=questions[4][:45], style=discord.TextStyle.paragraph, max_length=400)

        async def on_submit(self, interaction: discord.Interaction):
            answers = "\n\n".join([
                f"**{questions[i]}**\n{v.value}"
                for i, v in enumerate([self.q0, self.q1, self.q2, self.q3, self.q4])
            ])
            cur.execute("INSERT INTO applications (user_id, role, answers) VALUES (?,?,?)",
                        (str(interaction.user.id), role_key, answers))
            con.commit()
            app_id = cur.lastrowid

            # Notify log channel
            log_id = env("LOG_CHANNEL_ID")
            if log_id:
                log_ch = interaction.guild.get_channel(int(log_id))
                if log_ch:
                    embed = discord.Embed(
                        title=f"📋 New App #{app_id} — {emoji} {label}",
                        description=answers, color=DONUT
                    )
                    embed.add_field(name="Applicant", value=f"{interaction.user.mention} (`{interaction.user.id}`)")
                    admin_ping = f"<@&{env('ADMIN_ROLE_ID')}>" if env("ADMIN_ROLE_ID") else ""
                    await log_ch.send(content=admin_ping, embed=embed, view=QuickReviewView(app_id))

            await interaction.response.send_message(
                embed=e(f"{emoji} Application Submitted!", f"Your **{label}** application (#**{app_id}**) was submitted!\nWe'll DM you within 48h.", GREEN),
                ephemeral=True
            )
    return AppModal()

class AppRoleSelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=f"{label} Application", value=key, emoji=emoji)
            for key, (emoji, label, _) in APP_ROLES.items()
        ]
        super().__init__(placeholder="📋 Select a role to apply for…", options=options)

    async def callback(self, interaction: discord.Interaction):
        role_key = self.values[0]
        # Check for existing pending
        row = cur.execute("SELECT id FROM applications WHERE user_id=? AND role=? AND status='pending'",
                          (str(interaction.user.id), role_key)).fetchone()
        if row:
            return await interaction.response.send_message(f"❌ You already have a pending application (#{row[0]}).", ephemeral=True)
        await interaction.response.send_modal(make_app_modal(role_key))

class AppPanelView(discord.ui.View):
    def __init__(self): super().__init__(timeout=None); self.add_item(AppRoleSelect())

class QuickReviewView(discord.ui.View):
    def __init__(self, app_id: int):
        super().__init__(timeout=None)
        self.app_id = app_id

    @discord.ui.button(label="Accept", style=discord.ButtonStyle.success, emoji="✅")
    async def accept(self, interaction: discord.Interaction, _):
        await self._review(interaction, "accepted")

    @discord.ui.button(label="Deny", style=discord.ButtonStyle.danger, emoji="❌")
    async def deny(self, interaction: discord.Interaction, _):
        await self._review(interaction, "denied")

    async def _review(self, interaction: discord.Interaction, status: str):
        row = cur.execute("SELECT user_id, role FROM applications WHERE id=? AND status='pending'", (self.app_id,)).fetchone()
        if not row:
            return await interaction.response.send_message("❌ Already reviewed.", ephemeral=True)
        user_id, role_key = row
        cur.execute("UPDATE applications SET status=? WHERE id=?", (status, self.app_id))
        con.commit()

        emoji, label, _ = APP_ROLES[role_key]
        color = GREEN if status == "accepted" else RED

        # Give/revoke role
        if status == "accepted":
            role_env = env(f"{role_key.upper()}_ROLE_ID")
            if role_env:
                member = interaction.guild.get_member(int(user_id))
                role = interaction.guild.get_role(int(role_env))
                if member and role:
                    await member.add_roles(role)

        # DM applicant
        try:
            user = await bot.fetch_user(int(user_id))
            msg = f"🎉 Your **{label}** application was **{status}**!" if status == "accepted" else f"Your **{label}** application was **{status}**."
            await user.send(embed=e(f"{emoji} Application {status.capitalize()}", msg, color))
        except: pass

        await interaction.response.edit_message(
            embed=interaction.message.embeds[0].set_footer(text=f"{'✅ Accepted' if status=='accepted' else '❌ Denied'} by {interaction.user}"),
            view=None
        )

# ══════════════════════════════════════════════════════════════════════════════
# SLASH COMMANDS
# ══════════════════════════════════════════════════════════════════════════════

@bot.event
async def on_ready():
    bot.add_view(TicketActionsView())   # re-register persistent views
    bot.add_view(AppPanelView())
    try:
        synced = await bot.tree.sync()
        print(f"✅ {bot.user} online | {len(synced)} commands synced")
    except Exception as ex:
        print(f"Sync error: {ex}")

# ── /ticket-panel ──────────────────────────────────────────────────────────────
@bot.tree.command(name="ticket-panel", description="Post the support ticket panel here")
@app_commands.default_permissions(administrator=True)
async def ticket_panel(interaction: discord.Interaction):
    embed = discord.Embed(title="🎫 Donut SMP — Support", color=DONUT,
        description="Need help? Pick a category below and a ticket will be created!\n\n"
                    "🔨 Builder Issue\n📦 Trade Dispute\n💰 Payment Issue\n🤝 Partnership\n⚙️ General Support")
    view = discord.ui.View(timeout=None)
    view.add_item(TicketTypeSelect())
    await interaction.channel.send(embed=embed, view=view)
    await interaction.response.send_message("✅ Ticket panel posted!", ephemeral=True)

# ── /application-panel ─────────────────────────────────────────────────────────
@bot.tree.command(name="application-panel", description="Post the role applications panel here")
@app_commands.default_permissions(administrator=True)
async def app_panel(interaction: discord.Interaction):
    embed = discord.Embed(title="📋 Donut SMP — Apply for a Role", color=DONUT,
        description="Want a market role? Apply below!\n\n"
                    "🔨 **Builder** — Offer building services\n"
                    "📦 **Trader** — Buy & sell resources\n"
                    "💰 **Buyer** — Verified buyer status\n"
                    "🤝 **Partner** — Official partnership\n"
                    "🏪 **Dealer** — Licensed goods dealer")
    await interaction.channel.send(embed=embed, view=AppPanelView())
    await interaction.response.send_message("✅ Application panel posted!", ephemeral=True)

# ── /close-ticket ──────────────────────────────────────────────────────────────
@bot.tree.command(name="close-ticket", description="Close the current ticket")
@app_commands.describe(reason="Reason for closing")
async def close_ticket(interaction: discord.Interaction, reason: str = "No reason provided"):
    row = cur.execute("SELECT * FROM tickets WHERE channel_id=?", (str(interaction.channel.id),)).fetchone()
    if not row:
        return await interaction.response.send_message("❌ This is not a ticket channel.", ephemeral=True)
    cur.execute("UPDATE tickets SET status='closed' WHERE channel_id=?", (str(interaction.channel.id),))
    con.commit()
    await interaction.response.send_message(embed=e("🔒 Ticket Closed", f"Closed by {interaction.user.mention}\n**Reason:** {reason}", RED))
    await asyncio.sleep(5)
    await interaction.channel.delete()

# ── /review-application ────────────────────────────────────────────────────────
@bot.tree.command(name="review-application", description="Accept or deny an application")
@app_commands.describe(app_id="Application ID", action="accept or deny", reason="Optional reason")
@app_commands.choices(action=[app_commands.Choice(name="Accept", value="accepted"), app_commands.Choice(name="Deny", value="denied")])
@app_commands.default_permissions(manage_roles=True)
async def review_app(interaction: discord.Interaction, app_id: int, action: app_commands.Choice[str], reason: str = "No reason provided"):
    row = cur.execute("SELECT user_id, role FROM applications WHERE id=? AND status='pending'", (app_id,)).fetchone()
    if not row:
        return await interaction.response.send_message("❌ Application not found or already reviewed.", ephemeral=True)
    user_id, role_key = row
    cur.execute("UPDATE applications SET status=? WHERE id=?", (action.value, app_id))
    con.commit()

    emoji, label, _ = APP_ROLES[role_key]
    color = GREEN if action.value == "accepted" else RED

    if action.value == "accepted":
        role_env = env(f"{role_key.upper()}_ROLE_ID")
        if role_env:
            member = interaction.guild.get_member(int(user_id))
            role = interaction.guild.get_role(int(role_env))
            if member and role: await member.add_roles(role)

    try:
        user = await bot.fetch_user(int(user_id))
        msg = f"🎉 Your **{label}** application was **{action.value}**!\n**Reason:** {reason}"
        await user.send(embed=e(f"{emoji} Application {action.value.capitalize()}", msg, color))
    except: pass

    await interaction.response.send_message(embed=e(
        f"{'✅' if action.value=='accepted' else '❌'} Application #{app_id} {action.value.capitalize()}",
        f"Role: {emoji} {label}\nUser: <@{user_id}>\nReason: {reason}", color
    ))

# ── /applications ──────────────────────────────────────────────────────────────
@bot.tree.command(name="applications", description="List pending applications")
@app_commands.default_permissions(manage_roles=True)
async def list_apps(interaction: discord.Interaction):
    rows = cur.execute("SELECT id, user_id, role FROM applications WHERE status='pending' ORDER BY id DESC LIMIT 10").fetchall()
    if not rows:
        return await interaction.response.send_message("📋 No pending applications.", ephemeral=True)
    lines = [f"**#{r[0]}** — {APP_ROLES[r[2]][0]} {APP_ROLES[r[2]][1]} | <@{r[1]}>" for r in rows]
    await interaction.response.send_message(embed=e("📋 Pending Applications", "\n".join(lines)), ephemeral=True)

# ── /rate ──────────────────────────────────────────────────────────────────────
@bot.tree.command(name="rate", description="Rate a player after a transaction")
@app_commands.describe(user="Player to rate", stars_count="1 to 5 stars", comment="Review comment", amount="Transaction amount in DC")
async def rate(interaction: discord.Interaction, user: discord.Member, stars_count: app_commands.Range[int, 1, 5],
               comment: str = None, amount: str = None):
    if user.id == interaction.user.id:
        return await interaction.response.send_message("❌ Can't rate yourself!", ephemeral=True)
    if user.bot:
        return await interaction.response.send_message("❌ Can't rate a bot.", ephemeral=True)

    recent = cur.execute("SELECT id FROM ratings WHERE from_id=? AND to_id=? AND created_at > datetime('now','-1 day')",
                         (str(interaction.user.id), str(user.id))).fetchone()
    if recent:
        return await interaction.response.send_message("❌ You already rated this player in the last 24h.", ephemeral=True)

    cur.execute("INSERT INTO ratings (from_id, to_id, stars, comment, amount) VALUES (?,?,?,?,?)",
                (str(interaction.user.id), str(user.id), stars_count, comment, amount))
    con.commit()

    stats = cur.execute("SELECT AVG(stars), COUNT(*) FROM ratings WHERE to_id=?", (str(user.id),)).fetchone()
    avg, count = round(stats[0], 1), stats[1]

    embed = discord.Embed(title="⭐ New Rating", color=GREEN if stars_count >= 4 else GOLD if stars_count == 3 else RED)
    embed.description = f"{interaction.user.mention} rated {user.mention}\n\n**{stars(stars_count)}** ({stars_count}/5)"
    if comment: embed.add_field(name="💬 Comment", value=comment, inline=False)
    if amount:  embed.add_field(name="💰 Amount", value=f"{amount} DC", inline=True)
    embed.add_field(name="📊 New Average", value=f"{stars(round(avg))} {avg}/5 ({count} reviews)", inline=False)
    embed.set_thumbnail(url=user.display_avatar.url)

    reviews_id = env("REVIEWS_CHANNEL_ID")
    if reviews_id:
        ch = interaction.guild.get_channel(int(reviews_id))
        if ch and ch.id != interaction.channel.id: await ch.send(embed=embed)

    await interaction.response.send_message(embed=embed)

# ── /profile ───────────────────────────────────────────────────────────────────
@bot.tree.command(name="profile", description="View a player's market profile")
@app_commands.describe(user="Player to view (default: yourself)")
async def profile(interaction: discord.Interaction, user: discord.Member = None):
    user = user or interaction.user
    member = interaction.guild.get_member(user.id)

    stats  = cur.execute("SELECT AVG(stars), COUNT(*) FROM ratings WHERE to_id=?", (str(user.id),)).fetchone()
    recent = cur.execute("SELECT from_id, stars, comment FROM ratings WHERE to_id=? ORDER BY id DESC LIMIT 5", (str(user.id),)).fetchall()

    avg = round(stats[0], 1) if stats[0] else 0.0
    count = stats[1]

    role_map = [("BUILDER","🔨 Builder"),("TRADER","📦 Trader"),("BUYER","💰 Buyer"),("PARTNER","🤝 Partner"),("DEALER","🏪 Dealer")]
    roles_held = [lbl for env_key, lbl in role_map if env(f"{env_key}_ROLE_ID") and member and member.get_role(int(env(f"{env_key}_ROLE_ID") or 0))]

    embed = discord.Embed(title=f"🍩 {user.display_name}'s Profile", color=DONUT)
    embed.set_thumbnail(url=user.display_avatar.url)
    embed.add_field(name="⭐ Rating", value=f"{stars(round(avg))} **{avg}/5** ({count} reviews)", inline=False)
    embed.add_field(name="🏷️ Roles", value="\n".join(roles_held) if roles_held else "*None*", inline=True)

    if recent:
        embed.add_field(name="💬 Recent Reviews", inline=False,
            value="\n".join(f"{stars(r[1])} by <@{r[0]}>" + (f": *{r[2][:50]}*" if r[2] else "") for r in recent))

    await interaction.response.send_message(embed=embed)

# ── /leaderboard ───────────────────────────────────────────────────────────────
@bot.tree.command(name="leaderboard", description="Top rated market players")
async def leaderboard(interaction: discord.Interaction):
    rows = cur.execute(
        "SELECT to_id, AVG(stars) as avg, COUNT(*) as cnt FROM ratings GROUP BY to_id HAVING cnt >= 3 ORDER BY avg DESC LIMIT 10"
    ).fetchall()
    if not rows:
        return await interaction.response.send_message("📊 Not enough ratings yet!", ephemeral=True)
    medals = ["🥇","🥈","🥉"]
    lines = [f"{medals[i] if i<3 else f'**{i+1}.**'} <@{r[0]}> — {stars(round(r[1]))} **{round(r[1],1)}/5** *({r[2]} reviews)*"
             for i, r in enumerate(rows)]
    await interaction.response.send_message(embed=e("🏆 Top Rated Players", "\n".join(lines)))

# ── /list ──────────────────────────────────────────────────────────────────────
@bot.tree.command(name="list", description="Post a job or item listing")
@app_commands.describe(title="What you're selling/offering", price="Price in DonutCoins", description="Details about your listing")
async def listing(interaction: discord.Interaction, title: str, price: str, description: str = "No description."):
    embed = discord.Embed(title=f"🏪 {title}", description=description, color=DONUT)
    embed.add_field(name="💰 Price", value=f"{price} DC", inline=True)
    embed.add_field(name="👤 Seller", value=interaction.user.mention, inline=True)
    embed.set_footer(text="Donut SMP Market • DM the seller to buy")
    embed.timestamp = datetime.utcnow()
    await interaction.response.send_message(embed=embed)

# ── /rules ─────────────────────────────────────────────────────────────────────
@bot.tree.command(name="rules", description="View the market rules")
async def rules(interaction: discord.Interaction):
    embed = discord.Embed(title="📜 Donut SMP Market Rules", color=DONUT, description=
        "**1️⃣ No Scamming** — Confirmed scams = permanent ban.\n"
        "**2️⃣ Honest Listings** — Accurately represent what you sell.\n"
        "**3️⃣ Fair Pricing** — No price gouging or malicious undercutting.\n"
        "**4️⃣ Complete Deals** — Follow through once a deal is agreed.\n"
        "**5️⃣ Honest Ratings** — No fake/revenge ratings.\n"
        "**6️⃣ No Spam** — Don't flood market channels.\n"
        "**7️⃣ Respect Everyone** — No hate speech or harassment.\n"
        "**8️⃣ Use Tickets** — Settle disputes through tickets, not public channels."
    )
    await interaction.response.send_message(embed=embed)

# ── /info ──────────────────────────────────────────────────────────────────────
@bot.tree.command(name="info", description="About Donut SMP Market")
async def info(interaction: discord.Interaction):
    tickets = cur.execute("SELECT COUNT(*) FROM tickets WHERE status='open'").fetchone()[0]
    ratings = cur.execute("SELECT COUNT(*) FROM ratings").fetchone()[0]
    apps    = cur.execute("SELECT COUNT(*) FROM applications WHERE status='pending'").fetchone()[0]
    embed = discord.Embed(title="🍩 Donut SMP Market", color=DONUT,
        description="The premier marketplace for Donut SMP — find builders, traders, and more!")
    embed.add_field(name="🎫 Open Tickets", value=str(tickets), inline=True)
    embed.add_field(name="⭐ Total Ratings", value=str(ratings), inline=True)
    embed.add_field(name="📋 Pending Apps", value=str(apps), inline=True)
    embed.add_field(name="📋 How It Works", inline=False, value=
        "1. Apply for a role via `/application-panel`\n"
        "2. Post your offer with `/list`\n"
        "3. DM the seller to arrange a deal\n"
        "4. Rate your experience with `/rate`")
    await interaction.response.send_message(embed=embed)

# ── /announce ──────────────────────────────────────────────────────────────────
@bot.tree.command(name="announce", description="Send an announcement")
@app_commands.describe(title="Title", message="Message", ping_everyone="Ping @everyone?")
@app_commands.default_permissions(administrator=True)
async def announce(interaction: discord.Interaction, title: str, message: str, ping_everyone: bool = False):
    embed = discord.Embed(title=f"📢 {title}", description=message, color=DONUT)
    embed.set_footer(text=f"Posted by {interaction.user}")
    embed.timestamp = datetime.utcnow()
    content = "@everyone" if ping_everyone else ""
    await interaction.channel.send(content=content, embed=embed)
    await interaction.response.send_message("✅ Announced!", ephemeral=True)

# ── /warn ──────────────────────────────────────────────────────────────────────
@bot.tree.command(name="warn", description="Warn a user")
@app_commands.default_permissions(moderate_members=True)
async def warn(interaction: discord.Interaction, user: discord.Member, reason: str):
    embed = discord.Embed(title="⚠️ Warning Issued", color=GOLD,
        description=f"{user.mention} has been warned.\n**Reason:** {reason}")
    await interaction.response.send_message(embed=embed)
    try:
        await user.send(embed=e("⚠️ You've Been Warned", f"**Server:** {interaction.guild.name}\n**Reason:** {reason}", GOLD))
    except: pass

# ── /purge ─────────────────────────────────────────────────────────────────────
@bot.tree.command(name="purge", description="Delete messages (1-100)")
@app_commands.default_permissions(manage_messages=True)
async def purge(interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100]):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=amount)
    await interaction.followup.send(f"✅ Deleted {len(deleted)} messages.", ephemeral=True)

# ── /ping ──────────────────────────────────────────────────────────────────────
@bot.tree.command(name="ping", description="Check bot latency")
async def ping(interaction: discord.Interaction):
    await interaction.response.send_message(f"🏓 Pong! **{round(bot.latency * 1000)}ms**")

# ── /add-user & /remove-user ───────────────────────────────────────────────────
@bot.tree.command(name="add-user", description="Add a user to this ticket")
@app_commands.default_permissions(manage_channels=True)
async def add_user(interaction: discord.Interaction, user: discord.Member):
    row = cur.execute("SELECT * FROM tickets WHERE channel_id=?", (str(interaction.channel.id),)).fetchone()
    if not row: return await interaction.response.send_message("❌ Not a ticket channel.", ephemeral=True)
    await interaction.channel.set_permissions(user, view_channel=True, send_messages=True)
    await interaction.response.send_message(f"✅ Added {user.mention} to this ticket.")

@bot.tree.command(name="remove-user", description="Remove a user from this ticket")
@app_commands.default_permissions(manage_channels=True)
async def remove_user(interaction: discord.Interaction, user: discord.Member):
    row = cur.execute("SELECT * FROM tickets WHERE channel_id=?", (str(interaction.channel.id),)).fetchone()
    if not row: return await interaction.response.send_message("❌ Not a ticket channel.", ephemeral=True)
    await interaction.channel.set_permissions(user, view_channel=False)
    await interaction.response.send_message(f"✅ Removed {user.mention} from this ticket.")

# ── Run ────────────────────────────────────────────────────────────────────────
bot.run(TOKEN)
