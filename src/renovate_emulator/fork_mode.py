"""Emulate offline the fork mode that Renovate uses with a forkToken on GitHub.

Mirrors initForkMode in Renovate's lib/modules/platform/fork-mode.ts, and the GitHub functions
listForks, createFork and getTokenOwner in lib/modules/platform/github/index.ts.
"""

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Final, Literal

from renovate_emulator.config import ConfigError, parse_config_text

TOP_LEVEL_KEYS: Final = frozenset(
    {
        "repository",
        "defaultBranch",
        "tokenOwner",
        "forks",
        "forkOrg",
        "forkCreation",
        "isFork",
        "parentOfTarget",
    }
)
FORK_KEYS: Final = frozenset({"fullName", "owner", "defaultBranch"})


class ForkModeError(Enum):
    """The error values that Renovate raises in fork mode, named after the constants."""

    REPOSITORY_FORKED = "fork"
    REPOSITORY_FORK_MISSING = "fork-missing"
    REPOSITORY_CANNOT_FORK = "cannot-fork"


class ScenarioError(Exception):
    """A fork-mode scenario file cannot be used."""


@dataclass(frozen=True)
class ForkRepo:
    full_name: str
    owner: str
    default_branch: str


@dataclass(frozen=True)
class ForkScenario:
    repository: str
    default_branch: str
    token_owner: str | None
    forks: tuple[ForkRepo, ...] | None
    fork_org: str | None = None
    fork_creation: bool = True
    is_fork: bool = False
    parent_of_target: str | None = None


@dataclass(frozen=True)
class ForkModeResult:
    action: Literal["use", "create", "stop"]
    fork: str | None
    fork_name: str
    found_in: Literal["forkOrg", "tokenOwner"] | None
    fork_default_branch: str | None
    align_default_branch: bool
    upstream_remote: bool
    error: ForkModeError | None
    reason: str

    def to_json(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "fork": self.fork,
            "forkName": self.fork_name,
            "foundIn": self.found_in,
            "forkDefaultBranch": self.fork_default_branch,
            "alignDefaultBranch": self.align_default_branch,
            "upstreamRemote": self.upstream_remote,
            "error": None if self.error is None else self.error.name,
            "errorMessage": None if self.error is None else self.error.value,
            "reason": self.reason,
        }


def get_fork_name(parent_repo: str) -> str:
    """Replace only the first slash, as JavaScript's string replace does."""
    return parent_repo.replace("/", "-_-", 1)


def emulate_fork_mode(scenario: ForkScenario) -> ForkModeResult:
    """Return what Renovate would do, following the order of initForkMode."""
    repository = scenario.repository
    fork_name = get_fork_name(repository)

    if scenario.is_fork:
        parent = f", the fork of {scenario.parent_of_target}," if scenario.parent_of_target else ""
        return _stop(
            fork_name,
            ForkModeError.REPOSITORY_FORKED,
            f"{repository}{parent} is a fork and fork mode skips forks",
        )

    if scenario.forks is None:
        return _stop(
            fork_name,
            ForkModeError.REPOSITORY_CANNOT_FORK,
            f"the forks of {repository} cannot be listed",
        )

    if scenario.fork_org is not None:
        fork = _find_fork(scenario.forks, scenario.fork_org)
        if fork is not None:
            return _use(scenario, fork, "forkOrg")

    if scenario.token_owner is None:
        return _stop(
            fork_name,
            ForkModeError.REPOSITORY_CANNOT_FORK,
            "the token owner cannot be determined",
        )

    fork = _find_fork(scenario.forks, scenario.token_owner)
    if fork is not None:
        return _use(scenario, fork, "tokenOwner")

    if scenario.fork_creation:
        owner = scenario.fork_org or scenario.token_owner
        return ForkModeResult(
            action="create",
            fork=f"{owner}/{fork_name}",
            fork_name=fork_name,
            found_in=None,
            fork_default_branch=None,
            align_default_branch=False,
            upstream_remote=True,
            error=None,
            reason=f"no fork of {repository} was found and forkCreation is on",
        )

    return _stop(
        fork_name,
        ForkModeError.REPOSITORY_FORK_MISSING,
        f"no fork of {repository} was found and forkCreation is off",
    )


def _find_fork(forks: tuple[ForkRepo, ...], owner: str) -> ForkRepo | None:
    return next((fork for fork in forks if fork.owner == owner), None)


def _use(
    scenario: ForkScenario, fork: ForkRepo, found_in: Literal["forkOrg", "tokenOwner"]
) -> ForkModeResult:
    owner = (
        f'forkOrg "{scenario.fork_org}"'
        if found_in == "forkOrg"
        else f'the token owner "{scenario.token_owner}"'
    )
    return ForkModeResult(
        action="use",
        fork=fork.full_name,
        fork_name=get_fork_name(scenario.repository),
        found_in=found_in,
        fork_default_branch=fork.default_branch,
        align_default_branch=fork.default_branch != scenario.default_branch,
        upstream_remote=scenario.fork_creation,
        error=None,
        reason=f"found a fork of {scenario.repository} owned by {owner}",
    )


def _stop(fork_name: str, error: ForkModeError, reason: str) -> ForkModeResult:
    return ForkModeResult(
        action="stop",
        fork=None,
        fork_name=fork_name,
        found_in=None,
        fork_default_branch=None,
        align_default_branch=False,
        upstream_remote=False,
        error=error,
        reason=reason,
    )


def load_scenario(path: Path) -> tuple[ForkScenario, tuple[str, ...]]:
    """Read, parse and validate a scenario file, and return it with any warnings."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        raise ScenarioError(f"could not read {path}: {exc}") from exc
    try:
        data, parse_warnings = parse_config_text(text, path.name)
    except ConfigError as exc:
        raise ScenarioError(str(exc)) from exc
    if not isinstance(data, dict):
        raise ScenarioError(f"{path.name} must be a JSON object")

    warnings = list(parse_warnings)
    warnings.extend(f'unknown key "{key}" is ignored' for key in data if key not in TOP_LEVEL_KEYS)
    scenario = ForkScenario(
        repository=_repo_name(_require(data, "repository"), "repository"),
        default_branch=_string(_require(data, "defaultBranch"), "defaultBranch"),
        token_owner=_nullable_string(_require(data, "tokenOwner"), "tokenOwner"),
        forks=_forks(data.get("forks", []), warnings),
        fork_org=_nullable_string(data.get("forkOrg"), "forkOrg"),
        fork_creation=_bool(data, "forkCreation", default=True),
        is_fork=_bool(data, "isFork", default=False),
        parent_of_target=_nullable_string(data.get("parentOfTarget"), "parentOfTarget"),
    )
    return scenario, tuple(warnings)


def _forks(value: Any, warnings: list[str]) -> tuple[ForkRepo, ...] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise ScenarioError('"forks" must be a list or null')
    return tuple(_fork(entry, index, warnings) for index, entry in enumerate(value))


def _fork(entry: Any, index: int, warnings: list[str]) -> ForkRepo:
    where = f"forks[{index}]."
    if not isinstance(entry, dict):
        raise ScenarioError(f"forks[{index}] must be a JSON object")
    warnings.extend(
        f'unknown key "{key}" in forks[{index}] is ignored' for key in entry if key not in FORK_KEYS
    )
    full_name = _repo_name(_require(entry, "fullName", where), where + "fullName")
    owner = _nullable_string(entry.get("owner"), where + "owner")
    return ForkRepo(
        full_name=full_name,
        owner=owner or full_name.split("/", 1)[0],
        default_branch=_string(_require(entry, "defaultBranch", where), where + "defaultBranch"),
    )


def _require(data: dict[str, Any], key: str, where: str = "") -> Any:
    if key not in data:
        raise ScenarioError(f'missing required key "{where}{key}"')
    return data[key]


def _string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ScenarioError(f'"{label}" must be a non-empty string')
    return value


def _nullable_string(value: Any, label: str) -> str | None:
    return None if value is None else _string(value, label)


def _repo_name(value: Any, label: str) -> str:
    name = _string(value, label)
    owner, _, repo = name.partition("/")
    if not owner or not repo:
        raise ScenarioError(f'"{label}" must be "owner/name"')
    return name


def _bool(data: dict[str, Any], key: str, *, default: bool) -> bool:
    if key not in data:
        return default
    value = data[key]
    if not isinstance(value, bool):
        raise ScenarioError(f'"{key}" must be true or false')
    return value


def scenario_to_json(scenario: ForkScenario) -> dict[str, Any]:
    forks = None
    if scenario.forks is not None:
        forks = [
            {"fullName": fork.full_name, "owner": fork.owner, "defaultBranch": fork.default_branch}
            for fork in scenario.forks
        ]
    return {
        "repository": scenario.repository,
        "defaultBranch": scenario.default_branch,
        "tokenOwner": scenario.token_owner,
        "forks": forks,
        "forkOrg": scenario.fork_org,
        "forkCreation": scenario.fork_creation,
        "isFork": scenario.is_fork,
        "parentOfTarget": scenario.parent_of_target,
    }
