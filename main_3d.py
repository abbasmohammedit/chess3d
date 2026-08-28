"""
main_3d.py
----------
A 3D chess front end built with Ursina, inspired by Windows 7 Chess Titans.
All chess rules come from chess_engine.py (unchanged); this file only handles
3D rendering, the orbiting camera, and mouse input.

Run:
    python main_3d.py

Controls:
    - Left-click a piece to select it (its legal squares light up).
    - Left-click a highlighted square to move there.
    - Right-click drag (or arrow keys) to orbit the camera; scroll to zoom.
    - Keys 1-4 while promoting: 1=Queen, 2=Rook, 3=Bishop, 4=Knight.
    - U = undo, R = restart, Esc = quit.

Coordinate mapping
------------------
Engine board: row 0 = rank 8, row 7 = rank 1; col 0 = file a, col 7 = file h.
World space:  x = col (0..7), z = (7 - row) so rank 1 is at the near edge.
Squares are 1 unit; the board is centered so its middle sits near the origin.
"""

from ursina import (
    Ursina, Entity, camera, color, mouse, held_keys, destroy,
    Text, Vec3, application, window, time,
)
from ursina.models.procedural.cylinder import Cylinder, Cone
from ursina.shaders import unlit_shader

import chess_engine


def cylinder(radius=0.5, height=1.0, resolution=16):
    """Fresh cylinder mesh instance (Ursina bakes size into the geometry)."""
    return Cylinder(resolution=resolution, radius=radius, height=height)


def cone(radius=0.5, height=1.0, resolution=16):
    """Fresh cone mesh instance."""
    return Cone(resolution=resolution, radius=radius, height=height)


# ---- Visual constants ---- #
# NOTE: Ursina 7.0.0's color.rgb() expects 0.0-1.0 values and does NOT
# normalize 0-255 input. Passing 0-255 to color.rgb() produces out-of-range
# colors that render as white. color.rgb32() is the 0-255 variant.
# ---- Chess Titans-inspired color grade ----
# A warm, glassy palette: cream + mahogany board, frosted-cream and smoky
# charcoal "glass" pieces, warm gold highlights, and a warm ambient background.
# NOTE: Ursina 7.0.0's color.rgb() expects 0.0-1.0 values and does NOT
# normalize 0-255 input; color.rgb32() is the 0-255 variant used throughout.
LIGHT_SQUARE = color.rgb32(245, 226, 190)   # warm polished cream
DARK_SQUARE = color.rgb32(150, 95, 66)      # rich mahogany brown
SELECT_COLOR = color.rgb32(250, 224, 120)   # warm gold selection glow
MOVE_COLOR = color.rgb32(150, 205, 190)     # soft jade for quiet moves
CAPTURE_COLOR = color.rgb32(214, 120, 90)   # warm terracotta for captures
WHITE_PIECE = color.rgb32(232, 224, 205)    # frosted cream "glass" white
BLACK_PIECE = color.rgb32(60, 56, 62)       # smoky charcoal, not pure black
OUTLINE_COLOR = color.rgb32(38, 30, 28)     # warm dark edge
SHADOW_COLOR = color.rgba32(30, 18, 10, 95)  # warm-tinted soft contact shadow
FRAME_COLOR = color.rgb32(74, 46, 30)       # dark walnut frame
BACKGROUND_COLOR = color.rgb32(58, 48, 44)  # warm dim room tone
BOARD_OFFSET = -3.5  # centers the 8x8 board around the origin


def world_pos(row, col, y=0.0):
    """Convert an engine (row, col) to a world position centered on origin."""
    x = col + BOARD_OFFSET
    z = (7 - row) + BOARD_OFFSET
    return Vec3(x, y, z)


class Piece(Entity):
    """
    A chess piece built from stacked 3D primitives so no model files are
    needed. Shape depends on the piece kind; color on the side.
    """

    def __init__(self, code, row, col):
        super().__init__()
        self.code = code           # e.g. 'wP'
        self.row = row
        self.col = col
        self.base_color = WHITE_PIECE if code[0] == "w" else BLACK_PIECE
        self._add_shadow()
        self._build(code[1])
        self.position = world_pos(row, col)

    def _add_shadow(self):
        """A soft dark disc on the board beneath the piece (fake contact shadow)."""
        Entity(
            parent=self,
            model=cylinder(radius=0.36, height=0.02, resolution=24),
            color=SHADOW_COLOR,
            position=(0.06, 0.001, -0.06),   # slight offset for a lit-from-above feel
            scale=(1.15, 1, 1.15),
            collider=None,
            shader=unlit_shader,
            double_sided=True,
        )

    def _part(self, model, y, scale=1.0, tint=None, outline=True):
        """
        Add one primitive as a child of this piece, optionally with a dark
        outline shell drawn slightly larger behind it (Chess-Titans-style edge).

        `model` may be a string (e.g. 'cube', 'sphere') or a mesh instance
        (from cylinder()/cone()), which already carries its own dimensions.
        """
        # Outline via "inverted hull": a slightly larger dark copy with a
        # NEGATIVE scale. The negative scale flips face winding so the shell's
        # front faces are culled and only its inner back faces render, showing
        # as a thin dark rim around the real part's silhouette. (Verified to
        # render correctly on the target Intel/Mesa GPU.)
        if outline:
            if isinstance(scale, (int, float)):
                out_scale = -scale * 1.12
            else:
                out_scale = tuple(-s * 1.12 for s in scale)
            Entity(
                parent=self,
                model=model,
                color=OUTLINE_COLOR,
                position=(0, y, 0),
                scale=out_scale,
                collider=None,
                shader=unlit_shader,
            )

        Entity(
            parent=self,
            model=model,
            color=tint if tint else self.base_color,
            position=(0, y, 0),
            scale=scale,
            collider=None,
            shader=unlit_shader,
            # Procedural Cylinder/Cone meshes have face winding that gets
            # back-face culled on some GPUs, rendering them invisible (white).
            # double_sided disables culling so the surface always shows.
            double_sided=True,
        )

    def _build(self, kind):
        """Assemble the silhouette for each piece kind from primitives."""
        # Every piece shares a round base disc.
        self._part(cylinder(radius=0.34, height=0.12), 0.0)

        if kind == "P":  # Pawn: short stem + round head
            self._part(cylinder(radius=0.16, height=0.30), 0.12)
            self._part("sphere", 0.52, scale=0.32)

        elif kind == "R":  # Rook: chunky tower with a wider top
            self._part(cylinder(radius=0.22, height=0.55), 0.12)
            self._part(cylinder(radius=0.28, height=0.14), 0.67)

        elif kind == "N":  # Knight: stem + angled block suggesting a horse head
            self._part(cylinder(radius=0.2, height=0.4), 0.12)
            head = Entity(
                parent=self, model="cube", color=self.base_color,
                position=(0, 0.66, 0.08), scale=(0.28, 0.4, 0.5),
                shader=unlit_shader,
            )
            head.rotation_x = 25

        elif kind == "B":  # Bishop: tapered body + rounded top
            self._part(cone(radius=0.24, height=0.72), 0.12)
            self._part("sphere", 0.9, scale=0.16)

        elif kind == "Q":  # Queen: tall tapered body + crown ball
            self._part(cone(radius=0.28, height=0.9), 0.12)
            self._part("sphere", 1.06, scale=0.26)

        elif kind == "K":  # King: tall body + cross on top
            self._part(cylinder(radius=0.25, height=0.92), 0.12)
            self._part("cube", 1.16, scale=(0.12, 0.28, 0.12))
            self._part("cube", 1.2, scale=(0.32, 0.1, 0.12))

    def move_to(self, row, col):
        self.row = row
        self.col = col
        self.position = world_pos(row, col)


class Square(Entity):
    """A clickable board tile. Clicking routes back to the game via callback."""

    def __init__(self, row, col, on_click):
        base = LIGHT_SQUARE if (row + col) % 2 == 0 else DARK_SQUARE
        super().__init__(
            model="cube",
            color=base,
            position=world_pos(row, col, y=-0.05),
            scale=(1, 0.1, 1),
            collider="box",
            shader=unlit_shader,
        )
        self.row = row
        self.col = col
        self.base_color = base
        self._on_click = on_click

    def on_click(self):
        self._on_click(self.row, self.col)

    def reset_color(self):
        self.color = self.base_color


class ChessGame3D:
    """Owns the game state, the 3D scene, and all interaction."""

    def __init__(self):
        self.gs = chess_engine.GameState()
        self.valid_moves = self.gs.get_valid_moves()
        self.selected = None                # (row, col) or None
        self.piece_entities = {}            # (row, col) -> Piece
        self.squares = {}                   # (row, col) -> Square
        self.pending_promotion = None       # Move awaiting a piece choice

        self._build_scene()
        self._spawn_pieces()
        self._make_ui()
        self._setup_camera()

    # ---- scene setup ---- #
    def _build_scene(self):
        # A wooden frame under the board.
        Entity(
            model="cube",
            color=FRAME_COLOR,
            position=(0, -0.2, 0),
            scale=(9.2, 0.3, 9.2),
            shader=unlit_shader,
        )
        for row in range(8):
            for col in range(8):
                self.squares[(row, col)] = Square(row, col, self.on_square_click)

        # Note: entities use Ursina's default unlit shader, so they render
        # their own colors reliably on any GPU without needing scene lights.
        # (A DirectionalLight here previously caused a washed-out/white screen
        # on some drivers because it engaged the lit-shadow shader path.)

    def _spawn_pieces(self):
        for row in range(8):
            for col in range(8):
                code = self.gs.board[row][col]
                if code is not None:
                    self.piece_entities[(row, col)] = Piece(code, row, col)

    def _make_ui(self):
        self.status_text = Text(
            text="", position=(-0.87, 0.46), scale=1.3, color=color.white,
        )
        Text(
            text="Left-click: move   Right-drag: orbit   U: undo   R: restart",
            position=(-0.87, -0.46), scale=0.9, color=color.light_gray,
        )
        self._update_status()

    def _setup_camera(self):
        # Orbit the camera around the board center without reparenting it
        # (reparenting the Ursina camera is fragile across GPUs/drivers).
        # We store spherical coordinates and recompute the camera each frame.
        self.cam_target = Vec3(0, 0, 0)   # board center
        self.cam_yaw = 0.0                # horizontal angle, degrees
        self.cam_pitch = 55.0             # downward tilt, degrees
        self.cam_distance = 15.0          # zoom
        self._apply_camera()

    def _apply_camera(self):
        """Place the camera on a sphere around the board and look at center."""
        import math
        yaw = math.radians(self.cam_yaw)
        pitch = math.radians(self.cam_pitch)
        # Spherical -> cartesian offset from the target.
        x = self.cam_distance * math.cos(pitch) * math.sin(yaw)
        y = self.cam_distance * math.sin(pitch)
        z = -self.cam_distance * math.cos(pitch) * math.cos(yaw)
        camera.position = self.cam_target + Vec3(x, y, z)
        camera.look_at(self.cam_target)

    # ---- interaction ---- #
    def on_square_click(self, row, col):
        if self.pending_promotion is not None:
            return  # ignore board clicks until promotion is chosen
        if self.gs.checkmate or self.gs.stalemate:
            return

        piece_code = self.gs.board[row][col]

        if self.selected is None:
            # Select own piece.
            if piece_code is not None and (piece_code[0] == "w") == self.gs.white_to_move:
                self.selected = (row, col)
                self._highlight_moves()
            return

        # A piece is already selected: try to move to the clicked square.
        chosen = None
        for m in self.valid_moves:
            if (m.start_row, m.start_col, m.end_row, m.end_col) == (
                self.selected[0], self.selected[1], row, col
            ):
                chosen = m
                break

        if chosen is not None:
            if chosen.is_promotion:
                self.pending_promotion = chosen
                self._clear_highlights()
                self.status_text.text = "Promote: 1=Q  2=R  3=B  4=N"
                return
            self._apply_move(chosen)
        else:
            # Reselect another own piece, or clear.
            self._clear_highlights()
            if piece_code is not None and (piece_code[0] == "w") == self.gs.white_to_move:
                self.selected = (row, col)
                self._highlight_moves()
            else:
                self.selected = None

    def _apply_move(self, move):
        self.gs.make_move(move)
        self._clear_highlights()
        self.selected = None
        self._rebuild_pieces()
        self.valid_moves = self.gs.get_valid_moves()
        self._update_status()

    def _rebuild_pieces(self):
        """Resync 3D pieces with the engine board after any state change."""
        for entity in self.piece_entities.values():
            destroy(entity)
        self.piece_entities.clear()
        for row in range(8):
            for col in range(8):
                code = self.gs.board[row][col]
                if code is not None:
                    self.piece_entities[(row, col)] = Piece(code, row, col)

    # ---- highlighting ---- #
    def _highlight_moves(self):
        self._clear_highlights()
        if self.selected is None:
            return
        r, c = self.selected
        self.squares[(r, c)].color = SELECT_COLOR
        for m in self.valid_moves:
            if m.start_row == r and m.start_col == c:
                is_capture = m.piece_captured is not None or m.is_enpassant
                self.squares[(m.end_row, m.end_col)].color = (
                    CAPTURE_COLOR if is_capture else MOVE_COLOR
                )

    def _clear_highlights(self):
        for sq in self.squares.values():
            sq.reset_color()

    # ---- status ---- #
    def _update_status(self):
        if self.gs.checkmate:
            winner = "Black" if self.gs.white_to_move else "White"
            self.status_text.text = f"Checkmate - {winner} wins!  (R to restart)"
        elif self.gs.stalemate:
            self.status_text.text = "Stalemate - draw  (R to restart)"
        else:
            turn = "White" if self.gs.white_to_move else "Black"
            msg = f"{turn} to move"
            if self.gs.in_check():
                msg += "  -  CHECK"
            self.status_text.text = msg

    # ---- keyboard ---- #
    def handle_key(self, key):
        if self.pending_promotion is not None:
            mapping = {"1": "Q", "2": "R", "3": "B", "4": "N"}
            if key in mapping:
                self.pending_promotion.promotion_piece = mapping[key]
                move = self.pending_promotion
                self.pending_promotion = None
                self._apply_move(move)
            return

        if key == "u":
            self.gs.undo_move()
            self.selected = None
            self._clear_highlights()
            self._rebuild_pieces()
            self.valid_moves = self.gs.get_valid_moves()
            self._update_status()
        elif key == "r":
            self.gs = chess_engine.GameState()
            self.selected = None
            self.pending_promotion = None
            self._clear_highlights()
            self._rebuild_pieces()
            self.valid_moves = self.gs.get_valid_moves()
            self._update_status()

    def update_camera(self):
        """Orbit with right-drag or arrow keys; recompute camera each frame."""
        changed = False
        if mouse.right:
            self.cam_yaw += mouse.velocity[0] * 300
            self.cam_pitch = max(20, min(85, self.cam_pitch - mouse.velocity[1] * 300))
            changed = True
        if held_keys["left arrow"]:
            self.cam_yaw -= 60 * time.dt
            changed = True
        if held_keys["right arrow"]:
            self.cam_yaw += 60 * time.dt
            changed = True
        if held_keys["up arrow"]:
            self.cam_pitch = min(85, self.cam_pitch + 40 * time.dt)
            changed = True
        if held_keys["down arrow"]:
            self.cam_pitch = max(20, self.cam_pitch - 40 * time.dt)
            changed = True
        if changed:
            self._apply_camera()

    def zoom(self, amount):
        """Change camera distance (called on scroll)."""
        self.cam_distance = max(6.0, min(30.0, self.cam_distance + amount))
        self._apply_camera()


# The game instance is created in run() and referenced by the module-level
# update()/input() hooks below. Ursina calls __main__.update() every frame and
# __main__.input(key) on each key event, so these must live at module scope.
GAME = None


def update():
    if GAME is not None:
        GAME.update_camera()


def input(key):
    if key == "escape":
        application.quit()
        return
    if key == "scroll up":
        if GAME is not None:
            GAME.zoom(-1.5)
        return
    if key == "scroll down":
        if GAME is not None:
            GAME.zoom(1.5)
        return
    if GAME is not None:
        GAME.handle_key(key)


def run():
    global GAME
    app = Ursina()
    window.title = "Chess 3D"
    window.color = BACKGROUND_COLOR
    # Explicit integer window size avoids Panda3D "Invalid integer value for
    # ConfigVariable win-size" warnings when the default is computed as a float.
    window.size = (1280, 720)
    window.borderless = False
    # Force every entity to use an explicit unlit shader. Without this, entities
    # default to shader=None, which on some GPUs/drivers (e.g. Mesa software GL,
    # some Intel drivers) fail to render untextured geometry and show as white.
    Entity.default_shader = unlit_shader
    GAME = ChessGame3D()
    app.run()


if __name__ == "__main__":
    run()
