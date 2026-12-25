"""Audit raw PCB getDocumentSource() files offline. Never change a project."""
import argparse
import json
from collections import Counter
from pathlib import Path


def _pairs(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON key")
    return obj


def _invalid(value):
    raise ValueError("invalid number " + value)


def _read(path):
    rows, names = {}, {}
    board = None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        h, v = [json.loads(s, object_pairs_hook=_pairs, parse_constant=_invalid)
                for s in line.removesuffix("|").split("||", 1)]
        if not isinstance(h, dict) or not isinstance(v, dict):
            raise ValueError("expected header and record objects")
        kind, key = h.get("type"), h.get("id")
        if kind == "DOCHEAD":
            if board or v.get("docType") != "PCB":
                raise ValueError("expected one PCB document")
            board = v.get("uuid")
            if not isinstance(board, str) or not board.strip():
                raise ValueError("missing PCB UUID")
            continue
        if not board or not all(isinstance(x, str) and x for x in (kind, key)):
            raise ValueError("missing document header, type or id")
        if (kind, key) in rows:
            raise ValueError("duplicate record")
        rows[kind, key] = v
        if kind == "ATTR" and v.get("key") == "Designator":
            parent, name = v.get("parentId"), v.get("value")
            if (not isinstance(parent, str) or not isinstance(name, str)
                    or not name.strip() or parent in names):
                raise ValueError("invalid designator")
            names[parent] = name
    parts = {k for t, k in rows if t == "COMPONENT"}
    if not parts or names.keys() != parts or len(set(names.values())) != len(parts):
        raise ValueError("expected one unique designator per component")
    return board, rows, names


def _changes(a, b):
    _, old, refs = a
    _, new, current = b
    changes = {}
    for kind, key in sorted(old.keys() | new.keys()):
        left, right = old.get((kind, key)), new.get((kind, key))
        if left == right:
            continue
        tag = "add" if left is None else "remove" if right is None else "edit"
        v = right if right is not None else left
        row = dict(action=tag, type=kind, id=key)
        if kind in ("COMPONENT", "ATTR"):
            parent = key if kind == "COMPONENT" else v.get("parentId")
            row["ref"] = current.get(parent, refs.get(parent))
        if "netName" in v:
            row["net"] = v["netName"]
        if tag == "edit":
            keys = left.keys() | right.keys()
            row["fields"] = sorted(k for k in keys if k not in left or k not in right
                                   or left[k] != right[k])
            if kind == "COMPONENT":
                for label, src in (("before", left), ("after", right)):
                    row[label] = {k: src[k] for k in ("x", "y", "angle", "layerId", "locked") if k in src}
        changes[kind, key] = row
    return changes


def _signature(kind, body):
    # Flag a deleted route copied under another ID, including reversed lines.
    start = (body["startX"], body["startY"])
    end = (body["endX"], body["endY"])
    angle = body["angle"] if kind == "ARC" else 0
    if start > end:
        start, end, angle = end, start, -angle
    return kind, body.get("netName"), body["layerId"], start, end, angle


def audit(before, manual, finish=None):
    first, hand = _read(before), _read(manual)
    last = _read(finish) if finish is not None else None
    if first[0] != hand[0] or (last and last[0] != first[0]):
        raise ValueError("PCB UUID mismatch")
    delta = _changes(first, hand)
    out = dict(pcb=hand[0], manual=list(delta.values()))
    if last is None:
        return out
    work = _changes(hand, last)
    removed = {_signature(k[0], first[1][k]) for k, row in delta.items()
               if row["action"] == "remove" and k[0] in ("LINE", "ARC")}
    review = []
    for k, row in work.items():
        kind = k[0]
        if k in delta:
            reason = "manual object touched"
        elif row["action"] != "add":
            reason = "existing object changed"
        elif kind in ("LINE", "ARC") and _signature(kind, last[1][k]) in removed:
            reason = "removed geometry repeated"
        elif kind not in ("LINE", "ARC", "VIA", "POUR", "FILL", "STRING", "TEARDROP"):
            reason = "other addition"
        elif last[1][k].get("locked"):
            reason = "new editor lock"
        else:
            continue
        review.append(dict(row, reason=reason))
    out.update(added=dict(Counter(k[0] for k, v in work.items() if v["action"] == "add")),
               review=review)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="交接前的原始 PCB 单页源码，勿传规范化基线")
    parser.add_argument("manual", type=Path, help="手调交回时的原始单页")
    parser.add_argument("finish", type=Path, nargs="?", help="完工重开后的原始单页，有待核项时退出码为 1")
    args = parser.parse_args()
    try:
        data = audit(args.before, args.manual, args.finish)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 1 if data.get("review") else 0


if __name__ == "__main__":
    raise SystemExit(main())
