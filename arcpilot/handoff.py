"""Local, revisioned board notes. No editor or network calls."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

if __package__:
    from . import guide, styles
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import guide
    import styles


STAGES = ("intake", "research", "parts", "schematic", "pcb", "review", "release", "bench")
# These are reported references. Their presence alone never verifies the design.
BOARD_PROOF = {"requirements", "selection", "sample"}
PAGE_PROOF = {"layout", "pinmap", "geometry", "visual", "drc", "stackup", "return", "bom"}
NEEDS = {
    "intake": (), "research": ("requirements",), "parts": ("requirements",),
    "schematic": ("requirements", "selection", "page", "baseline", "zone", "reference", "alignment"),
    "pcb": ("requirements", "selection", "page", "baseline", "pinmap", "stackup"),
    "review": ("page", "baseline", "pinmap", "geometry", "visual", "drc"),
    "release": ("page", "baseline", "pinmap", "geometry", "visual", "drc", "return", "bom"),
    "bench": ("sample",),
}
LAYOUT = ("zone", "reference", "alignment")
PAIRS = {"decision": "decisions", "constraint": "constraints",
         "protect": "protected", "evidence": "evidence"}


def text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 2048 or "\x00" in value:
        raise ValueError("expected non-empty text up to 2048 characters")
    return value.strip()


def object_key(raw):
    key = unicodedata.normalize("NFKC", text(raw)).upper()
    if not re.fullmatch(r"[\w.-]{1,128}", key):
        raise ValueError("expected one object identifier")
    return key


def database():
    return styles.local_path().parent / "boards.sqlite3"


def latest(db, project, board):
    row = db.execute("SELECT revision, payload FROM checkpoints WHERE project=? AND board=? "
                     "ORDER BY revision DESC LIMIT 1", (project, board)).fetchone()
    if not row:
        return None
    s = json.loads(row[1])
    if (not isinstance(s, dict) or s.get("version") != 1 or
            (s.get("project"), s.get("board"), s.get("revision")) != (project, board, row[0])):
        raise ValueError("invalid checkpoint identity or schema")
    return s


def read_board(project, board):
    path = database()
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            state = latest(db, text(project), text(board))
            if state:
                return state
    raise ValueError("no checkpoint for this project and board, check identifiers first")


def update(s, changes):
    if changes.get("stage") and changes["stage"] not in STAGES:
        raise ValueError("unknown stage")
    for field in ("goal", "stage", "page", "baseline", *LAYOUT):
        if field not in changes:
            continue
        value = text(changes[field])
        if field in ("page", "baseline") and value != s[field]:
            s["evidence"] = {k: v for k, v in s["evidence"].items() if k in BOARD_PROOF}
            s.update(dict.fromkeys(LAYOUT))
            if field == "page":
                s["baseline"] = None
        s[field] = value
    if not s["goal"] or not s["stage"]:
        raise ValueError("first checkpoint requires --goal and --stage")
    if s["baseline"] and not s["page"]:
        raise ValueError("baseline requires a page or document")
    for entry in changes.get("unprotect", []):
        key = object_key(entry)
        if key not in s["protected"]:
            raise ValueError("unknown protected object")
        del s["protected"][key]
    for arg, field in PAIRS.items():
        seen = set()
        for entry in changes.get(arg, []):
            key, _, value = entry.partition("=")
            key = object_key(key) if arg == "protect" else text(key)
            if key in seen or (arg == "protect" and key in s[field] and s[field][key] != value):
                raise ValueError(f"duplicate or conflicting {arg}: {key}")
            if arg == "evidence" and key not in BOARD_PROOF | PAGE_PROOF:
                raise ValueError(f"unknown evidence type: {key}")
            seen.add(key)
            s[field][key] = text(value)
    if (any(s[k] for k in LAYOUT) or s["evidence"].keys() & PAGE_PROOF) and not s["baseline"]:
        raise ValueError("page-specific data requires --page and --baseline")
    for item in changes.get("done", []):
        item = text(item)
        if item not in s["todo"]:
            raise ValueError("unknown pending task")
        s["todo"].remove(item)
        s["done"].append(item)
    for item in changes.get("todo", []):
        item = text(item)
        if item not in s["todo"]:
            s["todo"].append(item)


def serialize(state):
    return json.dumps(state, ensure_ascii=False, sort_keys=True)


def save(project, board, revision, changes):
    if not changes:
        raise ValueError("no changes supplied")
    return transition(project, board, revision, lambda s: update(s, changes))


def unsettled(s):
    return s.get("batch", {}).get("phase") in {"inflight", "correcting", "unknown"}


def transition(project, board, revision, change):
    project, board = text(project), text(board)
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS checkpoints (project TEXT, board TEXT, "
                   "revision INTEGER, payload TEXT NOT NULL, PRIMARY KEY(project, board, revision))")
        s = latest(db, project, board) or dict(
            version=1, project=project, board=board, revision=0, stage=None, goal=None,
            page=None, baseline=None, decisions={}, constraints={}, protected={},
            todo=[], done=[], evidence={}, **dict.fromkeys(LAYOUT))
        if revision != s["revision"]:
            raise ValueError("stale revision, run next before updating")
        change(s)
        s["revision"] += 1
        s["saved_utc"] = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO checkpoints VALUES (?,?,?,?)",
                   (project, board, s["revision"], serialize(s)))
        return s


def missing(s, needs):
    return [k for k in needs if not (s.get(k) or s["evidence"].get(k))]


def task_sheet(s, task="", actions=(), **style):
    stage = s["stage"]
    task = task.strip()
    resume = task.rstrip("。！!") in ("", "继续", "接着做")
    if resume:
        task = next(iter(s["todo"]), "")
    active = set(actions) | guide.infer(task)
    if re.search(r"(?:^|[，,。！\s])(?:那就|开始)?画吧[。！!\s]*$", task):
        active.add("pcb" if stage == "pcb" else "schematic")
    if stage == "pcb" and {"parts", "schematic"} <= active:
        active.add("pcb")
    if unsettled(s):
        active.update(("recover", stage))
    if resume or not active:
        active.add(stage)
    report = guide.guide(task, active, **style)
    needs = dict.fromkeys(k for a in report["actions"] for k in NEEDS.get(a, ()))
    absent = missing(s, needs)
    report.update(state=s, task=task, missing=absent,
                  rules_source="references/rules.md", evidence_verified=False,
                  next="先补齐缺项，再核对本板规则。" if absent
                  else "核对记录与当前工程，证据索引仅供定位。")
    if unsettled(s):
        report["next"] = "上一批结果不明，先按批次编号独立对账，禁止重放。"
    return report


def identify(p):
    p.add_argument("--project", required=True)
    p.add_argument("--board", required=True)


def register(sub):
    p = sub.add_parser("checkpoint", help="append a local board checkpoint",
                       argument_default=argparse.SUPPRESS)
    identify(p)
    p.add_argument("--rev", type=int, required=True, help="current revision, 0 for a new board")
    p.add_argument("--stage", choices=STAGES)
    for key in ("goal", "page", "baseline", *LAYOUT):
        p.add_argument("--" + key)
    for key in PAIRS:
        p.add_argument("--" + key, action="append", metavar="KEY=TEXT")
    for key in ("todo", "done", "unprotect"):
        p.add_argument("--" + key, action="append")
    p = sub.add_parser("next", help="restore a board and get its task sheet")
    identify(p)
    p.add_argument("task", nargs="?", default="")
    p.add_argument("--action", choices=tuple(guide.PATTERNS), action="append", default=[])
    p.add_argument("--board-style", type=Path)
    p.add_argument("--style", type=Path)


def run(args):
    if args.command == "checkpoint":
        fields = {k: v for k, v in vars(args).items()
                  if k not in ("command", "project", "board", "rev")}
        return {"state": save(args.project, args.board, args.rev, fields), "can_write": False}
    return task_sheet(read_board(args.project, args.board), args.task, args.action,
                      board_style=args.board_style, style=args.style)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    import planning
    sub = parser.add_subparsers(dest="command", required=True)
    register(sub)
    planning.register(sub)
    try:
        args = parser.parse_args()
        result = planning.run(args) if args.command == "plan" else run(args)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if result.get("blocked"):
            raise SystemExit(1)
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))
