from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from core.config.settings import settings


@dataclass(frozen=True)
class AppConfig:
    env: str
    data_root: Path
    log_level: str
    padena_model_root: Path | None = None
    padena_model_version: str = "1.0.0"


def load_config() -> AppConfig:
    """
    Loads the core application configuration, utilizing the
    environment-aware settings profile from settings.py.
    """
    data_root = Path(settings.DATA_ROOT_RAW).expanduser().resolve()
    data_root.mkdir(parents=True, exist_ok=True)

    padena_root_raw = settings.PADENA_MODEL_ROOT_RAW

    padena_model_root = (
        Path(padena_root_raw).expanduser().resolve()
        if padena_root_raw and padena_root_raw.strip()
        else None
    )

    return AppConfig(
        env=settings.APP_ENV,
        data_root=data_root,
        log_level=settings.LOG_LEVEL,
        padena_model_root=padena_model_root,
        padena_model_version=settings.PADENA_MODEL_VERSION,
    )


def get_database_url() -> str:
    return settings.DATABASE_URL
