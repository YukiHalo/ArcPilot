"""Local, revisioned board notes. No editor or network calls."""
import argparse
import hashlib
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import sys
import unicodedata

if __package__:
    from . import guide, manual, styles, simulation
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import guide
    import manual
    import styles
    import simulation


STAGES = ("intake", "research", "parts", "schematic", "pcb", "review", "simulate", "release", "bench")
# These are reported references. Their presence alone never verifies the design.
BOARD_PROOF = {"requirements", "selection", "sample"}
PAGE_PROOF = {"layout", "pinmap", "geometry", "visual", "drc", "stackup", "return", "bom"}
NEEDS = {
    "intake": (), "create": ("requirements",), "research": ("requirements",), "parts": ("requirements",),
    "schematic": ("requirements", "selection", "page", "baseline", "zone", "reference", "alignment"),
    "pcb": ("requirements", "selection", "page", "baseline", "pinmap", "stackup"),
    "review": ("page", "baseline", "pinmap", "geometry", "visual", "drc"),
    "simulate": ("requirements",),
    "release": ("page", "baseline", "pinmap", "geometry", "visual", "drc", "return", "bom", "sim"),
    "bench": ("sample",),
}
LAYOUT = ("zone", "reference", "alignment")
PAIRS = {"decision": "decisions", "constraint": "constraints",
         "protect": "protected", "evidence": "evidence", "issue": "issues"}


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


def latest(db, project, board, revision=None):
    row = db.execute("SELECT revision, payload FROM checkpoints WHERE project=? AND board=? "
                     "AND (? IS NULL OR revision=?) ORDER BY revision DESC LIMIT 1",
                     (project, board, revision, revision)).fetchone()
    if not row:
        return None
    s = json.loads(row[1])
    if (not isinstance(s, dict) or s.get("version") != 1 or
            (s.get("project"), s.get("board"), s.get("revision")) != (project, board, row[0])):
        raise ValueError("invalid checkpoint identity or schema")
    return s


def read_board(project, board, revision=None):
    path = database()
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            state = latest(db, text(project), text(board), revision)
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
        if (field == "goal" and s["goal"] and value != s["goal"]
                and "goal" not in changes.get("revise", [])):
            raise ValueError("changing the goal requires --revise goal")
        if field in ("page", "baseline") and value != s[field]:
            s["evidence"] = {k: v for k, v in s["evidence"].items() if k in BOARD_PROOF}
            s.update(dict.fromkeys(LAYOUT))
            if field == "page":
                s["baseline"] = None
        if field == "goal" and s[field] != value:
            s["evidence"].pop("sim", None)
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
    issues = s.setdefault("issues", {})
    closed = set()
    for name in changes.get("resolve", []):
        if text(name) not in issues:
            raise ValueError("unknown issue")
        closed.add(text(name))
        del issues[text(name)]
    # Changing a durable fact requires explicitly naming what it supersedes.
    revisions = set(changes.get("revise", []))
    if "goal" in changes:
        revisions.discard("goal")
    for arg, field in PAIRS.items():
        seen = set()
        for entry in changes.get(arg, []):
            key, _, value = entry.partition("=")
            key = object_key(key) if arg == "protect" else text(key)
            if (key in seen or (arg == "issue" and key in closed)
                    or (arg == "protect" and key in s[field] and s[field][key] != value)):
                raise ValueError(f"duplicate or conflicting {arg}: {key}")
            if (arg in ("decision", "constraint", "issue") and key in s[field]
                    and s[field][key] != value):
                ref = f"{arg}.{key}"
                if ref not in revisions:
                    raise ValueError(f"conflicting fact, confirm before --revise {ref}")
                revisions.remove(ref)
            if arg == "evidence" and key not in BOARD_PROOF | PAGE_PROOF:
                raise ValueError(f"unknown evidence type: {key}")
            seen.add(key)
            text(value)
            affects_sim = (arg in ("constraint", "decision") or
                           arg == "evidence" and key in {"requirements", "selection", "stackup", "bom", "pinmap"})
            if affects_sim and s[field].get(key) != value:
                s["evidence"].pop("sim", None)
            s[field][key] = value
    if "sim_report" in changes:
        s["evidence"]["sim"] = simulation.index(changes["sim_report"], s)
    if revisions:
        raise ValueError("revision does not match a changed fact")
    pins = set(s.get("pinned", []))
    pins.update(changes.get("pin_action", []))
    for action in changes.get("unpin_action", []):
        if action not in pins:
            raise ValueError("action was not pinned")
        pins.remove(action)
    if not pins <= guide.PATTERNS.keys():
        raise ValueError("invalid pinned action")
    s["pinned"] = sorted(pins)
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
    return transition(project, board, revision, lambda s: update(s, changes), index=True)


def unsettled(s):
    return (s.get("batch", {}).get("phase") in {"inflight", "correcting", "unknown"}
            or s.get("trial", {}).get("phase") == "pending")


def transition(project, board, revision, change, *, index=False):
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
        previous = s["stage"]
        change(s)
        s["revision"] += 1
        now = datetime.now(timezone.utc)
        s["saved_utc"] = now.isoformat()
        if index:
            # A broken handbook must stop planning, never erase a user's new facts.
            db.execute("SAVEPOINT handbook")
            try:
                s["manual"] = manual.refresh(db, now, previous != s["stage"],
                                             retry="manual_error" in s)
                s.pop("manual_error", None)
            except (ValueError, OSError) as exc:
                db.execute("ROLLBACK TO handbook")
                s.pop("manual", None)
                s["manual_error"] = str(exc)
            db.execute("RELEASE handbook")
        db.execute("INSERT INTO checkpoints VALUES (?,?,?,?)",
                   (project, board, s["revision"], serialize(s)))
        return s


def brief(s):
    # Always project from the full checkpoint. Unknown and future fields survive.
    result = s.copy()
    if len(s["done"]) > 3:
        result["done_count"] = len(s["done"])
        result["done"] = s["done"][-3:]
    if "rounds" in s.get("batch", {}):
        b = s["batch"].copy()
        b["attempts"] = len(b.pop("rounds"))
        b.pop("before")
        result["batch"] = b
    if result != s:
        result["history_revision"] = s["revision"]
    return result


def missing(s, needs):
    absent = [k for k in needs if not (s.get(k) or s["evidence"].get(k))]
    if "sim" in needs and "sim" not in absent and s["evidence"]["sim"]["open"]:
        absent.append("sim")
    return absent


# Only bare continuation requests. Never drop a new scope, constraint or negation.
RESUME = re.compile(
    r"(?:(?:ok|行|好(?:的)?|可以)[，,。！!\s]*)?(?:那就?)?"
    r"(?:继续(?:推进)?|接着做)吧?"
    r"(?:[，,。！!\s]*有什么需要我(?:决定|处理)(?:(?:或者|或)处理)?的吗)?"
    r"[。！!？?\s]*", re.I,
)


def task_sheet(s, task="", actions=(), **style):
    stage = s["stage"]
    task = task.strip()
    resume = not task or RESUME.fullmatch(task) is not None
    if resume:
        task = next(iter(s["todo"]), "")
        actions = set(actions) | set(s.get("pinned", []))
    active = set(actions) | guide.infer(task)
    if re.search(r"(?:^|[，,。！\s])(?:那就|开始)?画吧[。！!\s]*$", task):
        active.add("pcb" if stage == "pcb" else "schematic")
    if stage == "pcb" and {"parts", "schematic"} <= active:
        active.add("pcb")
    if ("review" in active and stage in {"schematic", "pcb"}
            and not active.intersection({"schematic", "pcb"})):
        active.add(stage)
    if unsettled(s):
        active.update(("recover", stage))
    if resume or not active:
        active.add(stage)
    report = guide.guide(task, active, **style)
    needs = dict.fromkeys(k for a in report["actions"] for k in NEEDS.get(a, ()))
    if {"review", "pcb"} <= active:
        needs["return"] = None
    absent = missing(s, needs)
    report.update(state=brief(s), task=task, missing=absent,
                  rules_source="references/rules.md", evidence_verified=False,
                  next="先补齐缺项，再核对本板规则。" if absent
                  else "核对记录与当前工程，证据索引仅供定位。")
    if resume and not task:
        absent.append("todo")
        report["next"] = "未登记待办，先核对当前工程和交接目标，不能自行猜测下一步。"
    if s.get("batch", {}).get("phase") in (
            "drift", "limit", "no_progress", "partial", "applied_pending", "plan_changed"):
        report["next"] = "核对上次差异、未完成项和手调记录，重新读取现场后再规划。"
    if s.get("manual_error"):
        report["next"] = "手册索引未通过核对，保留本次记录，修复后重新登记。"
    if unsettled(s):
        report["next"] = "上一批结果不明，先按批次编号独立对账，禁止重放。"
    return report


def identify(p):
    p.add_argument("--project", required=True)
    p.add_argument("--board", required=True)


def _snapshot(path):
    raw = Path(path).read_bytes()
    if not raw.strip():
        raise argparse.ArgumentTypeError("empty snapshot")
    return hashlib.sha256(raw).hexdigest()


def baseline_options(parser, *, required=False):
    choice = parser.add_mutually_exclusive_group(required=required)
    choice.add_argument("--baseline", default=argparse.SUPPRESS)
    choice.add_argument("--snapshot", dest="baseline", type=_snapshot, metavar="FILE",
                        default=argparse.SUPPRESS, help="hash a fresh document readback")


def register(sub):
    p = sub.add_parser("checkpoint", help="append a local board checkpoint",
                       argument_default=argparse.SUPPRESS)
    identify(p)
    p.add_argument("--rev", type=int, required=True, help="current revision, 0 for a new board")
    p.add_argument("--stage", choices=STAGES)
    p.add_argument("--sim-report", type=Path, help="index a matching simulation report")
    baseline_options(p)
    for key in ("goal", "page", *LAYOUT):
        p.add_argument("--" + key)
    for key in PAIRS:
        p.add_argument("--" + key, action="append", metavar="KEY=TEXT")
    for key in ("pin-action", "unpin-action"):
        p.add_argument("--" + key, choices=tuple(guide.PATTERNS), action="append")
    for key in ("todo", "done", "unprotect", "resolve", "revise"):
        p.add_argument("--" + key, action="append")
    p = sub.add_parser("history", help="read an exact checkpoint without restoring it")
    identify(p)
    p.add_argument("--rev", type=int, required=True)
    p = sub.add_parser("manual", help="read a local handbook candidate or archived source")
    identify(p)
    p.add_argument("--rev", type=int)
    p.add_argument("--source", choices=("cases.md", "rules.md", "cli-validation.md", "operations.md", "simulation.md", "SKILL.md"))
    p.add_argument("--action", choices=tuple(guide.PATTERNS))
    p = sub.add_parser("next", help="restore a board and get its task sheet")
    identify(p)
    p.add_argument("--brief", action="store_true", help="merge reviewed cases by operation")
    p.add_argument("task", nargs="?", default="")
    p.add_argument("--action", choices=tuple(guide.PATTERNS), action="append", default=[])
    p.add_argument("--board-style", type=Path)
    p.add_argument("--style", type=Path)


def run(args):
    if args.command == "checkpoint":
        fields = {k: v for k, v in vars(args).items()
                  if k not in ("command", "project", "board", "rev")}
        s = save(args.project, args.board, args.rev, fields)
        if "stage" in fields or "pin_action" in fields:
            try:
                if not s.get("manual_error"):
                    return task_sheet(s)
            except (ValueError, OSError) as exc:
                return {"state": brief(s), "guide_error": str(exc), "can_write": False}
        return {"state": brief(s), "can_write": False}
    if args.command in ("history", "manual"):
        state = read_board(args.project, args.board, args.rev)
        if args.command == "history":
            return {"state": state, "historical": True, "can_write": False}
        if "manual" not in state:
            raise ValueError("no handbook archived at this revision")
        key = state["manual"]["version"]
        with closing(sqlite3.connect(database().resolve().as_uri() + "?mode=ro", uri=True)) as db:
            view = manual.view(db, key, args.action or state["stage"], args.source)
        return dict(view, version=key, candidate=True, can_write=False)
    report = task_sheet(read_board(args.project, args.board), args.task, args.action,
                        board_style=args.board_style, style=args.style)
    return guide.operations.shorten(report) if args.brief else report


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
