"""``pke`` command-line entrypoint.

Commands: status, collect, validate, publish.
"""

from __future__ import annotations

import argparse
import sys

from pipelines.publish.publish import print_report, publish
from pipelines.sources import poe2db_gems, poe2db_items, poe2db_patch_notes
from pipelines.sources.common import write_jsonl
from pipelines.sources.poe2db import Poe2DbClient
from pipelines.validate.validate import validate
from pipelines.sources.common import read_jsonl
from pathlib import Path

KINDS = ("gems", "items", "patch_notes", "all")
DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "normalized"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pke", description="PoE2 knowledge engine pipelines")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="print pipeline status")

    c = sub.add_parser("collect", help="collect data from a source")
    c.add_argument("source", choices=["poe2db"], help="source adapter to run")
    c.add_argument("--kind", choices=KINDS, default="all", help="what to collect")
    c.add_argument("--min-interval", type=float, default=1.2, help="seconds between requests")

    v = sub.add_parser("validate", help="validate normalized records")
    v.add_argument("--data-dir", type=Path, default=DATA_DIR)

    pb = sub.add_parser("publish", help="import and optionally switch release pointer")
    pb.add_argument("--version", required=True, help="game version, e.g. 0.5.5e")
    pb.add_argument("--league", default=None, help="league name")
    pb.add_argument("--activate", action="store_true", help="switch current_release pointer")
    pb.add_argument("--data-dir", type=Path, default=DATA_DIR)

    return p


def _collect(args: argparse.Namespace) -> int:
    client = Poe2DbClient(min_interval=args.min_interval)
    kind = args.kind
    if kind in ("gems", "all"):
        recs = poe2db_gems.collect_gems(client)
        write_jsonl("data/normalized/gems.jsonl", recs)
        print(f"wrote {len(recs)} gem records")
    if kind in ("items", "all"):
        recs = poe2db_items.collect_items(client)
        write_jsonl("data/normalized/items.jsonl", recs)
        print(f"wrote {len(recs)} item records")
    if kind in ("patch_notes", "all"):
        poe2db_patch_notes.collect_patch_notes(client)
    sources = list(client.sources.values())
    write_jsonl("data/normalized/sources.jsonl", sources)
    print(f"wrote {len(sources)} source records")
    return 0


def _validate(args: argparse.Namespace) -> int:
    records = read_jsonl(args.data_dir / "gems.jsonl") + read_jsonl(args.data_dir / "items.jsonl")
    sources = read_jsonl(args.data_dir / "sources.jsonl")
    report = validate(records, {s["id"] for s in sources})
    print(f"{report['valid']} valid / {report['invalid']} invalid of {report['total']}")
    for inv in report["invalid_records"][:20]:
        print(f"  INVALID {inv['entity_id']}: {inv['errors']}")
    return 1 if report["invalid"] else 0


def _publish(args: argparse.Namespace) -> int:
    result = publish(
        game_version=args.version,
        league=args.league,
        activate=args.activate,
        data_dir=args.data_dir,
    )
    print_report(result)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        print("poe2-knowledge-engine pipelines: OK")
        return 0
    if args.command == "collect":
        return _collect(args)
    if args.command == "validate":
        return _validate(args)
    if args.command == "publish":
        return _publish(args)
    build_parser().print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
