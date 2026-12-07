#!/usr/bin/env python3
"""Sense HAT – Fireplace: a crackling log fire with flickering flames, glowing embers and rising sparks."""
import atexit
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


# How the fire works: every LED above the logs has a "heat" between 0 (cold) and
# 1 (white hot). Each frame the logs feed heat into the row just above them, the
# heat rises one row and spreads a little sideways, and it cools down on the way
# up. The heat is then turned into a colour: black, dark red, red, orange, yellow.

FRAME_DELAY = 0.07       # Seconds between two frames (about 14 per second)
COOLING = 0.06           # How much heat a pixel loses on its way up (bigger = lower flames)
COOLING_RANDOM = 0.07    # Extra random cooling, so the flames flicker
FUEL = 0.85              # Starting strength of the fire, 0.4 (embers) to 1.0 (roaring)
FUEL_STEP = 0.1          # How much one push up or down on the joystick changes FUEL
SPARK_CHANCE = 0.08      # Chance per frame that a spark flies up
SWAY_CHANCE = 0.04       # Chance per frame that a draught changes the way the flames lean

# The colours the heat goes through, from cold to hot (red, green, blue 0-255)
PALETTE = [
    (0.00, (0, 0, 0)),
    (0.15, (40, 0, 0)),
    (0.35, (150, 10, 0)),
    (0.55, (230, 60, 0)),
    (0.75, (255, 140, 10)),
    (0.90, (255, 210, 60)),
    (1.00, (255, 240, 170)),
]
LOG = (70, 30, 8)        # The wood of the logs on the bottom row
EMBER = (255, 70, 0)     # The glow between and on the logs
SPARK = (255, 170, 40)   # A spark flying up

# Bottom row: which LEDs are wood (L) and which are glowing gaps (e). The fire is
# fed only above the logs and gaps, and burns strongest in the middle.
LOGS = "LLeLLeLL"
FEED = [0.25, 0.6, 0.95, 1.0, 1.0, 0.95, 0.6, 0.25]
EDGE_COOLING = [0.10, 0.03, 0, 0, 0, 0, 0.03, 0.10]   # Extra cooling at the sides: a fire is narrower at the top


def heat_color(heat):
    """The colour for a heat between 0 and 1, blended between the PALETTE colours."""
    heat = max(0.0, min(1.0, heat))
    for (h0, c0), (h1, c1) in zip(PALETTE, PALETTE[1:]):
        if heat <= h1:
            t = (heat - h0) / (h1 - h0)
            return tuple(round(a + (b - a) * t) for a, b in zip(c0, c1))
    return PALETTE[-1][1]


def scale(color, k):
    """A colour made k times as bright (k between 0 and 1)."""
    return tuple(round(c * k) for c in color)


class Fire:
    """The heat of the 7 rows above the logs, the sparks and the draught."""

    def __init__(self):
        self.heat = [[0.0] * 8 for _ in range(7)]   # Row 0 is the top, row 6 sits on the logs
        self.fuel = FUEL
        self.sway = 0          # -1: the flames lean left, 1: right, 0: straight up
        self.flare = 0.0       # Extra heat for a short while after a new log goes on
        self.glow = [random.random() for _ in range(8)]   # How brightly each gap glows
        self.sparks = []       # [x, y, drift, life] of every spark in the air

    def add_log(self):
        """Throw a log on: the fire flares up for a moment and sends up a shower of sparks."""
        self.flare = 0.6
        for _ in range(4):
            self.spark()

    def spark(self):
        """Send one spark up from somewhere above the middle of the logs."""
        self.sparks.append([random.uniform(2, 5), 6.0, random.uniform(-0.15, 0.15), random.randint(5, 9)])

    def step(self):
        """Move the fire one frame further."""
        # A draught now and then makes the flames lean the other way
        if random.random() < SWAY_CHANCE:
            self.sway = random.choice([-1, 0, 0, 1])
        self.flare = max(0.0, self.flare - 0.03)
        fuel = min(1.2, self.fuel + self.flare)

        # 1. The logs feed the bottom row: strongest in the middle, flickering
        new = [[0.0] * 8 for _ in range(7)]
        for x in range(8):
            new[6][x] = FEED[x] * fuel * random.uniform(0.55, 1.0)

        # 2. Every other row takes the heat of the row below it, mixed with its
        #    neighbours (leaning with the draught), minus some cooling
        cooling = COOLING / max(0.4, fuel)
        for y in range(5, -1, -1):
            for x in range(8):
                below = self.heat[y + 1]
                src = x - self.sway if random.random() < 0.5 else x
                left = below[max(0, src - 1)]
                mid = below[max(0, min(7, src))]
                right = below[min(7, src + 1)]
                h = (left + 2 * mid + right) / 4
                new[y][x] = max(0.0, h - cooling * random.uniform(0.6, 1.0) - COOLING_RANDOM * random.random() - EDGE_COOLING[x])
        self.heat = new

        # 3. The glowing gaps between the logs breathe slowly
        self.glow = [max(0.3, min(1.0, g + random.uniform(-0.15, 0.15))) for g in self.glow]

        # 4. Sparks fly up, drift a little and burn out
        if random.random() < SPARK_CHANCE * fuel:
            self.spark()
        for s in self.sparks:
            s[0] += s[2]
            s[1] -= random.uniform(0.5, 0.9)
            s[3] -= 1
        self.sparks = [s for s in self.sparks if s[3] > 0 and s[1] >= 0 and 0 <= s[0] <= 7]

    def frame(self):
        """The picture of this moment as an 8x8 list of rows of colours."""
        frame = [[heat_color(h) for h in row] for row in self.heat]
        bottom = []
        for x, kind in enumerate(LOGS):
            if kind == "L":
                # Wood, lit from above by the flames
                bottom.append(tuple(min(255, round(c + 60 * self.heat[6][x])) for c in LOG))
            else:
                bottom.append(scale(EMBER, self.glow[x]))
        frame.append(bottom)
        for x, y, _, life in self.sparks:
            frame[round(y)][round(x)] = scale(SPARK, min(1.0, 0.7 + life / 15))
        return frame


def joystick(fire, sense, state):
    """Up: a bigger fire, down: a smaller one, a press: put a log on."""
    if state["no_stick"]:
        return
    try:
        events = sense.stick.get_events()
    except (AttributeError, OSError):
        state["no_stick"] = True   # No joystick to read (emulator, no access): the fire burns on its own
        return
    for event in events:
        if event.action != "pressed":
            continue
        if event.direction == "up":
            fire.fuel = min(1.0, fire.fuel + FUEL_STEP)
        elif event.direction == "down":
            fire.fuel = max(0.4, fire.fuel - FUEL_STEP)
        elif event.direction == "middle":
            fire.add_log()


def main():
    """Let the fire burn forever, one frame every FRAME_DELAY seconds."""
    sense = init(hat)
    fire = Fire()
    state = {"no_stick": False}
    next_frame = time.monotonic()
    while True:
        joystick(fire, sense, state)
        fire.step()
        sense.set_pixels(flatten(fire.frame()))
        next_frame += FRAME_DELAY
        delay = next_frame - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        else:
            next_frame = time.monotonic()   # Running behind (a busy Pi): don't try to catch up


if __name__ == "__main__":
    run(main)
