"""``pke`` command-line entrypoint.

Phase 1 wires up collection; import/publication commands land in phase 2.
"""

from __future__ import annotations

import argparse
import sys

from pipelines.sources import poe2db_gems, poe2db_items, poe2db_patch_notes
from pipelines.sources.poe2db import Poe2DbClient

KINDS = ("gems", "items", "patch_notes", "all")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pke", description="PoE2 knowledge engine pipelines")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="print pipeline status")

    c = sub.add_parser("collect", help="collect data from a source")
    c.add_argument("source", choices=["poe2db"], help="source adapter to run")
    c.add_argument("--kind", choices=KINDS, default="all", help="what to collect")
    c.add_argument("--min-interval", type=float, default=1.2, help="seconds between requests")

    sub.add_parser("normalize", help="normalize raw output")
    sub.add_parser("validate", help="validate normalized records")
    sub.add_parser("publish", help="import and switch release pointer")

    return p


def _collect(args: argparse.Namespace) -> int:
    client = Poe2DbClient(min_interval=args.min_interval)
    kind = args.kind
    if kind in ("gems", "all"):
        poe2db_gems.run(client)
    if kind in ("items", "all"):
        poe2db_items.run(client)
    if kind in ("patch_notes", "all"):
        poe2db_patch_notes.run(client)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        print("poe2-knowledge-engine pipelines: OK")
        return 0
    if args.command == "collect":
        return _collect(args)
    if args.command:
        print(f"pke {args.command}: not implemented yet")
        return 1
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
