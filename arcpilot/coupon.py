"""Guarded D6 exercise on an explicitly prepared offline seven-lane coupon."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from . import handoff, planning
from .arc_lab import seven
from .arc_check import inspect_bundle
from .bundle import mil
from .sampling import Lab, cli


GUARD = """
const check=(v,m)=>{if(!v)throw Error(m)};
const p=await eda.dmt_Project.getCurrentProjectInfo();
const d=await eda.dmt_SelectControl.getCurrentDocumentInfo();
check(p?.uuid===q.project && p.friendlyName==="ArcPilot-D6-Seven" &&
  p.data.filter(b=>b.itemType==="Board").length===1 &&
  p.data[0].name==="Board1" && p.data[0].pcb.uuid===q.page &&
  d?.uuid===q.page && d.documentType===3 && d.parentProjectUuid===p.uuid,"scope");
const read=async()=>{const s=await eda.sys_FileManager.getDocumentSource();
  check(s.startsWith('{"type":"DOCHEAD"') && s.includes("\\n"),"source");
  return s.slice(s.indexOf("\\n")+1)};
"""
WRITE = """
check(await read()===q.before,"changed sheet");
for(const [net,path] of Object.entries(q.paths)){
  for(const [x,y,u,v,a] of path){
    const item=a?await eda.pcb_PrimitiveArc.create(net,1,x,y,u,v,a,q.width,1,false)
      :await eda.pcb_PrimitiveLine.create(net,1,x,y,u,v,q.width,false);
    check(item?.getState_PrimitiveId(),net);
  }
}
check(await eda.pcb_Document.save(),"save");
return true;
"""


def invoke(lab, body, **values):
    data = dict(project=lab.project, page=lab.page, **values)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "coupon.js"
        path.write_text("const q="+json.dumps(data)+";\n"+GUARD+body, encoding="utf8", newline="\n")
        return cli("invoke", "--session", lab.session, "--code-file", str(path), "--timeout", "40000")


def objects(source):
    result = {}
    for line in source.splitlines():
        if line:
            h, d = map(json.loads, line.removesuffix("|").split("||", 1))
            result.setdefault(h["type"], []).append(d)
    return result


def prepare(scene):
    if any(scene.get(k) for k in ("LINE", "ARC", "VIA", "COMPONENT", "FILL", "REGION")):
        raise ValueError("expected an unrouted fixture")
    zone, = scene["POUR"]
    if zone["layerId"] != 2 or zone["netName"] != "GND" or not scene.get("POURED"):
        raise ValueError("bottom return required")
    pads = scene["PAD"]
    if len(pads) != 20 or not all(p["locked"] for p in pads):
        raise ValueError("lock all 20 pads")
    obstacles = sorted((p for p in pads if p["centerX"] == 1200), key=lambda p: p["centerY"])
    low, high = obstacles
    if any(p["netName"] != "GND" or p["layerId"] != 12 or
           p["defaultPad"]["padType"] != "ELLIPSE" for p in obstacles):
        raise ValueError("expected round ground pads")
    # Reserve the actual distance on both sides of the centre track, even off-centre.
    opening = 2 * min(abs(p["centerY"] - 680) - p["defaultPad"]["height"]/2 for p in obstacles)
    if not low["centerY"] < 680 < high["centerY"] or opening * 25.4 < 2980:
        raise ValueError("insufficient clearance at fixed holes")
    paths = seven(opening_um=round(opening*25.4))
    for net, path in paths.items():
        ends = sorted([p["centerX"], p["centerY"]] for p in pads
                      if p["netName"] == net and p["layerId"] == 1)
        if ends != [path[0][:2], path[-1][2:4]]:
            raise ValueError(f"endpoints changed: {net}")
    return paths


def route(session, project, page, expected=None):
    lab = Lab(session, project, page)
    lab.guard()
    state = handoff.read_board(project, "Board1")
    source = invoke(lab, "return await read();")
    snapshot = sha256(source.encode()).hexdigest()
    scene = objects(source)
    paths = prepare(scene)
    plan = planning.build(state, op="route", rev=state["revision"], page=page,
                          baseline=snapshot, targets=list(paths), intent="七线通过固定地孔间隙")
    if plan["blocked"]:
        raise ValueError(str(plan["blocked"]))
    width = mil(180)
    key = sha256(handoff.serialize([paths, width, GUARD, WRITE, plan["plan_id"]]).encode()).hexdigest()
    if expected is None:
        return dict(preview=key, paths=paths, width_mil=width, can_write=False)
    if expected != key:
        raise ValueError("stale preview")

    def pending(s):
        s["trial"] = dict(group="D", phase="pending", before=snapshot, key=key)

    mark = handoff.transition(project, "Board1", state["revision"], pending)
    if invoke(lab, WRITE, paths=paths, width=width, before=source) is not True:
        raise ValueError("write not confirmed")
    after = invoke(lab, "return await read();")
    live = objects(after)
    if (len(live.get("ARC", [])) != 28 or len(live.get("LINE", [])) != 35
            or any(live.get(k) != scene.get(k) for k in ("PAD", "POLY", "RULE", "POUR"))):
        raise ValueError("reconcile against pending trial")
    metrics = inspect_bundle(live, "D")
    digest = sha256(after.encode()).hexdigest()

    def observe(s):
        s["trial"].update(phase="observed", after=digest)

    handoff.transition(project, "Board1", mark["revision"], observe)
    return dict(baseline=digest, metrics=metrics, requires_review=True)
