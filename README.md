<div align="center">

# Snaky

**Snake that plays itself in your terminal**

<img src="https://img.shields.io/badge/Python-3-3776AB?style=for-the-badge&labelColor=0d1b2a&logo=python&logoColor=white" alt="Python 3">
<img src="https://img.shields.io/badge/Libraries-none%20needed-2f855a?style=for-the-badge&labelColor=0d1b2a" alt="No libraries needed">
<img src="https://img.shields.io/badge/Linux-tested-c05621?style=for-the-badge&labelColor=0d1b2a&logo=linux&logoColor=white" alt="Tested on Linux">
<a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-c53030?style=for-the-badge&labelColor=0d1b2a" alt="MIT license"></a>

<img src="./assets/demo.gif" alt="Snaky playing, first slowly and then at full speed" width="100%">

[Install](#install) · [Controls](#controls) · [Speeds](#speeds) · [How it thinks](#how-it-thinks)

</div>

## What it does

| | |
|---|---|
| **Plays on its own** | It looks for a new way to every food. No fixed route, so no two games are the same |
| **Round and smooth** | In [kitty](https://sw.kovidgoyal.net/kitty/) the snake is drawn with real graphics and glides from square to square. Terminals without graphics get a snake made of lines |
| **Five speeds** | From easy to follow to as fast as your computer can think |
| **Shows its plan** | Press `V` and you see the way it wants to go |
| **Your colours** | Uses the colours of your terminal. On a [Caelestia](https://github.com/caelestia-dots/shell) desktop it follows the wallpaper, even in the middle of a game |
| **Best score** | Is saved for the next time |

## Install

```bash
git clone https://github.com/oNxZero/snaky.git
cd snaky
python3 snaky.py
```

To start it from everywhere with `snaky`:

```bash
sudo install -m755 snaky.py /usr/local/bin/snaky
```

> [!NOTE]
> Made and tested on Linux. There is code for Windows in it, but nobody has tried that yet.

## Controls

| Key | |
|:---:|---|
| <kbd>↑</kbd> <kbd>↓</kbd> | Change the speed |
| <kbd>Space</kbd> | Pause or resume |
| <kbd>+</kbd> <kbd>-</kbd> | Bigger or smaller squares, starts over (only with graphics) |
| <kbd>V</kbd> | Show or hide the way it wants to go |
| <kbd>H</kbd> | Show or hide the bars |
| <kbd>R</kbd> | Start over |
| <kbd>Q</kbd> | Quit |

## Speeds

| Speed | Start with | |
|---|---|---|
| **Normal** | `snaky` | Easy to follow |
| **Fast** | `snaky -s fast` | Faster |
| **Insane** | `snaky -s insane` | Very fast |
| **WTF** | `snaky -s wtf` | About 1000 steps a second |
| **MAX** | `snaky -s max` | No limit |

The first letter is enough too, like `snaky -s m`. Add `-v` to see its plan from the start, `-u` to hide the bars, or `-l` for the snake made of lines.

## How it thinks

1. **Look for ways.** It finds a few ways to the food: the shortest ones, and ones that stay close to the walls and its own body.
2. **Try them in its head.** A way is only good if it can still reach a part of its own body afterwards, so it does not lock itself in.
3. **Take the best one.** Short, and with few holes left behind.
4. **No good way?** Then it tries detours over other places on the field.
5. **Still nothing?** Then it stays alive and out of the way until something opens up.
6. **When it gets tight,** it follows its own tail, which is always safe, and bends that loop bit by bit until it runs through the food and the whole field. It makes that loop up itself, so it is a different one in every game.

In 1008 test games, on fields from 7 x 5 to 180 x 48 squares, it filled the whole field 1005 times.

<details>
<summary>Where is the best score saved?</summary>

In `~/.local/state/snaky/best.json`. Delete that file to start from zero.

</details>

## License

Distributed under the MIT License. See `LICENSE` for more information.
