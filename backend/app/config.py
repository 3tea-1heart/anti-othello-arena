"""Backend configuration.  Everything has a safe default; nothing is billed."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class Settings:
    db_path: Path = field(default_factory=lambda: Path(os.environ.get("AOA_DB", ROOT / "data" / "arena.db")))
    secret: str = field(default_factory=lambda: os.environ.get("AOA_SECRET", "dev-insecure-change-me"))
    token_ttl_minutes: int = int(os.environ.get("AOA_TOKEN_TTL", "720"))
    admin_users: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            u.strip() for u in os.environ.get("AOA_ADMINS", "admin").split(",") if u.strip()
        )
    )
    upload_dir: Path = field(default_factory=lambda: Path(os.environ.get("AOA_UPLOADS", ROOT / "data" / "uploads")))
    max_upload_bytes: int = int(os.environ.get("AOA_MAX_UPLOAD", str(2 * 1024 * 1024)))
    allowed_suffixes: tuple[str, ...] = (".py", ".cpp", ".cc", ".hpp", ".h", ".json", ".md", ".txt", ".rs", ".go", ".js", ".ts", ".java")
    #: Community code is never executed unless this is explicitly enabled.
    allow_untrusted: bool = field(default_factory=lambda: _bool("AOA_ALLOW_UNTRUSTED", False))
    isolation: str = field(default_factory=lambda: os.environ.get("AOA_ISOLATION", "local"))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip() for o in os.environ.get("AOA_CORS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()
        )
    )
    worker_poll_seconds: float = float(os.environ.get("AOA_WORKER_POLL", "2.0"))
    enable_worker: bool = field(default_factory=lambda: _bool("AOA_WORKER", True))

    def ensure_dirs(self) -> None:
        self.upload_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)


settings = Settings()
