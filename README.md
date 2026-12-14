# renovate-emulator

`renovate-emulator` is a command-line tool that shows locally what the [Renovate](https://docs.renovatebot.com/) dependency-update bot would do for a repository. It is read-only: it does not run the bot, does not contact any hosting platform, and needs no credentials.

> Status: MVP in progress, see #1. So far it can locate and parse a repository's Renovate config, resolve the options it models (presets, `ignoreDeps`, `ignorePaths`, `packageRules`), and emulate Renovate's fork mode from a scenario file. See [Architecture](#architecture) for what is built and what is planned.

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
renovate-emulator config [PATH] [--json] [--resolved] [--renovate-version VERSION]
```

Shows the Renovate config that applies to the repository at `PATH` (default: the current directory).

- Text output prints `Config file: <path>` followed by the effective config as JSON. Warnings go to stderr.
- `--json` prints one JSON object with the keys `path`, `config` and `warnings`.
- `--resolved` shows the config after presets are expanded and the options are checked, as described in [Resolved config](#resolved-config).
- `--renovate-version VERSION` sets the Renovate version that presets and matching are resolved for. It requires `--resolved`: without it, the command exits with code 2. The default is the latest version checked, `45.35.2`.

With `--resolved`, text output prints `Config file: <path>`, `Renovate version: <version>` and the resolved config as JSON. `--json` prints the keys `path`, `renovateVersion`, `config` (the raw config), `resolved` and `warnings`. Without `--resolved`, the output is unchanged.

Exit codes:

| Code | Meaning |
| ---- | ------- |
| 0 | A config was found and parsed. |
| 1 | No Renovate config was found. |
| 2 | Invalid input: the path is not a directory, or the config cannot be parsed (including `NaN`/`Infinity` and out-of-range numbers such as `1e400`, integers with more than 4300 digits, and excessive nesting) or is not a JSON object. With `--resolved`, also an option with the wrong type (such as `"ignoreDeps": "foo"`), or a `--renovate-version` that is not `X`, `X.Y` or `X.Y.Z`, or older than `35.0.0`. |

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

#### Resolved config

`config --resolved` turns the raw config into the options that the emulator models. Its `resolved` object has these keys:

| Key | Default | Notes |
| --- | ------- | ----- |
| `renovateVersion` | `45.35.2` | From `--renovate-version`. |
| `enabled` | `true` | From the top-level `enabled`. |
| `presets` | `[]` | The presets that were expanded, in order. |
| `ignoreDeps` | `[]` | Dependency names that are ignored. |
| `ignorePaths` | `["**/node_modules/**", "**/bower_components/**"]` | Paths that are ignored. |
| `separateMajorMinor` | `true` | Always `true`. Renovate's default. A value set in the config is reported as not emulated. |
| `packageRules` | `[]` | Each rule has `source` (such as `packageRules[2]`) and only the keys it sets. |

Supported options:

- `enabled` (boolean), `ignoreDeps` and `ignorePaths` (lists of strings), and `extends` (a string or a list of strings).
- `packageRules`, where each rule must have at least one `match*` or `exclude*` option. The matchers `matchPackageNames`, `matchManagers` and `matchUpdateTypes` are modelled, and the actions `enabled` and `groupName`.
- `$schema` and `description` are ignored silently. A global-only option (one that Renovate allows only in its global configuration, such as `token`) gets Renovate's own global-only warning. Any other top-level option is reported as not emulated and ignored.

Merge rules:

- Presets are expanded in `extends` order, depth first. A preset that appears more than once is applied once.
- The file's own options are applied on top of the presets.
- `ignoreDeps` and `packageRules` are concatenated, with the preset values first. Other options are replaced by the file's value.
- `ignoreDeps` matches a dependency name exactly.
- `ignorePaths` matches a path if the entry is a substring of the path, or if the entry is a glob that matches the path. Matching is case-sensitive, and dot files are matched.
- A rule applies when all of its matchers match. Rules are applied in order. A later `enabled` or `groupName` overrides an earlier one. A rule that matches on `matchUpdateTypes` never matches when no update type is given.
- A rule that uses an unsupported `match*` or `exclude*` option is skipped with a warning. Its other options are not applied.
- Unsupported action options inside a rule, such as `automerge`, are reported and ignored, and the rest of the rule still applies.

Matching depends on the Renovate version:

- From `38.0.0`, `matchPackageNames`, `matchManagers` and `matchUpdateTypes` accept exact names (case-insensitive), globs, `/regex/` and `/regex/i` patterns, and `!` negation. A list that has only `!` patterns matches what is not excluded. An empty list matches nothing.
- Before `38.0.0`, they are exact, case-sensitive lists.

Type checks run only with `--resolved`. A wrong type in the file is an error (exit 2), not a warning.

Presets (only the ones in this table are emulated):

| Preset | Renovate versions | What is emulated |
| ------ | ----------------- | ---------------- |
| `:ignoreModulesAndTests` | `35.0.0` to `44.253.2` | 8 `ignorePaths`: `**/node_modules/**`, `**/bower_components/**`, `**/vendor/**`, `**/examples/**`, `**/__tests__/**`, `**/test/**`, `**/tests/**`, `**/__fixtures__/**` |
| `:ignoreModulesAndTests` | `44.253.3` and later | The same 8, plus `**/.mise/locks/**` and `**/.config/mise/locks/**` |
| `config:base` | `35.0.0` to `35.x` | Extends `:ignoreModulesAndTests`. Only that part is emulated, with a warning. |
| `config:recommended` | `36.0.0` and later | Extends `:ignoreModulesAndTests`. Only that part is emulated, with a warning. |

- `config:base` was renamed to `config:recommended` in `36.0.0`. From that version, `config:base` is treated as `config:recommended`, with a warning.
- `config:recommended` does not exist before `36.0.0`, so it is skipped with a warning in `35.x`.
- Any other preset, including remote presets such as `github>org/repo` and parameterised presets such as `:label(x)`, is skipped with a warning.

The Renovate versions in this table are the ones where the emulated behaviour changes. The behaviour was checked up to `45.35.2`. Versions older than `35.0.0` are rejected, and newer versions produce a warning.

#### Known differences of resolved config

- An unknown or remote preset produces a warning and is skipped. Renovate would fetch it or fail.
- `config:recommended` and `config:base` are only partly emulated. Only `:ignoreModulesAndTests` is applied.
- Regexes use Python's `re` module, not RE2 or JavaScript regexes.
- Globs do not expand braces such as `{a,b}`.
- A rule that uses an unsupported `match*` or `exclude*` option is skipped, so it has no effect.
- The config file search order does not depend on the Renovate version yet.
- Only `config:base` is aliased to `config:recommended`.
- `:ignoreModulesAndTests` has a nuget override in Renovate, which is not emulated. It was added in `39.0.0` and leaves out `**/__tests__/**`, `**/test/**` and `**/tests/**`, so Renovate still scans nuget files in test directories. The emulator applies the full list to every manager.
- Renovate rejects a packageRule that has matchers but no action such as `enabled` or `groupName`. The emulator does not reject it.
- The global-only list (113 options at Renovate 45.35.2) is not version-dependent. Only top-level keys are checked, so Renovate's `isFalseGlobal` and inherit-config rules are not modelled.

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

## Architecture

```mermaid
flowchart TD
    repo[/"Repository directory (PATH)"/]
    discover["Config discovery<br/>config.py"]

    subgraph resolution["Config resolution"]
        resolve["repo_config.py"]
        presets["presets.py"]
        matching["matching.py"]
        version["renovate_version.py"]
        globalopts["global_options.py"]
    end

    extract["Extract: pip_requirements manager<br/>planned, #4"]:::planned
    lookup["Datasource lookup: PyPI<br/>planned, #5"]:::planned
    updates["Update calculation<br/>planned, #6"]:::planned
    report["Report<br/>planned, #7"]:::planned

    subgraph forkflow["Fork mode (separate flow)"]
        scenario[/"Scenario file (SCENARIO)"/]
        fork["fork_mode.py"]
    end

    repo --> discover
    discover -- "LoadedConfig" --> resolve
    resolve --> presets & matching & version & globalopts
    resolve -. "RepoConfig" .-> extract
    extract -. "Dependency list" .-> lookup
    lookup -. "Releases" .-> updates
    resolve -. "RepoConfig" .-> updates
    updates -. "ProposedUpdate list" .-> report
    scenario --> fork

    c_config(["config"]) ==> discover
    c_resolved(["config --resolved"]) ==> resolve
    c_extract(["extract (planned)"]):::planned ==> extract
    c_dryrun(["dry-run (planned)"]):::planned ==> report
    c_fork(["fork-mode"]) ==> fork

    classDef planned stroke-dasharray: 5 5

    click extract href "https://github.com/lioramilbaum/renovate-emulator/issues/4" _blank
    click lookup href "https://github.com/lioramilbaum/renovate-emulator/issues/5" _blank
    click updates href "https://github.com/lioramilbaum/renovate-emulator/issues/6" _blank
    click report href "https://github.com/lioramilbaum/renovate-emulator/issues/7" _blank
```

A thick arrow shows where a command stops: it runs every stage down to that box and prints its result. Labelled arrows show the data passed between stages; unlabelled arrows inside Config resolution mean "uses". Boxes with a dashed border and dotted arrows are planned, and each planned box names its issue; the rest are built. Module files are in `src/renovate_emulator/`.

| Box | Module | Role |
| --- | ------ | ---- |
| Commands | `cli.py` | parses arguments, runs the stages, prints text or JSON |
| Config discovery | `config.py` | `load_config` finds the first config file and returns `LoadedConfig` (path, raw config, warnings) |
| Config resolution | `repo_config.py` | `resolve_config` checks types, expands presets, merges options and returns `RepoConfig` and warnings |
| (resolution) | `presets.py` | built-in presets by Renovate version |
| (resolution) | `matching.py` | `match*` and `ignorePaths` matching |
| (resolution) | `renovate_version.py` | `RenovateVersion`, the supported range and the default |
| (resolution) | `global_options.py` | global-only option names |
| Fork mode | `fork_mode.py` | `load_scenario` (reuses `config.parse_config_text`) and `emulate_fork_mode` returning `ForkModeResult` |
| Extract ([planned, #4](https://github.com/lioramilbaum/renovate-emulator/issues/4)) | - | returns `Dependency` entries with skip reasons |
| Datasource lookup ([planned, #5](https://github.com/lioramilbaum/renovate-emulator/issues/5)) | - | `PypiDatasource.get_releases` returns `Release` entries |
| Update calculation ([planned, #6](https://github.com/lioramilbaum/renovate-emulator/issues/6)) | - | returns `ProposedUpdate` entries |
| Report ([planned, #7](https://github.com/lioramilbaum/renovate-emulator/issues/7)) | - | `dry-run` text and JSON output |

## Development

```sh
make install   # create .venv and install dependencies
make lint      # ruff check and format check
make test      # run the test suite
make format    # apply ruff fixes and formatting
make clean     # remove caches, build output and .venv
```
