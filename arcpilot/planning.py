"""Build an offline proposal. Never interpret a request as editor code."""
import hashlib
import unicodedata
from pathlib import Path

if __package__:
    from . import guide, handoff
else:
    import guide
    import handoff


# Action -> permitted current stages, required domains, checks to revisit on change.
SCH = ("pinmap", "geometry", "visual", "drc")
PART = (*SCH, "bom")
OPERATIONS = {
    "draw": (("schematic",), ("schematic",), PART),
    "annotate": (("schematic",), ("schematic",), SCH),
    "add-chip": (("schematic",), ("parts", "schematic"), PART),
    "replace-part": (("schematic", "pcb"), ("parts", "schematic"), PART),
    "route": (("pcb",), ("pcb",), ("geometry", "return", "visual", "drc")),
}

# Independent of the rule table: losing one mandatory row must block planning.
MANDATORY = {
    "schematic": "BASE SCH-ZONE SCH-PORT SCH-REPEAT SCH-NOTE SCH-LABEL SCH-NET SCH-VISUAL",
    "parts": "BASE COST EVIDENCE BATCH PART-PINS SCH-NET SCH-NOTE",
    "pcb": "BASE PCB-LOCK PCB-OUTLINE PCB-RETURN PCB-STYLE",
}


def rule_version():
    h = hashlib.sha256()
    for filename in ("rules.md", "cases.md", "cli-validation.md", "operations.md", "simulation.md"):
        h.update((guide.REFS / filename).read_bytes())
    for filename in ("guide.py", "cases.py", "handoff.py", "planning.py", "styles.py", "batches.py", "manual.py", "operations.py"):
        h.update(Path(__file__).with_name(filename).read_bytes())
    return h.hexdigest()


def overlaps(a, b):
    # A component and its pin are in the same scope. R1 and R10 are distinct.
    return a == b or a.startswith(b + ".") or b.startswith(a + ".")


def build(s, *, op, rev, page, baseline, targets, intent, expect=None,
          board_style=None, style=None):
    if op not in OPERATIONS or not isinstance(targets, list) or not targets:
        raise ValueError("expected a supported operation and explicit target identifiers")
    targets = sorted(set(handoff.object_key(t) for t in targets))
    page, baseline, intent = map(handoff.text, (page, baseline, intent))
    stages, domains, recheck = OPERATIONS[op]
    if op == "replace-part" and s["stage"] == "pcb":
        domains += ("pcb",)
        recheck += ("return",)
    domains = tuple(dict.fromkeys((*domains, *s.get("pinned", []))))
    report = guide.guide(intent, domains, board_style=board_style, style=style)
    needs = dict.fromkeys(k for a in domains for k in handoff.NEEDS[a])
    absent = handoff.missing(s, needs)
    required = {k for a in domains for k in MANDATORY.get(a, "").split()}
    protected = s["protected"]
    page_key = unicodedata.normalize("NFKC", page).upper()
    hits = [key for key in protected if key == page_key
            or any(overlaps(t, key) for t in targets)]
    blocked = {}
    if s.get("manual_error"):
        blocked["manual"] = "手册索引未通过核对，请修复后重新登记"
    batch = s.get("batch")
    if handoff.unsettled(s):
        blocked["batch"] = "先独立回读上次操作，禁止重放"
    elif batch and page == batch["request"]["page"] and baseline == batch["request"]["baseline"]:
        if batch["phase"] not in ("not_written", "no_progress", "plan_changed") or len(batch["rounds"]) > 1:
            blocked["batch"] = "旧快照已失效，重新读取并登记现场"
    if s["stage"] not in stages:
        blocked["stage"] = list(stages)
    for name, actual in (("revision", rev), ("page", page), ("baseline", baseline)):
        if actual != s[name]:
            blocked[name] = "与当前记录不符，先重新读取现场"
    if absent:
        blocked["dependencies"] = absent
    if hits:
        blocked["protected"] = {key: protected[key] for key in hits}
    if protected and page_key in targets:
        blocked["scope"] = "整页操作可能涉及保护对象，请缩小对象范围"
    lost = sorted(k for k in required if not report["rules"].get(k))
    if lost:
        blocked["rules"] = lost

    proposal = dict(project=s["project"], board=s["board"], revision=rev, page=page,
                    baseline=baseline, op=op, targets=targets, intent=intent)
    version = rule_version()
    context = dict(proposal=proposal, state=s, version=version, guidance=report)
    token = hashlib.sha256(handoff.serialize(context).encode("utf8")).hexdigest()
    if expect is not None and token != expect:
        blocked["plan_id"] = "计划已变化，请从当前记录重新规划"
    report.update(state=handoff.brief(s), request=proposal, plan_id=token, rule_version=version,
                  blocked=blocked, missing=absent, recheck=list(recheck),
                  rules_source="references/rules.md", evidence_verified=False,
                  simulation=[] if blocked else [proposal], can_write=False,
                  next="先解决 blocked 中的冲突。" if blocked else
                       "仅离线预演。尚未核实编辑器、快照内容与写入权限。")
    return report


def register(sub):
    p = sub.add_parser("plan", help="preflight one structured action offline")
    handoff.identify(p)
    p.add_argument("--rev", type=int, required=True)
    p.add_argument("--op", choices=tuple(OPERATIONS), required=True)
    handoff.baseline_options(p, required=True)
    for key in ("page", "intent"):
        p.add_argument("--" + key, required=True)
    p.add_argument("--target", dest="targets", action="append", required=True)
    p.add_argument("--brief", action="store_true", help="merge reviewed cases by operation")
    p.add_argument("--expect", help="compare with an earlier plan_id")
    p.add_argument("--board-style", type=Path)
    p.add_argument("--style", type=Path)


def run(args):
    s = handoff.read_board(args.project, args.board)
    report = build(s, **{k: v for k, v in vars(args).items()
                         if k not in ("command", "project", "board", "brief")})
    return guide.operations.shorten(report) if args.brief else report
