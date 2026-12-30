"""Tests for scripts/devctl.py using throw-away fake processes."""

import contextlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "devctl.py"
SLEEPER = (sys.executable, "-c", "import time; time.sleep(60)")


def load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("devctl_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def devctl() -> ModuleType:
    return load_module()


def fake_spec(devctl: ModuleType, root: Path, name: str = "backend") -> object:
    return devctl.ServiceSpec(
        name=name, argv=SLEEPER, cwd=root, host="127.0.0.1", port=None, url="http://x"
    )


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_gone(pid: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # Reap if it is our child (start_service Popen objects are not kept).
        with contextlib.suppress(ChildProcessError):
            os.waitpid(pid, os.WNOHANG)
        if not alive(pid):
            return True
        time.sleep(0.05)
    return not alive(pid)


def test_env_parsing_reuses_the_configure_env_reader(
    devctl: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".env.example").write_text("API_PORT=1111\nWEB_PORT=2222\n", "utf-8")
    assert devctl.read_env(tmp_path) == {"API_PORT": "1111", "WEB_PORT": "2222"}
    (tmp_path / ".env").write_text(
        "API_HOST=0.0.0.0\nAPI_PORT=3333\nWEB_HOST=127.0.0.2\nWEB_PORT='4444'\n",
        "utf-8",
    )
    env = devctl.read_env(tmp_path)
    specs = devctl.build_specs(env, tmp_path)
    assert specs["backend"].url == "http://0.0.0.0:3333"
    assert specs["frontend"].url == "http://127.0.0.2:4444"
    backend = specs["backend"].argv
    assert backend[:4] == ("uv", "run", "--directory", "backend")
    assert "--no-access-log" in backend and "--reload" in backend
    assert backend[backend.index("--port") + 1] == "3333"
    assert specs["frontend"].argv == ("pnpm", "--dir", "frontend", "dev")


def test_urls_use_env_ports(devctl: ModuleType) -> None:
    lines = devctl.url_lines(
        {"SERVICE_PUBLIC_HOST": "h.test", "PGADMIN_PORT": "6000", "WEB_PORT": "7000"}
    )
    text = "\n".join(lines)
    assert "http://127.0.0.1:7000" in text
    assert "http://h.test:6000" in text
    assert "http://127.0.0.1:8888/api/v2/docs" in text
    assert "bolt://h.test:7687" in text
    assert "Qdrant dashboard" in text and "/dashboard" in text


def test_start_stop_round_trip_with_a_real_process(
    devctl: ModuleType, tmp_path: Path
) -> None:
    spec = fake_spec(devctl, tmp_path)
    record = devctl.start_service(tmp_path, spec)
    try:
        assert alive(record.pid)
        assert json.loads((tmp_path / ".run" / "backend.json").read_text())["pid"] == (
            record.pid
        )
        assert devctl.service_state(tmp_path, "backend")[0] == "running"
        assert "running" in devctl.status_lines(tmp_path, {"backend": spec})[0]
        with pytest.raises(devctl.DevctlError, match="already running"):
            devctl.start_service(tmp_path, spec)
        outcome = devctl.stop_service(tmp_path, "backend")
        assert outcome == "backend: stopped"
        assert wait_gone(record.pid)
        assert not (tmp_path / ".run" / "backend.json").exists()
        assert devctl.service_state(tmp_path, "backend")[0] == "stopped"
    finally:
        if alive(record.pid):
            os.killpg(record.pid, signal.SIGKILL)
            wait_gone(record.pid)


def test_pid_identity_mismatch_is_never_killed(
    devctl: ModuleType, tmp_path: Path
) -> None:
    bystander = subprocess.Popen(list(SLEEPER), start_new_session=True)
    try:
        info = devctl.ps_lookup(bystander.pid)
        assert info is not None
        stale = devctl.PidRecord(
            pid=bystander.pid,
            started="Mon Jan  1 00:00:00 1990",  # a different process, same PID
            command=info.command,
            log="",
            url="",
        )
        devctl.write_record(tmp_path, "backend", stale)
        assert devctl.service_state(tmp_path, "backend")[0] == "stale"
        message = devctl.stop_service(tmp_path, "backend")
        assert "stale" in message
        assert bystander.poll() is None  # untouched
        assert not (tmp_path / ".run" / "backend.json").exists()

        wrong_command = devctl.PidRecord(
            pid=bystander.pid,
            started=info.started,
            command="something else entirely",
            log="",
            url="",
        )
        devctl.write_record(tmp_path, "frontend", wrong_command)
        assert devctl.service_state(tmp_path, "frontend")[0] == "stale"
        devctl.stop_service(tmp_path, "frontend")
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()


def test_stale_and_corrupt_pid_files_are_cleaned(
    devctl: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / ".run").mkdir()
    (tmp_path / ".run" / "backend.json").write_text("{not json", "utf-8")
    assert devctl.service_state(tmp_path, "backend")[0] == "stale"
    assert "stale" in devctl.stop_service(tmp_path, "backend")
    assert not (tmp_path / ".run" / "backend.json").exists()
    assert devctl.stop_service(tmp_path, "backend") == "backend: not running"
    gone = devctl.PidRecord(pid=2**22 + 12345, started="x", command="y", log="", url="")
    devctl.write_record(tmp_path, "frontend", gone)
    spec = fake_spec(devctl, tmp_path, "frontend")
    record = devctl.start_service(tmp_path, spec)  # stale file replaced
    try:
        assert record.pid != gone.pid
    finally:
        devctl.stop_service(tmp_path, "frontend")
        wait_gone(record.pid)


def test_status_lines_for_all_states(devctl: ModuleType, tmp_path: Path) -> None:
    specs = {
        "backend": fake_spec(devctl, tmp_path, "backend"),
        "frontend": fake_spec(devctl, tmp_path, "frontend"),
    }
    devctl.write_record(
        tmp_path,
        "frontend",
        devctl.PidRecord(pid=2**22 + 999, started="x", command="y", log="", url=""),
    )
    lines = devctl.status_lines(tmp_path, specs)
    assert lines[0].startswith("backend") and "stopped" in lines[0]
    assert lines[1].startswith("frontend") and "stale" in lines[1]


def test_start_refuses_a_port_held_by_another_process(
    devctl: ModuleType, tmp_path: Path
) -> None:
    import socket

    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]
        spec = devctl.ServiceSpec(
            name="backend",
            argv=SLEEPER,
            cwd=tmp_path,
            host="127.0.0.1",
            port=port,
            url="http://x",
        )
        with pytest.raises(devctl.DevctlError, match="already in use"):
            devctl.start_service(tmp_path, spec)
        assert not (tmp_path / ".run" / "backend.json").exists()


def test_foreground_run_prefixes_output_and_stops_when_one_child_exits(
    devctl: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chatty = (sys.executable, "-c", "print('hello from backend', flush=True)")
    sleeper = devctl.ServiceSpec(
        name="frontend",
        argv=SLEEPER,
        cwd=tmp_path,
        host="127.0.0.1",
        port=None,
        url="http://x",
    )
    quick = devctl.ServiceSpec(
        name="backend",
        argv=(*chatty,),
        cwd=tmp_path,
        host="127.0.0.1",
        port=None,
        url="http://x",
    )
    code = devctl.run_foreground(tmp_path, {"backend": quick, "frontend": sleeper})
    assert code == 1  # a child exited: everything stops, non-zero exit
    out = capsys.readouterr().out
    assert "[backend] hello from backend" in out
    assert "hello from backend" in (tmp_path / "logs" / "backend.log").read_text()


def test_makefile_has_no_env_parsing_and_covers_the_contract() -> None:
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    assert "awk" not in makefile and "include .env" not in makefile
    for target in [
        "help",
        "configure",
        "setup",
        "up",
        "down",
        "bootstrap",
        "migrate",
        "dev",
        "start",
        "stop",
        "restart",
        "status",
        "health",
        "logs",
        "logs-backend",
        "logs-frontend",
        "infra-logs",
        "ps",
        "prod-build",
        "prod-up",
        "prod-down",
        "prod-logs",
        "prod-config",
        "format",
        "lint",
        "typecheck",
        "test",
        "test-integration",
        "check",
        "audit",
        "hooks",
        "pre-commit",
        "reset",
        "users",
        "user-create",
        "user-password",
        "user-disable",
        "user-enable",
    ]:
        assert f"\n{target}:" in makefile, target
    assert ".DEFAULT_GOAL := help" in makefile
    assert "-eu -o pipefail -c" in makefile
