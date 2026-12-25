"""ArcPilot command line interface."""
import argparse
import sqlite3
import json
from decimal import InvalidOperation
from pathlib import Path

from . import guide, handoff, planning, styles
from .bend import plan, svg
from .bridge import doctor


def main():
    parser = argparse.ArgumentParser(prog="arcpilot")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check editor connection without opening a board")
    bend = sub.add_parser("bend", help="plan concentric quarter turns offline")
    bend.add_argument("--count", type=int, default=5)
    for name, default in (("width", "0.15"), ("gap", "0.15"),
                          ("radius", "0.6"), ("channel", "1.5")):
        bend.add_argument("--" + name, default=default, metavar="MM")
    bend.add_argument("--svg", type=Path, help="create a new SVG preview")
    guide.register(sub.add_parser("guide", help="read task-specific design checks"))
    styles.register(sub)
    handoff.register(sub)
    planning.register(sub)
    args = parser.parse_args()
    if args.command == "doctor":
        result = doctor()
        print(json.dumps(result))
        return 0 if result["ready"] else 1

    try:
        if args.command == "guide":
            guide.show(args)
            return 0
        if args.command == "plan":
            result = planning.run(args)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 1 if result["blocked"] else 0
        if args.command in ("style", "checkpoint", "next", "history", "manual"):
            result = (styles if args.command == "style" else handoff).run(args)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        result = plan(args.count, args.width, args.gap, args.radius, args.channel)
        if args.svg:
            with args.svg.open("x", encoding="utf-8", newline="\n") as output:
                output.write(svg(result))
    except (ValueError, InvalidOperation, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
