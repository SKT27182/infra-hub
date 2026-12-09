"""Tests for scripts/configure_env.py using synthetic values only."""

import importlib.util
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest
from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "configure_env.py"

TEMPLATE = """\
# header comment
MODE=development

# secrets
JWT_SECRET=
POSTGRES_PASSWORD=
QDRANT_API_KEY=

# optional
CORS_ORIGINS=
GREETING=hello
"""


def load_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("configure_env", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def mod(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = load_module()
    counter = {"n": 0}

    def fake_hex(nbytes: int) -> str:
        counter["n"] += 1
        return f"hex{counter['n']:02d}".ljust(nbytes * 2, "x")

    def fake_urlsafe(nbytes: int) -> str:
        counter["n"] += 1
        return f"tok{counter['n']:02d}".ljust(nbytes, "y")

    monkeypatch.setattr(module.secrets, "token_hex", fake_hex)
    monkeypatch.setattr(module.secrets, "token_urlsafe", fake_urlsafe)
    return module


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / ".env.example").write_text(TEMPLATE, encoding="utf-8")
    return tmp_path


def env_of(root: Path) -> dict[str, str | None]:
    return dotenv_values(root / ".env")


def test_first_creation_fills_generated_and_defaults(
    mod: ModuleType, root: Path
) -> None:
    assert mod.main(["--root", str(root)]) == 0
    values = env_of(root)
    assert values["MODE"] == "development"
    assert values["GREETING"] == "hello"
    assert values["CORS_ORIGINS"] == ""
    assert len(values["JWT_SECRET"] or "") == 64
    assert len(values["POSTGRES_PASSWORD"] or "") >= 8
    assert values["QDRANT_API_KEY"]
    text = (root / ".env").read_text(encoding="utf-8")
    assert text.startswith("# header comment\nMODE=development\n")


def test_rerun_is_byte_identical(mod: ModuleType, root: Path) -> None:
    mod.main(["--root", str(root)])
    first = (root / ".env").read_bytes()
    assert mod.main(["--root", str(root)]) == 0
    assert (root / ".env").read_bytes() == first


def test_custom_keys_retained_after_template_keys(mod: ModuleType, root: Path) -> None:
    (root / ".env").write_text("ZED=1\nALPHA=2\nMODE=production\n", encoding="utf-8")
    mod.main(["--root", str(root)])
    values = env_of(root)
    assert values["MODE"] == "production"
    assert list(values)[-2:] == ["ZED", "ALPHA"]
    assert values["ZED"] == "1" and values["ALPHA"] == "2"


def test_new_template_key_is_filled_without_rotation(
    mod: ModuleType, root: Path
) -> None:
    mod.main(["--root", str(root)])
    before = env_of(root)
    (root / ".env.example").write_text(TEMPLATE + "NEW_KEY=fresh\n", encoding="utf-8")
    mod.main(["--root", str(root)])
    after = env_of(root)
    assert after["NEW_KEY"] == "fresh"
    assert {k: v for k, v in after.items() if k != "NEW_KEY"} == before


def test_blank_generated_secret_is_replaced_but_optional_blank_kept(
    mod: ModuleType, root: Path
) -> None:
    (root / ".env").write_text(
        "JWT_SECRET=\nPOSTGRES_PASSWORD=kept-value\nCORS_ORIGINS=\n", encoding="utf-8"
    )
    mod.main(["--root", str(root)])
    values = env_of(root)
    assert len(values["JWT_SECRET"] or "") == 64
    assert values["POSTGRES_PASSWORD"] == "kept-value"
    assert values["CORS_ORIGINS"] == ""


def test_existing_nonblank_values_are_never_rotated(
    mod: ModuleType, root: Path
) -> None:
    (root / ".env").write_text("JWT_SECRET=short\n", encoding="utf-8")
    mod.main(["--root", str(root)])
    assert env_of(root)["JWT_SECRET"] == "short"


TRICKY = {
    "SPACED": "with space",
    "HASHED": "a#b",
    "EQUALS": "a=b=c",
    "QUOTED": 'say "hi"',
    "EMPTY": "",
    "PADDED": "  lead and trail  ",
    "SLASHED": "back\\slash",
    "TICKED": "back`tick`",
    "PLAIN": "plain-Value_1.2/3:4",
}


def write_tricky(path: Path, mod: ModuleType) -> None:
    lines = [f"{k}={mod.serialize_value(k, v)}" for k, v in TRICKY.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_special_character_round_trip(mod: ModuleType, root: Path) -> None:
    template = "".join(f"{k}=\n" for k in TRICKY)
    (root / ".env.example").write_text(template, encoding="utf-8")
    write_tricky(root / ".env", mod)
    mod.main(["--root", str(root)])
    assert env_of(root) == TRICKY
    lines = mod.parse_env((root / ".env").read_text(encoding="utf-8"), ".env")
    assert {line.key: line.value for line in lines if line.key} == TRICKY


@pytest.mark.parametrize(
    "line",
    [
        "export A=1",
        "A='it''s'",
        "A='unterminated",
        'A="unterminated',
        "A=has space",
        "A=has#hash",
        "A=cost$5",
        "A=1\nA=2",
        "A='x' # trailing",
        "NOT A PAIR",
    ],
)
def test_parser_rejects_unsupported_lines(
    mod: ModuleType, line: str, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(mod.EnvFormatError):
        mod.parse_env(line + "\n", ".env")


@pytest.mark.parametrize("value", ["it's", "a\nb", "cost$5", "a\rb"])
def test_writer_rejects_unsupported_values_naming_key_only(
    mod: ModuleType, value: str
) -> None:
    with pytest.raises(mod.EnvFormatError) as caught:
        mod.serialize_value("SOME_KEY", value)
    assert "SOME_KEY" in str(caught.value)
    assert value not in str(caught.value)


def test_invalid_existing_env_exits_nonzero_and_leaves_file(
    mod: ModuleType, root: Path
) -> None:
    (root / ".env").write_text("export A=1\n", encoding="utf-8")
    assert mod.main(["--root", str(root)]) == 2
    assert (root / ".env").read_text(encoding="utf-8") == "export A=1\n"


def test_env_file_mode_is_0600(mod: ModuleType, root: Path) -> None:
    mod.main(["--root", str(root)])
    assert stat.S_IMODE((root / ".env").stat().st_mode) == 0o600
    (root / ".env").chmod(0o644)
    mod.main(["--root", str(root)])
    assert stat.S_IMODE((root / ".env").stat().st_mode) == 0o600


def test_check_mode_exit_codes_and_no_writes(mod: ModuleType, root: Path) -> None:
    assert mod.main(["--root", str(root), "--check"]) == 1
    assert not (root / ".env").exists()
    mod.main(["--root", str(root)])
    assert mod.main(["--root", str(root), "--check"]) == 0
    text = (root / ".env").read_text(encoding="utf-8")
    blanked = re.sub(r"^JWT_SECRET=.*$", "JWT_SECRET=", text, flags=re.M)
    (root / ".env").write_text(blanked, encoding="utf-8")
    before = (root / ".env").read_bytes()
    assert mod.main(["--root", str(root), "--check"]) == 1
    assert (root / ".env").read_bytes() == before


def test_interrupted_write_leaves_original_and_no_temp_file(
    mod: ModuleType, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / ".env").write_text("MODE=production\n", encoding="utf-8")

    def boom(src: object, dst: object) -> None:
        raise OSError("simulated crash")

    monkeypatch.setattr(mod.os, "replace", boom)
    with pytest.raises(OSError):
        mod.main(["--root", str(root)])
    assert (root / ".env").read_text(encoding="utf-8") == "MODE=production\n"
    assert [p.name for p in root.iterdir() if p.name.endswith(".tmp")] == []


def test_output_logs_names_never_values(
    mod: ModuleType, root: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("INFO", logger="configure_env")
    mod.run(root, check=False)
    values = [v for v in env_of(root).values() if v and len(v) > 8]
    assert "JWT_SECRET" in caplog.text
    assert not any(v in caplog.text for v in values)


def test_documented_subset_is_read_identically_by_all_consumers(
    mod: ModuleType, tmp_path: Path
) -> None:
    """python-dotenv, Docker Compose and Vite must agree on every value."""
    env_dir = tmp_path / "env"
    env_dir.mkdir()
    write_tricky(env_dir / ".env", mod)

    assert dict(dotenv_values(env_dir / ".env")) == TRICKY

    docker = shutil.which("docker")
    if docker:
        env_block = "\n".join(f"      {k}: ${{{k}}}" for k in TRICKY)
        compose = tmp_path / "compose.yaml"
        compose.write_text(
            f"services:\n  x:\n    image: busybox\n    environment:\n{env_block}\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                docker,
                "compose",
                "--env-file",
                str(env_dir / ".env"),
                "-f",
                str(compose),
                "config",
                "--format",
                "json",
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        )
        assert result.returncode == 0, result.stderr
        rendered = json.loads(result.stdout)["services"]["x"]["environment"]
        assert rendered == TRICKY

    node = shutil.which("node")
    vite_dir = REPO_ROOT / "frontend" / "node_modules" / "vite"
    if node and vite_dir.is_dir():
        js = (
            "import { loadEnv } from 'vite'\n"
            "console.log(JSON.stringify(loadEnv('development', process.argv[2], '')))\n"
        )
        runner = REPO_ROOT / "frontend" / "node_modules" / ".load-env-check.mjs"
        runner.write_text(js, encoding="utf-8")
        try:
            result = subprocess.run(
                [node, str(runner), str(env_dir)],
                capture_output=True,
                text=True,
                check=False,
                timeout=60,
                env={"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path)},
            )
        finally:
            runner.unlink(missing_ok=True)
        assert result.returncode == 0, result.stderr
        loaded = json.loads(result.stdout)
        assert {k: loaded.get(k) for k in TRICKY} == TRICKY

    if not docker or not (node and vite_dir.is_dir()):
        pytest.skip("docker CLI or node/vite unavailable; partial check passed")
