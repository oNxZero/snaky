# Snaky

Snake that plays itself in the terminal. It looks for a new way to every food, so no two games are the same, and it does not follow a fixed route over the field (a Hamiltonian cycle). It can still trap itself, mostly when the field is almost full.

<p align="center">
  <img src="./assets/demo.gif" alt="Snaky playing, first slowly and then at full speed">
</p>

## What it does

* Plays Snake completely on its own
* One smooth line, in the colours of your terminal
* Five speeds, from easy to follow to as fast as your computer can think
* Shows the way it wants to go, if you like
* Remembers your best score
* One file, needs nothing but Python 3

On a [Caelestia](https://github.com/caelestia-dots/shell) desktop it takes the colours of the wallpaper, also when that changes in the middle of a game.

## How it thinks

1. It looks for a few ways to the food: the shortest ones, and ones that stay close to the walls and its own body. It knows that its body moves out of the way meanwhile.
2. It plays each one in its head. A way is only good if the snake can still reach a part of its own body afterwards, because then it can follow itself and never gets stuck.
3. Of the good ones it takes the one that is short and leaves the fewest holes behind.
4. If none is good, it tries detours over other places on the field.
5. If that does not help either, it stays alive and out of the way of the food until there is a way again.

On a field of 20 x 12 squares it filled everything in 7 of 10 test games, and at least 98% in the others.

## Installation

```bash
git clone https://github.com/oNxZero/snaky.git
cd snaky
python3 snaky.py
```

To start it with `snaky` from everywhere:

```bash
sudo install -m755 snaky.py /usr/local/bin/snaky
```

It is made and tested on Linux. There is code for Windows in it, but nobody has tried that yet.

## Usage

```
Usage:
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
```

The best score is in `~/.local/state/snaky/best.json`. Delete that file to start from zero.

## License

Distributed under the MIT License. See `LICENSE` for more information.
