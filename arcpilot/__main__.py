"""ArcPilot command line interface."""
import argparse
import sqlite3
import json
from decimal import InvalidOperation
from pathlib import Path

# Also support "python -I /path/to/arcpilot" from a project without pip.
if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arcpilot import guide, handoff, planning, styles, cases, operations
from arcpilot.bend import plan, svg
from arcpilot.bridge import doctor


def start(task, probe):
    records = cases.load()
    book = operations.compile_rows(records)
    lines = guide.rules_for(set(guide.PATTERNS))
    required = {"BOARD", "GOAL", "COST", "BASE", "BUILD", "BENCH", "SIM", "SIM-PLAN"}
    for names in planning.MANDATORY.values():
        required.update(names.split())
    missing = sorted(required - lines.keys())
    if not (guide.REFS / "simulation.md").is_file():
        missing.append("references/simulation.md")
    ready = bool(records) and not missing and not book["review"]
    out = dict(ready=ready, can_write=False, cases=len(records), operations=len(book["rows"]),
               missing=missing, review=book["review"],
               next="先听需求。已有工程用 next 核对项目、板和待办。")
    if task:
        report = operations.shorten(guide.guide(task))
        out.update(actions=report["actions"], rules=report["rules"])
        if not report["actions"]:
            out["missing"].append("todo")
            out["next"] = "没有明确动作。用 next 和实际工程、板标识取回待办，不能猜测。"
    if probe:
        out["eda"] = doctor()
    return out


def main():
    parser = argparse.ArgumentParser(prog="arcpilot")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="check editor connection without opening a board")
    first = sub.add_parser("start", help="只读检查手册，可选任务和 EDA 连接")
    first.add_argument("--eda", action="store_true")
    first.add_argument("task", nargs="?", default="")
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
        if args.command == "start":
            report = start(args.task, args.eda)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["ready"] else 1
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
