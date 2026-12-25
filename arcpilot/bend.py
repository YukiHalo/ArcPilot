"""Concentric 90 degree turns. Dimensions are integer micrometres."""
from decimal import Decimal


def um(value):
    mm = Decimal(str(value))
    if not mm.is_finite() or not 0 < mm <= 10000:
        raise ValueError("expected a positive dimension up to 10000 mm")
    if mm != mm.quantize(Decimal("0.001")):
        raise ValueError("use dimensions on a 0.001 mm grid")
    return int(mm * 1000)


def corridor(count, width, gap, channel):
    if type(count) is not int or not 1 <= count <= 128:
        raise ValueError("expected 1 to 128 tracks")
    width, gap, channel = map(um, (width, gap, channel))
    pitch = width + gap
    required = width + (count - 1) * pitch
    if required > channel:
        raise ValueError(f"channel short by {(required-channel)/1000:.3f} mm")
    return {"width_um": width, "pitch_um": pitch, "required_um": required,
            "spare_um": channel - required}


def plan(count, width, gap, radius, channel):
    result = corridor(count, width, gap, channel)
    radius = um(radius)
    if radius * 2 <= result["width_um"]:
        raise ValueError("inner copper radius must be positive")
    return dict(result, radii_um=[radius + i * result["pitch_um"] for i in range(count)])


def svg(bend):
    radii = bend["radii_um"]
    width = bend["width_um"]
    # Approach from the left, turn upwards. Both leads are tangent.
    reach = radii[-1] + width
    cx, cy = 2 * reach, reach
    colors = ("#59e4c6", "#83b9ff", "#ffd18a", "#e3a7ff", "#ff9389")
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {4*reach} {3*reach}">',
        '<title>ArcPilot | Concentric quarter turns</title>',
        '<rect width="100%" height="100%" fill="#0b2032"/>',
        f'<g stroke-width="{width}" fill="none" stroke-linecap="round">',
    ]
    for i, r in enumerate(radii):
        d = f"M {width} {cy+r} H {cx} A {r} {r} 0 0 0 {cx+r} {cy} V {width}"
        lines.append(f'<path stroke="{colors[i % len(colors)]}" d="{d}"/>')
    return "\n".join(lines + ["</g>", "</svg>", ""])
