"""Local handbook candidates. A short index can never replace the live guide."""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from . import guide
else:
    import guide


def sources():
    files = {"rules.md": (guide.REFS / "rules.md").read_text("utf8")}
    files["cases.md"] = guide.cases.BOOK.read_text("utf8")
    files["cli-validation.md"] = guide.cases.CHECKS.read_text("utf8")
    files["operations.md"] = guide.operations.BOOK.read_text("utf8")
    files["simulation.md"] = (guide.REFS / "simulation.md").read_text("utf8")
    files["SKILL.md"] = Path(__file__).with_name("SKILL.md").read_text("utf8")
    for name in ("guide.py", "cases.py", "manual.py", "operations.py"):
        files[name] = Path(__file__).with_name(name).read_text("utf8")
    return files


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def version(files):
    return hashlib.sha256(encode(files).encode()).hexdigest()


def triggers(files, now, previous=None):
    reasons = []
    active = [v for k, v in files.items()
              if k.endswith(".md") and k not in {"cases.md", "cli-validation.md"}]
    if sum(len(v.splitlines()) for v in active) > 1500:
        reasons.append("lines")
    if sum(len(v.encode()) for v in active) > 160_000:
        reasons.append("bytes")
    if previous and now - previous > timedelta(days=30):
        reasons.append("age")
    return reasons


def compile_index():
    records = guide.cases.load()
    index = {str(p["id"]): {**p, "tags": records[p["id"]]["tags"],
                            "silent": records[p["id"]]["silent"]}
             for p in guide.cases.pointers(records, sorted(records))}
    actions = {k: dict(rules=guide.rules_for({k}), cases=guide.REQUIRED[k])
               for k in guide.PATTERNS}
    return json.loads(encode(dict(index=index, actions=actions, topics=guide.cases.TOPICS,
                                  operations=guide.operations.compile_rows(records))))


def lookup(candidate, actions, task=""):
    rules, ids = {}, set()
    for action in actions:
        group = candidate["actions"][action]
        rules.update(group["rules"])
        ids.update(group["cases"])
    if set(actions) - {"research", "intake"}:
        for patterns, extra in candidate["topics"]:
            if all(re.search(p, task, re.I) for p in patterns):
                ids.update(extra)
    return dict(rules=rules, required_cases=[candidate["index"][str(i)] for i in sorted(ids)])


def validate(candidate):
    # Check the decoded representation, including negative triggers.
    records = guide.cases.load()
    expected = {str(p["id"]): p for p in guide.cases.pointers(records, sorted(records))}
    if set(candidate["index"]) != set(expected) or any(
        any(candidate["index"][key].get(k) != v for k, v in p.items())
        for key, p in expected.items()
    ):
        raise ValueError("handbook references changed")
    if candidate["operations"] != guide.operations.compile_rows(records):
        raise ValueError("operation guide mismatch")
    for action in guide.PATTERNS:
        entry = lookup(candidate, [action])
        if (entry["rules"] != guide.rules_for({action}) or
                [p["id"] for p in entry["required_cases"]] != sorted(guide.REQUIRED[action])):
            raise ValueError("handbook action mismatch")
    if encode(candidate["topics"]) != encode(guide.cases.TOPICS):
        raise ValueError("handbook trigger mismatch")
    for task in ("网标文字被挡", "网标", "地孔未连通", "画原理图", "只查价格，先不动画板"):
        actions = guide.infer(task)
        entry = lookup(candidate, actions, task)
        ids = {n for a in actions for n in guide.REQUIRED[a]}
        if actions - {"research", "intake"}:
            ids.update(guide.cases.related(task))
        if [p["id"] for p in entry["required_cases"]] != sorted(ids):
            raise ValueError("handbook example mismatch")


def refresh(db, now, stage_changed, *, retry=False):
    db.execute("CREATE TABLE IF NOT EXISTS manuals (version TEXT PRIMARY KEY, "
               "source TEXT, candidate TEXT, built TEXT)")
    files = sources()
    key = version(files)
    row = db.execute("SELECT built, candidate FROM manuals WHERE version=?", (key,)).fetchone()
    reasons = triggers(files, now, datetime.fromisoformat(row[0]) if row else None)
    if not row:
        reasons.append("new")
    if stage_changed:
        reasons.append("stage")
    if retry or not row or stage_changed or "age" in reasons:
        db.execute("INSERT OR IGNORE INTO manuals VALUES (?,?,NULL,NULL)", (key, encode(files)))
        candidate = compile_index()
        validate(candidate)
        if files != sources():
            raise ValueError("handbook changed during indexing")
        db.execute("UPDATE manuals SET candidate=?, built=? WHERE version=?",
                   (encode(candidate), now.isoformat(), key))
    else:
        candidate = json.loads(row[1])
    if candidate.get("operations", {}).get("review"):
        reasons.append("guide --review")
    return dict(version=key, review=reasons)


def view(db, key, action, source=None):
    row = db.execute("SELECT source, candidate FROM manuals WHERE version=?", (key,)).fetchone()
    if not row or version(json.loads(row[0])) != key:
        raise ValueError("missing or damaged handbook archive")
    if source:
        sources_at_revision = json.loads(row[0])
        if source not in sources_at_revision:
            raise ValueError("source unavailable at this revision")
        return {"source": sources_at_revision[source]}
    if key != version(sources()):
        raise ValueError("handbook changed, refresh at the next checkpoint")
    candidate = json.loads(row[1])
    if candidate != compile_index():
        raise ValueError("damaged candidate, use the live guide")
    view = lookup(candidate, [action])
    compact = guide.operations.condense(view.pop("required_cases"), candidate["operations"])
    return dict(view, **compact)
