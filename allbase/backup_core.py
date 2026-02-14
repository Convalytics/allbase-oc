from __future__ import annotations

import hashlib
import json
import shutil
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from .config_core import ConfigError, load_config, save_config


class BackupError(Exception):
    """Raised when backup operations fail."""


def create_backup(config_path: Path, mode: str, output_dir: Path) -> Path:
    if mode not in {"portable", "full-identity"}:
        raise BackupError(f"Unsupported backup mode: {mode}")

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        raise BackupError(str(exc)) from exc

    workspace = _workspace_from_config(config)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    artifact_name = f"allbase-backup-{timestamp}-{mode}.tar"

    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / artifact_name

    with TemporaryDirectory(prefix="allbase-backup-create-") as temp_dir:
        root = Path(temp_dir)
        bundle = root / "bundle"
        bundle.mkdir(parents=True, exist_ok=True)

        shutil.copy2(config_path, bundle / "config.yaml")

        if workspace.exists():
            workspace_dst = bundle / "workspace"
            _copy_tree_filtered(
                workspace,
                workspace_dst,
                exclude_secrets=(mode == "portable"),
            )

        manifest = _build_manifest(bundle, mode=mode, encryption="none")
        manifest_path = bundle / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        with tarfile.open(artifact_path, "w") as tar:
            tar.add(bundle, arcname="bundle")

    return artifact_path


def restore_backup(
    artifact_path: Path,
    config_path: Path,
    workspace_override: Path | None = None,
) -> None:
    if not artifact_path.exists():
        raise BackupError(f"Backup artifact not found: {artifact_path}")

    with TemporaryDirectory(prefix="allbase-backup-restore-") as temp_dir:
        root = Path(temp_dir)
        with tarfile.open(artifact_path, "r") as tar:
            tar.extractall(path=root)

        bundle = root / "bundle"
        manifest_path = bundle / "manifest.json"
        if not manifest_path.exists():
            raise BackupError("Backup manifest missing from artifact")

        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise BackupError(f"Invalid backup manifest: {exc}") from exc

        _verify_manifest(bundle, manifest)

        config_src = bundle / "config.yaml"
        if not config_src.exists():
            raise BackupError("Backup config payload missing")

        try:
            restored_cfg = load_config(config_src)
        except ConfigError as exc:
            raise BackupError(str(exc)) from exc

        if workspace_override is not None:
            docker_cfg = restored_cfg.get("docker")
            if isinstance(docker_cfg, dict):
                docker_cfg["workspaceMount"] = str(workspace_override.expanduser())

        save_config(config_path, restored_cfg)

        workspace_src = bundle / "workspace"
        if workspace_src.exists():
            if workspace_override is not None:
                target_workspace = workspace_override.expanduser()
            else:
                target_workspace = _workspace_from_config(restored_cfg)
            _copy_tree_overwrite(workspace_src, target_workspace)


def _workspace_from_config(config: dict[str, Any]) -> Path:
    docker_cfg = config.get("docker")
    if isinstance(docker_cfg, dict):
        raw = docker_cfg.get("workspaceMount")
        if isinstance(raw, str) and raw.strip():
            return Path(raw).expanduser()
    return Path("workspace")


def _copy_tree_filtered(src: Path, dst: Path, exclude_secrets: bool) -> None:
    for path in src.rglob("*"):
        relative = path.relative_to(src)
        if exclude_secrets and relative == Path(".allbase/secrets.env"):
            continue
        target = dst / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def _copy_tree_overwrite(src: Path, dst: Path) -> None:
    for path in src.rglob("*"):
        relative = path.relative_to(src)
        target = dst / relative
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)


def _build_manifest(bundle_path: Path, mode: str, encryption: str) -> dict[str, Any]:
    files: list[dict[str, str]] = []
    for path in sorted(bundle_path.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(bundle_path).as_posix()
        checksum = _sha256_file(path)
        files.append({"path": rel, "sha256": checksum})

    return {
        "version": 1,
        "mode": mode,
        "encryption": encryption,
        "createdAt": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "files": files,
    }


def _verify_manifest(bundle_path: Path, manifest: dict[str, Any]) -> None:
    files = manifest.get("files")
    if not isinstance(files, list):
        raise BackupError("Manifest missing files list")

    for entry in files:
        if not isinstance(entry, dict):
            raise BackupError("Invalid manifest file entry")
        rel = entry.get("path")
        expected = entry.get("sha256")
        if not isinstance(rel, str) or not isinstance(expected, str):
            raise BackupError("Invalid manifest file entry values")
        path = bundle_path / rel
        if not path.exists():
            raise BackupError(f"Manifest file missing in bundle: {rel}")
        actual = _sha256_file(path)
        if actual != expected:
            raise BackupError(f"Checksum mismatch for {rel}")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()
