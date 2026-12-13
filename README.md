# renovate-emulator

`renovate-emulator` is a command-line tool that shows locally what the [Renovate](https://docs.renovatebot.com/) dependency-update bot would do for a repository. It is read-only: it does not run the bot, does not contact any hosting platform, and needs no credentials.

> Status: MVP in progress, see #1. So far it can locate and parse a repository's Renovate config, and emulate Renovate's fork mode from a scenario file.

## Install

With [uv](https://docs.astral.sh/uv/), from a checkout of this repository:

```sh
uv sync
uv run renovate-emulator --help
```

Or with pip:

```sh
pip install .
renovate-emulator --help
```

Requires Python 3.13 or newer.

## Usage

### config

```sh
renovate-emulator config [PATH] [--json]
```

Shows the Renovate config that applies to the repository at `PATH` (default: the current directory).

- Text output prints `Config file: <path>` followed by the effective config as JSON. Warnings go to stderr.
- `--json` prints one JSON object with the keys `path`, `config` and `warnings`.

Exit codes:

| Code | Meaning |
| ---- | ------- |
| 0 | A config was found and parsed. |
| 1 | No Renovate config was found. |
| 2 | Invalid input: the path is not a directory, or the config cannot be parsed (including `NaN`/`Infinity` and out-of-range numbers such as `1e400`, integers with more than 4300 digits, and excessive nesting) or is not a JSON object. |

#### Config file search order

Like Renovate, the first matching file in this list is used, and the rest are ignored (with a warning):

1. `renovate.json`
2. `renovate.jsonc`
3. `renovate.json5`
4. `.github/renovate.json`
5. `.github/renovate.jsonc`
6. `.github/renovate.json5`
7. `.gitlab/renovate.json`
8. `.gitlab/renovate.jsonc`
9. `.gitlab/renovate.json5`
10. `.renovaterc`
11. `.renovaterc.json`
12. `.renovaterc.jsonc`
13. `.renovaterc.json5`
14. `package.json` (only if it has a `renovate` key; deprecated)

Files ending in `.json5` or `.jsonc` are parsed as JSON5, which allows comments and trailing commas. Other files are parsed as strict JSON first; if that fails, they are parsed leniently as JSON5 with a warning.

#### Known difference from Renovate

Renovate silently accepts comments in `.json` files. This tool accepts them too, but prints a warning, because Renovate deprecates this behaviour.

### fork-mode

```sh
renovate-emulator fork-mode SCENARIO [--json]
```

Shows what Renovate's fork mode would do for a repository, using a scenario file that describes the forks of the repository and of the token owner. It is an offline model of [GitHub fork mode](https://docs.renovatebot.com/self-hosted-configuration/#forktoken); it does not contact GitHub. `SCENARIO` is a JSON or JSON5 file, read with the same parser as `config`, so comments and trailing commas are allowed in `.json5` and `.jsonc` files.

Scenario keys (camelCase; global-only options, not read from the repository's Renovate config):

| Key | Type | Required | Default |
| --- | ---- | -------- | ------- |
| `repository` | `"owner/name"` | yes | - |
| `defaultBranch` | string | yes | - |
| `tokenOwner` | string or `null` (`null` = cannot be determined) | yes | - |
| `forks` | list or `null` (`null` = cannot list forks) | no | `[]` |
| `forks[].fullName` | `"owner/name"` | yes | - |
| `forks[].defaultBranch` | string | yes | - |
| `forks[].owner` | string | no | the part of `fullName` before `/` |
| `forkOrg` | non-empty string or `null` | no | `null` |
| `forkCreation` | boolean | no | `true` |
| `isFork` | boolean | no | `false` |
| `parentOfTarget` | string or `null` (used only in the reason text) | no | `null` |

Unknown keys at the top level or in a fork entry are reported as warnings and otherwise ignored.

Example scenario, saved as `example.json`:

```json
{"repository":"some/repo","defaultBranch":"master","forkOrg":"forked","tokenOwner":"me","forks":[{"fullName":"forked/repo","defaultBranch":"main"}]}
```

Text output (`renovate-emulator fork-mode example.json`):

```text
Repository: some/repo
Fork name: some-_-repo
Action: use existing fork forked/repo (found in forkOrg "forked")
Default branch: align forked/repo "main" -> "master"
Upstream remote: added (forkCreation is on)
Reason: found a fork of some/repo owned by forkOrg "forked"
```

JSON output (`renovate-emulator fork-mode example.json --json`):

```json
{
  "path": "example.json",
  "result": {
    "action": "use",
    "alignDefaultBranch": true,
    "error": null,
    "errorMessage": null,
    "fork": "forked/repo",
    "forkDefaultBranch": "main",
    "forkName": "some-_-repo",
    "foundIn": "forkOrg",
    "reason": "found a fork of some/repo owned by forkOrg \"forked\"",
    "upstreamRemote": true
  },
  "scenario": {
    "defaultBranch": "master",
    "forkCreation": true,
    "forkOrg": "forked",
    "forks": [
      {
        "defaultBranch": "main",
        "fullName": "forked/repo",
        "owner": "forked"
      }
    ],
    "isFork": false,
    "parentOfTarget": null,
    "repository": "some/repo",
    "tokenOwner": "me"
  },
  "warnings": []
}
```

`--json` prints one object with the keys `path` (the scenario path as given), `scenario` (the normalised scenario with defaults applied), `result` and `warnings`. In `result`, `error` is the enum name and `errorMessage` is the value that Renovate uses.

The text output of a `use` or `create` result shows the default branch alignment and whether an upstream remote is added. A `stop` result omits the Default branch and Upstream remote lines.

#### Outcomes and exit codes

| Situation | Action | `fork` | `foundIn` | `alignDefaultBranch` | `upstreamRemote` | `error` | Exit |
| --------- | ------ | ------ | --------- | -------------------- | ---------------- | ------- | ---- |
| `isFork` is true | stop | null | null | false | false | `REPOSITORY_FORKED` | 1 |
| `forks` is null | stop | null | null | false | false | `REPOSITORY_CANNOT_FORK` | 1 |
| Fork found in `forkOrg` | use | the fork | `forkOrg` | fork branch differs from parent | `forkCreation` | null | 0 |
| No fork in `forkOrg` (or no `forkOrg`), `tokenOwner` is null | stop | null | null | false | false | `REPOSITORY_CANNOT_FORK` | 1 |
| Fork found under `tokenOwner` | use | the fork | `tokenOwner` | fork branch differs from parent | `forkCreation` | null | 0 |
| No fork, `forkCreation` is true | create | `{forkOrg or tokenOwner}/{forkName}` | null | false | true | null | 0 |
| No fork, `forkCreation` is false | stop | null | null | false | false | `REPOSITORY_FORK_MISSING` | 1 |

Exit codes:

| Code | Meaning |
| ---- | ------- |
| 0 | The action is `use` or `create`. |
| 1 | The action is `stop`. The report is still printed on stdout. |
| 2 | Invalid scenario: a file that cannot be read or parsed, a wrong type, a missing required key, an empty string, a repository or fork name without `/`, or a root that is not an object. Nothing is printed on stdout, and the message is on stderr. |

#### Assumptions (GitHub)

- Fork mode applies only when Renovate runs with a non-empty `forkToken`.
- `forkCreation` defaults to true, as it does in Renovate's config options.
- Fork lookup checks `forkOrg` first, then the token owner. The first match in list order wins, and the token owner is not consulted when a fork is found in `forkOrg`.
- A new fork is created in `forkOrg` if it is set, otherwise in the token owner's account, and is named `owner-_-name` (the repository name with its first `/` replaced).
- A created fork is requested with `default_branch_only`, so only the default branch is copied.
- There is no default branch alignment after a fork is created.
- After a fork is created, Renovate waits 30 seconds.
- The upstream remote is added only when `forkCreation` is on.
- `forkProcessing` does not prevent the `REPOSITORY_FORKED` skip in fork mode, because `initRepo` runs before `validateIncludeForks`.
- `forkOrg` must be an organisation.
- `forkOrg` and `forkCreation` are global-only options, so they are not read from the repository's Renovate config. The scenario keys are not read from repository config either.
- Fork mode is GitHub-only.

#### Known differences

- Runtime API failures, such as fork creation failing or `forkOrg` being a user account, cannot be predicted offline.
- The owner is derived from `fullName` when `owner` is omitted.
- `defaultBranchSha` is not modelled.
- The rule about maintainer edits on PRs is not modelled.
- Matches Renovate 37.224.0 and later.

## Development

```sh
make install   # create .venv and install dependencies
make lint      # ruff check and format check
make test      # run the test suite
make format    # apply ruff fixes and formatting
make clean     # remove caches, build output and .venv
```
