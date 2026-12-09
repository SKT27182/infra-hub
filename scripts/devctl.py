#!/usr/bin/env python3
"""Run the host-side backend and frontend for local development (stdlib only).

Commands::

    devctl.py run      foreground; prefixed console output + logs/<service>.log
    devctl.py start    background (detached); PID identity in .run/<service>.json
    devctl.py stop     stop only processes whose recorded identity still matches
    devctl.py status   running / stopped / stale per service
    devctl.py urls     frontend, backend, API docs and admin UI URLs
    devctl.py health   GET /api/v2/health/ready on the backend (exit 1 if not ready)

Safety rules:

* Every service runs in its own process group (``start_new_session``). Stopping
  signals that group.
* A PID file records the PID, the process start time and the command line. A
  process is only ever signalled when ``ps`` still reports the same start time
  and command, so a recycled PID is never killed.
* Nothing ever kills "whatever listens on a port".

Configuration comes from the repository ``.env`` (falling back to
``.env.example``) parsed with the dotenv subset reader of ``configure_env.py``.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from types import ModuleType
from typing import IO

logger = logging.getLogger("devctl")

HERE = Path(__file__).resolve().parent
STOP_TIMEOUT_SECONDS = 10.0
POLL_SECONDS = 0.1
SERVICE_NAMES = ("backend", "frontend")


def _load_configure_env() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "_devctl_configure_env", HERE / "configure_env.py"
    )
    if spec is None or spec.loader is None:
        raise ImportError("cannot load configure_env.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve annotations via sys.modules
    spec.loader.exec_module(module)
    return module


def read_env(root: Path) -> dict[str, str]:
    """Values from ``.env`` (or ``.env.example``) via the shared dotenv parser."""
    module = _load_configure_env()
    for name in (".env", ".env.example"):
        path = root / name
        if path.is_file():
            lines = module.parse_env(path.read_text(encoding="utf-8"), name)
            return {line.key: line.value or "" for line in lines if line.key}
    return {}


@dataclass(frozen=True)
class ServiceSpec:
    """How to launch one host service."""

    name: str
    argv: tuple[str, ...]
    cwd: Path
    host: str
    port: int | None
    url: str


def build_specs(env: Mapping[str, str], root: Path) -> dict[str, ServiceSpec]:
    """Backend and frontend launch specs from the environment values."""
    api_host = env.get("API_HOST") or "127.0.0.1"
    api_port = int(env.get("API_PORT") or "8888")
    web_host = env.get("WEB_HOST") or "127.0.0.1"
    web_port = int(env.get("WEB_PORT") or "5143")
    return {
        "backend": ServiceSpec(
            name="backend",
            argv=(
                "uv",
                "run",
                "--directory",
                "backend",
                "uvicorn",
                "app.main:app",
                "--reload",
                "--host",
                api_host,
                "--port",
                str(api_port),
                "--no-access-log",
            ),
            cwd=root,
            host=api_host,
            port=api_port,
            url=f"http://{api_host}:{api_port}",
        ),
        "frontend": ServiceSpec(
            name="frontend",
            argv=("pnpm", "--dir", "frontend", "dev"),
            cwd=root,
            host=web_host,
            port=web_port,
            url=f"http://{web_host}:{web_port}",
        ),
    }


# --- process identity ---------------------------------------------------


@dataclass(frozen=True)
class ProcessInfo:
    """What ``ps`` reports about a PID."""

    started: str
    command: str


PsLookup = Callable[[int], ProcessInfo | None]


def ps_lookup(pid: int) -> ProcessInfo | None:
    """Start time and command line of ``pid`` (works on macOS and Linux)."""
    result = subprocess.run(
        ["ps", "-o", "lstart=", "-o", "command=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    )
    line = result.stdout.strip()
    if result.returncode != 0 or not line:
        return None
    # lstart is a fixed five-field timestamp: "Tue Dec  9 02:45:11 2026".
    parts = line.split(None, 5)
    if len(parts) < 6:
        return None
    return ProcessInfo(started=" ".join(parts[:5]), command=parts[5])


@dataclass(frozen=True)
class PidRecord:
    """Contents of ``.run/<service>.json``."""

    pid: int
    started: str
    command: str
    log: str
    url: str


def run_dir(root: Path) -> Path:
    return root / ".run"


def log_dir(root: Path) -> Path:
    return root / "logs"


def record_path(root: Path, name: str) -> Path:
    return run_dir(root) / f"{name}.json"


def read_record(root: Path, name: str) -> PidRecord | None:
    """Load a PID record; unreadable or malformed files count as stale."""
    path = record_path(root, name)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return PidRecord(
            pid=int(data["pid"]),
            started=str(data["started"]),
            command=str(data["command"]),
            log=str(data.get("log", "")),
            url=str(data.get("url", "")),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def write_record(root: Path, name: str, record: PidRecord) -> None:
    run_dir(root).mkdir(parents=True, exist_ok=True)
    record_path(root, name).write_text(
        json.dumps(asdict(record), indent=2) + "\n", encoding="utf-8"
    )


def identity_matches(record: PidRecord, lookup: PsLookup = ps_lookup) -> bool:
    """True only if the PID still belongs to the process we started."""
    info = lookup(record.pid)
    return (
        info is not None
        and info.started == record.started
        and info.command == record.command
    )


def service_state(
    root: Path, name: str, lookup: PsLookup = ps_lookup
) -> tuple[str, PidRecord | None]:
    """('running' | 'stopped' | 'stale', record)."""
    path = record_path(root, name)
    if not path.exists():
        return "stopped", None
    record = read_record(root, name)
    if record is not None and identity_matches(record, lookup):
        return "running", record
    return "stale", record


def port_in_use(host: str, port: int) -> bool:
    """True if something already accepts connections or holds the port."""
    probe_host = "127.0.0.1" if host in {"0.0.0.0", ""} else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        if sock.connect_ex((probe_host, port)) == 0:
            return True
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host or "127.0.0.1", port))
        except OSError:
            return True
    return False


# --- start / stop -------------------------------------------------------


class DevctlError(RuntimeError):
    """A user-facing failure (printed without a traceback)."""


def start_service(
    root: Path,
    spec: ServiceSpec,
    lookup: PsLookup = ps_lookup,
    env: Mapping[str, str] | None = None,
) -> PidRecord:
    """Start ``spec`` detached; refuse if it is already running or the port is busy."""
    state, _ = service_state(root, spec.name, lookup)
    if state == "running":
        raise DevctlError(f"{spec.name} is already running")
    if state == "stale":
        record_path(root, spec.name).unlink(missing_ok=True)
    if spec.port is not None and port_in_use(spec.host, spec.port):
        raise DevctlError(
            f"port {spec.port} is already in use by another process; "
            f"not starting {spec.name}"
        )
    log_dir(root).mkdir(parents=True, exist_ok=True)
    log_path = log_dir(root) / f"{spec.name}.log"
    child_env = {**os.environ, **(env or {}), "PYTHONUNBUFFERED": "1"}
    with open(log_path, "ab") as log:
        process = subprocess.Popen(
            list(spec.argv),
            cwd=spec.cwd,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=child_env,
        )
    info = lookup(process.pid)
    if info is None:
        raise DevctlError(f"{spec.name} exited immediately; see {log_path}")
    record = PidRecord(
        pid=process.pid,
        started=info.started,
        command=info.command,
        log=str(log_path),
        url=spec.url,
    )
    write_record(root, spec.name, record)
    return record


def _group_alive(pgid: int) -> bool:
    # Reap if the group leader is our own child: on Linux, killpg(pgid, 0)
    # still succeeds while an unreaped zombie remains in the process group.
    with contextlib.suppress(ChildProcessError):
        os.waitpid(pgid, os.WNOHANG)
    try:
        os.killpg(pgid, 0)
    except (ProcessLookupError, PermissionError):
        # EPERM also means "not ours / only a zombie leader is left" (macOS).
        return False
    return True


def stop_service(
    root: Path,
    name: str,
    lookup: PsLookup = ps_lookup,
    timeout: float = STOP_TIMEOUT_SECONDS,
) -> str:
    """Stop a service we started; returns a one-line outcome."""
    state, record = service_state(root, name, lookup)
    if state == "stopped":
        return f"{name}: not running"
    if state == "stale" or record is None:
        record_path(root, name).unlink(missing_ok=True)
        return f"{name}: removed stale PID file (process identity did not match)"
    pgid = record.pid  # start_new_session makes the leader its own group leader
    _signal_group(pgid, signal.SIGTERM)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and _group_alive(pgid):
        time.sleep(POLL_SECONDS)
    outcome = "stopped"
    if _group_alive(pgid):
        _signal_group(pgid, signal.SIGKILL)
        outcome = "killed after timeout"
        kill_deadline = time.monotonic() + 3.0
        while time.monotonic() < kill_deadline and _group_alive(pgid):
            time.sleep(POLL_SECONDS)
    record_path(root, name).unlink(missing_ok=True)
    return f"{name}: {outcome}"


def _signal_group(pgid: int, sig: signal.Signals) -> None:
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError):
        return


# --- status / urls ------------------------------------------------------


def status_lines(
    root: Path, specs: Mapping[str, ServiceSpec], lookup: PsLookup = ps_lookup
) -> list[str]:
    """One line per service."""
    lines: list[str] = []
    for name, spec in specs.items():
        state, record = service_state(root, name, lookup)
        pid = f" pid={record.pid}" if record else ""
        url = f" {spec.url}" if state == "running" else ""
        lines.append(f"{name:<9} {state}{pid}{url}")
    return lines


def url_lines(env: Mapping[str, str]) -> list[str]:
    """Application and admin UI URLs derived from the environment values."""
    specs = build_specs(env, Path("."))
    public = env.get("SERVICE_PUBLIC_HOST") or "127.0.0.1"

    def admin(port_key: str, default: str, path: str = "") -> str:
        return f"http://{public}:{env.get(port_key) or default}{path}"

    entries = [
        ("Frontend (dev)", specs["frontend"].url),
        ("Backend API (dev)", specs["backend"].url),
        ("API docs (dev)", f"{specs['backend'].url}/api/v2/docs"),
        ("Web (prod)", admin("PROD_WEB_PORT", "8080")),
        ("pgAdmin", admin("PGADMIN_PORT", "5050")),
        ("RedisInsight", admin("REDISINSIGHT_PORT", "5540")),
        ("Mongo Express", admin("MONGO_EXPRESS_PORT", "8081")),
        ("Qdrant dashboard", admin("QDRANT_HTTP_PORT", "6333", "/dashboard")),
        ("RustFS console", admin("RUSTFS_CONSOLE_PORT", "9001", "/rustfs/console/")),
        ("Neo4j Browser", admin("NEO4J_HTTP_PORT", "7474")),
        (
            "Neo4j Bolt",
            f"bolt://{public}:{env.get('NEO4J_BOLT_PORT') or '7687'}",
        ),
        ("OpenSearch", admin("OPENSEARCH_PORT", "9200")),
        ("OpenSearch Dashboards", admin("OPENSEARCH_DASHBOARDS_PORT", "5601")),
    ]
    width = max(len(label) for label, _ in entries)
    return [f"{label:<{width}}  {url}" for label, url in entries]


def readiness(env: Mapping[str, str], timeout: float = 5.0) -> tuple[bool, str]:
    """Fetch the backend readiness probe; returns (ready, response body)."""
    url = build_specs(env, Path("."))["backend"].url + "/api/v2/health/ready"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status == 200, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return False, exc.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        return False, f"backend unreachable at {url} ({type(exc).__name__})"


# --- foreground runner --------------------------------------------------


def _pump(stream: IO[bytes], prefix: str, log: IO[str], lock: threading.Lock) -> None:
    for raw in iter(stream.readline, b""):
        text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        with lock:
            sys.stdout.write(f"[{prefix}] {text}\n")
            sys.stdout.flush()
            log.write(text + "\n")
            log.flush()


def run_foreground(root: Path, specs: Mapping[str, ServiceSpec]) -> int:
    """Run all services until Ctrl-C/SIGTERM or until one of them exits."""
    for spec in specs.values():
        if spec.port is not None and port_in_use(spec.host, spec.port):
            raise DevctlError(f"port {spec.port} is already in use ({spec.name})")
    log_dir(root).mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    processes: dict[str, subprocess.Popen[bytes]] = {}
    threads: list[threading.Thread] = []
    stack = contextlib.ExitStack()
    stop_requested = threading.Event()

    def request_stop(_signum: int, _frame: object) -> None:
        stop_requested.set()

    previous = {
        sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)
    }
    exit_code = 0
    try:
        for name, spec in specs.items():
            log = stack.enter_context(
                (log_dir(root) / f"{name}.log").open("a", encoding="utf-8")
            )
            process = subprocess.Popen(
                list(spec.argv),
                cwd=spec.cwd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            processes[name] = process
            assert process.stdout is not None
            thread = threading.Thread(
                target=_pump, args=(process.stdout, name, log, lock), daemon=True
            )
            thread.start()
            threads.append(thread)
        while not stop_requested.is_set():
            exited = [n for n, p in processes.items() if p.poll() is not None]
            if exited:
                exit_code = processes[exited[0]].returncode or 1
                logger.error(
                    "%s exited (code %s); stopping the rest", exited[0], exit_code
                )
                break
            time.sleep(POLL_SECONDS)
    finally:

        def _any_group_alive() -> bool:
            alive = False
            for process in processes.values():
                process.poll()
                if _group_alive(process.pid):
                    alive = True
            return alive

        for process in processes.values():
            _signal_group(process.pid, signal.SIGTERM)
        deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
        while time.monotonic() < deadline and _any_group_alive():
            time.sleep(POLL_SECONDS)
        for process in processes.values():
            process.poll()
            if _group_alive(process.pid):
                _signal_group(process.pid, signal.SIGKILL)
            process.wait()
        for thread in threads:
            thread.join(timeout=2)
        stack.close()
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    return exit_code


# --- CLI ----------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Infra Hub dev process runner")
    parser.add_argument(
        "command", choices=["run", "start", "stop", "status", "urls", "health"]
    )
    parser.add_argument("--root", type=Path, default=HERE.parent)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    root = args.root.resolve()
    env = read_env(root)
    specs = build_specs(env, root)
    try:
        if args.command == "urls":
            sys.stdout.write("\n".join(url_lines(env)) + "\n")
        elif args.command == "health":
            ready, body = readiness(env)
            sys.stdout.write(body.rstrip() + "\n")
            return 0 if ready else 1
        elif args.command == "status":
            sys.stdout.write("\n".join(status_lines(root, specs)) + "\n")
        elif args.command == "stop":
            for name in reversed(SERVICE_NAMES):
                sys.stdout.write(stop_service(root, name) + "\n")
        elif args.command == "start":
            for name in SERVICE_NAMES:
                record = start_service(root, specs[name])
                sys.stdout.write(
                    f"{name}: started pid={record.pid} {record.url} (log: {record.log})\n"
                )
        else:
            return run_foreground(root, specs)
    except DevctlError as exc:
        logger.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
