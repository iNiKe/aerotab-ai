"""Command-line access to AeroTab's public data."""

import argparse
import json
import sys
from datetime import date

from .client import AeroTabClient, AeroTabError


def main() -> int:
    parser = argparse.ArgumentParser(prog="aerotab", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("catalog", help="List sources, editions and access modes.")
    airports = commands.add_parser("airport-search", help="Find aerodromes by code or name.")
    airports.add_argument("query")
    airports.add_argument("--lang", choices=("en", "ru"), default="en")
    airports.add_argument("--limit", type=int, default=8)
    card = commands.add_parser("airport", help="Show a published aerodrome card.")
    card.add_argument("code")
    features = commands.add_parser("features", help="Search a single public data release.")
    features.add_argument("query")
    features.add_argument("--source", required=True)
    version = features.add_mutually_exclusive_group()
    version.add_argument("--cycle")
    version.add_argument("--at", type=date.fromisoformat, help="UTC date in YYYY-MM-DD format.")
    features.add_argument("--kind", choices=("airport", "airway", "holding", "navaid", "waypoint"))
    features.add_argument("--limit", type=int, default=20)
    compare = commands.add_parser(
        "compare-airway", help="Compare an AIP airway between AIRAC cycles."
    )
    compare.add_argument("airway")
    compare.add_argument("from_cycle")
    compare.add_argument("to_cycle")
    compare.add_argument("--limit", type=int, default=25)
    args = parser.parse_args()

    try:
        with AeroTabClient() as client:
            match args.command:
                case "catalog":
                    result = client.catalog()
                case "airport-search":
                    result = client.search_airports(args.query, lang=args.lang, limit=args.limit)
                case "airport":
                    result = client.airport(args.code)
                case "features":
                    result = client.search_features(
                        args.source,
                        args.query,
                        cycle=args.cycle,
                        at=args.at,
                        kind=args.kind,
                        limit=args.limit,
                    )
                case "compare-airway":
                    result = client.compare_airway(
                        args.airway, args.from_cycle, args.to_cycle, limit=args.limit
                    )
    except AeroTabError as error:
        print(
            json.dumps({"error": {"code": error.code, "message": str(error)}}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(result.model_dump_json(indent=2, by_alias=True))
    return 0
