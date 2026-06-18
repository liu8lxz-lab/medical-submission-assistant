#!/usr/bin/env python3
"""Manage the macOS LaunchAgent for Submission Assistant."""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


LABEL = "com.submission-assistant"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8765
LOG_NAME = "submission-assistant.log"
ERR_LOG_NAME = "submission-assistant.err.log"


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def default_python() -> str:
    return os.environ.get("SUBMISSION_ASSISTANT_PYTHON", sys.executable)


def default_data_dir(root: str | Path | None = None) -> Path:
    return Path(root) / "data" if root is not None else repo_root() / "data"


def log_dir(data_root: str | Path | None = None) -> Path:
    return (Path(data_root) if data_root is not None else default_data_dir()).joinpath("logs")


def runtime_dir(data_root: str | Path | None = None) -> Path:
    return (Path(data_root) if data_root is not None else default_data_dir()).joinpath("runtime")


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def service_target() -> str:
    return f"gui/{os.getuid()}/{LABEL}"


def domain_target() -> str:
    return f"gui/{os.getuid()}"


def build_plist(
    root: str | Path,
    python_executable: str,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    public_url: str = "",
    data_root: str | Path | None = None,
) -> dict[str, object]:
    root_path = Path(root).resolve()
    data_path = Path(data_root).resolve() if data_root is not None else default_data_dir(root_path)
    logs = log_dir(data_path)
    return {
        "Label": LABEL,
        "ProgramArguments": [python_executable, str(root_path / "app.py")],
        "WorkingDirectory": str(root_path),
        "EnvironmentVariables": {
            "APP_HOST": host,
            "APP_PORT": str(port),
            "APP_PUBLIC_URL": public_url,
            "PYTHONUNBUFFERED": "1",
            "SUBMISSION_ASSISTANT_DATA_DIR": str(data_path),
        },
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(logs / LOG_NAME),
        "StandardErrorPath": str(logs / ERR_LOG_NAME),
        "ProcessType": "Background",
    }


def write_plist(
    path: str | Path,
    root: str | Path,
    python_executable: str,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    public_url: str = "",
    data_root: str | Path | None = None,
) -> dict[str, object]:
    plist = build_plist(root, python_executable, host=host, port=port, public_url=public_url, data_root=data_root)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    log_dir(plist["EnvironmentVariables"]["SUBMISSION_ASSISTANT_DATA_DIR"]).mkdir(parents=True, exist_ok=True)  # type: ignore[index]
    runtime_dir(plist["EnvironmentVariables"]["SUBMISSION_ASSISTANT_DATA_DIR"]).mkdir(parents=True, exist_ok=True)  # type: ignore[index]
    with path.open("wb") as handle:
        plistlib.dump(plist, handle, sort_keys=False)
    return plist


def run_launchctl(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["launchctl", *args], text=True, capture_output=True, check=False)
    if check and proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip() or f"launchctl {' '.join(args)} failed"
        raise RuntimeError(message)
    return proc


def bootstrap(path: str | Path) -> None:
    proc = run_launchctl(["bootstrap", domain_target(), str(path)], check=False)
    if proc.returncode != 0:
        status = run_launchctl(["print", service_target()], check=False)
        if status.returncode != 0:
            message = proc.stderr.strip() or proc.stdout.strip() or "launchctl bootstrap failed"
            raise RuntimeError(message)
    run_launchctl(["enable", service_target()], check=False)
    run_launchctl(["kickstart", "-k", service_target()], check=False)


def bootout(path: str | Path | None = None) -> None:
    first = run_launchctl(["bootout", service_target()], check=False)
    if first.returncode == 0:
        return
    if path is not None:
        run_launchctl(["bootout", domain_target(), str(path)], check=False)


def health_check(url: str, timeout: float = 2.0) -> dict[str, object]:
    opener = build_opener(ProxyHandler({}))
    started = datetime.now(timezone.utc)
    try:
        with opener.open(url, timeout=timeout) as response:
            status = int(response.getcode())
    except URLError as exc:
        return {"ok": False, "url": url, "error": str(exc.reason), "checked_at": started.isoformat()}
    except OSError as exc:
        return {"ok": False, "url": url, "error": str(exc), "checked_at": started.isoformat()}
    return {"ok": 200 <= status < 400, "url": url, "status": status, "checked_at": started.isoformat()}


def load_runtime_status(data_root: str | Path | None = None) -> dict[str, object]:
    path = runtime_dir(data_root) / "status.json"
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def tail_file(path: str | Path, lines: int) -> str:
    path = Path(path)
    if not path.exists():
        return f"{path} does not exist."
    content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(content[-lines:])


def command_install(args: argparse.Namespace) -> None:
    root = Path(args.root).resolve()
    data_root = Path(args.data_dir).resolve()
    path = plist_path()
    write_plist(path, root, args.python, host=args.host, port=args.port, public_url=args.public_url, data_root=data_root)
    bootout(path)
    bootstrap(path)
    print(f"Installed and started {LABEL}")
    print(f"Plist: {path}")
    print(f"Health: {json.dumps(health_check(f'http://127.0.0.1:{args.port}/'), ensure_ascii=False)}")


def command_start(args: argparse.Namespace) -> None:
    path = plist_path()
    if not path.exists():
        raise SystemExit(f"{path} does not exist. Run install first.")
    bootstrap(path)
    print(f"Started {LABEL}")


def command_stop(args: argparse.Namespace) -> None:
    bootout(plist_path())
    print(f"Stopped {LABEL}")


def command_restart(args: argparse.Namespace) -> None:
    bootout(plist_path())
    command_start(args)


def command_uninstall(args: argparse.Namespace) -> None:
    path = plist_path()
    bootout(path)
    if path.exists():
        path.unlink()
    print(f"Uninstalled {LABEL}")


def command_status(args: argparse.Namespace) -> None:
    print(f"Service target: {service_target()}")
    proc = run_launchctl(["print", service_target()], check=False)
    print("Launchd: loaded" if proc.returncode == 0 else "Launchd: not loaded")
    if proc.returncode != 0 and proc.stderr.strip():
        print(proc.stderr.strip())
    print("Health:", json.dumps(health_check(f"http://127.0.0.1:{args.port}/"), ensure_ascii=False))
    status = load_runtime_status(args.data_dir)
    if status:
        print("Runtime:", json.dumps(status, ensure_ascii=False, indent=2))


def command_logs(args: argparse.Namespace) -> None:
    logs = log_dir(args.data_dir)
    print(f"== {logs / LOG_NAME} ==")
    print(tail_file(logs / LOG_NAME, args.lines))
    print(f"\n== {logs / ERR_LOG_NAME} ==")
    print(tail_file(logs / ERR_LOG_NAME, args.lines))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "start", "stop", "restart", "status", "logs", "uninstall"])
    parser.add_argument("--root", default=str(repo_root()), help="Project root containing app.py.")
    parser.add_argument("--python", default=default_python(), help="Python executable used by launchd.")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--public-url", default="")
    parser.add_argument("--data-dir", default=str(default_data_dir()))
    parser.add_argument("--lines", type=int, default=80)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    commands = {
        "install": command_install,
        "start": command_start,
        "stop": command_stop,
        "restart": command_restart,
        "status": command_status,
        "logs": command_logs,
        "uninstall": command_uninstall,
    }
    commands[args.command](args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
