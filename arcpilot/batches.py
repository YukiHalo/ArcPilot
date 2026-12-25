"""Bounded offline batches. The adapter supplies a settled, independent page read."""
from copy import deepcopy
import hashlib
from uuid import uuid4

from . import handoff, planning


def snapshot(values):
    if not isinstance(values, dict) or not values or not all(
        isinstance(k, str) and k == handoff.object_key(k) and isinstance(v, str)
        for k, v in values.items()
    ):
        raise ValueError("expected complete object map with canonical keys")
    return values.copy()


def digest(values):
    return hashlib.sha256(handoff.serialize(snapshot(values)).encode("utf8")).hexdigest()


def observe(adapter, scope):
    # None also represents a request that might still finish later.
    try:
        return snapshot(adapter.read(*scope))
    except (OSError, ValueError):
        return None


def record(s, b, phase):
    b["phase"] = phase
    if phase not in ("inflight", "correcting", "verified"):
        b["local_case"] = dict(trigger=b["request"]["op"], result=phase,
                               revision=s["revision"] + 1, review_required=True)

    def change(current):
        current["batch"] = b
    return handoff.transition(s["project"], s["board"], s["revision"], change)


def classify(b, actual):
    last = b["rounds"][-1]
    if actual is None:
        return "unknown"
    last["after"] = digest(actual)
    before, allowed = b["before"], last["patch"]
    expected = {**before, **b["desired"]}
    # A fixed target may not regress, even to its original value.
    if actual.keys() != before.keys() or any(
        v != expected[k] and (k not in allowed or v != before[k])
        for k, v in actual.items()
    ):
        last["unexpected"] = actual
        return "drift"
    b["remaining"] = [k for k, v in b["desired"].items() if actual[k] != v]
    if not b["remaining"]:
        return "applied_pending" if last.get("interrupted") else "verified"
    if actual == before:
        return "not_written"
    return "partial"


def run(project, board, plan_id, desired, adapter, *, limit=3, **spec):
    """Run an exact offline diff only. A plan never grants editor permissions."""
    if type(limit) is not int or not 1 <= limit <= 3:
        raise ValueError("expected 1 to 3 rounds")
    s = handoff.read_board(project, board)
    initial = s
    plan = planning.build(initial, expect=handoff.text(plan_id), **spec)
    desired = snapshot(desired)
    req = plan["request"]
    if plan["blocked"] or sorted(desired) != req["targets"]:
        raise ValueError("blocked plan or target mismatch")
    scope = (s["project"], s["board"], req["page"])
    before = observe(adapter, scope)
    if before is None or digest(before) != req["baseline"] or not desired.keys() <= before.keys():
        raise ValueError("snapshot missing or changed")
    pending = [k for k in desired if desired[k] != before[k]]
    if not pending:
        raise ValueError("no changes required")
    b = dict(id=uuid4().hex, request=req, plan_id=plan_id, rule_version=plan["rule_version"],
             before=before, desired=desired, remaining=pending, rounds=[], limit=limit,
             recheck=plan["recheck"], offline=True)
    actual = before
    for n in range(1, limit + 1):
        patch = {k: desired[k] for k in b["remaining"]}
        entry = dict(before=digest(actual), patch=patch)
        b["rounds"].append(entry)
        s = record(s, b, "inflight")
        fresh = observe(adapter, scope)
        if fresh is None:
            return record(s, b, "unknown")
        if fresh != actual:
            entry["unexpected"] = fresh
            return record(s, b, "drift")
        # Recheck applicable rules and style files against the original plan.
        if planning.build(initial, expect=plan_id, **spec)["blocked"]:
            return record(s, b, "plan_changed")
        if handoff.read_board(project, board)["revision"] != s["revision"]:
            raise ValueError("stale revision, reconcile the inflight batch")
        try:
            adapter.apply(*scope, entry["before"], patch.copy())
        except OSError:
            entry["interrupted"] = True
        actual = observe(adapter, scope)
        phase = classify(b, actual)
        if not entry.get("interrupted") and phase in ("partial", "not_written"):
            if len(b["remaining"]) >= len(patch):
                phase = "no_progress"
            elif n == limit:
                phase = "limit"
            else:
                s = record(s, b, "correcting")
                continue
        return record(s, b, phase)


def reconcile(project, board, batch_id, adapter):
    """Read only, including after a hard exit between two rounds."""
    s = handoff.read_board(project, board)
    b = deepcopy(s.get("batch", {}))
    if b.get("id") != batch_id or not handoff.unsettled(s):
        raise ValueError("no matching unsettled batch")
    b["rounds"][-1]["interrupted"] = True
    actual = observe(adapter, (project, board, b["request"]["page"]))
    return record(s, b, classify(b, actual))
