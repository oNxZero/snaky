#!/usr/bin/env python3
"""Snaky: Snake that plays itself in the terminal."""
import argparse
import heapq
import json
import math
import os
import random
import re
import signal
import sys
import time

WINDOWS = os.name == "nt"
if WINDOWS:
    import msvcrt
else:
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

HELP = """Usage:
  snaky [-s SPEED] [-v] [-u]
  snaky -h | --help

Flags:
  -s,  --speed SPEED    Set initial speed (default: Normal)
  -v,  --vision         Show the way it wants to go
  -u,  --hide-ui        Start with UI hidden
  -h,  --help           Show this help and exit

Controls:
  [UP] / [DOWN]         Change the speed
  [SPACE]               Pause or resume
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
        sys.stdout.write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()
        if not WINDOWS:
            termios.tcsetattr(self.fd, termios.TCSAFLUSH, self.before)

    def ask(self):
        """Which colours does the terminal have? The last question is one that every terminal answers"""
        sys.stdout.write("\x1b]10;?\x07\x1b]11;?\x07" + "".join(f"\x1b]4;{n};?\x07" for n in range(1, 5)) + "\x1b[c")
        sys.stdout.flush()
        answer, end = b"", time.monotonic() + 0.4
        while time.monotonic() < end and not re.search(rb"\x1b\[\?[\d;]*c", answer):
            if select.select([self.fd], [], [], 0.05)[0]:
                answer += os.read(self.fd, 4096)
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

    def size_now(self):
        try:
            return tuple(os.get_terminal_size(sys.stdout.fileno()))
        except OSError:
            return 80, 24

    def fit(self):
        """A new screen for the size the window has now. False when that is too small"""
        self.size = self.size_now()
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
                demo = Field(self.screen, 0, height, self.colours, (x - 3, y - 1, x + wide + 3, y + len(logo) + 3), 24)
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
                    if now - then >= 0.06:
                        then = now
                        if demo.game.length > demo.game.area // 3 or not demo.move():
                            demo.game = Game(demo.across, demo.down, demo.game.walls, 24)
                            demo.pulses.clear()
                    demo.draw(now)
                self.screen.draw()
                self.rest(now)
        return False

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

    def card(self, lines):
        """A box in the middle. lines: lists of (text, colour, bold)"""
        c = self.colours
        inner = max(sum(len(p[0]) for p in l) for l in lines) + 6
        x, y = (self.size[0] - inner - 2) // 2, (self.size[1] - len(lines) - 4) // 2
        side = ("│", c.main, False)
        out = [(x, y, [("╭" + "─" * inner + "╮", c.main, False)]), (x, y + 1, [side, (" " * inner, 0, False), side])]
        for i, l in enumerate(lines):
            room = inner - sum(len(p[0]) for p in l)
            out.append((x, y + 2 + i, [side, (" " * (room // 2), 0, False), *l, (" " * (room - room // 2), 0, False), side]))
        out += [(x, y + 2 + len(lines), [side, (" " * inner, 0, False), side]), (x, y + 3 + len(lines), [("╰" + "─" * inner + "╯", c.main, False)])]
        self.screen.layer("card", out)

    # The game

    def new_game(self):
        self.screen.layer("card", [])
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
                    elif key == "h":
                        self.hidden = not self.hidden
                    elif key == "r" or self.ended and key in ("space", "enter"):
                        self.best.add(self.field.game.score)
                        self.new_game()
                        then = now
                    elif key == "space":
                        self.paused = not self.paused
                        then = now
                        self.screen.layer("card", [])
                        if self.paused:
                            self.card([[("Paused", self.colours.text, True)], [("Space", self.colours.main, True), (" goes on", self.colours.dim, False)]])
                if self.colours.changed():
                    self.screen.codes.clear()
                    self.field.repaint()
                    if self.paused:
                        self.paused = False
                        self.screen.layer("card", [])
                        then = now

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
                self.field.draw(now, self.vision and not self.ended)
                self.bars()
                self.screen.draw()
                self.rest(now, 120 if delay < 0.02 else 60)

    def end(self, now):
        game = self.field.game
        self.won = game.food is None
        if self.won:
            game.mood = "done"
        self.record = self.best.add(game.score)
        self.ended = now
        if not self.won:
            game.food = None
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
        if t > 1.9 and not self.screen.layers.get("card"):
            share = f"{int(field.game.length / field.game.area * 100)}% full"
            if self.won:
                share = "The whole field is full"
            title = "Perfect!" if self.won else "Trapped itself"
            best = [("New best score!", c.food, True)] if self.record else [("Best ", c.dim, False), (f"{self.best.score}", c.text, True)]
            self.card([[(title, c.main, True)], [(" ", 0, False)], [("Score ", c.dim, False), (f"{field.game.score}", c.text, True)], best, [(share, c.dim, False)]])
        return t > (9 if self.won else 5.5)


def arguments():
    if "-h" in sys.argv or "--help" in sys.argv:
        print(HELP)
        sys.exit(0)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-s", "--speed", type=str, default="Normal")
    parser.add_argument("-u", "--hide-ui", action="store_true")
    parser.add_argument("-v", "--vision", action="store_true")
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
