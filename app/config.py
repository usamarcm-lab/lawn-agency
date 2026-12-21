"""Settings loaded from environment variables and /config JSON files. No secrets live in code."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
CONTENT_DIR = Path(os.getenv("CONTENT_DIR", ROOT / "Content"))


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def brand() -> dict:
    return json.loads((CONFIG_DIR / "brand_settings.json").read_text())


def schedule() -> dict:
    return json.loads((CONFIG_DIR / "publishing_schedule.json").read_text())


DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{ROOT / 'lawn_agency.db'}"
AGENT_MODE = os.getenv("AGENT_MODE", "offline")  # "live" or "offline"
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-haiku-5-5")  # cheapest; set claude-sonnet-5-5 for higher quality
AUTO_PUBLISH_ENABLED = os.getenv("AUTO_PUBLISH_ENABLED", "false").lower() == "true"
APPROVAL_PHRASE = "POST IT"
