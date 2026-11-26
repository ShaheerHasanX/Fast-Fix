from dataclasses import dataclass
import os
from pathlib import Path

from dotenv import load_dotenv


ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Settings:
    database_url: str
    session_secret: str
    secure_cookie: bool
    demo_mode: bool
    storage: str
    photo_dir: Path

    @classmethod
    def from_env(cls):
        hosted = os.getenv("VERCEL") == "1"
        settings = cls(
            database_url=os.getenv("DATABASE_URL", ""),
            session_secret=os.getenv("SESSION_SECRET", ""),
            secure_cookie=os.getenv("COOKIE_SECURE", "true" if hosted else "false").lower() == "true",
            demo_mode=os.getenv("DEMO_MODE", "false").lower() == "true",
            storage=os.getenv("PHOTO_STORAGE", "s3" if hosted else "local"),
            photo_dir=ROOT / os.getenv("PHOTO_DIR", ".photos"),
        )
        if not settings.database_url:
            raise RuntimeError("Set DATABASE_URL in your environment or .env.")
        if len(settings.session_secret) < 32:
            raise RuntimeError("Set SESSION_SECRET to a random value of at least 32 characters.")
        if settings.storage not in {"local", "s3"}:
            raise RuntimeError("PHOTO_STORAGE must be local or s3.")
        if settings.storage == "s3" and not os.getenv("S3_BUCKET"):
            raise RuntimeError("Set S3_BUCKET for S3 photo storage.")
        if hosted and (settings.storage != "s3" or not settings.secure_cookie or settings.demo_mode):
            raise RuntimeError("Vercel requires S3 storage, secure cookies, and DEMO_MODE=false.")
        return settings
