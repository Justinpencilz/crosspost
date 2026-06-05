"""CrossPost Telegram Bot — Main bot logic."""

import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
    ContextTypes,
)

# Add parent dir for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from db.store import TokenStore
from bot.auth import (
    x_get_auth_url, facebook_get_auth_url, tiktok_get_auth_url,
    x_exchange_code, facebook_exchange_code, tiktok_exchange_code,
    facebook_get_long_lived_token,
    generate_state, consume_state, extract_code_from_url,
    make_adapter_config,
)
from adapters import PostResult
from adapters.x_adapter import XAdapter
from adapters.facebook_adapter import FacebookAdapter
from adapters.instagram_adapter import InstagramAdapter
from adapters.tiktok_adapter import TikTokAdapter

logger = logging.getLogger(__name__)

# Platform display names and emojis
PLATFORM_INFO = {
    "x":         {"emoji": "🐦", "name": "X / Twitter"},
    "facebook":  {"emoji": "📘", "name": "Facebook"},
    "instagram": {"emoji": "📸", "name": "Instagram"},
    "tiktok":    {"emoji": "🎵", "name": "TikTok"},
}


class CrossPostBot:
    """The Telegram bot for cross-posting to all social platforms."""

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.db = TokenStore(config.get("database", {}).get("path", "~/.crosspost-bot.db"))
        self._adapter_cache: Dict[str, Any] = {}  # (user_id, platform) -> adapter

        # Platform OAuth configs
        self.x_config = config.get("x", {})
        self.fb_config = config.get("facebook", {})
        self.tt_config = config.get("tiktok", {})

        # Callback URI (user registers this with their apps)
        self.callback_uri = config.get("callback_uri", "http://localhost:8765/callback")

    def _check_user(self, update: Update) -> bool:
        """Check if user is allowed. Returns True if allowed."""
        if not update.effective_user:
            return False
        allowed = self.config.get("bot", {}).get("allowed_users", [])
        if not allowed:  # Empty = allow anyone
            return True
        return update.effective_user.id in allowed

    async def start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command."""
        if not self._check_user(update):
            await update.message.reply_text("⛔ You're not authorized to use this bot.")
            return

        user = update.effective_user
        self.db.ensure_user(user.id, user.username or "", user.first_name or "")

        text = (
            f"👋 *Welcome to CrossPost Bot, {user.first_name}!*\n\n"
            "I can post your messages and media to all your social platforms at once.\n\n"
            "*Setup (one-time):*\n"
            "First, register OAuth apps at each platform's developer portal.\n"
            "Then use the commands below to log in.\n\n"
            "*Commands:*\n"
            "🔧 `/setup` — Step-by-step guide to get API keys\n"
            "🔑 `/login x` — Login to X/Twitter\n"
            "🔑 `/login facebook` — Login to Facebook\n"
            "🔑 `/login instagram` — Login to Instagram\n"
            "🔑 `/login tiktok` — Login to TikTok\n"
            "📊 `/status` — Check login status\n"
            "🚪 `/logout x` — Remove X token\n\n"
            "*Posting:*\n"
            "Just send me any message or media — I'll post it everywhere! 🚀"
        )
        await update.message.reply_text(text, parse_mode="Markdown")

    async def setup(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /setup — step-by-step instructions for each platform."""
        if not self._check_user(update):
            return

        text = (
            "*🔧 CrossPost Setup Guide*\n\n"
            "You need to create OAuth apps at each platform's developer portal.\n"
            "Here's exactly how for each platform:\n\n"
            "*🐦 X / Twitter*\n"
            "1. Go to https://developer.x.com/en/portal/dashboard\n"
            "2. Create a project → Create an app\n"
            "3. In User Authentication Settings:\n"
            "   • App type: Web App\n"
            "   • Callback URI: `http://localhost:8765/callback`\n"
            "   • Website URL: any valid URL\n"
            "4. Generate Client ID + Client Secret\n"
            "5. Copy them to `config.yaml` under `x.client_id` and `x.client_secret`\n\n"
            "*📘 Facebook / 📸 Instagram*\n"
            "1. Go to https://developers.facebook.com/\n"
            "2. Create App → Business type\n"
            "3. Add Products → Facebook Login\n"
            "4. In OAuth settings: add `http://localhost:8765/callback`\n"
            "5. Add Instagram Basic + Content Publish to app review (or use dev mode)\n"
            "6. Copy App ID + App Secret → `config.yaml` under `facebook.app_id`/`facebook.app_secret`\n"
            "7. Instagram uses the same Facebook app — just set `instagram.enabled: true`\n\n"
            "*🎵 TikTok*\n"
            "1. Go to https://developers.tiktok.com/\n"
            "2. Create App → select Content Posting API\n"
            "3. Add redirect URI: `http://localhost:8765/callback`\n"
            "4. Enable scopes: `user.info.basic`, `video.publish`, `video.upload`\n"
            "5. Copy Client Key + Client Secret → `config.yaml` under `tiktok.client_key`/`tiktok.client_secret`\n\n"
            "*After setup:*\n"
            "Use `/login <platform>` to connect each one!\n"
            "Then just send me messages or media to cross-post 🚀"
        )
        await update.message.reply_text(text, parse_mode="Markdown",
                                        disable_web_page_preview=True)

    async def login(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /login <platform> command."""
        if not self._check_user(update):
            return

        user = update.effective_user
        platform = (context.args[0] if context.args else "").strip().lower()

        if platform not in PLATFORM_INFO:
            platforms = "`, `/login ".join(PLATFORM_INFO.keys())
            await update.message.reply_text(
                f"❌ Unknown platform. Use:\n`/login {platforms}`",
                parse_mode="Markdown",
            )
            return

        info = PLATFORM_INFO[platform]
        state = generate_state(user.id, platform)

        # Generate auth URL based on platform
        if platform == "x":
            if not self.x_config.get("client_id"):
                await update.message.reply_text(
                    "❌ X/Twitter client_id not configured.\n"
                    "Register an app at https://developer.x.com and fill config.yaml",
                )
                return
            auth_url = x_get_auth_url(
                self.x_config["client_id"], state, self.callback_uri
            )

        elif platform == "facebook":
            if not self.fb_config.get("app_id"):
                await update.message.reply_text(
                    "❌ Facebook app_id not configured.\n"
                    "Register an app at https://developers.facebook.com and fill config.yaml",
                )
                return
            auth_url = facebook_get_auth_url(
                self.fb_config["app_id"], state, self.callback_uri
            )

        elif platform == "instagram":
            # Instagram uses Facebook's OAuth
            if not self.fb_config.get("app_id"):
                await update.message.reply_text(
                    "❌ Facebook app_id not configured (required for Instagram).\n"
                    "Register an app at https://developers.facebook.com",
                )
                return
            auth_url = facebook_get_auth_url(
                self.fb_config["app_id"], state, self.callback_uri
            )

        elif platform == "tiktok":
            if not self.tt_config.get("client_key"):
                await update.message.reply_text(
                    "❌ TikTok client_key not configured.\n"
                    "Register an app at https://developers.tiktok.com and fill config.yaml",
                )
                return
            auth_url = tiktok_get_auth_url(
                self.tt_config["client_key"], state, self.callback_uri
            )

        # Store state for later callback
        context.user_data["oauth_state"] = state
        context.user_data["oauth_platform"] = platform

        await update.message.reply_text(
            f"{info['emoji']} *Login to {info['name']}*\n\n"
            f"1️⃣ Click the link below to authorize\n"
            f"2️⃣ After authorizing, you'll be redirected to `{self.callback_uri}`\n"
            f"3️⃣ *Copy the ENTIRE URL you were redirected to* and paste it here\n\n"
            f"[🔗 Click here to authorize]({auth_url})",
            parse_mode="Markdown",
            disable_web_page_preview=True,
        )

    async def handle_callback_url(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle a pasted OAuth callback URL from the user."""
        if not self._check_user(update):
            return

        user = update.effective_user
        text = update.message.text.strip()

        state = context.user_data.get("oauth_state")
        platform = context.user_data.get("oauth_platform")

        if not state or not platform:
            await update.message.reply_text(
                "❌ No pending login. Start with `/login <platform>` first.",
                parse_mode="Markdown",
            )
            return

        # Extract code from URL
        result = extract_code_from_url(text)
        if result is None:
            await update.message.reply_text(
                "❌ Couldn't find an authorization code in that URL.\n"
                "Make sure you paste the full URL you were redirected to.\n"
                "It should contain `?code=...` in the address bar.",
            )
            return

        if isinstance(result, dict) and "error" in result:
            await update.message.reply_text(
                f"❌ Authorization failed: {result.get('error')}\n"
                f"{result.get('error_description', '')}\n\n"
                "Try `/login` again.",
                parse_mode="Markdown",
            )
            context.user_data.pop("oauth_state", None)
            context.user_data.pop("oauth_platform", None)
            return

        code = result.get("code")

        # Verify state matches
        stored_state = consume_state(state)
        if stored_state is None or stored_state.get("user_id") != user.id:
            await update.message.reply_text("❌ Invalid or expired login session. Start again with `/login`.")
            return

        # Exchange code for token
        await update.message.reply_text(f"🔄 Exchanging authorization code for {PLATFORM_INFO[platform]['name']} token...")

        try:
            if platform == "x":
                result_data = await x_exchange_code(
                    self.x_config["client_id"],
                    self.x_config["client_secret"],
                    code,
                    state,
                    self.callback_uri,
                )
                if "access_token" in result_data:
                    self.db.save_token(user.id, "x", result_data)
                    await update.message.reply_text("✅ *X/Twitter* logged in successfully! 🐦", parse_mode="Markdown")
                else:
                    await update.message.reply_text(
                        f"❌ Token exchange failed: {result_data}",
                    )

            elif platform in ("facebook", "instagram"):
                result_data = await facebook_exchange_code(
                    self.fb_config["app_id"],
                    self.fb_config["app_secret"],
                    code,
                    self.callback_uri,
                )
                if "access_token" in result_data:
                    short_token = result_data["access_token"]
                    # Get long-lived token
                    long_result = await facebook_get_long_lived_token(
                        self.fb_config["app_id"],
                        self.fb_config["app_secret"],
                        short_token,
                    )
                    long_token = long_result.get("access_token", short_token)
                    result_data["access_token"] = long_token

                    # Try to get pages the user manages
                    from urllib.parse import urlencode
                    import json, urllib.request
                    pages_url = f"https://graph.facebook.com/v21.0/me/accounts?access_token={long_token}"
                    try:
                        with urllib.request.urlopen(pages_url, timeout=15) as resp:
                            pages_data = json.loads(resp.read().decode())
                        pages = pages_data.get("data", [])
                        if pages:
                            page = pages[0]
                            result_data["page_id"] = page["id"]
                            result_data["page_access_token"] = page["access_token"]

                            # Try to get IG business account
                            ig_url = f"https://graph.facebook.com/v21.0/{page['id']}?fields=instagram_business_account&access_token={page['access_token']}"
                            try:
                                with urllib.request.urlopen(ig_url, timeout=10) as resp:
                                    ig_data = json.loads(resp.read().decode())
                                ig_acct = ig_data.get("instagram_business_account", {})
                                if ig_acct:
                                    result_data["business_account_id"] = ig_acct.get("id", "")
                            except Exception:
                                pass
                    except Exception:
                        pass

                    # Save for both Facebook and Instagram if applicable
                    self.db.save_token(user.id, "facebook", result_data)
                    emoji = "📘"
                    await update.message.reply_text(
                        f"✅ *Facebook* logged in successfully! {emoji}\n"
                        f"Page: {result_data.get('page_id', '?')}",
                        parse_mode="Markdown",
                    )

                    if result_data.get("business_account_id"):
                        self.db.save_token(user.id, "instagram", result_data)
                        await update.message.reply_text(
                            f"✅ *Instagram* also connected! 📸\n"
                            f"IG Business Account: {result_data.get('business_account_id')}",
                            parse_mode="Markdown",
                        )
                else:
                    await update.message.reply_text(
                        f"❌ Token exchange failed: {result_data}",
                    )

            elif platform == "tiktok":
                result_data = await tiktok_exchange_code(
                    self.tt_config["client_key"],
                    self.tt_config["client_secret"],
                    code,
                    self.callback_uri,
                )
                if "access_token" in result_data.get("data", {}):
                    token_data = result_data["data"]
                    self.db.save_token(user.id, "tiktok", token_data)
                    await update.message.reply_text(
                        f"✅ *TikTok* logged in successfully! 🎵",
                        parse_mode="Markdown",
                    )
                else:
                    await update.message.reply_text(
                        f"❌ Token exchange failed: {result_data}",
                    )

        except Exception as e:
            logger.exception(f"Token exchange failed for {platform}")
            await update.message.reply_text(f"❌ Error during login: {e}")

        # Cleanup
        context.user_data.pop("oauth_state", None)
        context.user_data.pop("oauth_platform", None)

    async def status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /status — show connected platforms."""
        if not self._check_user(update):
            return

        user = update.effective_user
        platforms = self.db.get_all_platforms(user.id)

        lines = ["📊 *Connected Platforms*\n"]
        for p, is_connected in platforms.items():
            info = PLATFORM_INFO[p]
            icon = "✅" if is_connected else "❌"
            lines.append(f"{icon} {info['emoji']} {info['name']}")

        lines.append("\n---")
        lines.append("🔑 Use `/login <platform>` to connect")
        lines.append("🚪 Use `/logout <platform>` to disconnect")

        await update.message.reply_text("\n".join(lines), parse_mode="Markdown")

    async def logout(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /logout <platform>."""
        if not self._check_user(update):
            return

        user = update.effective_user
        platform = (context.args[0] if context.args else "").strip().lower()

        if platform not in PLATFORM_INFO:
            await update.message.reply_text(
                "❌ Unknown platform. Options: x, facebook, instagram, tiktok",
            )
            return

        if self.db.delete_token(user.id, platform):
            await update.message.reply_text(
                f"🚪 Logged out of {PLATFORM_INFO[platform]['name']}",
            )
        else:
            await update.message.reply_text(
                f"❌ Not logged into {PLATFORM_INFO[platform]['name']}",
            )

        # Also clear from adapter cache
        self._adapter_cache.pop((user.id, platform), None)

    def _get_adapter(self, user_id: int, platform: str) -> Optional[Any]:
        """Get a posting adapter for a user+platform."""
        cache_key = (user_id, platform)
        if cache_key in self._adapter_cache:
            return self._adapter_cache[cache_key]

        token_data = self.db.get_token(user_id, platform)
        if not token_data:
            return None

        platform_config = self.config.get(platform, {})
        adapter_config = make_adapter_config(platform, token_data, platform_config)

        # Build the right adapter
        if platform == "x":
            adapter = XAdapter(adapter_config)
        elif platform == "facebook":
            adapter = FacebookAdapter(adapter_config)
        elif platform == "instagram":
            adapter = InstagramAdapter(adapter_config)
        elif platform == "tiktok":
            adapter = TikTokAdapter(adapter_config)
        else:
            return None

        self._adapter_cache[cache_key] = adapter
        return adapter

    async def handle_post(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle any user message — post to all connected platforms."""
        if not self._check_user(update):
            return

        user = update.effective_user
        message = update.message

        # Get text
        text = message.text or message.caption or ""

        # Get media files
        media_paths = []
        media_type = "none"

        if message.photo:
            # Download the largest photo
            photo = message.photo[-1]
            file = await photo.get_file()
            media_path = f"/tmp/crosspost_bot_{user.id}_{photo.file_id}.jpg"
            await file.download_to_drive(media_path)
            media_paths.append(media_path)
            media_type = "image"

        elif message.video:
            file = await message.video.get_file()
            ext = "mp4"
            media_path = f"/tmp/crosspost_bot_{user.id}_{file.file_id}.{ext}"
            await file.download_to_drive(media_path)
            media_paths.append(media_path)
            media_type = "video"

        elif message.document:
            file = await message.document.get_file()
            fname = message.document.file_name or "file"
            ext = fname.split(".")[-1] if "." in fname else "bin"
            media_path = f"/tmp/crosspost_bot_{user.id}_{file.file_id}.{ext}"
            await file.download_to_drive(media_path)
            if ext in ("jpg", "jpeg", "png", "gif", "webp"):
                media_type = "image"
            elif ext in ("mp4", "mov", "avi"):
                media_type = "video"
            media_paths.append(media_path)

        if not text and not media_paths:
            await update.message.reply_text(
                "Send me text, a photo, or a video and I'll post it everywhere! 📤",
            )
            return

        # Check which platforms are connected
        connected = self.db.get_connected_platforms(user.id)
        if not connected:
            await update.message.reply_text(
                "❌ No platforms connected yet.\n"
                "Use `/login x`, `/login facebook`, etc. to connect.",
                parse_mode="Markdown",
            )
            return

        # Get posting platforms (from config defaults, filtered by connected)
        default_p = self.config.get("posting", {}).get("default_platforms", connected)
        platforms = [p for p in default_p if p in connected]
        if not platforms:
            await update.message.reply_text("❌ No connected platforms match your defaults.")
            return

        # Send progress message
        progress_msg = await update.message.reply_text(
            f"📤 Posting to {len(platforms)} platform(s)...\n"
            + "\n".join(f"  ⏳ {PLATFORM_INFO[p]['emoji']} {PLATFORM_INFO[p]['name']}" for p in platforms)
        )

        # Post to each platform
        results = []
        for platform in platforms:
            adapter = self._get_adapter(user.id, platform)
            if not adapter:
                results.append(PostResult(platform, False, error="Not logged in"))
                continue

            try:
                result = adapter.post(
                    text=text,
                    media_paths=media_paths or None,
                    media_type=media_type,
                )
                results.append(result)
            except Exception as e:
                logger.exception(f"Post to {platform} failed")
                results.append(PostResult(platform, False, error=str(e)))

        # Build result message
        lines = ["📊 *Post Results*\n"]
        for r in results:
            info = PLATFORM_INFO.get(r.platform, {"emoji": "❓", "name": r.platform})
            if r.success:
                url_part = f" — [View]({r.url})" if r.url else ""
                lines.append(f"✅ {info['emoji']} {info['name']}{url_part}")
            else:
                lines.append(f"❌ {info['emoji']} {info['name']}: `{r.error}`")

        successes = sum(1 for r in results if r.success)
        lines.append(f"\n📊 {successes}/{len(results)} posted successfully")

        # Edit the progress message
        await progress_msg.edit_text("\n".join(lines), parse_mode="Markdown",
                                     disable_web_page_preview=True)

        # Cleanup temp files
        for path in media_paths:
            try:
                os.remove(path)
            except OSError:
                pass

    async def help_cmd(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help."""
        text = (
            "*CrossPost Bot — Post everywhere at once*\n\n"
            "*Setup:*\n"
            "1. Create OAuth apps at each platform's developer portal\n"
            "2. Fill in the API credentials in config.yaml\n"
            "3. Use `/login <platform>` to connect each platform\n\n"
            "*Commands:*\n"
            "`/start` — Welcome + intro\n"
            "`/login <platform>` — Connect a platform (x, facebook, instagram, tiktok)\n"
            "`/status` — Check which platforms are connected\n"
            "`/logout <platform>` — Disconnect a platform\n"
            "`/help` — This message\n\n"
            "*Posting:*\n"
            "Simply type any message, share a photo, or send a video!\n"
            "It will be posted to all your connected platforms.\n\n"
            "*Developer Portals:*\n"
            "🐦 X: https://developer.x.com\n"
            "📘 FB: https://developers.facebook.com\n"
            "🎵 TT: https://developers.tiktok.com"
        )
        await update.message.reply_text(text, parse_mode="Markdown",
                                        disable_web_page_preview=True)

    async def handle_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Route messages to the right handler."""
        text = (update.message.text or "").strip()

        # Check if it looks like a callback URL (contains code parameter)
        if "?code=" in text.lower() or "&code=" in text.lower():
            return await self.handle_callback_url(update, context)

        # Otherwise, treat as a post
        await self.handle_post(update, context)

    def build_app(self) -> Application:
        """Build and return the Telegram Application."""
        token = self.config.get("bot", {}).get("token", "")
        if not token:
            raise ValueError("Bot token is required! Get one from @BotFather")

        app = Application.builder().token(token).build()

        # Register handlers
        app.add_handler(CommandHandler("start", self.start))
        app.add_handler(CommandHandler("setup", self.setup))
        app.add_handler(CommandHandler("help", self.help_cmd))
        app.add_handler(CommandHandler("status", self.status))
        app.add_handler(CommandHandler("login", self.login))
        app.add_handler(CommandHandler("logout", self.logout))

        # Message handlers (text, photo, video, document)
        app.add_handler(MessageHandler(
            filters.TEXT & ~filters.COMMAND,
            self.handle_message,
        ))
        app.add_handler(MessageHandler(
            filters.PHOTO | filters.VIDEO | filters.Document.ALL,
            self.handle_message,
        ))

        return app

    def run(self):
        """Run the bot."""
        app = self.build_app()
        logger.info("CrossPost Bot started! Press Ctrl+C to stop.")
        print("🚀 CrossPost Bot running... Send /start on Telegram")
        app.run_polling(allowed_updates=Update.ALL_TYPES)