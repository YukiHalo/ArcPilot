"""Offline, single-board review of one schematic and one PCB. No editor writes."""
import hashlib
from collections import Counter


def _text(s):
    if not isinstance(s, str) or not s or s != s.strip():
        raise ValueError("expected a non-empty identifier")
    return s


def stamp(project, board, page, source, **files):
    """Call at capture time and compare with a fresh read, not an old checkpoint."""
    if not files or not source or not isinstance(source, bytes):
        raise ValueError("missing page source or evidence")
    if not all(isinstance(v, bytes) and v for v in files.values()):
        raise ValueError("empty evidence")
    return dict(project=_text(project), board=_text(board), page=_text(page),
                baseline=hashlib.sha256(source).hexdigest(),
                files={k: hashlib.sha256(v).hexdigest() for k, v in files.items()})


def verify(record, project, board, page, source, **files):
    current = stamp(project, board, page, source, **files)
    if record != current:
        raise ValueError("scope, source or evidence changed")
    return current


def _index(rows, schematic):
    pins, refs, labels, identities = {}, {}, {}, set()
    for row in rows:
        if schematic:
            props = row["props"]
            ref = _text(props["Designator"])
            uid = _text(props["Unique ID"])
            footprint = _text(props["Footprint"])
            pads = row["pinInfoMap"].items()
        else:
            ref = _text(row["designator"])
            uid = _text(row["uniqueId"])
            value = row["footprint"]
            footprint = _text(value["uuid"] if isinstance(value, dict) else value)
            pads = ((_text(p["padNumber"]), p) for p in row["pads"])
        if ref in refs or uid in identities:
            raise ValueError(f"duplicate component or unique ID at {ref}")
        refs[ref] = (uid, footprint)
        identities.add(uid)
        seen = set()
        for number, pad in pads:
            number = _text(number)
            if number in seen or (schematic and pad["number"] != number):
                raise ValueError(f"ambiguous pin at {ref}.{number}")
            seen.add(number)
            net = pad["net"]
            if net != "":
                label = _text(net).upper()
                if labels.setdefault(label, net) != net:
                    raise ValueError(f"case collision at {ref}.{number}")
            pins[ref, number] = net.upper()
        if not seen:
            raise ValueError(f"missing pins at {ref}")
    if not pins or not labels:
        raise ValueError("no connected pins")
    return refs, pins


def compare(netlist, pcb, *, project, canaries):
    """Use a project-scoped JLCEDA netlist, PCB readback and independent known pins."""
    if netlist["projectId"] != _text(project) or pcb["projectId"] != project:
        raise ValueError("wrong project")
    if not canaries:
        raise ValueError("supply a known connected pin")
    left, a = _index(netlist["components"].values(), True)
    right, b = _index(pcb["components"], False)
    if left != right:
        refs = sorted(r for r in left.keys() | right.keys() if left.get(r) != right.get(r))
        raise ValueError(f"component, unique ID or footprint differs: {refs}")
    for key, net in canaries.items():
        if a.get(key) != _text(net).upper():
            raise ValueError(f"unexpected schematic pin {key}")
    delta = [f"{r}.{n} {a.get((r, n))!r} -> {b.get((r, n))!r}"
             for r, n in sorted(a.keys() | b.keys()) if a.get((r, n)) != b.get((r, n))]
    if delta:
        raise ValueError("pin mismatch: " + ", ".join(delta))
    counts = Counter(a.values())
    blank = counts.pop("", 0)
    return dict(components=len(left), pins=len(a), blank=blank, nets=len(counts),
                singletons=sorted(k for k, v in counts.items() if v == 1))


def exports(sch, pcb, *, project, canaries):
    """Both inputs are JLCEDA v2.0.0 exports from a single board."""
    for side in (sch, pcb):
        if side["version"] != "2.0.0" or not isinstance(side["components"], dict):
            raise ValueError("expected JLCEDA 2.0.0")
        for key, row in side["components"].items():
            if key != row["props"]["Unique ID"]:
                raise ValueError(f"inconsistent unique ID {key}")
    rows = []
    for uid, row in pcb["components"].items():
        p = row["props"]
        origin = sch["components"][uid]["props"]
        for key in ("Device", "Supplier Part", "Manufacturer Part", "Value", "Symbol", "Channel ID"):
            if origin.get(key) != p.get(key):
                raise ValueError(f"{p['Designator']} differs at {key}")
        pads = []
        for number, pin in row["pinInfoMap"].items():
            if number != pin["number"]:
                raise ValueError("PCB pin number differs from map key")
            pads.append(dict(padNumber=number, net=pin["net"]))
        rows.append(dict(designator=p["Designator"], uniqueId=uid, footprint=p["Footprint"],
                         pads=pads))
    return compare(sch, dict(projectId=pcb["projectId"], components=rows),
                   project=project, canaries=canaries)


def main():
    import argparse
    import json
    from pathlib import Path

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate JSON key")
        return obj

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schematic", type=Path)
    parser.add_argument("pcb", type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--pin", action="append", metavar="REF.NUMBER=NET", required=True)
    args = parser.parse_args()
    try:
        pins = {}
        for item in args.pin:
            left, net = item.split("=", 1)
            ref, number = left.rsplit(".", 1)
            key = (_text(ref), _text(number))
            if key in pins:
                raise ValueError(f"duplicate reference pin {key}")
            pins[key] = _text(net)
        sheets = [json.loads(p.read_text("utf-8-sig"), object_pairs_hook=unique)
                  for p in (args.schematic, args.pcb)]
        print(json.dumps(exports(*sheets, project=args.project, canaries=pins), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
