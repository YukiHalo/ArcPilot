"""Isolated five-lane PCB exercise. All fixture inputs here use mil."""
from math import cos, sin, radians

from .bundle import micron, mil, parallel

# Baseline, turn angle, spine radius, ramp straight, initial straight, width, pitch.
GROUPS = {"A": (1140, 90, 125, 40, 420, 10, 25),
          "B": (660, 45, 160, 235, 280, 10, 25),
          "C": (185, 60, 260, 0, 320, 10, 25)}


def fixture(group, channel_mm="2.794"):
    y, angle, radius, straight, lead, width, pitch = GROUPS[group]
    a = radians(angle)
    span = 2*radius*sin(a) + straight*cos(a)
    middle = 2260 - 140 - 2*(lead + span)
    half = [(radius, angle)]
    if straight:
        half.append((straight, 0))
    half.append((radius, -angle))
    steps = [(lead, 0), *half, (middle, 0), *((s, -v) for s, v in half), (lead, 0)]
    paths = parallel(complex(micron(140), micron(y)), 0,
                     [(micron(size), turn) for size, turn in steps], 5,
                     micron(width)/1000, micron(pitch-width)/1000, channel_mm)
    return {group+str(i): [seg.editor() for seg in path] for i, path in enumerate(paths, 1)}


def seven(width_um=180, opening_um=3000):
    """Seven lanes on a 400 µm pitch through a fixed opening, 200 µm per side."""
    if type(width_um) is not int or type(opening_um) is not int:
        raise ValueError("integer micrometres required")
    radius = micron(220)
    angle = radians(60)
    straight = (micron(360)-2*radius*(1-cos(angle))) / sin(angle)
    span = 2*radius*sin(angle) + straight*cos(angle)
    lead = micron(380)
    middle = micron(2120) - 2*(lead+span)
    steps = [(lead, 0), (radius, 60), (straight, 0), (radius, -60),
             (middle, 0), (radius, -60), (straight, 0), (radius, 60), (lead, 0)]
    paths = parallel(complex(micron(140), micron(320)), 0, steps, 7,
                     width_um/1000, (400-width_um)/1000, (opening_um-400)/1000)
    return {"D"+str(i): [seg.editor() for seg in path] for i, path in enumerate(paths, 1)}
