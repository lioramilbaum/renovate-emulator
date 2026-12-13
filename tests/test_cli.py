import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

import pytest

from renovate_emulator.cli import main
from renovate_emulator.config import LoadedConfig


def test_config_command_prints_path_and_config(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "renovate.json").write_text('{"extends": ["config:recommended"]}')

    assert main(["config", str(tmp_path)]) == 0

    out = capsys.readouterr().out
    assert "Config file: renovate.json" in out
    assert '"extends": [' in out
    assert '"config:recommended"' in out


def test_config_command_json_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "renovate.json").write_text('{"extends": ["config:recommended"]}')

    assert main(["config", str(tmp_path), "--json"]) == 0

    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"path", "config", "warnings"}
    assert result["path"] == "renovate.json"
    assert result["config"] == {"extends": ["config:recommended"]}
    assert result["warnings"] == []


def test_config_command_no_config_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    assert main(["config", str(tmp_path)]) == 1

    assert f"No Renovate config found in {tmp_path}" in capsys.readouterr().err


def test_config_command_invalid_config_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "renovate.json").write_text("{not valid")

    assert main(["config", str(tmp_path)]) == 2

    assert capsys.readouterr().err.startswith("error:")


def test_config_command_deeply_nested_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    (tmp_path / "renovate.json").write_text("[" * 100000)

    assert main(["config", str(tmp_path)]) == 2

    err = capsys.readouterr().err
    assert err.startswith("error:")
    assert "nested too deeply" in err


def test_config_command_integer_over_digit_limit_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "renovate.json").write_text('{"a": ' + "9" * 10000 + "}")

    assert main(["config", str(tmp_path)]) == 2

    assert capsys.readouterr().err.startswith("error:")


def test_config_command_deeply_nested_valid_config_exit_0(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "renovate.json").write_text('{"a":' * 900 + "1" + "}" * 900)

    assert main(["config", str(tmp_path)]) == 0
    assert main(["config", str(tmp_path), "--json"]) == 0

    assert capsys.readouterr().err == ""


def test_config_command_non_finite_number_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    (tmp_path / "renovate.json5").write_text('{"a": NaN}')

    assert main(["config", str(tmp_path), "--json"]) == 2

    assert capsys.readouterr().err.startswith("error:")


BIG_HEX_INTEGER = "0x" + "f" * 5000


@pytest.mark.parametrize("extra_args", [[], ["--json"]])
@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("renovate.json5", '{"x": ' + BIG_HEX_INTEGER + "}"),
        ("renovate.json", '// comment\n{"x": ' + BIG_HEX_INTEGER + "}"),
    ],
)
def test_config_command_hex_integer_too_large_to_print_exit_2(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    text: str,
    extra_args: list[str],
):
    (tmp_path / name).write_text(text)

    assert main(["config", str(tmp_path), *extra_args]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")


@pytest.mark.parametrize("extra_args", [[], ["--json"]])
def test_output_failure_is_reported_as_exit_2(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    extra_args: list[str],
):
    # Bypasses the config-level check to exercise the output backstop directly.
    oversized = LoadedConfig(path="renovate.json", config={"x": 10**5000}, warnings=("kept",))
    monkeypatch.setattr("renovate_emulator.cli.load_config", lambda _repo: oversized)

    assert main(["config", str(tmp_path), *extra_args]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")
    assert "warning:" not in captured.err


FORK_SCENARIO = (
    '{"repository": "some/repo", "defaultBranch": "master", "forkOrg": "forked",'
    ' "tokenOwner": "me", "forks": [{"fullName": "forked/repo", "defaultBranch": "main"}]}'
)


def test_fork_mode_json_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(FORK_SCENARIO)

    assert main(["fork-mode", str(scenario), "--json"]) == 0

    result = json.loads(capsys.readouterr().out)
    assert set(result) == {"path", "scenario", "result", "warnings"}
    assert result["result"]["action"] == "use"
    assert result["result"]["alignDefaultBranch"] is True


def test_fork_mode_text_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(FORK_SCENARIO)

    assert main(["fork-mode", str(scenario)]) == 0

    out = capsys.readouterr().out
    assert "Fork name: some-_-repo" in out
    assert "Action: use existing fork forked/repo" in out


@pytest.mark.parametrize("extra_args", [[], ["--json"]])
def test_fork_mode_stop_exit_1_prints_report(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], extra_args: list[str]
):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(
        '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": "me",'
        ' "forks": [], "forkCreation": false}'
    )

    assert main(["fork-mode", str(scenario), *extra_args]) == 1

    captured = capsys.readouterr()
    assert "REPOSITORY_FORK_MISSING" in captured.out
    assert captured.err == ""


def test_fork_mode_invalid_scenario_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    scenario = tmp_path / "scenario.json"
    scenario.write_text('{"defaultBranch": "master", "tokenOwner": "me"}')

    assert main(["fork-mode", str(scenario)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")


def test_fork_mode_warnings_go_to_stderr_in_text_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    scenario = tmp_path / "scenario.json"
    scenario.write_text(FORK_SCENARIO[:-1] + ', "extra": 1}')

    assert main(["fork-mode", str(scenario)]) == 0

    captured = capsys.readouterr()
    assert "Action: use existing fork" in captured.out
    assert "warning: " in captured.err
    assert "warning:" not in captured.out


def test_fork_mode_text_output_failure_is_reported_as_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    # The JSON escape yields a lone surrogate, which stdout cannot encode in text mode.
    scenario = tmp_path / "scenario.json"
    scenario.write_text(
        '{"repository": "some/\\ud800", "defaultBranch": "master", "tokenOwner": "me"}'
    )

    assert main(["fork-mode", str(scenario)]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error:")


def test_version_flag(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])

    assert excinfo.value.code == 0
    assert version("renovate-emulator") in capsys.readouterr().out


def test_python_dash_m_entrypoint():
    result = subprocess.run(
        [sys.executable, "-m", "renovate_emulator", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert "config" in result.stdout
    assert "fork-mode" in result.stdout
