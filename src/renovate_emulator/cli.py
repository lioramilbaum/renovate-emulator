"""Command-line interface for renovate-emulator."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from renovate_emulator import __version__
from renovate_emulator.config import ConfigError, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="renovate-emulator",
        description="Emulate locally what Renovate would do for a repository.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    config = subparsers.add_parser("config", help="show the Renovate config of a repository")
    config.add_argument(
        "path", nargs="?", default=".", metavar="PATH", help="repository directory (default: .)"
    )
    config.add_argument("--json", action="store_true", help="print the result as JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        loaded = load_config(Path(args.path))
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if loaded is None:
        print(f"No Renovate config found in {args.path}", file=sys.stderr)
        return 1

    # Serialise everything before printing, so a failure cannot leave partial output on stdout.
    try:
        if args.json:
            result = {
                "path": loaded.path,
                "config": loaded.config,
                "warnings": list(loaded.warnings),
            }
            stdout = json.dumps(result, indent=2, sort_keys=True, allow_nan=False)
        else:
            config_json = json.dumps(loaded.config, indent=2, sort_keys=True, allow_nan=False)
            stdout = f"Config file: {loaded.path}\n{config_json}"
    except (ValueError, RecursionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(stdout)
    if not args.json:
        for warning in loaded.warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return 0
