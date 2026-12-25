"""Read back D6 native tracks. Measurements come from endpoints and signed sweeps."""
import cmath
import json
from math import degrees, radians, tan
from itertools import pairwise


def measure(row):
    start = complex(row["startX"], row["startY"])
    end = complex(row["endX"], row["endY"])
    theta = radians(row.get("angle", 0))
    chord = end-start
    if not abs(chord) or abs(theta) > radians(180):
        raise ValueError("invalid chord or sweep")
    direction = chord/abs(chord)
    center = (start+end)/2 + 0.5j*chord/tan(theta/2) if theta else None
    return (start, end, center, theta, direction*cmath.exp(-.5j*theta),
            direction*cmath.exp(.5j*theta), row["width"])


def at(seg, t):
    a, b, center, angle, *_ = seg
    if center is None:
        return a + (b-a)*t
    return center + (a-center)*cmath.exp(1j*angle*t)


def ordered(scene, net):
    pads = sorted((complex(p["centerX"], p["centerY"]) for p in scene["PAD"]
                   if p["netName"] == net and p["layerId"] == 1), key=lambda p: p.real)
    if len(pads) != 2:
        raise ValueError(f"{net} needs two endpoints")
    left, dest = pads
    pieces = []
    for kind in ("LINE", "ARC"):
        for row in scene.get(kind, []):
            if row["netName"] != net:
                continue
            if row["layerId"] != 1 or (kind == "ARC") != bool(row.get("angle")):
                raise ValueError(f"{net} wrong layer or primitive")
            pieces.append(measure(row))
    chain = []
    while pieces:
        candidates = [seg for seg in pieces if left in seg[:2]]
        if len(candidates) != 1:
            raise ValueError(f"{net} disconnected or forked at {left}")
        seg = candidates[0]
        pieces.remove(seg)
        if seg[1] == left:
            a, b, c, theta, first, last, width = seg
            seg = (b, a, c, -theta, -last, -first, width)
        chain.append(seg)
        left = seg[1]
    if left != dest or not chain:
        raise ValueError(f"{net} did not reach destination")
    return chain


def angle_error(d):
    return abs(degrees(cmath.phase(d)))


def inspect_bundle(scene, group):
    if group not in ("A", "B", "C", "D"):
        raise ValueError("unknown exercise")
    count, width, pitch = (7, 180, 400) if group == "D" else (5, 254, 635)
    lanes = [ordered(scene, group+str(i)) for i in range(1, count+1)]
    gaps, center_errors, joins, radii = [], [], [], []
    sweep = {"A": 90, "B": 45, "C": 60, "D": 60}[group]
    for lane in lanes:
        turns = [round(degrees(seg[3]), 6) for seg in lane if seg[2] is not None]
        if turns != [sweep, -sweep, -sweep, sweep] or len(lane) != (7 if group == "C" else 9):
            raise ValueError(f"{group} unexpected turns")
        if any(abs(seg[6]*25.4-width) > .01 for seg in lane):
            raise ValueError(f"{group} width mismatch")
        joins.extend(angle_error(a[5]/b[4]) for a, b in pairwise(lane))
        joins.extend([angle_error(lane[0][4]), angle_error(lane[-1][5])])
        radii.extend(abs(s[0]-s[2])*25.4 for s in lane if s[2] is not None)
    for bundle in zip(*lanes):
        for seg in bundle[1:]:
            if seg[3] != bundle[0][3]:
                raise ValueError(f"{group} sweep mismatch")
            if seg[2] is not None:
                center_errors.append(25.4*abs(seg[2]-bundle[0][2]))
        for a, b in pairwise(bundle):
            for k in range(33):
                t = k / 32
                normal = 1j*a[4]*cmath.exp(1j*t*a[3])
                offset = (at(b, t)-at(a, t))/normal*25.4
                if abs(offset-pitch) > .02:
                    raise ValueError(f"{group} unequal pitch")
                gaps.append(offset.real - (a[6]+b[6])*12.7)
    if max(joins) > .001 or max(center_errors) > .02:
        raise ValueError(f"{group} not smooth")
    return dict(tracks=count, arcs=len(radii), width_um=width, pitch_um=pitch,
                gap_um=[min(gaps), max(gaps)], radius_um=[min(radii), max(radii)],
                join_error_deg=max(joins), center_error_um=max(center_errors))


def audit(before, after, groups):
    """Compare the locked, prepared fixture with the re-opened canvas."""
    if groups not in ("ABC", "D"):
        raise ValueError("unknown board")
    expected = {g + str(i) for g in groups for i in range(1, 8 if g == "D" else 6)}
    if {row["netName"] for kind in ("LINE", "ARC") for row in after[kind]} != expected:
        raise ValueError("unexpected signal set")
    if not before.get("PAD") or not all(row["locked"] for row in before["PAD"]):
        raise ValueError("expected locked pads")
    def canonical(rows):
        return sorted(json.dumps(x, sort_keys=True) for x in rows)

    for k in ("PAD", "POLY", "RULE", "POUR", "VIA", "COMPONENT", "REGION"):
        if canonical(before.get(k, [])) != canonical(after.get(k, [])):
            raise ValueError(f"protected {k} changed")
    if not after.get("POURED") or not any(
            z["netName"] == "GND" and z["layerId"] == 2 for z in after.get("POUR", [])):
        raise ValueError("check reference plane")
    fills = after.get("FILL", [])
    if len(fills) != int(groups == "D") or any(
            f["netName"] != "GND" or f["layerId"] != 2 for f in fills):
        raise ValueError("check local ground fill")
    return {g: inspect_bundle(after, g) for g in groups}


def main():
    import argparse
    from pathlib import Path
    from .coupon import objects

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", choices=("ABC", "D"))
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    result = audit(objects(args.before.read_text(encoding="utf-8-sig")),
                   objects(args.after.read_text(encoding="utf-8-sig")), args.groups)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
