# renovate-emulator

`renovate-emulator` is a command-line tool that shows locally what the [Renovate](https://docs.renovatebot.com/) dependency-update bot would do for a repository. It is read-only: it does not run the bot, does not contact any hosting platform, and needs no credentials.

> Status: MVP in progress, see #1. So far it can locate and parse a repository's Renovate config.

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

### Config file search order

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

### Known difference from Renovate

Renovate silently accepts comments in `.json` files. This tool accepts them too, but prints a warning, because Renovate deprecates this behaviour.

## Development

```sh
make install   # create .venv and install dependencies
make lint      # ruff check and format check
make test      # run the test suite
make format    # apply ruff fixes and formatting
make clean     # remove caches, build output and .venv
```
