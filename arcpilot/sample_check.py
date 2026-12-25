"""Independent acceptance checks for the two-channel RC exercise only."""
from collections import Counter
import json

SPECS = {"J": ("C158012", None), "R": ("C25804", "10kΩ"), "C": ("C14663", "100nF")}


def expected(groups):
    if groups not in ("A", "AB"):
        raise ValueError("review A or AB")
    result = {}
    for i, g in enumerate(groups, 1):
        src, out = "IN_" + g, "OUT_" + g
        y = 600 if i == 1 else 370
        result.update({
            f"J{2*i-1}": (205, y, (src, "GND")),
            f"R{i}": (455, y, (src, out)),
            f"C{i}": (705, y, (out, "GND")),
            f"J{2*i}": (955, y, (out, "GND")),
        })
    return result


def electrical(parts, goal):
    errors, refs = [], Counter()
    for c in parts.values():
        p = c["props"]
        ref = p["Designator"]
        refs[ref] += 1
        if ref not in goal:
            continue
        sku, value = SPECS[ref[0]]
        if p.get("Supplier Part") != sku or (value and p.get("Value") != value):
            errors.append(f"{ref} 料号或数值不符")
        if not all(p.get(k) for k in ("Device", "Footprint", "Symbol")):
            errors.append(f"{ref} 缺少库绑定")
        pins = c["pinInfoMap"]
        if set(pins) != {"1", "2"}:
            errors.append(f"{ref} 脚号不符")
        for n, net in enumerate(goal[ref][2], 1):
            got = pins.get(str(n), {}).get("net")
            if got != net:
                errors.append(f"{ref}.{n} 应为 {net}，读到 {got}")
    for ref in sorted(set(refs) | set(goal)):
        if refs[ref] != int(ref in goal):
            errors.append(f"{ref} 位号数量 {refs[ref]}")
    return errors


def geometry(objects, wires, goal):
    errors = []
    pins, ends, used = {}, {}, Counter()
    refs = Counter()
    for c in objects:
        pos = c["x"], c["y"]
        if c["type"] == "part":
            ref = c["ref"]
            refs[ref] += 1
            if ref not in goal or pos != goal[ref][:2] or c["rotation"] != 0:
                errors.append(f"{ref} 位置或角度异常 {pos}")
                continue
            if Counter(p[0] for p in c["pins"]) != Counter(["1", "2"]):
                errors.append(f"{ref} 缺脚或重号 {pos}")
                continue
            for n, x, y in c["pins"]:
                cx, cy = pos
                if ref.startswith("J"):
                    anchor = (cx + (25 if cx == 205 else -25), cy + (5 if n == "1" else -5))
                else:
                    anchor = (cx + (-20 if n == "1" else 20), cy)
                if (x, y) != anchor:
                    errors.append(f"{ref}.{n} 锚点方向或位置异常 {(x, y)}")
                if (x, y) in pins:
                    errors.append(f"{ref}.{n} 引脚重合 {(x, y)}")
                pins[x, y] = (ref + "." + n, goal[ref][2][int(n)-1])
        elif c["type"] in ("netflag", "netport"):
            if pos in ends or len(c["pins"]) != 1 or tuple(c["pins"][0][1:]) != pos:
                errors.append(f"端口锚点异常 {pos}")
            ends[pos] = c
        else:
            errors.append(f"意外对象 {pos}")
    if refs != Counter(goal.keys()):
        errors.append("画布位号不符")
    for line, name in wires:
        a, b = tuple(line[:2]), tuple(line[2:])
        if b in pins:
            a, b = b, a
        if len(line) != 4 or a not in pins or b not in ends:
            errors.append(f"{name or '短线'} 端点未接 {a} — {b}")
            continue
        used.update([a, b])
        pin, net = pins[a]
        endpoint = ends[b]
        dx = b[0] - a[0]
        if abs(dx) != 20 or a[1] != b[1]:
            errors.append(f"{pin} 短线长度或方向异常 {a} — {b}")
        if endpoint["label"][0] != net or name not in ("", net):
            errors.append(f"{pin} 端口与目标 {net} 不符 {b}")
        flag = pin.startswith("J") and net == "GND"
        if (endpoint["type"] == "netflag") != flag or (
                not flag and endpoint["rotation"] != (0 if dx > 0 else 180)):
            errors.append(f"{pin} 标志或朝向异常 {b}")
    for pos, (pin, _) in pins.items():
        if used[pos] != 1:
            errors.append(f"{pin} 接线数 {used[pos]} {pos}")
    for pos, c in ends.items():
        if used[pos] != 1:
            errors.append(f"{c['label'][0]} 端口接线数 {used[pos]} {pos}")
    return errors


def visual(objects, source, groups):
    # Source uses inverted Y. These checks cover the fixture, not general font metrics.
    from .sampling import design
    errors = []
    notes, frames, refs = Counter(), Counter(), Counter()
    for line in source.splitlines():
        if not line:
            continue
        h, d = map(json.loads, line.removesuffix("|").split("||", 1))
        if h["type"] == "TEXT":
            notes[d["x"], -d["y"], d["value"]] += 1
        elif h["type"] == "RECT":
            frames[d["dotX1"], -d["dotY1"], d["dotX2"], -d["dotY2"]] += 1
        elif h["type"] == "ATTR" and d["key"] == "Designator" and d["valueVisible"]:
            refs[d["value"], d["x"], -d["y"]] += 1
    target = Counter()
    for g in groups:
        target.update((x, y, note) for x, y, note, *_ in design(g)["notes"])
    for key in sorted(set(target) | set(notes)):
        if notes[key] != target[key]:
            errors.append(f"说明缺失、重复或移动 {key}")
    if frames != Counter((95, y+99, 1065, y-99) for y in (600, 370)[:len(groups)]):
        errors.append("分区框不符")
    for c in objects:
        x, y = c["x"], c["y"]
        label, visible, lx, ly = c["label"]
        if c["type"] == "part":
            ref = c["ref"]
            dy = 28 if ref.startswith("J") else 19
            if refs[ref, x, y + dy] != 1 or not visible or (lx, ly) != (x, y-dy):
                errors.append(f"{ref} 位号或数值未居中 {(x, y)}")
        elif c["type"] == "netport":
            side = 1 if c["rotation"] == 0 else -1
            if not visible or ly != y or lx != x + side*56:
                errors.append(f"{label} 网名偏移，检查端口间隙 {(lx, ly)}")
            for nx, ny, text in notes:
                if abs(ly-ny) < 12 and abs(lx-nx) < 3*len(label) + 5*len(text):
                    errors.append(f"{label} 疑似压字 {(lx, ly)} {text}")
    return errors


def check(data, groups="AB"):
    goal = expected(groups)
    scene = data["objects"]
    return dict(electrical=electrical(data["net"]["components"], goal),
                geometry=geometry(scene["objects"], scene["wires"], goal),
                visual=visual(scene["objects"], data["source"], groups),
                drc=[] if data["drc"] == {"strict": True, "errors": []} else [data["drc"]])


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--groups", choices=("A", "AB"), default="AB")
    args = parser.parse_args()
    result = check(json.loads(args.snapshot.read_text(encoding="utf-8-sig")), args.groups)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(result.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
