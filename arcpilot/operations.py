"""Condense reviewed cases by operation. Never infer equivalence from keywords."""
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re

if __package__:
    from . import cases
else:
    import cases

BOOK = Path(__file__).with_name("references") / "operations.md"


def stamp(line, records, ids):
    data = json.dumps([line, [records[i] for i in ids]], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(data.encode()).hexdigest()[:24]


def compile_rows(records):
    rows, seen, review = [], set(), []
    for line in BOOK.read_text("utf8").splitlines():
        if not line.startswith("| ") or line.startswith("| 操作 |"):
            continue
        text, _, marker = line.partition(" <!-- ")
        name, check, refs = [s.strip() for s in text.strip("|").split("|")]
        ids = [int(i) for i in refs.split()]
        if (not ids or not name or not check or len(set(ids)) != len(ids)
                or seen.intersection(ids) or not set(ids) <= records.keys()):
            raise ValueError(f"invalid operation references: {name}")
        seen.update(ids)
        current = stamp(text, records, ids)
        if marker != current + " -->":
            review.append(dict(operation=name, cases=ids, expected=current))
        else:
            rows.append(dict(check=name + " · " + check, cases=ids))
    # New or edited evidence is visible immediately. No stale summary can mask it.
    for i in sorted(records.keys() - seen):
        review.append(dict(operation=None, cases=[i]))
    pending = {}
    for item in review:
        for i in item["cases"]:
            evidence = {k: v for k, v in records[i].items() if k not in ("id", "original")}
            pending[str(i)] = hashlib.sha256(json.dumps(evidence, sort_keys=True).encode()).hexdigest()
    return dict(rows=rows, review=review, pending=pending)


def audit(records):
    book = compile_rows(records)
    for item in book["review"]:
        # Suggest neighbours only. Even similar wording can invert an exception.
        matches = set()
        for i in item["cases"]:
            source = records[i]["summary"]
            for j, other in records.items():
                if j in item["cases"]:
                    continue
                ratio = SequenceMatcher(None, source, other["summary"]).ratio()
                if ratio >= .72:
                    matches.add(j)
        item["compare"] = sorted(matches)
    return dict(cases=len(records), operations=len(book["rows"]), review=book["review"],
                can_write=False)


def condense(pointers, book):
    pending = {p["id"]: p for p in pointers}
    checks = []
    for row in book["rows"]:
        ids = [n for n in row["cases"] if n in pending]
        if ids:
            checks.append(dict(check=row["check"], cases=ids))
            for n in ids:
                pending.pop(n)
    # Never fold different histories just because their first lines match.
    extra = {}
    fingerprints = book.get("pending", {})
    for n, p in pending.items():
        key = (p["summary"], fingerprints.get(str(n), n))
        extra.setdefault(key, []).append(n)
    checks.extend(dict(check=summary, cases=ids, review=True)
                  for (summary, _), ids in extra.items())
    status = {}
    for p in pointers:
        obs = p["cli_check"]
        key = ((obs["version"] or "") + " " + obs["status"]).strip()
        status.setdefault(key, []).append(p["id"])
    return dict(checks=checks, evidence=status, details="guide.py --case N")


def shorten(report):
    if "required_cases" not in report:
        return report
    records = cases.load()
    pointers = report["required_cases"]
    if pointers != cases.pointers(records, [p["id"] for p in pointers]):
        raise ValueError("case book changed, reload the guide")
    result = report.copy()
    result.pop("required_cases")
    result.update(condense(pointers, compile_rows(records)))
    return result
