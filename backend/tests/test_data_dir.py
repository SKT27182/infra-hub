"""DATA_DIR resolution, safety and Make-to-Compose interpolation policy."""

import importlib
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(REPO_ROOT / "scripts"))
    return importlib.import_module("data_dir")


@pytest.mark.parametrize("value", [None, "", "data", "./data"])
def test_default_is_at_repo_root(
    data_dir: ModuleType, tmp_path: Path, value: str
) -> None:
    assert data_dir.resolve_data_dir(value, tmp_path) == tmp_path / "data"


def test_relative_absolute_and_normalized_paths(
    data_dir: ModuleType, tmp_path: Path
) -> None:
    root = tmp_path / "repo"
    assert data_dir.resolve_data_dir("../storage/x/..", root) == tmp_path / "storage"
    assert (
        data_dir.resolve_data_dir(str(tmp_path / "storage"), root)
        == tmp_path / "storage"
    )


@pytest.mark.parametrize(
    "value",
    [
        "/",
        ".",
        "./frontend/x",
        "backend",
        "infra/x",
        "scripts/x",
        "with space",
        "x\ty",
        "x\ny",
        "x:y",
        "$HOME/x",
        "x\x00y",
    ],
)
def test_unsafe_paths_rejected(
    data_dir: ModuleType, tmp_path: Path, value: str
) -> None:
    with pytest.raises(data_dir.DataDirError, match="DATA_DIR"):
        data_dir.resolve_data_dir(value, tmp_path)


def test_home_repo_and_symlink_aliases_rejected(
    data_dir: ModuleType, tmp_path: Path
) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    for path in (root, home):
        with pytest.raises(data_dir.DataDirError):
            data_dir.resolve_data_dir(str(path), root, home)
    (root / "alias").symlink_to(root / "frontend", target_is_directory=True)
    with pytest.raises(data_dir.DataDirError):
        data_dir.resolve_data_dir("alias/x", root, home)
    (root / "file").write_text("x")
    with pytest.raises(data_dir.DataDirError, match="directory"):
        data_dir.resolve_data_dir("file", root, home)


def test_unresolvable_home_is_a_validation_error(
    data_dir: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unknown_home(path: Path) -> Path:
        raise RuntimeError("Could not determine home directory")

    monkeypatch.setattr(Path, "expanduser", unknown_home)
    with pytest.raises(data_dir.DataDirError, match="cannot be resolved"):
        data_dir.resolve_data_dir("~unknown/data", tmp_path)


def test_cli_precedence_and_errors(
    data_dir: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config = tmp_path / "synthetic.conf"
    config.write_text("DATA_DIR=from-file\n")
    args = ["--root", str(tmp_path), "--env-file", str(config)]
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert data_dir.main(args) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "from-file")
    monkeypatch.setenv("DATA_DIR", "from-shell")
    assert data_dir.main(args) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "from-shell")
    assert data_dir.main([*args, "--value", ""]) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "data")
    assert data_dir.main([*args, "--value", "/"]) == 2
    capsys.readouterr()  # Other tests may have installed a JSON stdout log handler.
    config.write_text("DATA_DIR='broken\n")
    monkeypatch.delenv("DATA_DIR")
    assert data_dir.main(args) == 2


def test_make_exports_absolute_data_dir_without_shell_evaluation(
    tmp_path: Path,
) -> None:
    config = tmp_path / "synthetic.conf"
    config.write_text(f"DATA_DIR={tmp_path}/from-file\n")
    docker = tmp_path / "docker"
    docker.write_text(
        f'#!{sys.executable}\nimport os\nprint("COMPOSE_DATA_DIR=" + os.environ["DATA_DIR"])\n'
    )
    docker.chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    env.pop("DATA_DIR", None)
    for value, expected in [
        (None, str(tmp_path / "from-file")),
        ("", "data"),
        ("./data", "data"),
    ]:
        args = ["make", "--no-print-directory", "ps", f"ENV_FILE={config}"]
        if value is not None:
            args.append(f"DATA_DIR={value}")
        result = subprocess.run(
            args, cwd=REPO_ROOT, env=env, text=True, capture_output=True, timeout=10
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines()[-1] == "COMPOSE_DATA_DIR=" + str(
            REPO_ROOT / expected
        )
    # Invalid paths must stop Make before Compose, even on macOS Make where
    # .SHELLFLAGS alone does not reliably stop a failed command substitution.
    sentinel = tmp_path / "shell-command-ran"
    rejected = (
        "/",
        str(Path.home()),
        str(REPO_ROOT),
        "frontend/x",
        "scripts/x",
        "with space",
        "x:y",
        "$HOME",
        f"$(touch {sentinel})",
        "a'b c",
    )
    for value in rejected:
        result = subprocess.run(
            [
                "make",
                "--no-print-directory",
                "ps",
                f"ENV_FILE={config}",
                f"DATA_DIR={value}",
            ],
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
        )
        assert result.returncode != 0
        assert "DATA_DIR" in result.stderr
        assert "COMPOSE_DATA_DIR=" not in result.stdout
        assert not sentinel.exists()
    # The fake Compose call is the only consumer; remove its empty test folder.
    (tmp_path / "from-file").rmdir()
