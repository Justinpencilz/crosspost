"""OAuth login flows for all platforms.

Provides auth URLs and token exchange for X, Facebook, Instagram, TikTok.
Supports both:
  1. Callback server (web server handles redirect)
  2. Manual paste (user copies redirect URL back to bot)
"""

import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request
import urllib.error
from typing import Any, Dict, Optional, Tuple


# In-memory state store for OAuth (maps state -> user_id + platform)
_oauth_states: Dict[str, Dict] = {}


def generate_state(user_id: int, platform: str) -> str:
    """Generate a unique OAuth state and store it."""
    state = secrets.token_urlsafe(32)
    _oauth_states[state] = {"user_id": user_id, "platform": platform}
    return state


def consume_state(state: str) -> Optional[Dict]:
    """Retrieve and remove a stored OAuth state."""
    return _oauth_states.pop(state, None)


# =============================================================================
# PKCE helpers
# =============================================================================

def generate_pkce_pair() -> Tuple[str, str]:
    """Generate PKCE code_verifier and code_challenge (SHA256)."""
    code_verifier = secrets.token_urlsafe(64)
    code_challenge = base64.urlsafe_b64encode(
        hashlib.sha256(code_verifier.encode()).digest()
    ).rstrip(b"=").decode()
    return code_verifier, code_challenge


# PKCE verifiers stored per state
_pkce_verifiers: Dict[str, str] = {}


def save_pkce_verifier(state: str, verifier: str):
    _pkce_verifiers[state] = verifier


def pop_pkce_verifier(state: str) -> Optional[str]:
    return _pkce_verifiers.pop(state, None)


# =============================================================================
# X / Twitter OAuth 2.0 PKCE
# =============================================================================

def x_get_auth_url(client_id: str, state: str, redirect_uri: str) -> str:
    """Generate X OAuth 2.0 authorization URL with PKCE."""
    verifier, challenge = generate_pkce_pair()
    save_pkce_verifier(state, verifier)

    params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": "tweet.read tweet.write users.read offline.access",
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    })
    return f"https://x.com/i/oauth2/authorize?{params}"


async def x_exchange_code(client_id: str, client_secret: str,
                          code: str, state: str, redirect_uri: str) -> Dict:
    """Exchange auth code for X tokens."""
    import aiohttp
    verifier = pop_pkce_verifier(state) or state
    data = {
        "code": code,
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "code_verifier": verifier,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            "https://api.x.com/2/oauth2/token",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ) as resp:
            return await resp.json()


async def x_refresh_token(client_id: str, client_secret: str,
                           refresh_token: str) -> Dict:
    """Refresh X OAuth token."""
    import aiohttp
    data = {
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            "https://api.x.com/2/oauth2/token",
            data=data,
        ) as resp:
            return await resp.json()


# =============================================================================
# Facebook OAuth 2.0
# =============================================================================

def facebook_get_auth_url(app_id: str, state: str, redirect_uri: str) -> str:
    """Generate Facebook OAuth authorization URL."""
    params = urllib.parse.urlencode({
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": "pages_show_list pages_read_engagement pages_manage_posts "
                 "instagram_basic instagram_content_publish business_management",
        "response_type": "code",
    })
    return f"https://www.facebook.com/v21.0/dialog/oauth?{params}"


async def facebook_exchange_code(app_id: str, app_secret: str,
                                  code: str, redirect_uri: str) -> Dict:
    """Exchange auth code for Facebook short-lived token."""
    import aiohttp
    params = {
        "client_id": app_id,
        "client_secret": app_secret,
        "code": code,
        "redirect_uri": redirect_uri,
    }
    async with aiohttp.ClientSession() as session:
        url = f"https://graph.facebook.com/v21.0/oauth/access_token?{urllib.parse.urlencode(params)}"
        async with session.get(url) as resp:
            return await resp.json()


async def facebook_get_long_lived_token(app_id: str, app_secret: str,
                                         short_token: str) -> Dict:
    """Exchange short-lived FB token for 60-day token."""
    import aiohttp
    params = {
        "grant_type": "fb_exchange_token",
        "client_id": app_id,
        "client_secret": app_secret,
        "fb_exchange_token": short_token,
    }
    async with aiohttp.ClientSession() as session:
        url = f"https://graph.facebook.com/v21.0/oauth/access_token?{urllib.parse.urlencode(params)}"
        async with session.get(url) as resp:
            return await resp.json()


# =============================================================================
# TikTok OAuth 2.0
# =============================================================================

def tiktok_get_auth_url(client_key: str, state: str, redirect_uri: str) -> str:
    """Generate TikTok OAuth authorization URL."""
    params = urllib.parse.urlencode({
        "client_key": client_key,
        "scope": "user.info.basic,video.publish,video.upload",
        "redirect_uri": redirect_uri,
        "state": state,
        "response_type": "code",
    })
    return f"https://www.tiktok.com/v2/auth/authorize?{params}"


async def tiktok_exchange_code(client_key: str, client_secret: str,
                                code: str, redirect_uri: str) -> Dict:
    """Exchange auth code for TikTok tokens."""
    import aiohttp
    data = {
        "client_key": client_key,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            "https://open.tiktokapis.com/v2/oauth/token/",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        ) as resp:
            return await resp.json()


async def tiktok_refresh_token(client_key: str, client_secret: str,
                                refresh_token: str) -> Dict:
    """Refresh TikTok token."""
    import aiohttp
    data = {
        "client_key": client_key,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            "https://open.tiktokapis.com/v2/oauth/token/",
            data=data,
        ) as resp:
            return await resp.json()


# =============================================================================
# Helper: extract code from callback URL
# =============================================================================

def extract_code_from_url(url: str) -> Optional[Dict]:
    """Extract OAuth code and state from a callback URL."""
    # Strip fragments (#) and extra params
    parsed = urllib.parse.urlparse(url)
    params = urllib.parse.parse_qs(parsed.query)
    code = params.get("code", [None])[0]
    state = params.get("state", [None])[0]
    error = params.get("error", [None])[0]
    if error:
        error_desc = params.get("error_description", [""])[0]
        return {"error": error, "error_description": error_desc}
    if code and state:
        return {"code": code, "state": state}
    return None


# =============================================================================
# Adapter: wraps the stored tokens into a format our posting adapters expect
# =============================================================================

def make_adapter_config(platform: str, token_data: Dict,
                        platform_config: Dict) -> Dict:
    """Build a config dict for our posting adapters from stored OAuth tokens."""
    if platform == "x":
        return {
            "enabled": True,
            "app_name": "crosspost",
            "username": token_data.get("username", ""),
        }
    elif platform == "facebook":
        return {
            "enabled": True,
            "page_id": token_data.get("page_id", ""),
            "page_access_token": token_data.get("page_access_token", "")
                         or token_data.get("access_token", ""),
            "api_version": "v21.0",
        }
    elif platform == "instagram":
        return {
            "enabled": True,
            "business_account_id": token_data.get("business_account_id", ""),
            "page_access_token": token_data.get("page_access_token", "")
                         or token_data.get("access_token", ""),
            "api_version": "v21.0",
        }
    elif platform == "tiktok":
        data = token_data.get("data", token_data)
        return {
            "enabled": True,
            "open_id": data.get("open_id", token_data.get("open_id", "")),
            "access_token": data.get("access_token", token_data.get("access_token", "")),
        }
    return {}