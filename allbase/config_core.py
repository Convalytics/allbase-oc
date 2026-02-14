from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - environment dependent
    yaml = None


DEFAULT_CONFIG_PATH = Path("config.yaml")
DEFAULT_TEMPLATE_PATH = Path("templates/config.v1.yaml")
SCHEMA_VERSION = 1
TOP_LEVEL_SECTIONS = (
    "gateway",
    "docker",
    "channels",
    "agents",
    "routing",
    "security",
    "backup",
    "meta",
)
SENSITIVE_KEYWORDS = ("secret", "token", "password", "apikey", "api_key", "credential")


class ConfigError(Exception):
    """Base error for config operations."""


class ConfigIOError(ConfigError):
    """Raised when config files cannot be read/written."""


def default_config() -> dict[str, Any]:
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    return {
        "schemaVersion": SCHEMA_VERSION,
        "gateway": {
            "bindHost": "127.0.0.1",
            "bindPort": 18789,
            "authTokenEnabled": True,
        },
        "docker": {
            "image": "ghcr.io/openclaw/openclaw:latest",
            "securityProfile": "compatible",
            "workspaceMount": "~/allbase-workspace",
            "stateVolume": "allbase_state",
        },
        "channels": {
            "telegram": {
                "enabled": False,
                "bot_token_ref": "secrets:telegram_bot_token",
                "chat_id_ref": "state:telegram_chat_id",
            }
        },
        "agents": {
            "default": {
                "enabled": True,
                "profile": "default",
                "model": "auto",
                "workspace": "~/allbase-workspace/default",
                "agentDir": "agents/default",
            }
        },
        "routing": {
            "bindings": [],
        },
        "security": {
            "defaultProfile": "compatible",
            "profiles": {
                "compatible": {
                    "readOnlyRootfs": False,
                    "sandboxNetwork": "restricted",
                },
                "strict": {
                    "readOnlyRootfs": True,
                    "sandboxNetwork": "none",
                },
            },
        },
        "backup": {
            "defaultMode": "portable",
            "encryption": {
                "tool": "age",
                "keySource": "passphrase",
            },
        },
        "meta": {
            "managedByVersion": "0.1.0",
            "createdAt": now,
            "updatedAt": now,
        },
    }


def load_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise ConfigIOError(f"Config file not found: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigIOError(f"Failed reading config file {path}: {exc}") from exc
    data = _parse_text(text, path)
    if not isinstance(data, dict):
        raise ConfigIOError(f"Config root must be an object: {path}")
    return data


def save_config(path: Path, config: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = serialize_config(config)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ConfigIOError(f"Failed writing config file {path}: {exc}") from exc


def serialize_config(config: dict[str, Any]) -> str:
    if yaml is not None:
        return yaml.safe_dump(config, sort_keys=False, allow_unicode=False)
    return json.dumps(config, indent=2) + "\n"


def validate_config(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    schema_version = config.get("schemaVersion")
    if schema_version is None:
        errors.append("Missing required key: schemaVersion")
    elif not isinstance(schema_version, int):
        errors.append("schemaVersion must be an integer")
    elif schema_version != SCHEMA_VERSION:
        errors.append(
            f"schemaVersion must be {SCHEMA_VERSION} (found {schema_version})"
        )

    for section in TOP_LEVEL_SECTIONS:
        if section not in config:
            errors.append(f"Missing top-level section: {section}")
            continue
        if not isinstance(config[section], dict):
            errors.append(f"Top-level section must be an object: {section}")

    routing = config.get("routing")
    if isinstance(routing, dict) and "bindings" in routing:
        if not isinstance(routing["bindings"], list):
            errors.append("routing.bindings must be a list")

    security = config.get("security")
    if isinstance(security, dict):
        default_profile = security.get("defaultProfile")
        profiles = security.get("profiles")
        if default_profile is not None and not isinstance(default_profile, str):
            errors.append("security.defaultProfile must be a string")
        if profiles is not None and not isinstance(profiles, dict):
            errors.append("security.profiles must be an object")

    meta = config.get("meta")
    if isinstance(meta, dict):
        managed_by = meta.get("managedByVersion")
        if managed_by is not None and not isinstance(managed_by, str):
            errors.append("meta.managedByVersion must be a string")

    errors.extend(_validate_no_inline_secrets(config))
    return errors


def _parse_text(text: str, path: Path) -> Any:
    if yaml is not None:
        try:
            return yaml.safe_load(text)
        except Exception as exc:  # pragma: no cover - parser dependent
            raise ConfigIOError(f"Invalid YAML in {path}: {exc}") from exc

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigIOError(
            "PyYAML is not installed, so config must be JSON-compatible YAML. "
            f"Unable to parse {path}: {exc}"
        ) from exc


def _validate_no_inline_secrets(config: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    def walk(node: Any, path_parts: list[str]) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                lower = key.lower()
                dotted = ".".join(path_parts + [key])
                if (
                    isinstance(value, str)
                    and any(word in lower for word in SENSITIVE_KEYWORDS)
                    and not lower.endswith("_ref")
                ):
                    errors.append(
                        f"Inline secret-like value at {dotted}; use *_ref indirection"
                    )
                walk(value, path_parts + [key])
        elif isinstance(node, list):
            for idx, value in enumerate(node):
                walk(value, path_parts + [str(idx)])

    walk(config, [])
    return errors
