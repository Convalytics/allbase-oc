from __future__ import annotations

import os
from pathlib import Path


def default_home_path() -> Path:
    raw = os.getenv("ALLBASE_HOME", "~/.allbase")
    return Path(raw).expanduser()


def default_config_path() -> Path:
    raw = os.getenv("ALLBASE_CONFIG_PATH")
    if raw:
        return Path(raw).expanduser()
    return default_home_path() / "config.yaml"


def default_compose_path() -> Path:
    raw = os.getenv("ALLBASE_COMPOSE_FILE")
    if raw:
        return Path(raw).expanduser()
    return default_home_path() / "docker" / "docker-compose.safe.yml"


def default_template_path() -> Path:
    raw = os.getenv("ALLBASE_TEMPLATE_PATH")
    if raw:
        return Path(raw).expanduser()
    return default_home_path() / "templates" / "config.v1.yaml"


def default_backups_path() -> Path:
    raw = os.getenv("ALLBASE_BACKUPS_DIR")
    if raw:
        return Path(raw).expanduser()
    return default_home_path() / "backups"


def default_workspace_path() -> Path:
    raw = os.getenv("ALLBASE_WORKSPACE_PATH", "~/allbase-workspace")
    return Path(raw).expanduser()


def fallback_secrets_path(workspace_path: Path) -> Path:
    return workspace_path / ".allbase" / "secrets.env"
