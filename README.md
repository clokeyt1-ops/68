# 🍩 Donut SMP Market Bot (Python)

One file. No complexity. Everything works.

---

## 📁 Files
```
donut_smp_bot.py   ← the whole bot
.env               ← your config (rename .env.example)
requirements.txt   ← dependencies
donut.db           ← auto-created database
```

---

## 🚀 Setup (5 steps)

**1. Install Python 3.10+**
Download from https://python.org

**2. Install dependencies**
```
pip install -r requirements.txt
```

**3. Create your bot**
- Go to https://discord.com/developers/applications
- New Application → Bot tab → Add Bot → copy Token
- Enable: Server Members Intent + Message Content Intent
- Invite with `bot` + `applications.commands` scopes + Administrator permission

**4. Fill in `.env`**
- Rename `.env.example` to `.env`
- Paste your token and IDs (enable Developer Mode in Discord to copy IDs)

**5. Run it**
```
python donut_smp_bot.py
```

Commands sync automatically on startup!

---

## ✅ Commands

| Command | What it does |
|---|---|
| `/ticket-panel` | Posts ticket dropdown (admin only) |
| `/application-panel` | Posts application dropdown (admin only) |
| `/close-ticket` | Closes current ticket |
| `/add-user` / `/remove-user` | Manage ticket access |
| `/review-application` | Accept or deny an app |
| `/applications` | List pending applications |
| `/rate @user 1-5` | Rate a player after a deal |
| `/profile [@user]` | View market profile + reviews |
| `/leaderboard` | Top rated players |
| `/list` | Post a market listing |
| `/rules` | Show server rules |
| `/info` | Bot stats |
| `/announce` | Post announcement embed |
| `/warn @user` | Warn someone |
| `/purge 1-100` | Delete messages |
| `/ping` | Check latency |

---

## 🏠 Hosting for free
- **Railway** → railway.app (easiest)
- **Render** → render.com
- Just upload the 3 files and set the env variables in their dashboard.
