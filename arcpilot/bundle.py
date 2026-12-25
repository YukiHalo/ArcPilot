"""Parallel line/arc paths, in micrometres until the editor boundary."""
from dataclasses import dataclass
from math import cos, sin, radians, isfinite, copysign

from .bend import corridor


def mil(um):
    return round(um / 25.4, 4)


def micron(mils):
    return round(mils * 25.4, 9)


@dataclass(frozen=True)
class Segment:
    start: complex
    end: complex
    sweep: float = 0

    def editor(self):
        return [mil(self.start.real), mil(self.start.imag),
                mil(self.end.real), mil(self.end.imag), self.sweep]


def rotate(angle):
    return complex(cos(radians(angle)), sin(radians(angle)))


def parallel(start, heading, steps, count, width, gap, channel):
    """Offsets of one spine. Each step is (length, 0) or (centreline radius, signed degrees).

    Start and step dimensions are in µm. Width, gap and free channel are in mm,
    as in bend.plan. Local checks only. Check the complete paths for collisions.
    """
    if not all(isfinite(v) for v in (start.real, start.imag, heading)):
        raise ValueError("invalid origin")
    dims = corridor(count, width, gap, channel)
    half = (dims["required_um"] - dims["width_um"]) / 2
    offsets = [i * dims["pitch_um"] - half for i in range(count)]
    paths = [[] for _ in offsets]
    pos, direction = start, rotate(heading)
    for size, angle in steps:
        if not (isfinite(size) and isfinite(angle) and size > 0 and abs(angle) <= 180):
            raise ValueError("invalid step")
        normal = 1j * direction
        next_direction = direction * rotate(angle)
        if angle:
            if size <= half + dims["width_um"] / 2:
                raise ValueError("inner copper radius must be positive")
            # The normal reverses its relation to the centre on a reverse bend.
            center = pos + copysign(size, angle) * normal
            end = center - copysign(size, angle) * 1j * next_direction
        else:
            end = pos + size * direction
        for path, offset in zip(paths, offsets):
            path.append(Segment(pos + offset*normal, end + offset*1j*next_direction, angle))
        pos, direction = end, next_direction
    if not paths[0]:
        raise ValueError("empty path")
    return paths
