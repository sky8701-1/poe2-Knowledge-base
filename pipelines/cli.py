"""``pke`` command-line entrypoint (v2 relational pipeline).

Commands:
- ``status``: print pipeline health
- ``collect``: run Phase A (crafting/items/mods/currencies), Phase B (gems/uniques/passives), or all
- ``validate``: load & validate all JSONL tables via Pydantic v2 + referential checks
- ``publish``: idempotent batched import into DB + Markdown documents + atomic release switch
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pipelines.collectors.aliases_zh import collect_cn_aliases
from pipelines.collectors.base_items import collect_all_base_items
from pipelines.collectors.build_data import collect_phase_b
from pipelines.collectors.currencies import collect_all_currencies
from pipelines.collectors.modifiers import collect_all_modifiers
from pipelines.models import RelationalBundle
from pipelines.publish.publish import DATA_DIR, print_report, publish, validate_bundle
from pipelines.sources import poe2db_patch_notes
from pipelines.sources.constants import GAME_VERSION
from pipelines.sources.poe2db import Poe2DbClient

PHASES = ("A", "B", "all")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pke", description="PoE2 relational knowledge engine pipelines")
    sub = p.add_subparsers(dest="command")

    sub.add_parser("status", help="print pipeline status")

    c = sub.add_parser("collect", help="collect relational data from poe2db")
    c.add_argument("source", choices=["poe2db"], help="source adapter to run")
    c.add_argument("--phase", choices=PHASES, default="A", help="Phase A (crafting), B (build), or all")
    c.add_argument("--version", default=GAME_VERSION, help="game version tag, e.g. 0.5.5e")
    c.add_argument("--include-aliases", action="store_true", help="also collect zh-CN aliases")
    c.add_argument("--fetch-details", action="store_true", help="fetch per-gem/unique detail pages in Phase B")
    c.add_argument("--min-interval", type=float, default=1.2, help="seconds between HTTP requests")
    c.add_argument("--data-dir", type=Path, default=DATA_DIR)

    v = sub.add_parser("validate", help="validate normalized v2 JSONL bundle")
    v.add_argument("--data-dir", type=Path, default=DATA_DIR)

    pb = sub.add_parser("publish", help="import relational bundle + docs and switch release pointer")
    pb.add_argument("--version", required=True, help="game version, e.g. 0.5.5e")
    pb.add_argument("--league", default=None, help="league name")
    pb.add_argument("--activate", action="store_true", help="switch current_release pointer")
    pb.add_argument("--no-docs", action="store_true", help="skip importing knowledge/ Markdown docs")
    pb.add_argument("--init-db", action="store_true", help="run metadata.create_all before import")
    pb.add_argument("--data-dir", type=Path, default=DATA_DIR)

    return p


def _collect(args: argparse.Namespace) -> int:
    client = Poe2DbClient(min_interval=args.min_interval)
    bundle = RelationalBundle()

    if args.phase in ("A", "all"):
        print("Collecting Phase A: base items...")
        bundle.merge(collect_all_base_items(client, game_version=args.version))
        print("Collecting Phase A: modifier pools (ModsView)...")
        bundle.merge(collect_all_modifiers(client, game_version=args.version))
        print("Collecting Phase A: currencies, essences, omens, runes, recipes...")
        bundle.merge(collect_all_currencies(client, game_version=args.version))

    if args.phase in ("B", "all"):
        print("Collecting Phase B: gems, uniques, passives, ascendancies...")
        bundle.merge(
            collect_phase_b(client, game_version=args.version, fetch_details=args.fetch_details)
        )
        poe2db_patch_notes.collect_patch_notes(client)

    if args.include_aliases:
        print(f"Collecting zh-CN aliases for phase={args.phase}...")
        bundle.merge(collect_cn_aliases(client, phase=args.phase))

    counts = bundle.save_dir(args.data_dir)
    non_zero = {k: v for k, v in counts.items() if v}
    print(f"Saved relational bundle to {args.data_dir}: {non_zero}")
    return 0


def _validate(args: argparse.Namespace) -> int:
    bundle = RelationalBundle.load_dir(args.data_dir)
    report = validate_bundle(bundle)
    non_zero = {k: v for k, v in report["counts"].items() if v}
    print(f"Loaded {report['total_rows']} typed rows: {non_zero}")
    if report["error_count"]:
        print(f"FAILED with {report['error_count']} referential errors:")
        for err in report["errors"]:
            print(f"  - {err}")
        return 1
    print("Validation OK (all Pydantic v2 schemas & foreign references valid).")
    return 0


def _publish(args: argparse.Namespace) -> int:
    result = publish(
        game_version=args.version,
        league=args.league,
        activate=args.activate,
        include_docs=not args.no_docs,
        create_schema=args.init_db,
        data_dir=args.data_dir,
    )
    print_report(result)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "status":
        print("poe2-knowledge-engine relational pipelines v2: OK")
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
