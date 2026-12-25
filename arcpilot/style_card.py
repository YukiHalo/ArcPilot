"""Illustrative style swatch. Coordinates are pixels, never board data."""
from .styles import OPTIONS


def render(prefs):
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="400" viewBox="0 0 960 400">',
        '<title>ArcPilot / PCB style preview</title>',
        '<rect width="960" height="400" rx="22" fill="#081523"/>',
        '<path stroke="#24394c" d="M40 78H920 M485 105V360 M520 237H920"/>',
        '<g font-family="Segoe UI,Arial,sans-serif" fill="#e2ebf6">',
        '<text x="40" y="51" font-size="24" font-weight="bold">ArcPilot</text>',
        '<text x="920" y="49" text-anchor="end" font-size="14" letter-spacing="3" '
        'fill="#8bacc5">PCB STYLE   /   01</text>',
    ]
    add = parts.append

    def label(x, y, text):
        add(f'<text x="{x}" y="{y}" fill="#9db6cd" font-size="14" '
            f'letter-spacing="2">{text}</text>')

    def via(x, y, color):
        add(f'<circle cx="{x}" cy="{y}" r="8" stroke="{color}" '
            'stroke-width="5" fill="#081523"/>')

    label(40, 121, "SIGNALS")
    colors = ("#57e3c3", "#70c9fc", "#a9a3ff", "#ff9baa", "#ffcd83")
    for i, color in enumerate(colors):
        r = 54 + 28 * i
        x, y = 239 + r, 168 + r
        top = 119 if prefs.get("vias") != "local" else 113 + (i % 3) * 16
        if prefs.get("turns") == "45":
            # Keep the diagonal offsets equal to the perpendicular track pitch.
            cut = round(r * (2 - 2**0.5), 3)
            d = f"M66 {y} H{x-cut} L{x} {y-cut} V{top}"
        else:
            d = f"M66 {y} H239 A{r} {r} 0 0 0 {x} 168 V{top}"
        add(f'<path d="{d}" stroke="{color}" stroke-width="9" fill="none"/>')
        add(f'<rect x="40" y="{y-8}" width="42" height="16" rx="4" fill="{color}"/>')
        via(x, top, color)

    label(520, 121, "POWER")
    if prefs.get("power") == "chamfer":
        d = "M548 158H617L696 138H895L914 157V195L895 214H696L617 194H548Z"
    else:
        d = "M548 158H603C657 158 653 138 716 138H893Q914 138 914 159V193Q914 214 893 214H716C653 214 657 194 603 194H548Z"
    add(f'<path d="{d}" fill="#287b79"/>')
    for x in (530, 846):
        add(f'<rect x="{x}" y="146" width="60" height="60" rx="8" fill="#66dfc1"/>')
    label(520, 277, "BOARD EDGE")
    add('<path stroke="#627d97" stroke-width="2" d="M520 351H920"/>')
    xs = (540, 571, 602, 690, 804, 845, 900) if prefs.get("edge_vias") == "local" else range(540, 901, 60)
    for x in xs:
        via(x, 322, "#82aac7")
    # Only short fixed tokens; absent choices are illustrative, not saved defaults.
    def labels(*keys):
        return "  /  ".join(k + "=" + prefs[k] for k in keys if prefs.get(k) in OPTIONS[k])
    add('<text x="40" y="377" font-size="13" fill="#9db6cd" font-family="monospace">'
        + labels("turns", "vias") + '</text>')
    add('<text x="520" y="377" font-size="13" fill="#9db6cd" font-family="monospace">'
        + labels("power", "edge_vias") + '</text>')
    return "\n".join(parts + ["</g>", "</svg>", ""])
