#!/usr/bin/env python3
"""Snaky: Snake that plays itself in the terminal."""
import argparse
import base64
import heapq
import json
import math
import os
import random
import re
import signal
import struct
import sys
import time
import zlib

WINDOWS = os.name == "nt"
if WINDOWS:
    import msvcrt
else:
    import fcntl
    import select
    import termios
    import tty

SPEEDS = [("Normal", 0.05), ("Fast", 0.03), ("Insane", 0.01), ("WTF", 0.001), ("MAX", 0)]

LOGO = [
    "███████╗███╗   ██╗ █████╗ ██╗  ██╗██╗   ██╗",
    "██╔════╝████╗  ██║██╔══██╗██║ ██╔╝╚██╗ ██╔╝",
    "███████╗██╔██╗ ██║███████║█████╔╝  ╚████╔╝ ",
    "╚════██║██║╚██╗██║██╔══██║██╔═██╗   ╚██╔╝  ",
    "███████║██║ ╚████║██║  ██║██║  ██╗   ██║   ",
    "╚══════╝╚═╝  ╚═══╝╚═╝  ╚═╝╚═╝  ╚═╝   ╚═╝   ",
]

LETTERS = {
    "A": [" █████╗ ", "██╔══██╗", "███████║", "██╔══██║", "██║  ██║", "╚═╝  ╚═╝"],
    "C": [" ██████╗", "██╔════╝", "██║     ", "██║     ", "╚██████╗", " ╚═════╝"],
    "D": ["██████╗ ", "██╔══██╗", "██║  ██║", "██║  ██║", "██████╔╝", "╚═════╝ "],
    "E": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "███████╗", "╚══════╝"],
    "F": ["███████╗", "██╔════╝", "█████╗  ", "██╔══╝  ", "██║     ", "╚═╝     "],
    "P": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔═══╝ ", "██║     ", "╚═╝     "],
    "R": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔══██╗", "██║  ██║", "╚═╝  ╚═╝"],
    "S": ["███████╗", "██╔════╝", "███████╗", "╚════██║", "███████║", "╚══════╝"],
    "T": ["████████╗", "╚══██╔══╝", "   ██║   ", "   ██║   ", "   ██║   ", "   ╚═╝   "],
    "U": ["██╗   ██╗", "██║   ██║", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
}

HELP = """Usage:
  snaky [-s SPEED] [-v] [-u] [-l]
  snaky -h | --help

Flags:
  -s,  --speed SPEED    Set initial speed (default: Normal)
  -v,  --vision         Show the way it wants to go
  -u,  --hide-ui        Start with UI hidden
  -l,  --line           Draw the snake as a thin line, like in terminals that cannot show pictures
  -h,  --help           Show this help and exit

Controls:
  [UP] / [DOWN]         Change the speed
  [SPACE]               Pause or resume
  [+] / [-]             Bigger or smaller squares (starts over)
  [R]                   Start over
  [V]                   Show or hide the way it wants to go
  [H]                   Show or hide the bars
  [Q]                   Quit

Speed options:
  n, normal             Easy to follow
  f, fast               Faster
  i, insane             Very fast
  w, wtf                1000 steps a second
  m, max                No limit, as fast as it can think

Examples:
  snaky
  snaky -s fast -v
  snaky -s w -v -u
"""


# Colours

def rgb(text):
    return int(text.lstrip("#"), 16)


def mix(a, b, t):
    """a, with t of b in it"""
    out = 0
    for shift in (16, 8, 0):
        x, y = a >> shift & 255, b >> shift & 255
        out |= round(x + (y - x) * t) << shift
    return out


def apart(a, b):
    return sum(abs((a >> s & 255) - (b >> s & 255)) for s in (16, 8, 0))


class Colours:
    """The colours of the wallpaper in Caelestia, else the ones of the terminal, else some that always work"""

    def __init__(self, asked):
        state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
        self.file = os.path.join(state, "caelestia", "scheme.json") if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") else None
        self.asked = asked
        self.seen = None
        self.seen_before = False
        self.checked = 0
        self.use(self.find())

    def find(self):
        if self.file:
            try:
                self.seen = os.stat(self.file).st_mtime_ns
                with open(self.file, encoding="utf-8") as f:
                    c = json.load(f)["colours"]
                found = [rgb(c[k]) for k in ("surface", "onSurface", "primary", "error", "term3", "term2")]
                if self.seen_before or apart(self.asked.get("back", found[0]), found[0]) < 90:
                    self.seen_before = True
                    return found
                self.file = None  # This terminal does not follow the wallpaper
            except (OSError, ValueError, KeyError, TypeError):
                pass
        a = self.asked
        back, text = a.get("back", 0x11131A), a.get("text", 0xE6E9EF)
        return [back, text, a.get(2, 0x8BD17C), a.get(1, 0xF0737C), a.get(3, 0xE8CD80), a.get(4, 0x82B0EE)]

    def changed(self):
        """True when there is a new wallpaper"""
        now = time.monotonic()
        if not self.file or now - self.checked < 0.4:
            return False
        self.checked = now
        try:
            if os.stat(self.file).st_mtime_ns == self.seen:
                return False
        except OSError:
            return False
        self.use(self.find())
        return True

    def use(self, colours):
        self.back, self.text, self.main, *foods = colours
        self.food = next((c for c in foods if apart(c, self.main) > 130), foods[0])
        self.bad = foods[0]
        self.good = foods[-1]
        self.dim = mix(self.text, self.back, 0.3 if self.back & 255 > 128 else 0.45)  # On white it needs to be stronger
        self.line = mix(self.text, self.back, 0.78)
        self.dots = mix(self.main, self.back, 0.5)


# The screen: only what changed is sent to the terminal

class Screen:
    def __init__(self, width, height, back):
        self.width, self.height = width, height
        self.back = back
        self.layers = {"field": {}, "logo": {}, "bars": {}, "card": {}}  # The later ones cover the others
        self.shown = [None] * (width * height)
        self.dirty = set(range(width * height))
        term = os.environ.get("TERM", "")
        self.full = WINDOWS or os.environ.get("COLORTERM") in ("truecolor", "24bit") or "kitty" in term or "direct" in term
        self.codes = {}

    def layer(self, name, lines):
        """lines: (x, y, [(text, colour, bold)])"""
        new = {}
        for x, y, parts in lines:
            if not 0 <= y < self.height:
                continue
            for text, colour, bold in parts:
                for ch in text:
                    if 0 <= x < self.width:
                        new[y * self.width + x] = (ch, colour, -1, bold)
                    x += 1
        self.show(name, new)

    def show(self, name, new):
        old = self.layers.get(name, {})
        if new != old:
            self.dirty.update(i for i in {*old, *new} if old.get(i) != new.get(i))
            self.layers[name] = new

    def code(self, colour, ground):
        key = (colour, ground)
        if key not in self.codes:
            kind = 48 if ground else 38
            if colour < 0:
                text = f"{kind + 1}"
            elif self.full:
                text = f"{kind};2;{colour >> 16 & 255};{colour >> 8 & 255};{colour & 255}"
            else:
                r, g, b = (colour >> s & 255 for s in (16, 8, 0))
                if max(r, g, b) - min(r, g, b) < 12:
                    grey = round(((r + g + b) / 3 - 8) / 10)
                    text = f"{kind};5;{232 + min(23, max(0, grey))}"
                else:
                    r, g, b = (0 if v < 48 else 1 if v < 115 else (v - 35) // 40 for v in (r, g, b))
                    text = f"{kind};5;{16 + 36 * r + 6 * g + b}"
            self.codes[key] = text
        return self.codes[key]

    def draw(self):
        out = []
        width, last, style = self.width, -2, None
        layers = [l for l in self.layers.values() if l]
        for i in sorted(self.dirty):
            for layer in reversed(layers):
                if i in layer:
                    cell = layer[i]
                    break
            else:
                cell = (" ", -1, -1, False)
            if cell == self.shown[i]:
                continue
            self.shown[i] = cell
            if i != last + 1 or i % width == 0:
                out.append(f"\x1b[{i // width + 1};{i % width + 1}H")
            if cell[1:] != style:
                style = cell[1:]
                out.append(f"\x1b[{1 if cell[3] else 22};{self.code(cell[1], False)};{self.code(cell[2], True)}m")
            out.append(cell[0])
            last = i
        self.dirty.clear()
        if out:
            sys.stdout.write("\x1b[?2026h" + "".join(out) + "\x1b[?2026l")  # All at once, so nothing flickers
            sys.stdout.flush()


class Terminal:
    """Keys in, and the terminal as it was afterwards"""

    def __enter__(self):
        self.asked = {}
        self.pictures = False
        if WINDOWS:
            os.system("")  # Switches the colour codes on
            sys.stdout.reconfigure(encoding="utf-8")
        else:
            self.fd = sys.stdin.fileno()
            self.before = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
            self.ask()
        sys.stdout.write("\x1b[?1049h\x1b[?25l\x1b[?7l\x1b[2J")
        sys.stdout.flush()
        return self

    def __exit__(self, *_):
        try:
            sys.stdout.write(("\x1b_Ga=d,d=A,q=2\x1b\\" if self.pictures else "") + "\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
            sys.stdout.flush()
            if not WINDOWS:
                termios.tcsetattr(self.fd, termios.TCSAFLUSH, self.before)
        except (OSError, termios.error if not WINDOWS else OSError):
            pass  # The terminal is gone

    def ask(self):
        """Which colours does the terminal have? The last question is one that every terminal answers"""
        sys.stdout.write("\x1b]10;?\x07\x1b]11;?\x07" + "".join(f"\x1b]4;{n};?\x07" for n in range(1, 5)) )
        known = "kitty" in os.environ.get("TERM", "") or "ghostty" in os.environ.get("TERM", "")
        if known:  # Can it show pictures?
            sys.stdout.write("\x1b_Gi=31,s=1,v=1,a=q,t=d,f=24;AAAA\x1b\\")
        sys.stdout.write("\x1b[c")
        sys.stdout.flush()
        answer, end = b"", time.monotonic() + 0.4
        while time.monotonic() < end and not re.search(rb"\x1b\[\?[\d;]*c", answer):
            if select.select([self.fd], [], [], 0.05)[0]:
                answer += os.read(self.fd, 4096)
        self.pictures = b"\x1b_Gi=31;OK" in answer
        for what, r, g, b in re.findall(rb"\x1b\](10|11|4;\d+);rgb:([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)", answer):
            colour = int(b"".join((v * 2)[:2] for v in (r, g, b)), 16)
            self.asked[{b"10": "text", b"11": "back"}.get(what) or int(what[2:])] = colour

    def keys(self):
        found = []
        if WINDOWS:
            while msvcrt.kbhit():
                k = msvcrt.getwch()
                if k in "\x00\xe0":
                    k = {"H": "up", "P": "down"}.get(msvcrt.getwch(), "")
                found.append({"\r": "enter", " ": "space", "\x03": "q"}.get(k, k.lower()))
            return found
        data = b""
        while select.select([self.fd], [], [], 0)[0]:
            more = os.read(self.fd, 1024)
            if not more:
                return ["q"]  # The terminal is gone
            data += more
        for k in re.findall(r"\x1b[\[O][\d;]*[A-Za-z~]|.", data.decode("utf-8", "ignore"), re.S):
            if len(k) > 1:
                found.append({"A": "up", "B": "down"}.get(k[-1], ""))
            else:
                found.append({"\n": "enter", "\r": "enter", " ": "space"}.get(k, k.lower()))
        return found


# The rules and the brain

class Game:
    """The rules. Every cell remembers the step in which the head entered it, so it is easy to say when it is free again."""

    def __init__(self, width, height, walls=(), length=10):
        self.width, self.height = width, height
        self.size = width * height
        self.walls = set(walls)
        self.near = [[] for _ in range(self.size)]
        for c in range(self.size):
            if c in self.walls:
                continue
            x, y = c % width, c // width
            for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if 0 <= nx < width and 0 <= ny < height and ny * width + nx not in self.walls:
                    self.near[c].append(ny * width + nx)
        self.cells = [c for c in range(self.size) if c not in self.walls]
        self.area = len(self.cells)
        self.length = max(2, min(length, self.area // 3))
        self.body = self.start()
        self.length = self.first = len(self.body)
        self.step = self.length
        self.entered = [-10 ** 9] * self.size
        for i, c in enumerate(self.body):
            self.entered[c] = self.step - i
        self.old_tail = None
        self.score = 0
        self.hungry = 0  # Steps since the last food
        self.pause = 0  # Steps until it looks for a way again
        self.loop = None  # Late in the game: which cell comes after which when it follows its own tail
        self.idea = None
        self.plan = []
        self.mood = "ready"
        self.food = self.new_food()

    def start(self):
        """A free line close to the middle, or a short snake where there is no room for one"""
        w, h = self.width, self.height
        for length in range(self.length, 1, -1):
            for y in sorted(range(h), key=lambda y: abs(y - h // 2)):
                for head in sorted(range(length - 1, w), key=lambda x: abs(x - w // 2)):
                    line = [y * w + head - i for i in range(length)]
                    if not self.walls.intersection(line):
                        return line
        return self.cells[:1]

    def new_food(self):
        gone = self.step - self.length
        free = [c for c in self.cells if self.entered[c] <= gone]
        return random.choice(free) if free else None

    def move(self):
        """One step. False when there is nowhere left to go"""
        to = self.think()
        if to is None:
            return False
        self.step += 1
        self.hungry += 1
        self.entered[to] = self.step
        self.body.insert(0, to)
        if to == self.food:
            self.length += 1
            self.score += 1
            self.hungry = 0
            self.old_tail = None
            self.food = self.new_food()
        else:
            self.old_tail = self.body.pop()
        return True

    # How it thinks

    def think(self):
        if self.food is None:
            return None
        if self.plan:
            return self.plan.pop(0)
        head = self.body[0]
        late = self.length > self.area * (0.7 if self.area > 1000 else 0.5) and self.hungry <= 200 * self.area
        if not late:
            self.loop = None
        elif (self.loop or self.close(head)):
            return self.follow(head)
        best = None
        self.pause -= 1
        for path in self.ways(head) if self.pause < 0 else ():
            cost = self.judge(path)
            if cost is not None and (best is None or cost < best[0]):
                best = (cost, path)
        if not best and self.pause < 0:
            for path in self.detours(head):
                if self.judge(path) is not None:
                    best = (0, path)
                    break
        if best:
            self.mood = "hunting"
            self.plan = best[1]
            return self.plan.pop(0)
        if self.pause < 0:
            self.pause = self.length // 32  # The field has to change first, and looking every time makes it slow
        return self.wait(head)

    def detours(self, head):
        """Ways to the food by way of some other place"""
        food = self.food
        for _ in range(6):
            by = random.choice(self.cells)
            if self.entered[by] > self.step - self.length or by == food:
                continue
            first = self.reach(head, by, self.entered, self.step)
            if not first or food in first:
                continue
            entered, step = self.entered[:], self.step
            for c in first:
                step += 1
                entered[c] = step
            second = self.reach(by, food, entered, step)
            if second:
                yield first + second

    def reach(self, start, goal, entered, step, turned=False):
        near = self.near
        now = step - self.length  # Its own body moves out of the way meanwhile
        came = {start: None}
        edge = [start]
        while edge:
            now += 1
            following = []
            for c in edge:
                for n in (reversed(near[c]) if turned else near[c]):
                    if n not in came and entered[n] <= now:
                        came[n] = c
                        if n == goal:
                            return self.trace(came, n)
                        following.append(n)
            edge = following
        return None

    def ways(self, head):
        """Different ways to the food: the shortest ones, and ones that stay close to walls and its own body"""
        seen = set()
        for path in (self.reach(head, self.food, self.entered, self.step), self.reach(head, self.food, self.entered, self.step, True), self.snug(head, 1.0), self.snug(head, 4.0)):
            if path and tuple(path) not in seen:
                seen.add(tuple(path))
                yield path

    def snug(self, head, weight):
        entered, near, food = self.entered, self.near, self.food
        gone = self.step - self.length
        came, cost, heap = {head: None}, {head: 0}, [(0, 0, head)]
        done = set()
        while heap:
            total, steps, c = heapq.heappop(heap)
            if c in done:
                continue
            done.add(c)
            if c == food:
                return self.trace(came, c)
            for n in near[c]:
                if n in done or entered[n] > gone + steps + 1:
                    continue
                open_sides = 0
                for m in near[n]:
                    if entered[m] <= gone:
                        open_sides += 1
                new = total + 1 + weight * open_sides
                if new < cost.get(n, 1e9):
                    cost[n] = new
                    came[n] = c
                    heapq.heappush(heap, (new, steps + 1, n))
        return None

    @staticmethod
    def trace(came, c):
        path = []
        while came[c] is not None:
            path.append(c)
            c = came[c]
        path.reverse()
        return path

    def judge(self, path):
        """Plays the way in its head. None when it could be stuck afterwards, else how bad the field looks then"""
        entered = self.entered[:]
        step = self.step
        for c in path:
            step += 1
            if entered[c] > step - self.length:
                return None
            entered[c] = step
        length = self.length + 1
        if length < self.area and not self.escapes(path[-1], entered, step, length, 1):  # One to spare, the next food can lie on that way
            return None
        gone = step - length
        near = self.near
        holes = 0
        for c in self.cells:
            if entered[c] <= gone:
                open_sides = 0
                for n in near[c]:
                    if entered[n] <= gone:
                        open_sides += 1
                if open_sides == 0:
                    holes += 3
                elif open_sides == 1:
                    holes += 1
        return len(path) + holes * 2

    def escapes(self, head, entered, step, length, spare=0, avoid=-1):
        """Can it reach a part of its own body just when that part has moved on? Then it can follow itself for ever"""
        near = self.near
        gone = now = step - length
        now -= spare
        seen = {head, avoid}
        edge = [head]
        while edge:
            now += 1
            following = []
            for c in edge:
                for n in near[c]:
                    if n not in seen:
                        since = entered[n]
                        if since <= gone:
                            seen.add(n)
                            following.append(n)
                        elif since <= now:
                            return True
            edge = following
        return False

    # The end of the game: it follows its own tail round and round, which is always safe, and bends that loop until it
    # goes through the food

    def close(self, head):
        """Makes a loop out of its body and the shortest way back to it"""
        entered, near = self.entered, self.near
        gone = now = self.step - self.length
        came = {head: None}
        edge = [head]
        while edge:
            now += 1
            following = []
            for c in edge:
                for n in near[c]:
                    if n in came:
                        continue
                    if entered[n] <= gone:
                        came[n] = c
                        following.append(n)
                    elif entered[n] <= now:
                        ring = self.body[self.step - entered[n]::-1] + self.trace(came, c)
                        self.loop, self.back = [-1] * self.size, [-1] * self.size
                        for a, b in zip(ring, ring[1:] + ring[:1]):
                            self.loop[a], self.back[b] = b, a
                        self.idea, self.look = None, 0
                        if self.works(head):
                            return True
                        self.loop = None
                        return False
            edge = following
        return False

    def works(self, head):
        """Goes round the loop once in its head. After that every round is the same"""
        loop, entered = self.loop, self.entered[:]
        step, length, food, c = self.step, self.length, self.food, loop[head]
        if c < 0:
            return False
        first = step
        more = max(0, min(3, self.size - loop.count(-1) - length))  # Food can turn up on the way and make it longer
        while True:
            step += 1
            if entered[c] > step - length - more:
                return False
            entered[c] = step
            if c == food:
                length += 1
                if length >= self.area:
                    return True
                more = max(0, more - 1)
                food = None
            if c == head:
                return step - first >= length or length >= self.area
            c = loop[c]
            if step - first > self.size:
                return False

    def follow(self, head):
        loop, food = self.loop, self.food
        if loop[head] < 0 or self.entered[loop[head]] > self.step + 1 - self.length:  # Cannot go on like that
            self.loop = None
            return self.wait(head)
        self.look -= 1
        if self.look < 0:
            if self.idea:
                self.use_idea(head)
            if not self.idea and (loop[food] < 0 or -1 in loop):
                self.bend(head)
            self.look = self.length // (200 if -1 in loop else 1)
        self.mood = "waiting" if loop[food] < 0 else "hunting"
        if loop[food] >= 0:
            c = loop[head]
            plan = [c]
            while c != food:
                c = loop[c]
                plan.append(c)
            self.plan = plan[:max(1, self.look + 1)]
            self.look -= len(self.plan)
            return self.plan.pop(0)
        return loop[head]

    def put(self, a, b, log):
        """b comes after a from now on"""
        log.append((a, self.loop[a], b, self.back[b]))
        self.loop[a], self.back[b] = b, a

    def drop(self, c, log):
        log.append((c, self.loop[c], c, self.back[c]))
        self.loop[c] = self.back[c] = -1

    def undo(self, log):
        for a, after, b, before in reversed(log):
            self.loop[a], self.back[b] = after, before

    def use_idea(self, head):
        """A new loop can only be used when the cells it needs are free in time, and that depends on where the head is"""
        now = {c: (self.loop[c], self.back[c]) for c in self.idea}
        for c, (after, before) in self.idea.items():
            self.loop[c], self.back[c] = after, before
        self.tries -= 1
        if self.works(head):
            self.idea = None
            return True
        for c, (after, before) in now.items():
            self.loop[c], self.back[c] = after, before
        if self.tries <= 0:
            self.idea = None
        return False

    def bend(self, head):
        """Changes the loop a little at a time around a cell it misses, until it reaches the food or more of the field"""
        loop, back, near, food = self.loop, self.back, self.near, self.food
        missing = [c for c in self.cells if loop[c] < 0]
        if not missing or len(missing) == 1 and missing[0] != food and self.corner(missing[0]):
            return
        away = loop[food] < 0
        for attempt in range(40):
            h = food if away and attempt % 3 else random.choice(missing)
            log, gain, start = [], 0, h
            if random.random() < 0.4:
                self.switch(random.choice(near[h]), log)
            for _ in range(random.randint(1, 10)):
                todo = []
                for g in near[h]:
                    if loop[g] < 0:  # Two free cells next to each other fit in anywhere beside them
                        for a in near[h]:
                            if loop[a] >= 0:
                                for b in (loop[a], back[a]):
                                    if b in near[g]:
                                        todo.append((2, a, b, g))
                    else:
                        z = loop[g]
                        y = loop[z]
                        if y != h and y in near[h]:  # A corner: the loop can go through this cell and leave the other one out
                            todo.append((0, g, z, y))
                        for c, d in ((g, z), (back[g], g)):
                            a, b = back[c], loop[d]
                            if a in near[b] and a != d:  # A bump that can be left out
                                todo.append((-2, a, b, c))
                if not todo:
                    break
                grow = [t for t in todo if t[0] == 2]
                kind, a, b, c = random.choice(grow or todo)
                if kind == 2:
                    if loop[a] == b:
                        self.put(a, h, log), self.put(h, c, log), self.put(c, b, log)
                    else:
                        self.put(b, c, log), self.put(c, h, log), self.put(h, a, log)
                    spot = None
                elif kind == 0:
                    self.drop(b, log), self.put(a, h, log), self.put(h, c, log)
                    spot = b
                else:
                    d = loop[c]
                    self.drop(c, log), self.drop(d, log), self.put(a, b, log)
                    spot = h
                gain += kind
                if (loop[food] >= 0) if away else (gain > 0 and loop[food] >= 0):
                    break
                if gain > 0:
                    break
                if spot is None:
                    break
                h = spot if random.random() < 0.7 else random.choice([n for n in near[spot] if loop[n] < 0] or [spot])
            good = gain > 0 and (away or loop[food] >= 0) or away and loop[food] >= 0
            if not good and gain == 0 and log and (away or loop[food] >= 0):
                good = self.closer(start, log, missing)
            if good and self.works(head):
                return
            if good:
                self.idea = {c: (loop[c], back[c]) for t in log for c in (t[0], t[2])}
                self.tries = 200
            self.undo(log)
            if good:
                return

    def corner(self, h):
        """Could the loop go through this cell and leave out the one diagonal to it instead?"""
        loop, near = self.loop, self.near[h]
        return any(loop[g] >= 0 and loop[loop[g]] != h and loop[loop[g]] in near for g in near)

    def closer(self, h, log, missing):
        """Two cells the loop misses can only be taken in together, so they have to come closer to each other"""
        width = self.width
        left = {c for t in log for c in (t[0], t[2]) if self.loop[c] < 0}
        fresh = [c for c in left if c not in missing]
        if len(fresh) != 1 or self.loop[h] < 0:
            return False
        x, y = h % width, h // width
        nx, ny = fresh[0] % width, fresh[0] // width
        others = [(c % width, c // width) for c in missing if c != h and (c % width + c // width + x + y) % 2]
        if not others:  # A single one is always left on a field with an odd number of cells. It only has to sit at a corner
            return self.corner(fresh[0]) or random.random() < 0.2
        before = min(abs(x - a) + abs(y - b) for a, b in others)
        after = min(abs(nx - a) + abs(ny - b) for a, b in others)
        return after < before or random.random() < 0.03

    def switch(self, a, log):
        """Cuts a piece off the loop and puts it back in at another place"""
        loop, near = self.loop, self.near
        b = loop[a]
        if b < 0:
            return
        for d in near[a]:
            c = self.back[d]
            if d == b or c < 0 or c == a or c not in near[b]:
                continue
            piece = [b]
            while piece[-1] != c and len(piece) < 400:
                piece.append(loop[piece[-1]])
            if piece[-1] != c:
                continue
            inside = set(piece)
            if a in inside:
                continue
            places = []
            for p, q in zip(piece, piece[1:]):
                for s in near[p]:
                    r = self.back[s]
                    if s not in inside and r >= 0 and r not in inside and r in near[q]:
                        places.append((p, q, r, s))
            if places:
                p, q, r, s = random.choice(places)
                self.put(a, d, log), self.put(c, b, log)
                self.put(p, s, log), self.put(r, q, log)
                return

    def wait(self, head):
        """No safe way to the food yet: stay alive and tidy up until there is one"""
        gone = self.step - self.length
        moves = [n for n in self.near[head] if self.entered[n] <= gone + 1]
        if not moves:
            self.mood = "stuck"
            return None
        safe = []
        for n in moves:
            before = self.entered[n]
            self.entered[n] = self.step + 1
            grown = self.length + (n == self.food)
            if self.escapes(n, self.entered, self.step + 1, grown, 0, self.food) or self.escapes(n, self.entered, self.step + 1, grown, 1):
                safe.append(n)
            self.entered[n] = before
        if self.hungry > 10 * self.area:  # Better a risk than going round for ever
            path = self.reach(head, self.food, self.entered, self.step)
            if path:
                self.mood = "risky"
                self.plan = path
                return self.plan.pop(0)
        if not safe:
            self.mood = "risky"
            return max(moves, key=lambda n: self.room(n))
        self.mood = "waiting"
        if self.hungry > self.area and random.random() < 0.15:
            return random.choice(safe)
        return max(safe, key=lambda n: self.taste(n, gone))  # Close to walls and itself, and out of the way of the food

    def taste(self, n, gone):
        x, y = n % self.width, n // self.width
        fx, fy = self.food % self.width, self.food // self.width
        open_sides = sum(self.entered[m] <= gone for m in self.near[n])
        return (abs(x - fx) + abs(y - fy) - open_sides, random.random())

    def room(self, start):
        gone = self.step - self.length
        seen, edge = {start}, [start]
        while edge:
            c = edge.pop()
            for n in self.near[c]:
                if n not in seen and self.entered[n] <= gone:
                    seen.add(n)
                    edge.append(n)
        return len(seen)


# Drawing the game

# Links: 1 right, 2 left, 4 down, 8 up. Two characters for every square, so that it is about as wide as it is high
LINES = {1: "╶─", 2: "╴ ", 3: "──", 4: "╷ ", 8: "╵ ", 12: "│ ", 5: "╭─", 6: "╮ ", 9: "╰─", 10: "╯ "}
HEADS = {1: "◀─", 2: "▶ ", 4: "▲ ", 8: "▼ "}


class Field:
    """A game in a frame"""

    def __init__(self, screen, top, height, colours, hole=None, length=10):
        self.screen, self.colours = screen, colours
        self.across, self.down = (screen.width - 3) // 2, height - 2
        self.left, self.top = (screen.width - self.across * 2 - 3) // 2, top
        walls = set()
        if hole:
            x1, y1, x2, y2 = hole
            walls = {y * self.across + x for y in range(self.down) for x in range(self.across)
                     if self.left + 2 + x * 2 >= x1 - 1 and self.left + 2 + x * 2 <= x2 and y1 <= self.top + 1 + y < y2}
        self.game = Game(self.across, self.down, walls, length)
        self.pulses = []
        self.faded = 0
        self.tint = None
        self.border = {}

    def frame(self):
        wide, line = self.across * 2 + 1, self.colours.line
        self.border = {}
        rows = [(self.top, "╭" + "─" * wide + "╮"), (self.top + self.down + 1, "╰" + "─" * wide + "╯")]
        for y, text in rows:
            for i, ch in enumerate(text):
                self.border[y * self.screen.width + self.left + i] = (ch, line, -1, False)
        for y in range(self.top + 1, self.top + self.down + 1):
            for x in (self.left, self.left + wide + 1):
                self.border[y * self.screen.width + x] = ("│", line, -1, False)

    repaint = frame

    def move(self):
        return self.game.move()

    @staticmethod
    def link(a, b):
        return {1: 1, -1: 2}.get(b - a) or (4 if b > a else 8)

    def draw(self, now, vision=False):
        game, c, body = self.game, self.colours, self.game.body
        last, new = len(body) - 1, dict(self.border)
        across, width, start = self.across, self.screen.width, (self.top + 1) * self.screen.width + self.left + 2

        def put(cell, text, colour):
            i = start + cell // across * width + cell % across * 2
            new[i] = (text[0], colour, -1, True)
            new[i + 1] = (text[1], colour, -1, True)
        if vision:
            for cell in game.plan:
                put(cell, "· ", c.dots)
        if game.food is not None:
            put(game.food, "● ", c.food if now % 1 < 0.6 else mix(c.food, c.back, 0.3))
        colour = c.main if self.tint is None else self.tint
        for i in range(last + 1 - self.faded):
            links = (self.link(body[i], body[i - 1]) if i else 0) | (self.link(body[i], body[i + 1]) if i < last else 0)
            wave = mix(c.main, c.food, 0.8) if self.pulses and any(0 <= i - p < 6 for p in self.pulses) else colour
            put(body[i], HEADS.get(links, "● ") if i == 0 else LINES.get(links, "  "), wave)
        self.screen.show("field", new)


# Drawing the game with real pictures, in terminals that can (kitty, Ghostty). The pictures are made once, afterwards the
# terminal only hears where to put them

def painted(width, height, layers):
    """RGBA. layers: (distance, colour, opacity), where distance(x, y) says how far outside the shape a point is"""
    out = bytearray(width * height * 4)
    i = 0
    for y in range(height):
        for x in range(width):
            r = g = b = a = 0.0
            for distance, colour, opacity in layers:
                d = distance(x + 0.5, y + 0.5)
                if d >= 0.5:
                    continue
                s = opacity if d <= -0.5 else (0.5 - d) * opacity
                left = 1 - s
                r = (colour >> 16) * s + r * left
                g = (colour >> 8 & 255) * s + g * left
                b = (colour & 255) * s + b * left
                a = s + a * left
            if a:
                out[i], out[i + 1], out[i + 2], out[i + 3] = round(r / a), round(g / a), round(b / a), round(a * 255)
            i += 4
    return bytes(out)


def turned(data, size):
    """A square picture, a quarter to the right"""
    rows = [data[y * size * 4:(y + 1) * size * 4] for y in range(size)]
    return b"".join(rows[size - 1 - x][y * 4:y * 4 + 4] for y in range(size) for x in range(size))


def circle(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) - r


def stick(x1, y1, x2, y2, r):
    """A line with round ends"""
    dx, dy = x2 - x1, y2 - y1
    long = dx * dx + dy * dy or 1

    def distance(x, y):
        t = max(0, min(1, ((x - x1) * dx + (y - y1) * dy) / long))
        return math.hypot(x - x1 - dx * t, y - y1 - dy * t) - r
    return distance


class Pictures:
    """Sends pictures to the terminal and remembers where they are, so only changes are sent"""

    def __init__(self, cell):
        self.cell = cell  # Size of a character in pixels
        self.shown = {}
        self.out = []

    def load(self, number, width, height, data, kind=32):
        data = base64.standard_b64encode(zlib.compress(data, 1))
        head = f"a=t,q=2,f={kind},o=z,i={number},s={width},v={height},"
        for i in range(0, len(data), 4096):
            more = int(i + 4096 < len(data))
            self.out.append(f"\x1b_G{head}m={more};{data[i:i + 4096].decode()}\x1b\\")
            head = ""

    def show(self, wanted):
        """wanted: {(picture, copy): (x, y, layer, part of the picture or None)}"""
        cw, ch = self.cell
        for key in self.shown.keys() - wanted.keys():
            self.out.append(f"\x1b_Ga=d,d=i,q=2,i={key[0]},p={key[1]}\x1b\\")
        for key, place in wanted.items():
            if self.shown.get(key) == place:
                continue
            x, y, layer, part = place
            cut = "" if part is None else "x=%d,y=%d,w=%d,h=%d," % part
            self.out.append(f"\x1b[{y // ch + 1};{x // cw + 1}H\x1b_Ga=p,q=2,C=1,i={key[0]},p={key[1]},{cut}X={x % cw},Y={y % ch},z={layer}\x1b\\")
        self.shown = wanted

    def clear(self):
        self.shown = {}
        self.out.append("\x1b_Ga=d,d=A,q=2\x1b\\")

    def flush(self):
        if self.out:
            sys.stdout.write("\x1b[?2026h" + "".join(self.out) + "\x1b[?2026l")
            sys.stdout.flush()
            self.out = []


class Board:
    """A game in a frame, with a round snake that glides. Without a board behind it, so it stays a terminal program"""

    FOOD, DOT, SHADE, FLAT, UPRIGHT, HEADS = 1, 5, 6, 10, 20, 30  # FLAT, UPRIGHT and HEADS come in several colours
    WAYS = {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}

    def __init__(self, screen, top, height, colours, pictures, zoom=0, hole=None, length=4):
        self.screen, self.colours, self.pictures = screen, colours, pictures
        cw, ch = pictures.cell
        wide, high = (screen.width - 4) * cw, (height - 2) * ch
        side = self.side = int(max(14, min(ch * 1.5 * 1.25 ** zoom, wide / 6, high / 5)))
        self.across, self.down = wide // side, high // side
        columns, rows = math.ceil(self.across * side / cw) + 2, math.ceil(self.down * side / ch)
        self.edge = ((screen.width - columns - 2) // 2, top + (height - rows - 2) // 2, columns, rows)
        self.x = (self.edge[0] + 1) * cw + (columns * cw - self.across * side) // 2
        self.y = (self.edge[1] + 1) * ch + (rows * ch - self.down * side) // 2
        walls = set()
        if hole:
            x1, y1, x2, y2 = (v * s for v, s in zip(hole, (cw, ch, cw, ch)))
            walls = {y * self.across + x for y in range(self.down) for x in range(self.across)
                     if self.x + (x + 1) * side > x1 and self.x + x * side < x2 and self.y + (y + 1) * side > y1 and self.y + y * side < y2}
        self.game = Game(self.across, self.down, walls, length)
        self.pulses, self.tint, self.faded = [], None, 0  # For the ending
        self.glide = 1.0  # How far it is from the last square to the next one
        self.shade = False
        self.fed = None
        self.repaint()

    def frame(self):
        x, y, columns, rows = self.edge
        line = self.colours.line
        cells = [(x, y, [("╭" + "─" * columns + "╮", line, False)]), (x, y + rows + 1, [("╰" + "─" * columns + "╯", line, False)])]
        for i in range(1, rows + 1):
            cells += [(x, y + i, [("│", line, False)]), (x + columns + 1, y + i, [("│", line, False)])]
        self.screen.layer("field", cells)

    def repaint(self):
        self.frame()
        c, side, p = self.colours, self.side, self.pictures
        r = self.r = max(3, round(side * 0.36))  # Whole pixels, so the pieces join without bumps
        room = self.room = math.ceil(r) + 1
        p.clear()
        # The body: a line with round ends from the middle of one square to the middle of the next
        long, thick = side + 2 * room, 2 * room
        reds = (c.bad, 0xE01B24, 0x8E0F18)
        self.red = next((red for red in reds if apart(red, c.main) > 130), max(reds, key=lambda red: apart(red, c.main)))
        shades = (c.main, self.red, mix(c.main, c.food, 0.8), c.line)  # Normal, trapped, the wave after winning, fading away
        for n, colour in enumerate(shades):
            flat = painted(long, thick, [(stick(room, room, room + side, room, r), colour, 1)])
            p.load(self.FLAT + n, long, thick, flat)
            p.load(self.UPRIGHT + n, thick, long, b"".join(flat[(x * long + y) * 4:(x * long + y) * 4 + 4] for y in range(long) for x in range(thick)))
        # The head, looking right: in the same colours
        size = self.head = 2 * (math.ceil(r) + 1)
        m = size / 2
        for n, colour in enumerate(shades):
            data = painted(size, size, [(circle(m, m, r), colour, 1)] + [(circle(m + side * 0.06, m + s * side * 0.16, side * 0.085), c.back, 1) for s in (-1, 1)])
            for way in range(4):
                p.load(self.HEADS + n * 4 + way, size, size, data)
                data = turned(data, size)
        # The food, also other sizes for when it appears
        size = 2 * math.ceil(side * 0.4)
        for n, scale in enumerate((0.3, 0.36, 0.22, 0.12)):
            p.load(self.FOOD + n, size, size, painted(size, size, [(circle(size / 2, size / 2, side * scale), c.food, 1)]))
        size = 2 * math.ceil(side * 0.12)
        p.load(self.DOT, size, size, painted(size, size, [(circle(size / 2, size / 2, side * 0.1), c.main, 0.55)]))
        self.shade_loaded = False  # Only made when it is needed

    def move(self):
        return self.game.move()

    def middle(self, cell):
        return self.x + cell % self.across * self.side + self.side // 2, self.y + cell // self.across * self.side + self.side // 2

    def part(self, a, b, share, shade):
        """The body from the middle of square a on, as far as it goes towards b"""
        (ax, ay), (bx, by) = self.middle(a), self.middle(b)
        side, room = self.side, self.room
        far = round(side * share)
        if bx > ax:
            return self.FLAT + shade, (ax, ay - room, -5, (room + side - far, 0, far + room, 2 * room))
        if bx < ax:
            return self.FLAT + shade, (ax - far - room, ay - room, -5, (0, 0, far + room, 2 * room))
        if by > ay:
            return self.UPRIGHT + shade, (ax - room, ay, -5, (0, room + side - far, 2 * room, far + room))
        return self.UPRIGHT + shade, (ax - room, ay - far - room, -5, (0, 0, 2 * room, far + room))

    def draw(self, now, vision=False):
        game, p, body, side, room = self.game, self.pictures, self.game.body, self.side, self.room
        across, half = self.across, self.side // 2
        x0, y0 = self.x + half - room, self.y + half - room
        glide = max(0.0, min(1.0, self.glide)) if len(body) > 1 else 1.0
        new = {}
        # Whole pieces, each one belongs to the square that is further right or further down
        length = len(body)
        shown = length - self.faded
        basic = 0 if self.tint is None else 3 if self.tint == self.colours.line else 1
        wave = {int(p) + i for p in self.pulses for i in range(6)}
        last = body[1] if length > 1 else body[0]
        for i in range(2, shown):
            c = body[i]
            left = c if c < last else last
            shade = 2 if i in wave else basic
            new[((self.FLAT if abs(c - last) == 1 else self.UPRIGHT) + shade, left + 1)] = (x0 + left % across * side, y0 + left // across * side, -5, None)
            last = c
        spare = game.size + 1
        shade = 2 if 0 in wave else basic
        if length > 1:
            if glide > 0 and shown > 1:
                number, place = self.part(body[1], body[0], glide, shade)
                new[(number, spare)] = place
            if game.old_tail is not None and glide < 1 and not self.faded and game.old_tail in game.near[body[-1]]:
                number, place = self.part(body[-1], game.old_tail, 1 - glide, basic)
                new[(number, spare + 1)] = place
            (ax, ay), (bx, by) = self.middle(body[1]), self.middle(body[0])
            way = self.WAYS.get(((bx > ax) - (bx < ax), (by > ay) - (by < ay)), 0)
        else:
            (ax, ay), way = self.middle(body[0]), 0
            bx, by = ax, ay
        h = self.head // 2
        if shown > 0:
            new[(self.HEADS + shade * 4 + way, 1)] = (ax + round((bx - ax) * glide) - h, ay + round((by - ay) * glide) - h, -3, None)
        if game.food is not None:
            if self.fed is None or self.fed[0] != game.food:
                self.fed = (game.food, now)
            age = now - self.fed[1]
            n = 3 if age < 0.04 else 2 if age < 0.08 else 1 if age < 0.16 else 0
            x, y = self.middle(game.food)
            h = math.ceil(side * 0.4)
            new[(self.FOOD + n, 1)] = (x - h, y - h, -4, None)
        if vision:
            h = math.ceil(side * 0.12)
            for c in game.plan:
                if c != game.food:
                    x, y = self.middle(c)
                    new[(self.DOT, c + 1)] = (x - h, y - h, -6, None)
        if self.shade:
            width, height = across * side, self.down * side
            if not self.shade_loaded:
                self.shade_loaded = True
                p.load(self.SHADE, width, height, (self.colours.back.to_bytes(3, "big") + b"\xde") * (width * height))
            new[(self.SHADE, 1)] = (self.x, self.y, -2, None)
        p.show(new)


# Everything around it

class Best:
    def __init__(self):
        folder = os.environ.get("LOCALAPPDATA") if WINDOWS else os.environ.get("XDG_STATE_HOME")
        self.path = os.path.join(folder or os.path.expanduser("~/.local/state"), "snaky", "best.json")
        try:
            with open(self.path, encoding="utf-8") as f:
                self.score = int(json.load(f)["best"])
        except (OSError, ValueError, KeyError, TypeError):
            self.score = 0

    def add(self, score):
        if score <= self.score:
            return False
        self.score = score
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".new", "w", encoding="utf-8") as f:
                json.dump({"best": score}, f)
            os.replace(self.path + ".new", self.path)
        except OSError:
            pass  # Then it only counts until you quit
        return True


class App:
    def __init__(self, terminal, args):
        self.terminal = terminal
        self.colours = Colours(terminal.asked)
        self.best = Best()
        self.speed = {"n": 0, "f": 1, "i": 2, "w": 3, "m": 4}.get(str(args.speed).lower()[:1], 0)
        self.vision, self.hidden = args.vision, args.hide_ui
        self.paused = False
        self.size = None
        self.zoom = 0
        self.pictures = None
        self.can_draw = terminal.pictures and not args.line

    def size_now(self):
        try:
            return tuple(os.get_terminal_size(sys.stdout.fileno()))
        except OSError:
            return 80, 24

    def fit(self):
        """A new screen for the size the window has now. False when that is too small"""
        self.size = self.size_now()
        if self.pictures:
            self.pictures.clear()
            self.pictures.flush()
        self.pictures = None
        if self.can_draw:
            rows, columns, wide, high = struct.unpack("HHHH", fcntl.ioctl(sys.stdout.fileno(), termios.TIOCGWINSZ, b"\0" * 8))
            if wide >= columns * 4 and high >= rows * 8:
                self.pictures = Pictures((wide // columns, high // rows))
        sys.stdout.write("\x1b[0m\x1b[2J")
        self.screen = Screen(*self.size, self.colours.back)
        if self.size[0] >= 24 and self.size[1] >= 10:
            return True
        text = "Make this window bigger"[:self.size[0]]
        self.screen.layer("small", [((self.size[0] - len(text)) // 2, self.size[1] // 2, [(text, self.colours.text, True)])])
        self.screen.draw()
        return False

    def wait_for_room(self):
        while not self.fit():
            while self.size_now() == self.size:
                if "q" in self.terminal.keys():
                    return False
                time.sleep(0.05)
        return True

    # Start screen

    def intro(self):
        while self.wait_for_room():
            width, height = self.size
            big = width >= len(LOGO[0]) + 4 and height >= 14
            logo = LOGO if big else ["s n a k y"]
            wide = len(logo[0])
            x, y = (width - wide) // 2, (height - len(logo) - 2) // 2
            demo = None
            if width >= wide + 30 and height >= 22:
                hole = (x - 3, y - 1, x + wide + 3, y + len(logo) + 3)
                demo = Board(self.screen, 0, height, self.colours, self.pictures, 0, hole, 12) if self.pictures else Field(self.screen, 0, height, self.colours, hole, 24)
                demo.frame()
            begin = then = time.monotonic()
            while self.size_now() == self.size:
                now = time.monotonic()
                keys = self.terminal.keys()
                if "q" in keys:
                    return False
                if "enter" in keys or "space" in keys:
                    return True
                if self.colours.changed() and demo:
                    self.screen.codes.clear()
                    demo.repaint()
                lines = []
                for i, line in enumerate(logo):
                    parts = []
                    for j, ch in enumerate(line):
                        wave = 0.5 + 0.5 * math.sin((j + i * 2) * 0.13 - (now - begin) * 2)
                        solid = ch in "█" or not big
                        parts.append((ch, mix(self.colours.main, self.colours.back, round(wave * 12) * 0.035 + (0 if solid else 0.35)), True))
                    lines.append((x, y + i, parts))
                hint = [("Enter", self.colours.text, True), (" starts   ", self.colours.dim, False), ("Q", self.colours.text, True), (" quits", self.colours.dim, False)]
                lines.append(((width - sum(len(p[0]) for p in hint)) // 2, y + len(logo) + 1, hint))
                self.screen.layer("logo", lines)
                if demo:
                    pace = 0.07 if self.pictures else 0.06
                    if now - then >= pace:
                        then = now
                        if demo.game.length > demo.game.area // 3 or not demo.move():
                            demo.game = Game(demo.across, demo.down, demo.game.walls, 12 if self.pictures else 24)
                            demo.pulses.clear()
                    if self.pictures:
                        demo.glide = (now - then) / pace
                    demo.draw(now)
                self.show()
                self.rest(now, 120 if demo and self.pictures else 60)
        return False

    def show(self):
        if self.pictures:
            self.pictures.flush()
        self.screen.draw()

    @staticmethod
    def rest(begin, fps=60):
        time.sleep(max(0.001, 1 / fps - (time.monotonic() - begin)))

    # The bars

    def bars(self):
        if self.hidden:
            self.screen.layer("bars", [])
            return
        c, game, width = self.colours, self.field.game, self.size[0]
        share = game.length / game.area
        full = round(share * 12)
        name = SPEEDS[self.speed][0]
        groups = [
            [("Score ", c.dim, False), (f"{game.score}", c.text, True)],
            [("Best ", c.dim, False), (f"{max(game.score, self.best.score)}", c.text, True)],
            [("Full ", c.dim, False), ("━" * full, c.main, False), ("━" * (12 - full), c.line, False), (f" {int(share * 100):2}%", c.text, True)],
            [("Speed ", c.dim, False), ("━" * 2 * (self.speed + 1), c.main, False), ("━" * 2 * (len(SPEEDS) - 1 - self.speed), c.line, False), (f" {name:6}", c.text, True)],
            [("●" if self.mood() == "hunting" else "○", c.food, True), (f" {self.mood():7}", c.dim, False)],
        ]
        keys = [("↑↓", "speed"), ("Space", "resume" if self.paused else "pause"), ("V", "hide path" if self.vision else "show path"), ("R", "restart"), ("H", "hide"), ("Q", "quit")]
        if self.pictures:
            keys.insert(3, ("+-", "size"))
        below = [[(k, c.main, True), (f" {what}", c.dim, False)] for k, what in keys]
        self.screen.layer("bars", [self.centre(groups, 0, width), self.centre(below, self.size[1] - 1, width)])

    def mood(self):
        return "paused" if self.paused else self.field.game.mood

    @staticmethod
    def centre(groups, y, width):
        """As many of them as fit, with the same space between"""
        long = lambda g: sum(len(p[0]) for p in g)
        while len(groups) > 1 and sum(map(long, groups)) + 3 * (len(groups) - 1) > width - 2:
            groups = groups[:-1]
        parts = []
        for g in groups:
            parts += ([("   ", 0, False)] if parts else []) + g
        return max(0, (width - long(parts)) // 2), y, parts

    def big(self, word, lines):
        """A word in big letters in the middle, and lines of (text, colour, bold) below it"""
        c, (width, height) = self.colours, self.size
        rows = ["".join(LETTERS[ch][i] for ch in word) for i in range(6)]
        large = width >= len(rows[0]) + 6 and height >= len(lines) + 14
        if not large:
            rows = [word.capitalize()]
        y = (height - len(rows) - 1 - len(lines)) // 2
        out = []
        for i, row in enumerate(rows):
            out.append([(ch, c.main if ch == "█" or not large else mix(c.main, c.back, 0.5), True) for ch in row])
        out += [[]] + lines
        edge = 0 if self.pictures else 2  # Without pictures the snake is not covered, so leave some room
        wide = max(sum(len(p[0]) for p in l) for l in out) + edge * 2
        cells = []
        if edge:
            cells += [(max(0, (width - wide) // 2), y + i, [(" " * wide, 0, False)]) for i in range(-1, len(out) + 1)]
        for i, parts in enumerate(out):
            x = max(0, (width - sum(len(p[0]) for p in parts)) // 2)
            cells.append((x, y + i, parts))
        self.screen.layer("card", cells)

    # The game

    def new_game(self):
        self.screen.layer("card", [])
        if self.pictures:
            self.field = Board(self.screen, 1, self.size[1] - 2, self.colours, self.pictures, self.zoom)
        else:
            self.field = Field(self.screen, 1, self.size[1] - 2, self.colours)
        self.field.frame()
        self.paused = False
        self.ended = None

    def play(self):
        while True:  # Once for every size of the window
            if not self.wait_for_room():
                return
            self.new_game()
            then = time.monotonic()
            held = 0
            while self.size_now() == self.size:
                now = time.monotonic()
                for key in self.terminal.keys():
                    if key == "q":
                        return
                    if key == "up":
                        self.speed = min(len(SPEEDS) - 1, self.speed + 1)
                    elif key == "down":
                        self.speed = max(0, self.speed - 1)
                    elif key == "v":
                        self.vision = not self.vision
                    elif key in ("+", "=", "-") and self.pictures and not self.ended:
                        zoom = max(-4, min(3, self.zoom + (-1 if key == "-" else 1)))
                        if zoom != self.zoom:
                            self.zoom = zoom
                            self.best.add(self.field.game.score)
                            self.new_game()
                            then = now
                    elif key == "h":
                        self.hidden = not self.hidden
                    elif key == "r" or self.ended and key in ("space", "enter"):
                        self.best.add(self.field.game.score)
                        self.new_game()
                        then = now
                    elif key == "space":
                        self.paused = not self.paused
                        then = now - (now - then if self.paused else held)
                        held = now - then
                        self.pause()
                if self.colours.changed():
                    self.screen.codes.clear()
                    self.field.repaint()
                    if self.paused:
                        self.pause()

                delay = SPEEDS[self.speed][1]
                if self.ended:
                    if self.ending(now):
                        self.new_game()
                        then = now
                elif not self.paused:
                    if now - then > 0.5:
                        then = now - delay  # The computer was asleep, or very busy
                    while now - then >= delay:
                        then += delay
                        if not self.field.move():
                            self.end(now)
                            break
                        if time.monotonic() - now > 0.006:  # Time to draw
                            then = now
                            break
                if self.pictures and not self.paused:
                    self.field.glide = (now - then) / delay if delay > 0.004 and not self.ended else 1.0
                self.field.draw(now, self.vision and not self.ended)
                self.bars()
                self.show()
                self.rest(now, 120 if self.pictures or delay < 0.02 else 60)

    def pause(self):
        c, field = self.colours, self.field
        field.shade, field.tint = self.paused, c.line if self.paused and not self.pictures else None
        self.screen.layer("card", [])
        if self.paused:
            parts = []
            for key, what in (("Space", "resume"), ("R", "restart"), ("Q", "quit")):
                parts += [("    " if parts else "", 0, False), (key, c.text, True), (f" {what}", c.dim, False)]
            self.big("PAUSED", [parts])

    def end(self, now):
        game = self.field.game
        self.won = game.food is None
        if self.won:
            game.mood = "done"
        self.record = self.best.add(game.score)
        self.ended = now
        if not self.won:
            game.food = None
            game.mood = "trapped"
        self.field.pulses.clear()

    def ending(self, now):
        """Flash, fade away, show the score. True when it is time for a new game"""
        t, field, c = now - self.ended, self.field, self.colours
        if self.won:
            field.pulses = [(t * 60 + i * 24) % (field.game.length + 1) for i in range(1 + field.game.length // 24)]
        elif t < 0.9:
            field.tint = c.bad if int(t / 0.15) % 2 == 0 else None
        else:
            field.tint = c.line
            field.faded = min(len(field.game.body), int((t - 0.9) / 0.9 * field.game.length))
        if t > (3.5 if self.won and self.pictures else 1.9) and not self.screen.layers.get("card"):
            field.shade = True
            share = "The whole field is full" if self.won else f"{int(field.game.length / field.game.area * 100)}% full"
            best = [("New best score!", c.food, True)] if self.record else [("Best ", c.dim, False), (f"{self.best.score}", c.text, True)]
            self.big("PERFECT" if self.won else "TRAPPED", [[("Score ", c.dim, False), (f"{field.game.score}", c.text, True), ("    ", 0, False)] + best + [(f"    {share}", c.dim, False)]])
        return t > (9 if self.won else 5.5)


def arguments():
    if "-h" in sys.argv or "--help" in sys.argv:
        print(HELP)
        sys.exit(0)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-s", "--speed", type=str, default="Normal")
    parser.add_argument("-u", "--hide-ui", action="store_true")
    parser.add_argument("-v", "--vision", action="store_true")
    parser.add_argument("-l", "--line", action="store_true")
    return parser.parse_args()


def main():
    args = arguments()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        sys.exit("Snaky needs a terminal")
    stop = lambda *_: sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    if not WINDOWS:
        signal.signal(signal.SIGHUP, stop)
    try:
        with Terminal() as terminal:
            app = App(terminal, args)
            try:
                if len(sys.argv) > 1 or app.intro():
                    app.play()
            finally:
                if hasattr(app, "field"):
                    app.best.add(app.field.game.score)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
