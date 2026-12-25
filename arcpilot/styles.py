"""Portable visual preferences. Never read project files or invoke the editor."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


# The agent receives fixed instructions, never text supplied by the sender.
OPTIONS = {
    "turns": {
        "arc": "并排转弯优先用相切的同心圆弧。",
        "45": "转弯优先用 45° 斜切。",
    },
    "parallel": {
        "group": "同向线优先等距并行，靠近分支再分开。",
        "direct": "优先各走短路径，允许提前分开。",
    },
    "pad_entry": {
        "center_or_corner": "优先从焊盘边中点垂直进出，斜入时对准角部。",
        "center": "优先从焊盘边中点垂直进出。",
    },
    "vias": {
        "aligned": "成组过孔尽量对齐、居中。",
        "local": "过孔优先就近放置。",
    },
    "edge_vias": {
        "even": "已有板边地孔沿轮廓尽量均布。",
        "local": "板边地孔优先靠近各自的回流位置。",
    },
    "power": {
        "rounded": "电源铜皮优先圆润、饱满地衔接，避免尖角。",
        "chamfer": "电源铜皮优先斜切收边。",
    },
    "silk": {
        "outline": "空间允许时保留完整的封装外框。",
        "minimal": "简化封装外框，保留必要标识和方向。",
    },
}


def local_path():
    home = os.environ.get("ARCPILOT_HOME") or Path.home() / ".arcpilot"
    return Path(home) / "style.json"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate style key")
        result[key] = value
    return result


def load(path):
    with path.open("rb") as source:
        raw = source.read(8193)
    if len(raw) > 8192:
        raise ValueError("style file exceeds 8 KiB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid UTF-8 style JSON") from exc
    if (not isinstance(data, dict) or set(data) != {"version", "preferences"}
            or type(data["version"]) is not int or data["version"] != 1):
        raise ValueError("expected version 1 and preferences only")
    prefs = data["preferences"]
    if not isinstance(prefs, dict) or not prefs:
        raise ValueError("expected at least one preference")
    for key, value in prefs.items():
        if key not in OPTIONS or not isinstance(value, str) or value not in OPTIONS[key]:
            raise ValueError("unsupported preference or value, see style options")
    return prefs


def select(prefs, only):
    if only and set(only) - prefs.keys():
        raise ValueError("requested preference is missing")
    return {k: prefs[k] for k in OPTIONS if k in prefs and (not only or k in only)}


def encode(prefs):
    return json.dumps({"version": 1, "preferences": prefs}, indent=2) + "\n"


def save_local(path, prefs):
    if not prefs:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
    try:
        tmp.write_bytes(encode(prefs).encode("ascii"))
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def register(sub):
    group = sub.add_parser("style", help="personal PCB aesthetics, offline")
    commands = group.add_subparsers(dest="action", required=True)
    commands.add_parser("options", help="list supported preferences")
    commands.add_parser("show", help="read personal preferences for this agent")
    for name, help_text in (
        ("preview", "try a file for this task without saving"),
        ("apply", "merge selected preferences into your local style"),
        ("export", "share selected preferences in a new file"),
        ("reset", "forget selected preferences or reset all"),
    ):
        cmd = commands.add_parser(name, help=help_text)
        if name != "reset":
            cmd.add_argument("file", type=Path)
        cmd.add_argument("--only", nargs="+", choices=tuple(OPTIONS))
        if name == "preview":
            cmd.add_argument("--svg", type=Path, help="illustrate selected file preferences only")


def describe(prefs):
    return {
        "preferences": select(prefs, None),
        "guidance": [OPTIONS[k][prefs[k]] for k in OPTIONS if k in prefs],
        "priority": "仅供审美参考。遵守电气、制造、结构约束及用户锁定范围。",
    }


def resolve(board_style=None, style=None):
    """Read explicit overlays, keeping provenance and paths separate."""
    merged, sources = {}, {}
    for label, path in (("personal", local_path()), ("board", board_style), ("task", style)):
        if path is None:
            continue
        try:
            fields = load(path)
        except FileNotFoundError:
            if label == "personal":
                continue
            raise
        merged.update(fields)
        sources.update(dict.fromkeys(fields, label))
    return {**describe(merged), "sources": sources}


def run(args):
    if args.action == "options":
        return OPTIONS
    path = local_path()
    try:
        current = load(path)
    except FileNotFoundError:
        current = {}
    if args.action == "export":
        prefs = select(current, args.only)
        if not prefs:
            raise ValueError("no personal preferences to export")
        if args.file.resolve() == path.resolve():
            raise ValueError("choose a separate export file")
        with args.file.open("x", encoding="ascii", newline="\n") as out:
            out.write(encode(prefs))
        return {"exported": list(prefs)}

    prefs = current.copy()
    if args.action in ("preview", "apply"):
        incoming = select(load(args.file), args.only)
        prefs.update(incoming)
    elif args.action == "reset":
        for key in select(current, args.only):
            del prefs[key]

    result = describe(prefs)
    if args.action != "show":
        result["changes"] = {
            k: {"from": current.get(k), "to": prefs.get(k)}
            for k in OPTIONS if current.get(k) != prefs.get(k)
        }
    if args.action == "preview" and args.svg:
        from .style_card import render
        if args.svg.suffix.lower() != ".svg":
            raise ValueError("expected a .svg file")
        with args.svg.open("x", encoding="utf-8", newline="\n") as out:
            out.write(render(incoming))
    if args.action in ("apply", "reset") and prefs != current:
        save_local(path, prefs)
    return result
