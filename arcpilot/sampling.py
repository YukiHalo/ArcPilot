"""Controlled two-channel RC fixture. Only for an isolated, disposable offline project."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from . import handoff, planning
from .sample_check import check

SCRIPT = Path(__file__).with_name("sampling.js")


def design(group):
    if group not in ("A", "B"):
        raise ValueError("expected A or B")
    i, y = (1, 600) if group == "A" else (2, 370)
    src, out = "IN_" + group, "OUT_" + group
    parts, notes = [], []

    def part(ref, sku, x, pins, purpose, mirror=False):
        parts.append(dict(ref=ref, sku=sku, x=x, y=y, pins=pins, mirror=mirror))
        notes.append([x, y-57, purpose, 13, "#B9D4E8", False, 5])

    part(f"J{2*i-1}", "C158012", 205, [("1", src, 1), ("2", "GND", 1)], "采样输入", True)
    part(f"R{i}", "C25804", 455, [("1", src, -1), ("2", out, 1)], f"串联电阻 · 与 C{i} 设定截止频率")
    part(f"C{i}", "C14663", 705, [("1", out, -1), ("2", "GND", 1)], "滤波电容 · 旁路高频分量")
    part(f"J{2*i}", "C158012", 955, [("1", out, -1), ("2", "GND", -1)], "滤波输出")
    notes.extend([[125, y+68, "采样通道  " + group, 17, "#51D6C5", True, 2],
                  [1035, y+68, f"{src}   /   {out}", 12, "#9DBAD1", False, 8]])
    if group == "A":
        notes.extend([[95, 752, "双路采样   /   RC 低通滤波", 22, "#D9EDFF", True, 2],
                      [1065, 752, "ArcPilot    ·    D5", 16, "#8DAFD1", True, 8],
                      [95, 225, "10 kΩ   ×   100 nF       /       空载截止频率约 159 Hz       /       两路共地", 12,
                       "#A2BFD9", False, 2]])
    return dict(group=group, parts=parts, notes=notes, frame=[95, y+99, 970, 198])


def token(text):
    return hashlib.sha256(text.encode("utf8")).hexdigest()


def cli(*args):
    exe = os.getenv("EDA_CLI") or shutil.which("lceda-pro") or shutil.which("easyeda-pro")
    if not exe:
        raise ValueError("editor CLI unavailable")
    p = subprocess.run([exe, *args], capture_output=True, timeout=55)
    reply = json.loads(p.stdout.decode("utf-8-sig"))
    if p.returncode or reply.get("ok") is not True:
        raise ValueError(str(reply.get("error", "CLI error"))[:450])
    return reply["value"]


class Lab:
    def __init__(self, session, project, page):
        self.session, self.project, self.page = session, project, page

    def guard(self):
        sessions = cli("session", "list")
        if not any(s["sessionId"] == self.session and s["status"] == "alive"
                   and s["origin"] == "cli" and s["headless"] and s["mode"] == "OFFLINE"
                   for s in sessions):
            raise ValueError("isolated offline session required")

    def call(self, mode, **values):
        data = dict(values, mode=mode, project=self.project, page=self.page)
        code = "const request=" + json.dumps(data, ensure_ascii=False) + ";\n"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sampling.js"
            path.write_text(code + SCRIPT.read_text("utf8"), encoding="utf8", newline="\n")
            return cli("invoke", "--session", self.session, "--timeout", "40000",
                       "--code-file", str(path))

    def inspect(self, *, retry_read=False):
        # A save may finish during inspection. Discard the entire mixed observation.
        before = self.call("read")
        for _ in range(3):
            fresh = self.call("read")
            if fresh == before:
                break
            before = fresh
        else:
            raise ValueError("page has not settled")
        result = dict(objects=self.call("objects"), drc=self.call("drc"), net=self.call("net"))
        if result["net"]["projectId"] != self.project:
            raise ValueError("project mismatch")
        if self.call("read") != before:
            if retry_read:
                return self.inspect()
            raise ValueError("unstable page")
        return dict(result, baseline=token(before), source=before)


def preflight(s, page, group, source):
    if s["board"] != "Board1":
        raise ValueError("expected Board1")
    spec = design(group)
    refs = [p["ref"] for p in spec["parts"]]
    p = planning.build(s, op="draw", rev=s["revision"], page=page, baseline=token(source),
                       targets=refs, intent="双路采样原理图 · 通道 " + group)
    if s.get("trial", {}).get("phase") == "pending":
        raise ValueError("pending trial requires independent reconciliation")
    if p["blocked"]:
        raise ValueError(str(p["blocked"]))
    action = dict(plan=p["plan_id"], spec=spec, scripts=[
        token(path.read_text("utf8")) for path in (SCRIPT, Path(__file__), SCRIPT.with_name("sample_check.py"))
    ])
    return token(handoff.serialize(action)), spec


def execute(lab, board, group, expect=None):
    lab.guard()
    s = handoff.read_board(lab.project, board)
    source = lab.call("read")
    key, spec = preflight(s, lab.page, group, source)
    current = lab.call("objects")
    refs = {c["ref"] for c in current["objects"] if c["type"] == "part"}
    previous = set() if group == "A" else {p["ref"] for p in design("A")["parts"]}
    if refs != previous or len(current["objects"]) != 3*len(previous) or len(current["wires"]) != 2*len(previous):
        raise ValueError("unexpected initial population")
    if group == "A" and any(json.loads(line.split("||", 1)[0])["type"] not in
                            {"CANVAS", "COMPONENT", "ATTR"} for line in source.splitlines() if line):
        raise ValueError("expected blank sheet")
    if group == "B" and (s.get("trial", {}).get("after") != token(source) or
                         s["trial"]["group"] != "A" or s["trial"]["phase"] != "reviewed"):
        raise ValueError("verify channel A before continuing")
    if expect is None:
        return {"preview": key, "operation": spec, "can_write": False}
    if key != expect:
        raise ValueError("stale preview")
    trial = dict(group=group, phase="pending", before=token(source), key=key, operation=spec)
    def record(state):
        state["trial"] = trial
    pending = handoff.transition(lab.project, board, s["revision"], record)
    if lab.call("draw", before=source, **spec) != group:
        raise ValueError("unconfirmed action")
    time.sleep(0.6)  # Save acknowledges before the editor updates object IDs.
    result = lab.inspect(retry_read=True)
    if result["baseline"] == trial["before"]:
        raise ValueError("no change observed")
    result["checks"] = check(result, "A" if group == "A" else "AB")
    trial.update(phase="observed", after=result["baseline"], checks=result["checks"])
    handoff.transition(lab.project, board, pending["revision"], record)
    return result


def reconcile(lab, board, reviewed):
    """Record an independently reviewed full write after a timeout. No editor writes."""
    lab.guard()
    s = handoff.read_board(lab.project, board)
    trial = s.get("trial", {})
    if trial.get("phase") != "pending" or s["page"] != lab.page:
        raise ValueError("no pending trial on this page")
    result = lab.inspect()
    count = 4 if trial["group"] == "A" else 8
    if (reviewed != result["baseline"] or reviewed == trial["before"]
            or result["drc"] != {"strict": True, "errors": []}
            or len(result["net"]["components"]) != count
            or len(result["objects"]["wires"]) != 2 * count):
        raise ValueError("incomplete observation")

    checks = check(result, "A" if count == 4 else "AB")
    if any(checks.values()):
        raise ValueError(str(checks))

    def observe(state):
        state["trial"].update(phase="observed", after=reviewed, checks=checks)

    return handoff.transition(lab.project, board, s["revision"], observe)


def setup(lab, board, reviewed=None):
    """Explicit local checkpoints only. Never initialize over another trial."""
    lab.guard()
    result = lab.inspect()
    changes = dict(page=lab.page, baseline=result["baseline"],
                   zone="同页上下两区，避开标题栏", alignment="四列对齐，行距 230",
                   reference="采样通道 A")
    if reviewed is None:
        if board != "Board1" or result["net"]["components"] or result["objects"] != {"objects": [], "wires": []}:
            raise ValueError("expected blank lab")
        changes.update(goal="双路 RC 采样，共地", stage="schematic",
                       evidence=["requirements=双路 10kΩ 与 100nF", "selection=限定三种库件"],
                       decision=["frame=默认横版 A4，不改变图框"], todo=["验收 A 后再画 B"])
        return handoff.save(lab.project, board, 0, changes)
    s = handoff.read_board(lab.project, board)
    trial = s.get("trial", {})
    if (trial.get("group") != "A" or trial.get("phase") != "observed"
            or s["page"] != lab.page or reviewed != trial["after"] or reviewed != result["baseline"]
            or result["drc"] != {"strict": True, "errors": []}):
        raise ValueError("expected independently reviewed channel A")
    checks = check(result, "A")
    if any(checks.values()):
        raise ValueError(str(checks))
    changes["protect"] = [p["ref"] + "=已复核第一路" for p in design("A")["parts"]]

    def accept(state):
        handoff.update(state, changes)
        state["trial"]["phase"] = "reviewed"

    return handoff.transition(lab.project, board, s["revision"], accept, index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("session", "project", "board", "page"):
        parser.add_argument("--" + field, required=True)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--group", choices=("A", "B"))
    choice.add_argument("--inspect", action="store_true")
    choice.add_argument("--reconcile", metavar="REVIEWED_HASH")
    choice.add_argument("--begin", action="store_true")
    choice.add_argument("--accept-a", metavar="REVIEWED_HASH")
    parser.add_argument("--apply", metavar="PREVIEW")
    args = parser.parse_args()
    lab = Lab(args.session, args.project, args.page)
    if args.apply is not None and not args.group:
        parser.error("--apply requires --group")
    if args.inspect:
        result = lab.inspect()
    elif args.reconcile is not None:
        result = reconcile(lab, args.board, args.reconcile)
    elif args.group:
        result = execute(lab, args.board, args.group, args.apply)
    else:
        result = setup(lab, args.board, args.accept_a)
    print(json.dumps(result, ensure_ascii=False))
    if any(result.get("checks", {}).values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
