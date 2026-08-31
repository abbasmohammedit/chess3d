# Chess

A cross-platform chess game (Linux, Windows, macOS) built from scratch in Python.
Inspired by the classic Windows 7 *Chess Titans*.

It comes in two versions that share the same rules engine:

- **2D** (`main.py`) — a clean top-down board drawn with Pygame.
- **3D** (`main_3d.py`) — a real 3D board with an orbiting camera, built with
  Ursina, closer to the Chess Titans look.

## Features

- Full standard chess rules
- Click-to-move with legal-move highlighting
- Check, checkmate, and stalemate detection
- Castling, en passant, and pawn promotion
- Undo and restart
- Turn-based two-player (hot-seat) on one machine
- **Computer opponent (AI) with 5 difficulty levels**
- 3D board you can orbit around and zoom, with piece outlines and contact shadows

Sound and save/load are on the roadmap.

## Playing against the computer

Both the 2D and 3D versions include an AI opponent (see `ai.py`), using minimax
search with alpha-beta pruning and positional evaluation.

- Press **M** to toggle between 2-player hot-seat and playing the computer.
- Press **C** to choose your color (White or Black). This restarts the game.
  White always moves first, so if you pick Black the computer opens the game.
- Press **+ / -** to raise or lower the difficulty (levels 1-5).

Difficulty levels: 1 is easy (shallow, semi-random), 5 is strongest (deeper
search, slower to move).

## Requirements

- Python 3.9+
- Pygame (for the 2D version)
- Ursina (for the 3D version)

## Setup

```bash
# Create and activate a virtual environment (recommended)
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

## Run

2D version:

```bash
python main.py
```

3D version:

```bash
python main_3d.py
```

> The 3D version needs a working OpenGL context (a normal desktop is fine).
> On a headless machine it will not open a window.

## How to play

Both versions use the same idea: click a piece to select it (its legal moves
light up), then click a highlighted square to move.

Highlighting:
- The selected square is tinted yellow.
- Quiet moves show a marker; captures show a red/ring marker.
- A king in check is tinted red.

### 2D controls (`main.py`)

- Left-click to select and move.
- Promotion: press `Q` / `R` / `B` / `N`.
- `U` = undo, `R` = restart.

### 3D controls (`main_3d.py`)

- Left-click to select and move.
- Right-click drag to orbit the camera; left/right arrow keys also rotate.
- Scroll wheel to zoom in/out.
- Promotion: press `1` = Queen, `2` = Rook, `3` = Bishop, `4` = Knight.
- `U` = undo, `R` = restart, `Esc` = quit.

## Project structure

```
chess/
├── chess_engine.py    # Board state, move generation, rules (no UI)
├── ai.py              # Computer opponent (minimax + alpha-beta), no UI
├── main.py            # 2D Pygame front end
├── main_3d.py         # 3D Ursina front end
├── assets/            # 3D model assets (currently a sculpted knight)
├── requirements.txt
├── LICENSE
└── README.md
```

The engine (`chess_engine.py`) has no UI dependency, so both front ends reuse it
unchanged. The same separation makes it straightforward to add an AI opponent
later: it only needs `get_valid_moves()` and `make_move()`.

## Packaging into standalone apps

Install PyInstaller and build for the OS you are on:

```bash
pip install pyinstaller

# 2D build
pyinstaller --onefile --windowed --name Chess main.py

# 3D build (bundles Ursina/Panda3D assets)
pyinstaller --onefile --windowed --name Chess3D main_3d.py
```

The result appears in the `dist/` folder. Build on each target OS to get that
platform's binary (a Windows `.exe`, a macOS `.app`, or a Linux executable).
Note that the 3D build is larger because it includes the Panda3D runtime.

## License

This project is licensed under the [MIT License](LICENSE) — you are free to use,
modify, and distribute it, including for commercial purposes, as long as the
copyright notice and license text are retained.
