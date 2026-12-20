"""``python -m wse_settings show --service <name>`` — effective configuration with the source of each value."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from wse_settings.loader import ConfigError, load_settings
from wse_settings.registry import discover_schemas, schema_for
from wse_settings.snapshot import format_table, snapshot


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m wse_settings", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("show", help="print the effective configuration of a service")
    show.add_argument("--service", required=True, help="service name, e.g. search-api")
    show.add_argument("--config-dir", type=Path, default=None, help="default: $WSE_CONFIG_DIR or ./config upwards")
    commands.add_parser("services", help="list services with a registered settings schema")
    args = parser.parse_args(argv)

    try:
        if args.command == "services":
            print("\n".join(discover_schemas()))
            return 0
        loaded = load_settings(args.service, schema_for(args.service), config_dir=args.config_dir)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"# service: {loaded.service}  config: {loaded.config_dir}")
    print(format_table(snapshot(loaded)))
    return 0
