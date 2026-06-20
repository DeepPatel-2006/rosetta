"""A small command-line tool for trying Rosetta by hand.

Examples:
    rosetta actions
    rosetta sites
    rosetta capabilities books_toscrape
    rosetta execute books_toscrape search --params '{"query": "dune"}'
    rosetta discover https://quotes.toscrape.com
"""
from __future__ import annotations

import argparse
import json
import sys

from .service import RosettaService


def main(argv=None):
    parser = argparse.ArgumentParser(prog="rosetta", description="Rosetta web-action layer")
    parser.add_argument("--profiles-dir", default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("actions", help="list the standard actions")
    sub.add_parser("sites", help="list known site profiles")

    cap = sub.add_parser("capabilities", help="list a site's supported actions")
    cap.add_argument("site")

    run = sub.add_parser("execute", help="run an action on a site")
    run.add_argument("site")
    run.add_argument("action")
    run.add_argument("--params", default="{}", help="JSON object of action inputs")

    batch = sub.add_parser("batch", help="run an action over many inputs (one browser)")
    batch.add_argument("site")
    batch.add_argument("action")
    batch.add_argument("--params", required=True, help="JSON array of input objects")

    disc = sub.add_parser("discover", help="profile a site from a URL (needs browser + AI)")
    disc.add_argument("url")

    args = parser.parse_args(argv)

    # Only execute/batch/discover need a browser.
    use_browser = args.cmd in ("execute", "batch", "discover")
    service_args = {"use_browser": use_browser}
    if args.profiles_dir:
        service_args["profiles_dir"] = args.profiles_dir
    service = RosettaService(**service_args)

    try:
        if args.cmd == "actions":
            short = []
            for action in service.list_actions():
                short.append({"name": action["name"], "description": action["description"]})
            emit(short)

        elif args.cmd == "sites":
            emit(service.known_sites())

        elif args.cmd == "capabilities":
            emit(service.list_capabilities(args.site))

        elif args.cmd == "execute":
            params = parse_json(args.params)
            if params is None:
                return 2
            result = service.execute(args.site, args.action, params)
            emit(result)
            return 0 if result.get("ok") else 1

        elif args.cmd == "batch":
            params_list = parse_json(args.params)
            if params_list is None:
                return 2
            results = service.execute_batch(args.site, args.action, params_list)
            emit(results)
            for result in results:
                if not result.get("ok"):
                    return 1
            return 0

        elif args.cmd == "discover":
            emit(service.discover(args.url))
    finally:
        service.close()

    return 0


def parse_json(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        print("--params is not valid JSON: " + str(error), file=sys.stderr)
        return None


def emit(obj):
    # Print as UTF-8 so page text with accents doesn't crash on Windows.
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    print(json.dumps(obj, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    raise SystemExit(main())
