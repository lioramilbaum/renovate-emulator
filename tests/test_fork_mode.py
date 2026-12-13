import json
import re
from pathlib import Path
from typing import Any

import pytest

from renovate_emulator.fork_mode import (
    ForkModeError,
    ForkRepo,
    ForkScenario,
    ScenarioError,
    emulate_fork_mode,
    get_fork_name,
    load_scenario,
    scenario_to_json,
)

FORK = ForkRepo("forked/repo", "forked", "main")
OWN_FORK = ForkRepo("me/repo", "me", "main")


def _scenario(**overrides: Any) -> ForkScenario:
    values: dict[str, Any] = {
        "repository": "some/repo",
        "default_branch": "master",
        "token_owner": "me",
        "forks": (),
    }
    values.update(overrides)
    return ForkScenario(**values)


def _write(tmp_path: Path, text: str, name: str = "scenario.json") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("parent_repo", "expected"),
    [("some/repo", "some-_-repo"), ("a/b/c", "a-_-b/c")],
)
def test_get_fork_name_replaces_first_slash(parent_repo: str, expected: str):
    assert get_fork_name(parent_repo) == expected


def test_rejects_fork_target_before_listing_forks():
    result = emulate_fork_mode(_scenario(is_fork=True, forks=None, token_owner=None))

    assert result.action == "stop"
    assert result.error is ForkModeError.REPOSITORY_FORKED


def test_uses_fork_found_in_fork_org_without_token_owner():
    result = emulate_fork_mode(_scenario(fork_org="forked", forks=(FORK,), token_owner=None))

    assert result.action == "use"
    assert result.fork == "forked/repo"
    assert result.found_in == "forkOrg"


def test_falls_back_to_token_owner_when_fork_org_has_no_fork():
    result = emulate_fork_mode(_scenario(fork_org="other-org", forks=(FORK, OWN_FORK)))

    assert result.action == "use"
    assert result.fork == "me/repo"
    assert result.found_in == "tokenOwner"


def test_uses_token_owner_fork_without_fork_org():
    result = emulate_fork_mode(_scenario(forks=(FORK, OWN_FORK)))

    assert result.action == "use"
    assert result.fork == "me/repo"


def test_aligns_default_branch_when_fork_differs():
    result = emulate_fork_mode(_scenario(forks=(OWN_FORK,), default_branch="master"))

    assert result.align_default_branch is True
    assert result.fork_default_branch == "main"


def test_does_not_align_default_branch_when_it_matches():
    result = emulate_fork_mode(_scenario(forks=(OWN_FORK,), default_branch="main"))

    assert result.align_default_branch is False


def test_creates_fork_in_fork_org_when_missing():
    result = emulate_fork_mode(_scenario(fork_org="forked"))

    assert result.action == "create"
    assert result.fork == "forked/some-_-repo"
    assert result.fork_name == "some-_-repo"
    assert result.align_default_branch is False


def test_fork_missing_when_fork_creation_disabled():
    result = emulate_fork_mode(_scenario(fork_creation=False))

    assert result.action == "stop"
    assert result.error is ForkModeError.REPOSITORY_FORK_MISSING


def test_cannot_fork_when_token_owner_unknown():
    result = emulate_fork_mode(_scenario(token_owner=None))

    assert result.action == "stop"
    assert result.error is ForkModeError.REPOSITORY_CANNOT_FORK


def test_creates_fork_in_token_owner_account_without_fork_org():
    result = emulate_fork_mode(_scenario())

    assert result.action == "create"
    assert result.fork == "me/some-_-repo"


def test_fork_creation_defaults_to_true(tmp_path: Path):
    path = _write(
        tmp_path,
        '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": "me"}',
    )

    scenario, _ = load_scenario(path)

    assert scenario.fork_creation is True
    assert emulate_fork_mode(scenario).action == "create"


def test_cannot_fork_when_token_owner_unknown_even_with_fork_org_and_creation():
    result = emulate_fork_mode(_scenario(fork_org="forked", token_owner=None, fork_creation=True))

    assert result.action == "stop"
    assert result.error is ForkModeError.REPOSITORY_CANNOT_FORK


def test_cannot_fork_when_forks_cannot_be_listed():
    result = emulate_fork_mode(_scenario(forks=None, fork_org="forked"))

    assert result.action == "stop"
    assert result.error is ForkModeError.REPOSITORY_CANNOT_FORK


@pytest.mark.parametrize("fork_creation", [True, False])
def test_upstream_remote_follows_fork_creation(fork_creation: bool):
    result = emulate_fork_mode(_scenario(forks=(OWN_FORK,), fork_creation=fork_creation))

    assert result.action == "use"
    assert result.upstream_remote is fork_creation


def test_error_values_match_renovate():
    assert ForkModeError.REPOSITORY_FORKED.value == "fork"
    assert ForkModeError.REPOSITORY_FORK_MISSING.value == "fork-missing"
    assert ForkModeError.REPOSITORY_CANNOT_FORK.value == "cannot-fork"


def test_loads_valid_json_round_trip(tmp_path: Path):
    text = json.dumps(
        {
            "repository": "some/repo",
            "defaultBranch": "master",
            "tokenOwner": "me",
            "forks": [{"fullName": "forked/repo", "owner": "forked", "defaultBranch": "main"}],
            "forkOrg": "forked",
            "forkCreation": False,
            "isFork": False,
            "parentOfTarget": None,
        }
    )

    scenario, warnings = load_scenario(_write(tmp_path, text))

    assert warnings == ()
    assert scenario_to_json(scenario) == json.loads(text)


def test_loads_json5_with_comments(tmp_path: Path):
    text = """{
      // the repository being processed
      repository: "some/repo",
      defaultBranch: "master",
      tokenOwner: "me",
      forks: [],
    }"""

    scenario, warnings = load_scenario(_write(tmp_path, text, "scenario.json5"))

    assert warnings == ()
    assert scenario.repository == "some/repo"
    assert scenario.forks == ()


def test_owner_defaults_to_full_name_prefix(tmp_path: Path):
    text = (
        '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": null,'
        ' "forks": [{"fullName": "forked/repo", "defaultBranch": "main"}]}'
    )

    scenario, _ = load_scenario(_write(tmp_path, text))

    assert scenario.forks == (FORK,)
    assert scenario.token_owner is None


def test_warns_for_unknown_top_level_key(tmp_path: Path):
    text = '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": "me", "x": 1}'

    _, warnings = load_scenario(_write(tmp_path, text))

    assert warnings == ('unknown key "x" is ignored',)


def test_warns_for_unknown_fork_key(tmp_path: Path):
    text = (
        '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": "me",'
        ' "forks": [{"fullName": "forked/repo", "defaultBranch": "main", "sshUrl": "x"}]}'
    )

    _, warnings = load_scenario(_write(tmp_path, text))

    assert warnings == ('unknown key "sshUrl" in forks[0] is ignored',)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            '{"defaultBranch": "master", "tokenOwner": "me"}',
            'missing required key "repository"',
        ),
        (
            '{"repository": "some/repo", "defaultBranch": "master"}',
            'missing required key "tokenOwner"',
        ),
        (
            '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": "me",'
            ' "forkCreation": "yes"}',
            '"forkCreation" must be true or false',
        ),
        (
            '{"repository": "norepo", "defaultBranch": "master", "tokenOwner": "me"}',
            '"repository" must be "owner/name"',
        ),
        (
            '{"repository": "some/repo", "defaultBranch": "master", "tokenOwner": ""}',
            '"tokenOwner" must be a non-empty string',
        ),
        ('["some/repo"]', "scenario.json must be a JSON object"),
        ('{"repository": ', "scenario.json is not valid JSON or JSON5"),
    ],
)
def test_rejects_invalid_scenario(tmp_path: Path, text: str, message: str):
    with pytest.raises(ScenarioError, match=re.escape(message)):
        load_scenario(_write(tmp_path, text))


def test_rejects_missing_file(tmp_path: Path):
    with pytest.raises(ScenarioError, match="could not read"):
        load_scenario(tmp_path / "missing.json")
