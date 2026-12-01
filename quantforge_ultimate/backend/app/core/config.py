"""Runtime configuration.

Values come from environment variables (optionally loaded from ``backend/.env``).
No secret has a default: a missing API key means the provider is reported as
"not configured", never silently replaced by fake data.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_NAME = "QUANTFORGE ULTIMATE AI"
API_VERSION = "1.0.0"
# Oldest Android client version this backend accepts (semantic version).
MIN_CLIENT_VERSION = "1.0.0"
TRADING_MODE = "PAPER_ONLY"  # V1: there is no live execution code path at all.

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = BACKEND_DIR.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (no extra dependency). Existing env vars win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _env_bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def _version_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for p in v.split("."):
        num = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(num) if num else 0)
    return tuple(parts)


def version_at_least(version: str, minimum: str) -> bool:
    return _version_tuple(version) >= _version_tuple(minimum)


@dataclass
class Settings:
    data_dir: Path
    log_dir: Path
    database_url: str
    host: str = "127.0.0.1"
    port: int = 8765
    twelve_data_api_key: str | None = None
    allow_remote: bool = False
    admin_key: str | None = None
    llm_provider: str = "none"
    llm_api_key: str | None = None
    llm_model: str | None = None
    scheduler_enabled: bool = True
    scheduler_tick_seconds: int = 30
    paper_tick_seconds: int = 60
    max_cpu_load_per_core: float = 1.5
    min_free_memory_mb: int = 150
    log_max_bytes: int = 2_000_000
    log_backups: int = 5
    extra: dict = field(default_factory=dict)

    @property
    def db_path(self) -> Path | None:
        if self.database_url.startswith("sqlite:///"):
            return Path(self.database_url.removeprefix("sqlite:///"))
        return None


def load_settings() -> Settings:
    _load_dotenv(BACKEND_DIR / ".env")
    data_dir = Path(os.environ.get("QF_DATA_DIR", PROJECT_DIR / "data")).resolve()
    log_dir = Path(os.environ.get("QF_LOG_DIR", PROJECT_DIR / "logs")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    db_url = os.environ.get("QF_DATABASE_URL", f"sqlite:///{data_dir / 'quantforge.db'}")
    host = os.environ.get("QF_HOST", "127.0.0.1")
    allow_remote = _env_bool("QF_ALLOW_REMOTE", False)
    if host not in {"127.0.0.1", "localhost", "::1"} and not allow_remote:
        # Security default: never expose the API beyond the device unless
        # explicitly allowed.
        host = "127.0.0.1"
    return Settings(
        data_dir=data_dir,
        log_dir=log_dir,
        database_url=db_url,
        host=host,
        port=int(os.environ.get("QF_PORT", "8765")),
        twelve_data_api_key=os.environ.get("TWELVE_DATA_API_KEY") or None,
        allow_remote=allow_remote,
        admin_key=os.environ.get("QF_ADMIN_KEY") or None,
        llm_provider=os.environ.get("QF_LLM_PROVIDER", "none"),
        llm_api_key=os.environ.get("QF_LLM_API_KEY") or None,
        llm_model=os.environ.get("QF_LLM_MODEL") or None,
        scheduler_enabled=_env_bool("QF_SCHEDULER_ENABLED", True),
        scheduler_tick_seconds=int(os.environ.get("QF_SCHEDULER_TICK", "30")),
        paper_tick_seconds=int(os.environ.get("QF_PAPER_TICK", "60")),
        max_cpu_load_per_core=float(os.environ.get("QF_MAX_LOAD_PER_CORE", "1.5")),
        min_free_memory_mb=int(os.environ.get("QF_MIN_FREE_MEM_MB", "150")),
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def override_settings(s: Settings | None) -> None:
    """Used by tests and the CLI."""
    global _settings
    _settings = s
