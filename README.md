# CrossPost 🚀

**Post to X (Twitter), Facebook, Instagram, and TikTok from one place.**

CrossPost is a Telegram bot + web dashboard that lets you compose a post once and share it across all your social platforms simultaneously.

## Features

- 🤖 **Telegram Bot** — Send any message, photo, or video to the bot. It cross-posts everywhere.
- 🌐 **Web Dashboard** — Or use the web interface to compose and send posts.
- 🔑 **OAuth Login** — Log into each platform once. Tokens stored securely in SQLite.
- 📸 **Auto Media Processing** — Images and videos auto-resize for each platform's specs.
- 🆓 **Free & Open Source** — Host it yourself. No monthly fees.

## Supported Platforms

| Platform | Posts | Images | Videos |
|----------|-------|--------|--------|
| 🐦 X / Twitter | ✅ | ✅ | ✅ |
| 📘 Facebook | ✅ | ✅ | ✅ |
| 📸 Instagram | ✅ | ✅ | ✅ |
| 🎵 TikTok | ✅ | ✅ | ✅ |

## Quick Start

```bash
# 1. Clone
git clone https://github.com/Justinpencilz/crosspost
cd crosspost

# 2. Install
pip install -r requirements.txt

# 3. Configure
cp config.yaml config.local.yaml
# Edit config.local.yaml with your bot token and OAuth credentials
# Then change main.py to use config.local.yaml (or edit config.yaml directly)

# 4. Run
python3 main.py
```

## Setup Guide

1. **Create a Telegram Bot** — Message [@BotFather](https://t.me/botfather), create a new bot, copy the token.
2. **Register OAuth Apps** at each platform's developer portal:
   - [X Developer Portal](https://developer.x.com)
   - [Facebook Developers](https://developers.facebook.com)
   - [TikTok Developers](https://developers.tiktok.com)
3. **Add credentials** to `config.yaml`
4. **Run the bot** and use `/login <platform>` on Telegram to connect each platform.
5. **Send any message** or media to the bot — it posts everywhere!

## Usage

Once the bot is running and you're logged into your platforms:

```
🤖 Telegram Bot Commands:
  /start          — Welcome message
  /setup          — Step-by-step setup guide
  /login <p>      — Login to a platform (x, facebook, instagram, tiktok)
  /status         — Check which platforms are connected
  /logout <p>     — Disconnect a platform

📤 Posting:
  Just send any text, photo, or video message to the bot!
  It automatically cross-posts to all connected platforms.
```

## Architecture

```
crosspost/
├── main.py              # Entry point — run the bot
├── config.yaml          # Bot token + OAuth credentials
├── bot/
│   ├── __init__.py      # Telegram bot logic
│   └── auth.py          # OAuth flows for all platforms
├── adapters/
│   ├── x_adapter.py         # X/Twitter posting
│   ├── facebook_adapter.py  # Facebook posting
│   ├── instagram_adapter.py # Instagram posting
│   └── tiktok_adapter.py    # TikTok posting
├── db/
│   └── store.py         # SQLite token storage
└── docs/
    └── index.html       # GitHub Pages website
```

## Tech Stack

- **Python** — Bot backend (python-telegram-bot)
- **SQLite** — Token & user storage
- **GitHub Pages** — Web dashboard frontend
- **Platform APIs** — X API, Facebook Graph API, Instagram Graph API, TikTok Content Posting API

## License

MIT