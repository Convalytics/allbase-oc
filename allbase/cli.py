import argparse
import difflib
from pathlib import Path
import shutil
import stat
import subprocess
import time
from typing import Callable, Optional, Sequence

from .backup_core import BackupError, create_backup, restore_backup
from .config_core import (
    ConfigError,
    default_config,
    load_config,
    save_config,
    serialize_config,
    validate_config,
)
from .runtime import (
    default_backups_path,
    default_compose_path,
    default_config_path,
    default_template_path,
    default_workspace_path,
    fallback_secrets_path,
)


Handler = Callable[[argparse.Namespace], int]


def _print_stub(command: str) -> int:
    print(f"[stub] {command} is scaffolded but not implemented yet.")
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    mode = "quick" if args.quick else "advanced" if args.advanced else "default"
    config_path = Path(args.config_path)
    workspace_path = default_workspace_path()
    secrets_path = fallback_secrets_path(workspace_path)

    workspace_path.mkdir(parents=True, exist_ok=True)
    secrets_path.parent.mkdir(parents=True, exist_ok=True)

    if not secrets_path.exists():
        secrets_path.write_text(
            "# fallback local secrets file\n"
            "# keep permissions at 600 and do not commit\n",
            encoding="utf-8",
        )
        try:
            secrets_path.chmod(0o600)
        except OSError:
            pass

    if config_path.exists():
        try:
            config = load_config(config_path)
        except ConfigError as exc:
            print(f"error: {exc}")
            return 2
    else:
        config = default_config()
        config["docker"]["workspaceMount"] = str(workspace_path)
        try:
            save_config(config_path, config)
        except ConfigError as exc:
            print(f"error: {exc}")
            return 2

    errors = validate_config(config)
    if errors:
        print(f"error: config failed validation after init: {config_path}")
        for err in errors:
            print(f"- {err}")
        return 1

    print(f"Initialized Allbase ({mode} mode)")
    print(f"- config: {config_path}")
    print(f"- workspace: {workspace_path}")
    print(f"- fallback secrets: {secrets_path}")
    if args.onboard:
        onboard_args = argparse.Namespace(
            compose_file=args.compose_file,
            extra_args=[],
        )
        return cmd_onboard(onboard_args)
    return 0


def cmd_agent_add(args: argparse.Namespace) -> int:
    config_path = Path(args.config_path)
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    agents = config.get("agents")
    if not isinstance(agents, dict):
        print("error: config.agents must be an object")
        return 1

    if args.name in agents:
        print(f"error: agent already exists: {args.name}")
        return 1

    docker_cfg = config.get("docker", {})
    workspace_root_raw = (
        docker_cfg.get("workspaceMount")
        if isinstance(docker_cfg, dict)
        else str(default_workspace_path())
    )
    workspace_root = Path(str(workspace_root_raw)).expanduser()
    agent_workspace = workspace_root / args.name
    agent_workspace.mkdir(parents=True, exist_ok=True)

    agents[args.name] = {
        "enabled": True,
        "profile": "default",
        "model": "auto",
        "workspace": str(agent_workspace),
        "agentDir": f"agents/{args.name}",
    }

    try:
        save_config(config_path, config)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    print(f"Added agent: {args.name}")
    print(f"- workspace: {agent_workspace}")
    return 0


def cmd_agent_update(args: argparse.Namespace) -> int:
    print(f"[stub] agent update: {args.name}")
    return _print_stub("agent update")


def cmd_agent_list(_: argparse.Namespace) -> int:
    config_path = Path(_.config_path)
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    agents = config.get("agents")
    if not isinstance(agents, dict):
        print("error: config.agents must be an object")
        return 1

    if not agents:
        print("No agents configured.")
        return 0

    for agent_name in sorted(agents.keys()):
        print(agent_name)
    return 0


def cmd_backup_create(args: argparse.Namespace) -> int:
    config_path = Path(args.config_path)
    output_dir = Path(args.output_dir)
    try:
        artifact = create_backup(config_path, args.mode, output_dir)
    except BackupError as exc:
        print(f"error: {exc}")
        return 2

    print(f"Backup created: {artifact}")
    if artifact.suffix != ".age":
        print(
            "[warn] Backup is not encrypted yet. "
            "Age encryption will be added in a follow-up step."
        )
    return 0


def cmd_backup_restore(args: argparse.Namespace) -> int:
    artifact_path = Path(args.path)
    config_path = Path(args.config_path)
    workspace_override = Path(args.workspace_path) if args.workspace_path else None
    try:
        restore_backup(artifact_path, config_path, workspace_override)
    except BackupError as exc:
        print(f"error: {exc}")
        return 2

    print(f"Backup restored from: {artifact_path}")
    print(f"- config: {config_path}")
    if workspace_override is not None:
        print(f"- workspace override: {workspace_override}")
    return 0


def cmd_doctor(_: argparse.Namespace) -> int:
    config_path = Path(_.config_path)
    compose_path = Path(_.compose_file)
    failed = 0

    def ok(msg: str) -> None:
        print(f"[PASS] {msg}")

    def warn(msg: str) -> None:
        print(f"[WARN] {msg}")

    def fail(msg: str) -> None:
        nonlocal failed
        failed += 1
        print(f"[FAIL] {msg}")

    if compose_path.exists():
        ok(f"Compose file found: {compose_path}")
    else:
        fail(f"Compose file missing: {compose_path}")

    if shutil.which("docker"):
        ok("Docker CLI is available")
        compose_check = subprocess.run(
            ["docker", "compose", "version"],
            capture_output=True,
            text=True,
        )
        if compose_check.returncode == 0:
            ok("Docker Compose plugin is available")
        else:
            warn("Docker Compose plugin not available (`docker compose` failed)")
    else:
        warn("Docker CLI not found in PATH")

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        fail(str(exc))
        config = None

    if isinstance(config, dict):
        errors = validate_config(config)
        if errors:
            fail(f"Config validation failed: {config_path}")
            for err in errors:
                print(f"  - {err}")
        else:
            ok(f"Config valid: {config_path}")

        docker_cfg = config.get("docker")
        workspace_raw = (
            docker_cfg.get("workspaceMount")
            if isinstance(docker_cfg, dict)
            else str(default_workspace_path())
        )
        workspace = Path(str(workspace_raw)).expanduser()
        if workspace.exists():
            ok(f"Workspace path exists: {workspace}")
        else:
            fail(f"Workspace path missing: {workspace}")

        secrets_path = fallback_secrets_path(workspace)
        if not secrets_path.exists():
            warn(f"Fallback secrets file missing: {secrets_path}")
        else:
            mode = stat.S_IMODE(secrets_path.stat().st_mode)
            if mode & 0o077:
                fail(
                    f"Fallback secrets file permissions too open ({oct(mode)}): "
                    f"{secrets_path}"
                )
            else:
                ok(f"Fallback secrets file permissions look safe: {secrets_path}")

    if failed:
        print(f"Doctor completed with {failed} failure(s).")
        return 1
    print("Doctor completed successfully.")
    return 0


def _run_compose(compose_file: Path, args: list[str]) -> int:
    if not shutil.which("docker"):
        print("error: docker CLI not found in PATH")
        return 2
    cmd = ["docker", "compose", "-f", str(compose_file), *args]
    result = subprocess.run(cmd)
    return result.returncode


def cmd_onboard(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2

    extra_args = list(args.extra_args)
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]

    print(
        "Onboarding tip: keep defaults lean and skip optional dependency installs "
        "(such as Homebrew) unless you explicitly need those skills."
    )
    code = _run_compose(
        compose_file,
        ["run", "--rm", "openclaw-cli", "onboard", *extra_args],
    )
    if code == 0:
        print("If dashboard shows 'pairing required', run:")
        print("  allbase pair list")
        print("  allbase pair approve <requestId>")
    return code


def cmd_setup(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    config_path = Path(args.config_path)

    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2

    print("Allbase setup started.")
    print("This flow will run: init -> up -> onboard/configure -> restart -> status.")

    def run_step(label: str, runner: Callable[[], int]) -> int:
        print(f"\n==> {label}")
        code = runner()
        if code != 0:
            print(f"error: setup step failed ({label}) with exit code {code}")
            return code
        return 0

    if not args.no_init:
        init_args = argparse.Namespace(
            quick=True,
            advanced=False,
            config_path=str(config_path),
            compose_file=str(compose_file),
            onboard=False,
        )
        code = run_step("Initialize Allbase", lambda: cmd_init(init_args))
        if code != 0:
            return code

    up_args = argparse.Namespace(compose_file=str(compose_file))
    code = run_step("Start gateway stack", lambda: cmd_up(up_args))
    if code != 0:
        return code

    ran_onboard = False
    if not args.no_onboard:
        code = run_step(
            "Run OpenClaw onboarding",
            lambda: _run_compose(compose_file, ["run", "--rm", "openclaw-cli", "onboard"]),
        )
        if code != 0:
            return code
        ran_onboard = True

    should_run_configure = (
        not args.no_configure and (not ran_onboard or args.configure_after_onboard)
    )
    if should_run_configure:
        code = run_step(
            "Run OpenClaw configure (model + channels)",
            lambda: _run_compose(compose_file, ["run", "--rm", "openclaw-cli", "configure"]),
        )
        if code != 0:
            return code
    elif ran_onboard and not args.no_configure:
        print("\n==> Configure step skipped (onboard already captured config).")

    if not args.no_restart:
        down_args = argparse.Namespace(compose_file=str(compose_file))
        code = run_step("Restart gateway stack", lambda: cmd_down(down_args))
        if code != 0:
            return code
        code = run_step("Start gateway stack", lambda: cmd_up(up_args))
        if code != 0:
            return code

    def final_status_check() -> int:
        last_code = 1
        last_error = "connect failed during startup"
        for attempt in range(1, args.status_retries + 1):
            cmd = _build_gateway_cli_cmd(
                compose_file, ["status", "--deep"], interactive=False
            )
            result = subprocess.run(cmd, capture_output=True, text=True)
            last_code = result.returncode
            if last_code == 0:
                if attempt > 1:
                    print(f"Gateway became ready on attempt {attempt}/{args.status_retries}.")
                if result.stdout:
                    print(result.stdout, end="")
                if result.stderr:
                    print(result.stderr, end="")
                return 0
            raw_error = result.stderr.strip() or result.stdout.strip()
            if raw_error:
                last_error = raw_error.splitlines()[0].strip()[:180]
            if attempt < args.status_retries:
                print(f"Gateway not ready ({attempt}/{args.status_retries}): {last_error}")
                print(f"Retrying in {args.status_retry_delay}s...")
                time.sleep(args.status_retry_delay)
        print(f"Final status check failed: {last_error}")
        print("hint: ensure gateway is running (`allbase up` and `allbase status`).")
        return last_code

    code = run_step("Final health/status check", final_status_check)
    if code != 0:
        return code

    print("\nSetup complete.")
    print("If Telegram DMs do not respond on first contact, approve pairing:")
    print("  allbase openclaw pairing list")
    print("  allbase openclaw pairing approve telegram <code>")
    return 0


def cmd_up(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2
    return _run_compose(compose_file, ["up", "-d"])


def cmd_down(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2
    return _run_compose(compose_file, ["down"])


def cmd_status(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2
    return _run_compose(compose_file, ["ps"])


def _run_gateway_cli(
    compose_file: Path, cli_args: list[str], *, interactive: bool = False
) -> int:
    if not compose_file.exists():
        print(f"error: compose file not found: {compose_file}")
        return 2
    if not shutil.which("docker"):
        print("error: docker CLI not found in PATH")
        return 2

    cmd = _build_gateway_cli_cmd(compose_file, cli_args, interactive=interactive)
    result = subprocess.run(cmd)
    if result.returncode != 0:
        print("hint: ensure gateway is running (`allbase up` and `allbase status`).")
    return result.returncode


def _build_gateway_cli_cmd(
    compose_file: Path, cli_args: list[str], *, interactive: bool = False
) -> list[str]:
    cmd = [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "exec",
        "gateway",
        "node",
        "/app/dist/index.js",
        *cli_args,
    ]
    if not interactive:
        cmd.insert(5, "-T")
    return cmd


def _is_gateway_running(compose_file: Path) -> bool:
    if not compose_file.exists() or not shutil.which("docker"):
        return False
    cmd = [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "ps",
        "--status",
        "running",
        "--services",
        "gateway",
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        return False
    services = {line.strip() for line in result.stdout.splitlines() if line.strip()}
    return "gateway" in services


def cmd_pair_list(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    return _run_gateway_cli(compose_file, ["devices", "list"])


def cmd_pair_approve(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    return _run_gateway_cli(compose_file, ["devices", "approve", args.request_id])


def cmd_openclaw(args: argparse.Namespace) -> int:
    compose_file = Path(args.compose_file)
    openclaw_args = list(args.openclaw_args)
    if openclaw_args and openclaw_args[0] == "--":
        openclaw_args = openclaw_args[1:]
    if not openclaw_args:
        openclaw_args = ["--help"]

    if args.run:
        return _run_compose(compose_file, ["run", "--rm", "openclaw-cli", *openclaw_args])
    if args.gateway or _is_gateway_running(compose_file):
        return _run_gateway_cli(compose_file, openclaw_args, interactive=True)
    print("Gateway is not running; using one-off CLI container.")
    return _run_compose(compose_file, ["run", "--rm", "openclaw-cli", *openclaw_args])


def cmd_config_validate(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        config = load_config(path)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    errors = validate_config(config)
    if errors:
        print(f"Config validation failed: {path}")
        for err in errors:
            print(f"- {err}")
        return 1

    print(f"Config valid: {path}")
    return 0


def cmd_config_export(args: argparse.Namespace) -> int:
    target = Path(args.path)
    source = Path(args.source) if args.source else default_config_path()

    if args.template:
        config = default_config()
    else:
        if source.exists():
            try:
                config = load_config(source)
            except ConfigError as exc:
                print(f"error: {exc}")
                return 2
        elif args.source:
            print(f"error: Source config not found: {source}")
            return 2
        else:
            config = default_config()

    try:
        save_config(target, config)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    print(f"Exported config to {target}")
    return 0


def cmd_config_diff(args: argparse.Namespace) -> int:
    left_path = Path(args.path)
    right_path = Path(args.against)

    try:
        left_cfg = load_config(left_path)
        right_cfg = load_config(right_path)
    except ConfigError as exc:
        print(f"error: {exc}")
        return 2

    left_text = serialize_config(left_cfg).splitlines(keepends=True)
    right_text = serialize_config(right_cfg).splitlines(keepends=True)
    diff = list(
        difflib.unified_diff(
            right_text,
            left_text,
            fromfile=str(right_path),
            tofile=str(left_path),
        )
    )
    if not diff:
        print("No config differences found.")
        return 0

    print("".join(diff), end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="allbase",
        description="Allbase command-line interface",
    )
    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True

    init_parser = subparsers.add_parser("init", help="Initialize Allbase")
    mode_group = init_parser.add_mutually_exclusive_group()
    mode_group.add_argument("--quick", action="store_true", help="Use quick defaults")
    mode_group.add_argument(
        "--advanced", action="store_true", help="Use advanced configuration flow"
    )
    init_parser.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    init_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    init_parser.add_argument(
        "--onboard",
        action="store_true",
        help="Run containerized OpenClaw onboarding after init",
    )
    init_parser.set_defaults(handler=cmd_init)

    setup_parser = subparsers.add_parser(
        "setup",
        help="Run guided first-time setup flow",
    )
    setup_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    setup_parser.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    setup_parser.add_argument(
        "--no-init",
        action="store_true",
        help="Skip `allbase init --quick`",
    )
    setup_parser.add_argument(
        "--no-onboard",
        action="store_true",
        help="Skip `openclaw onboard`",
    )
    setup_parser.add_argument(
        "--no-configure",
        action="store_true",
        help="Skip `openclaw configure`",
    )
    setup_parser.add_argument(
        "--configure-after-onboard",
        action="store_true",
        help="Force `openclaw configure` even when onboarding already ran",
    )
    setup_parser.add_argument(
        "--no-restart",
        action="store_true",
        help="Skip final down/up restart after configuration",
    )
    setup_parser.add_argument(
        "--status-retries",
        type=int,
        default=8,
        help="Final status check retry count (default: 8)",
    )
    setup_parser.add_argument(
        "--status-retry-delay",
        type=float,
        default=1.5,
        help="Seconds to wait between final status retries (default: 1.5)",
    )
    setup_parser.set_defaults(handler=cmd_setup)

    agent_parser = subparsers.add_parser("agent", help="Manage agents")
    agent_subparsers = agent_parser.add_subparsers(dest="agent_command")
    agent_subparsers.required = True

    agent_add = agent_subparsers.add_parser("add", help="Add an agent")
    agent_add.add_argument("name", help="Agent name")
    agent_add.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    agent_add.set_defaults(handler=cmd_agent_add)

    agent_update = agent_subparsers.add_parser("update", help="Update an agent")
    agent_update.add_argument("name", help="Agent name")
    agent_update.set_defaults(handler=cmd_agent_update)

    agent_list = agent_subparsers.add_parser("list", help="List agents")
    agent_list.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    agent_list.set_defaults(handler=cmd_agent_list)

    backup_parser = subparsers.add_parser("backup", help="Manage backups")
    backup_subparsers = backup_parser.add_subparsers(dest="backup_command")
    backup_subparsers.required = True

    backup_create = backup_subparsers.add_parser("create", help="Create backup")
    backup_create.add_argument(
        "--mode",
        choices=["portable", "full-identity"],
        default="portable",
        help="Backup mode",
    )
    backup_create.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    backup_create.add_argument(
        "--output-dir",
        default=str(default_backups_path()),
        help="Directory where backup artifacts are written",
    )
    backup_create.set_defaults(handler=cmd_backup_create)

    backup_restore = backup_subparsers.add_parser("restore", help="Restore backup")
    backup_restore.add_argument("path", help="Path to backup artifact")
    backup_restore.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to restore config file to",
    )
    backup_restore.add_argument(
        "--workspace-path",
        help="Optional workspace restore target path",
    )
    backup_restore.set_defaults(handler=cmd_backup_restore)

    doctor_parser = subparsers.add_parser("doctor", help="Run health checks")
    doctor_parser.add_argument(
        "--config-path",
        default=str(default_config_path()),
        help="Path to runtime config file",
    )
    doctor_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    doctor_parser.set_defaults(handler=cmd_doctor)

    onboard_parser = subparsers.add_parser(
        "onboard", help="Run OpenClaw onboarding inside the container"
    )
    onboard_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    onboard_parser.add_argument(
        "extra_args",
        nargs=argparse.REMAINDER,
        help="Extra args passed to `openclaw onboard` (use `-- ...`)",
    )
    onboard_parser.set_defaults(handler=cmd_onboard)

    up_parser = subparsers.add_parser("up", help="Start Allbase gateway container")
    up_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    up_parser.set_defaults(handler=cmd_up)

    down_parser = subparsers.add_parser("down", help="Stop Allbase gateway container")
    down_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    down_parser.set_defaults(handler=cmd_down)

    status_parser = subparsers.add_parser(
        "status", help="Show Allbase gateway container status"
    )
    status_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    status_parser.set_defaults(handler=cmd_status)

    pair_parser = subparsers.add_parser(
        "pair", help="Manage dashboard/device pairing requests"
    )
    pair_subparsers = pair_parser.add_subparsers(dest="pair_command")
    pair_subparsers.required = True

    pair_list = pair_subparsers.add_parser("list", help="List pending pair requests")
    pair_list.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    pair_list.set_defaults(handler=cmd_pair_list)

    pair_approve = pair_subparsers.add_parser(
        "approve", help="Approve a pending pair request"
    )
    pair_approve.add_argument("request_id", help="Pair request ID")
    pair_approve.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    pair_approve.set_defaults(handler=cmd_pair_approve)

    openclaw_parser = subparsers.add_parser(
        "openclaw",
        help="Run an OpenClaw CLI command inside Allbase containers",
    )
    openclaw_parser.add_argument(
        "--compose-file",
        default=str(default_compose_path()),
        help="Path to docker compose file",
    )
    openclaw_parser.add_argument(
        "--gateway",
        action="store_true",
        help="Run command in the running gateway container (`docker compose exec`)",
    )
    openclaw_parser.add_argument(
        "--run",
        action="store_true",
        help="Force one-off CLI container (`docker compose run`)",
    )
    openclaw_parser.add_argument(
        "openclaw_args",
        nargs=argparse.REMAINDER,
        help="Arguments passed to OpenClaw (use `-- ...` if needed)",
    )
    openclaw_parser.set_defaults(handler=cmd_openclaw)

    config_parser = subparsers.add_parser("config", help="Manage config")
    config_subparsers = config_parser.add_subparsers(dest="config_command")
    config_subparsers.required = True

    config_validate = config_subparsers.add_parser("validate", help="Validate config")
    config_validate.add_argument(
        "--path",
        default=str(default_config_path()),
        help="Path to config file",
    )
    config_validate.set_defaults(handler=cmd_config_validate)

    config_export = config_subparsers.add_parser("export", help="Export config")
    config_export.add_argument("path", help="Export path")
    config_export.add_argument(
        "--source",
        help="Source config path (defaults to config.yaml if present)",
    )
    config_export.add_argument(
        "--template",
        action="store_true",
        help="Export default template config",
    )
    config_export.set_defaults(handler=cmd_config_export)

    config_diff = config_subparsers.add_parser("diff", help="Diff config")
    config_diff.add_argument(
        "--path",
        default=str(default_config_path()),
        help="Config path to compare",
    )
    config_diff.add_argument(
        "--against",
        default=str(default_template_path()),
        help="Reference config path",
    )
    config_diff.set_defaults(handler=cmd_config_diff)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler = args.handler
    return handler(args)
