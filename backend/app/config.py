import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_env(path: Path = ROOT / ".env") -> None:
    """Lê o .env sem sobrescrever o que já veio do ambiente."""
    if not path.is_file():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


load_env()

DATABASE_URL = os.environ.get("DATABASE_URL", "")
API_TOKEN = os.environ.get("LINGUE_API_TOKEN", "")
MEDIA_DIR = Path(os.environ.get("LINGUE_MEDIA_DIR", ROOT / "data" / "media"))
TIMEZONE = os.environ.get("TZ", "America/Sao_Paulo")
MAX_MEDIA_BYTES = 25 * 1024 * 1024

DEFAULT_SETTINGS = {
    "language": "es",
    "level": "intermediate",
    "session_size": 12,
    "daily_goal_minutes": 20,
    "intervals_days": [1, 3, 7, 15, 30],
    "mix": {"review": 40, "difficulty": 30, "new": 20, "challenge": 10},
    "disabled_types": [],
}
