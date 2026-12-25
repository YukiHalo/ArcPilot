"""Small analytical example and an index for human-reviewed simulation reports."""
import argparse
import hashlib
import json
import math
from pathlib import Path


def index(path, state):
    raw = Path(path).read_bytes()
    report = json.loads(raw.decode("utf-8-sig"))
    keys = ("project", "board", "page", "baseline")
    if not isinstance(report, dict) or any(not state.get(k) or report.get(k) != state[k] for k in keys):
        raise ValueError("simulation report must match project, board, page and baseline")
    rows = report.get("cases")
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected simulation cases")
    seen, pending, excluded = set(), [], []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("expected a simulation case")
        status = row.get("status")
        if status == "na":
            fields = ("reviewer", "reason")
        elif status == "pending":
            fields = ("reason",)
        elif status in ("pass", "fail"):
            fields = ("model", "conditions", "criterion", "result", "artifact")
        else:
            raise ValueError("invalid simulation status")
        for k in ("id", *fields):
            if not isinstance(row.get(k), str) or not row[k].strip():
                raise ValueError("missing simulation field " + k)
        key = row["id"].strip()
        if key in seen:
            raise ValueError("duplicate simulation id")
        seen.add(key)
        if status in ("fail", "pending"):
            pending.append(key)
        if status == "na":
            excluded.append(key)
    previous = state["evidence"].get("sim", {})
    if set(previous.get("ids", ())) - seen:
        raise ValueError("missing previous simulation cases, mark exclusions with reason and reviewer")
    return dict(ids=sorted(seen), file=Path(path).name, sha256=hashlib.sha256(raw).hexdigest(),
                count=len(rows), open=pending, excluded=excluded)


def rc(r_ohm, c_nf, r_pct, c_pct, sample_us, max_error_pct):
    """Ideal step into series R and initially discharged shunt C. Unloaded output."""
    args = locals().copy()
    if not (all(map(math.isfinite, args.values())) and min(r_ohm, c_nf, sample_us) > 0
            and 0 <= r_pct < 100 and 0 <= c_pct < 100 and 0 < max_error_pct < 100):
        raise ValueError("check positive R, C, time and percentage limits")
    corners = []
    for i, j in ((0,0), (-1,-1), (-1,1), (1,-1), (1,1)):
        r, c = r_ohm * (1+i*r_pct/100), c_nf * (1+j*c_pct/100)
        tau = r*c*0.001
        if not math.isfinite(tau) or tau <= 0:
            raise ValueError("RC outside numeric range")
        corners.append(dict(r_ohm=r, c_nf=c, tau_us=tau, error_pct=100*math.exp(-sample_us/tau)))
    worst = max(c["error_pct"] for c in corners)
    return dict(model="ideal unloaded RC step", inputs=args, corners=corners,
                worst_pct=worst, passed=worst <= max_error_pct)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=rc.__doc__)
    for arg in ("r-ohm", "c-nf", "r-pct", "c-pct", "sample-us", "max-error-pct"):
        parser.add_argument("--" + arg, required=True, type=float)
    try:
        result = rc(**vars(parser.parse_args()))
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(result, allow_nan=False, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
