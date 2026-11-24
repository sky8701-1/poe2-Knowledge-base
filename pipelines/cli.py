"""``pke`` command-line entrypoint.

Phase 0 ships a bare skeleton; collection/import subcommands land in phases 1–2.
"""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pke", description="PoE2 knowledge engine pipelines")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="print pipeline status")

    c = sub.add_parser("collect", help="collect data from a source")
    c.add_argument("source", choices=["poe2db"], help="source adapter to run")
    c.add_argument("--kind", help="entity kind (gems, items, mods, patch_notes)")

    sub.add_parser("normalize", help="normalize raw output")
    sub.add_parser("validate", help="validate normalized records")
    sub.add_parser("publish", help="import and switch release pointer")

    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        print("poe2-knowledge-engine pipelines: OK (phase 0 skeleton)")
        return 0
    if args.command:
        print(f"pke {args.command}: not implemented yet (phase 0 skeleton)")
        return 1
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
