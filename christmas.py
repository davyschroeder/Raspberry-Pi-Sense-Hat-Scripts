#!/usr/bin/env python3
"""Sense HAT – Christmas: a Christmas tree with twinkling lights, a shining star, presents and falling snow."""
import atexit
import math
import os
import random
import signal
import sys
import time

try:
    from sense_hat import SenseHat
    hat = SenseHat()
except (ImportError, OSError):  # No Sense HAT library or board found: use the emulator
    from sense_emu import SenseHat
    hat = SenseHat()


# ---------------------------------------------------------------------------
# Sense HAT setup (the same in every script of this collection)
# ---------------------------------------------------------------------------
SCRIPT_DIR = os.path.dirname(os.path.realpath(__file__))


def stop_other_scripts():
    """Stop any other script from this folder that is still driving the LEDs."""
    me = os.getpid()
    stopped = False
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == me:
            continue
        try:
            with open(f"/proc/{entry}/cmdline", "rb") as f:
                args = [a.decode(errors="ignore") for a in f.read().split(b"\0") if a]
            cwd = os.readlink(f"/proc/{entry}/cwd")
        except OSError:
            continue
        if not args or "python" not in os.path.basename(args[0]):
            continue
        script = next((a for a in args[1:] if a.endswith(".py")), None)
        if script and os.path.dirname(os.path.realpath(os.path.join(cwd, script))) == SCRIPT_DIR:
            try:
                os.kill(int(entry), signal.SIGTERM)
                stopped = True
            except OSError:
                pass  # Already gone, or owned by another user
    if stopped:
        time.sleep(0.2)  # Let the old script clear the display before we draw


def init(sense, rotation=0):
    """Prepare the Sense HAT: stop other scripts, set the rotation (override with
    the SENSE_HAT_ROTATION environment variable) and clear the LEDs on exit."""
    stop_other_scripts()
    sense.set_rotation(int(os.environ.get("SENSE_HAT_ROTATION", rotation)))
    sense.clear()
    signal.signal(signal.SIGTERM, lambda signum, frame: sys.exit(0))
    atexit.register(sense.clear)
    return sense


def flatten(frame):
    """Turn an 8x8 list of rows into the flat 64-pixel list set_pixels() wants."""
    return [pixel for row in frame for pixel in row]


def run(main):
    """Run the main loop and exit quietly on Ctrl+C."""
    try:
        main()
    except KeyboardInterrupt:
        pass
# ---------------------------------------------------------------------------


# The picture: a tree in three layers with a star on top, a trunk between two
# presents, lights on the branches and snow falling around it. The joystick
# changes how the lights burn and how hard it snows.

FRAME_DELAY = 0.08       # Seconds between two frames (12.5 per second)
SNOW = 0.18              # Chance per frame that a new snowflake starts at the top
SNOW_STEP = 0.06         # How much one push up or down on the joystick changes SNOW
SNOW_MAX = 0.5

# The tree, row by row from the top: T = tree, S = star, B = trunk (bark),
# R and U = the red and the blue present, . = sky
PICTURE = [
    "...SS...",
    "...TT...",
    "..TTTT..",
    ".TTTTTT.",
    "..TTTT..",
    ".TTTTTT.",
    "TTTTTTTT",
    "RR.BB.UU",
]
# Where the lights hang (x, y) and their colour
LIGHTS = [
    (3, 2, "red"), (4, 1, "gold"), (2, 3, "blue"), (5, 3, "gold"), (4, 2, "pink"),
    (3, 4, "gold"), (1, 5, "red"), (4, 5, "blue"), (6, 5, "pink"), (2, 6, "gold"),
    (5, 6, "red"), (0, 6, "blue"), (7, 6, "gold"),
]
COLORS = {
    "red": (255, 20, 20),
    "gold": (255, 170, 20),
    "blue": (40, 90, 255),
    "pink": (255, 60, 160),
}
TREE = (0, 70, 10)           # The green of the branches
TREE_EDGE = (0, 45, 6)       # A little darker at the tips, so the layers show
TRUNK = (90, 40, 10)
PRESENT_RED = (200, 0, 20)
PRESENT_BLUE = (0, 70, 220)
RIBBON = (255, 190, 40)      # The bow on the presents shines now and then
STAR = (255, 190, 30)
STAR_FLASH = (255, 255, 200)
SNOWFLAKE = (170, 180, 200)

# The ways the lights can burn; a press on the joystick goes to the next one
MODES = ["twinkle", "chase", "steady", "rainbow"]


def mix(a, b, t):
    """A colour between a and b: t = 0 gives a, t = 1 gives b."""
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class Christmas:
    """Everything that moves: the lights, the star and the snow."""

    def __init__(self):
        self.mode = 0
        self.tick = 0
        self.snow = SNOW
        self.flakes = []                                    # [x, y, speed] of every snowflake
        self.phase = [random.random() for _ in LIGHTS]      # Where each light is in its twinkle
        self.speed = [random.uniform(0.03, 0.09) for _ in LIGHTS]

    def next_mode(self):
        self.mode = (self.mode + 1) % len(MODES)

    def step(self):
        """Move everything one frame further."""
        self.tick += 1
        self.phase = [(p + s) % 1.0 for p, s in zip(self.phase, self.speed)]
        # New snowflakes start at the top, beside the star
        if random.random() < self.snow:
            x = random.choice([0, 1, 2, 5, 6, 7])
            self.flakes.append([x, 0.0, random.uniform(0.15, 0.35)])
        for flake in self.flakes:
            flake[1] += flake[2]
            # Now and then a flake drifts sideways, but never into the tree
            if random.random() < 0.15:
                nx = flake[0] + random.choice([-1, 1])
                if 0 <= nx <= 7 and self.sky(nx, int(flake[1])):
                    flake[0] = nx
        # A flake melts away when it lands on the tree, a present or the ground
        self.flakes = [f for f in self.flakes if f[1] < 8 and self.sky(f[0], int(f[1]))]

    @staticmethod
    def sky(x, y):
        return 0 <= y <= 7 and PICTURE[y][x] == "."

    def light(self, i):
        """The colour of light i in this frame, depending on the mode."""
        x, y, name = LIGHTS[i]
        color = COLORS[name]
        mode = MODES[self.mode]
        if mode == "twinkle":
            # Each light glows up and down at its own pace, and sometimes goes out for a moment
            level = 0.5 + 0.5 * math.sin(self.phase[i] * 2 * math.pi)
            return mix(TREE, color, 0.15 + 0.85 * level)
        if mode == "chase":
            # The lights go on one after the other, from the top to the bottom
            lit = (self.tick // 2) % (len(LIGHTS) + 3)
            return color if lit - 2 <= i <= lit else mix(TREE, color, 0.2)
        if mode == "steady":
            return color
        # rainbow: every light changes colour, one after the other
        names = list(COLORS)
        return COLORS[names[(i + self.tick // 6) % len(names)]]

    def frame(self):
        """The picture of this moment as an 8x8 list of rows of colours."""
        frame = []
        for y, row in enumerate(PICTURE):
            line = []
            for x, kind in enumerate(row):
                if kind == "T":
                    edge = x == 0 or x == 7 or row[x - 1] != "T" or row[x + 1] != "T"
                    line.append(TREE_EDGE if edge else TREE)
                elif kind == "B":
                    line.append(TRUNK)
                elif kind == "R":
                    line.append(RIBBON if x == 1 and self.tick % 40 < 4 else PRESENT_RED)
                elif kind == "U":
                    line.append(RIBBON if x == 6 and (self.tick + 20) % 40 < 4 else PRESENT_BLUE)
                elif kind == "S":
                    # The star glows slowly and flashes white now and then
                    glow = 0.75 + 0.25 * math.sin(self.tick * 0.15 + x)
                    line.append(STAR_FLASH if self.tick % 50 in (0, 1) else mix((0, 0, 0), STAR, glow))
                else:
                    line.append((0, 0, 0))
            frame.append(line)
        for i, (x, y, _) in enumerate(LIGHTS):
            frame[y][x] = self.light(i)
        for x, y, _ in self.flakes:
            frame[int(y)][x] = SNOWFLAKE
        return frame


def joystick(xmas, sense, state):
    """Up: more snow, down: less snow, a press: the next way of lighting the tree."""
    if state["no_stick"]:
        return
    try:
        events = sense.stick.get_events()
    except (AttributeError, OSError):
        state["no_stick"] = True   # No joystick to read (emulator, no access): it plays on its own
        return
    for event in events:
        if event.action != "pressed":
            continue
        if event.direction == "up":
            xmas.snow = min(SNOW_MAX, xmas.snow + SNOW_STEP)
        elif event.direction == "down":
            xmas.snow = max(0.0, xmas.snow - SNOW_STEP)
        elif event.direction == "middle":
            xmas.next_mode()


def main():
    """Show the Christmas tree forever, one frame every FRAME_DELAY seconds.

    Without anyone at the joystick the lights change their pattern every minute.
    """
    sense = init(hat)
    xmas = Christmas()
    state = {"no_stick": False}
    next_frame = time.monotonic()
    while True:
        joystick(xmas, sense, state)
        if xmas.tick and xmas.tick % 750 == 0:   # 750 frames = 1 minute
            xmas.next_mode()
        xmas.step()
        sense.set_pixels(flatten(xmas.frame()))
        next_frame += FRAME_DELAY
        delay = next_frame - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        else:
            next_frame = time.monotonic()   # Running behind (a busy Pi): don't try to catch up


if __name__ == "__main__":
    run(main)
