"""CrossPost Telegram Bot — Runner.

Usage:
    python main.py --config config.yaml
"""

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml

# Ensure we can import from the package
sys.path.insert(0, str(Path(__file__).parent))

from bot import CrossPostBot


def load_config(path: str) -> dict:
    """Load YAML config file."""
    with open(path) as f:
        return yaml.safe_load(f)


def setup_logging(level: str = "INFO"):
    """Configure logging."""
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        level=getattr(logging, level.upper(), logging.INFO),
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main():
    parser = argparse.ArgumentParser(
        description="CrossPost Telegram Bot — Post to all platforms from Telegram",
    )
    parser.add_argument("--config", "-c", default="config.yaml",
                        help="Path to config YAML (default: config.yaml)")
    parser.add_argument("--log-level", default="INFO",
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--token", help="Override bot token (env: CROSSPOST_BOT_TOKEN)")

    args = parser.parse_args()
    setup_logging(args.log_level)

    # Load config
    config_path = args.config
    if not os.path.exists(config_path):
        print(f"❌ Config file not found: {config_path}")
        print("   Copy config.yaml from the project root and fill in your credentials.")
        sys.exit(1)

    config = load_config(config_path)

    # Token: CLI arg > env var > config file
    token = args.token or os.environ.get("CROSSPOST_BOT_TOKEN") or config.get("bot", {}).get("token", "")
    if not token:
        print("❌ Bot token is required!")
        print("   Get one from @BotFather on Telegram.")
        print("   Set via: --token, CROSSPOST_BOT_TOKEN env, or config.yaml")
        sys.exit(1)

    config.setdefault("bot", {})["token"] = token

    print("🚀 CrossPost Bot Starting...")
    print(f"   Config: {config_path}")
    print(f"   Bot Token: {token[:8]}...{token[-4:]}")

    # Check which platforms have credentials
    for platform in ["x", "facebook", "tiktok"]:
        pconfig = config.get(platform, {})
        has_creds = bool(pconfig.get("client_id") or pconfig.get("app_id") or pconfig.get("client_key"))
        print(f"   {platform}: {'✅ has credentials' if has_creds else '❌ no credentials (set in config)'}")

    bot = CrossPostBot(config)
    bot.run()


if __name__ == "__main__":
    main()