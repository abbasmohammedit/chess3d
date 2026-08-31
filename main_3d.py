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
    - M = toggle opponent (2-player / computer).
    - C = choose your color vs the computer (restarts; White moves first).
    - +/- = computer difficulty (levels 1-5).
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
    DirectionalLight, AmbientLight,
)
from ursina.models.procedural.cylinder import Cylinder, Cone
from ursina.shaders import unlit_shader, lit_with_shadows_shader

import chess_engine
from ai import ChessAI

# Pieces and board use a lit shader so surfaces get real light-based shading
# (bright where the key light hits, darker below) - this is what gives the
# rounded, glossy Chess Titans look instead of flat single-color surfaces.
PIECE_SHADER = lit_with_shadows_shader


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
# ---- Chess Titans color palette (matched to the reference screenshot) ----
# High-contrast ivory/charcoal board, mid-toned pieces (so the lit shader has
# room to shade brighter AND darker), and a cool blue backdrop.
# NOTE: Ursina 7.0.0's color.rgb() expects 0.0-1.0 values and does NOT
# normalize 0-255 input; color.rgb32() is the 0-255 variant used throughout.
LIGHT_SQUARE = color.rgb32(232, 230, 224)   # ivory / near-white
DARK_SQUARE = color.rgb32(38, 40, 44)       # charcoal / near-black
SELECT_COLOR = color.rgb32(120, 190, 120)   # green selection glow
MOVE_COLOR = color.rgb32(110, 170, 210)     # blue for quiet moves
CAPTURE_COLOR = color.rgb32(210, 110, 90)   # red for captures
WHITE_PIECE = color.rgb32(205, 205, 210)    # light grey glass (shades to bright/dark)
BLACK_PIECE = color.rgb32(70, 70, 78)       # charcoal glass (dark but not flat black)
OUTLINE_COLOR = color.rgb32(25, 25, 30)     # dark edge
SHADOW_COLOR = color.rgba32(0, 0, 0, 70)    # soft contact shadow (blended in layers)
# Direction the shadow is cast on the board (away from the key light), and how
# far it stretches. The light sits upper-front-right, so shadows fall back-left.
SHADOW_DIR = (-0.55, 0.9)                    # (x, z) offset direction on the board
SHADOW_STRETCH = 1.7                         # how elongated the shadow is
FRAME_COLOR = color.rgb32(120, 120, 128)    # brushed metal frame (like reference)
BACKGROUND_COLOR = color.rgb32(40, 55, 82)  # deep blue backdrop
BOARD_OFFSET = -3.5  # centers the 8x8 board around the origin

# ---- Animation / pacing tuning ---- #
MOVE_ANIM_DURATION = 0.45   # seconds for a piece to slide to its target square
MOVE_HOP_HEIGHT = 0.6       # how high a piece rises mid-slide (0 = flat slide)
AI_THINK_DELAY = 0.6        # extra pause (s) before the AI plays, so it feels
                            # deliberate rather than instant
# The AI's minimax search blocks the main thread, so the frame right after it
# "thinks" reports a huge time.dt (all the blocked time rolled into one frame).
# Advancing the slide by that raw dt would skip most of the animation, making
# the AI's move look instant while a human's looks smooth. Clamping each
# animation step to a small max keeps both moving at the same real speed.
MAX_ANIM_STEP = 1 / 30      # cap per-frame slide advance at ~one 30fps frame

# ---- Real 3D model assets: the full sculpted "Stone Chess" set ----
# Each piece is a Z-up Wavefront .obj with a diffuse texture. Heights are
# baked in (pawn short ... king tall), so a single uniform scale keeps the
# real proportions. All pieces are rotated the same way to stand upright.
# These are the Blender-cleaned meshes from tools/blender_convert.py: each is
# already centered on its origin, resting on the ground, and uniformly scaled
# (king ~1.15 units, others proportional). They are still Z-up, so the game
# rotates them -90 about X to stand upright in Ursina's Y-up world. Textures
# are the same diffuse JPEGs from the original piece folders.
PIECE_MODELS = {
    "P": ("assets/glb/pawn.obj",   "assets/pawn/12944_Stone_Chess_Pawn_Side_A_diff.jpg"),
    "R": ("assets/glb/rook.obj",   "assets/rook/12941_Stone_Chess_Rook_Side_A_diff.jpg"),
    "N": ("assets/glb/knight.obj", "assets/knight/12943_Stone_Chess_Night_Side_A_diff.jpg"),
    "B": ("assets/glb/bishop.obj", "assets/bishop/12942_Stone_Chess_Bishop_Side_A_diff.jpg"),
    "Q": ("assets/glb/queen.obj",  "assets/queen/12940_Stone_Chess_Queen_Side_A_diff.jpg"),
    "K": ("assets/glb/king.obj",   "assets/king/12939_Stone_Chess_King_Side_A_diff.jpg"),
}
PIECE_MODEL_SCALE = 1.0           # models are pre-scaled by the Blender pass
# The source meshes are modeled Z-up (crown at +Z) with a built-in ~6-degree
# lean (measured via PCA: long axis = (0, -0.10, 0.995)). The upright rotation
# is -90 about X to stand them right-side up in Ursina's Y-up world, minus a
# further ~6 degrees to cancel the model's own lean -> -96. (Using +90 put the
# crown pointing down, i.e. upside down.)
PIECE_MODEL_ROT = (-96, 0, 0)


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
        """A soft, elongated cast-shadow on the board.

        Ursina's real shadow-mapping does not render on this GPU/Panda3D build,
        so this fakes a realistic shadow with a single textured quad: a soft
        radial blob (assets/shadow_blob.png, dark center fading to transparent)
        laid flat on the board, elongated along the light's cast direction and
        offset away from the light. One smooth quad = no ring artifacts.
        """
        # Footprint size per piece kind (bigger pieces cast wider shadows).
        base = {"P": 0.6, "R": 0.7, "N": 0.7,
                "B": 0.7, "Q": 0.8, "K": 0.85}.get(self.code[1], 0.7)
        dx, dz = SHADOW_DIR
        off = 0.18   # shift the blob toward the cast direction
        Entity(
            parent=self,
            model="quad",
            texture="assets/shadow_blob.png",
            color=color.rgba(0, 0, 0, 0.55),
            # Lay the quad flat on the board (XZ plane) and stretch it along
            # the cast direction so the shadow trails away from the piece.
            rotation=(90, 0, 0),
            position=(dx * off, 0.012, dz * off),
            scale=(base, base * SHADOW_STRETCH, 1),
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
            # Lit shader gives the surface real light-based shading (the
            # rounded, glossy look). double_sided keeps the open-ended
            # procedural cylinder/cone surfaces visible.
            shader=PIECE_SHADER,
            double_sided=True,
        )

    def _build(self, kind):
        """Load the sculpted mesh for this piece kind, orient it upright,
        scale it, tint it for its side, and rest it centered on its square.

        The "stand upright" rotation is applied to the model child (always the
        same), while the "face direction" is applied to this parent Piece,
        which is upright in world space. Rotating the upright parent about Y
        spins the piece cleanly around its vertical axis without tipping it
        over (combining the facing turn into the tilted child's Euler angles
        was what tipped one side onto its back).
        """
        obj_path, tex_path = PIECE_MODELS[kind]
        # Facing: the model is Z-up, so spinning about its own Z axis turns the
        # piece around its vertical. The two armies must face EACH OTHER, so
        # White turns 180 degrees (the model's default facing points toward
        # White's side, so White is the one that needs turning to look across).
        rx, ry, rz = PIECE_MODEL_ROT
        if self.code[0] == "w":
            rz += 180
        model_entity = Entity(
            parent=self,
            model=obj_path,
            texture=tex_path,
            color=self.base_color,
            shader=PIECE_SHADER,
            scale=PIECE_MODEL_SCALE,
            rotation=(rx, ry, rz),
        )
        self._recenter_model(model_entity)

    @staticmethod
    def _recenter_model(model_entity):
        """Center a loaded model on x/z and rest it on y=0 using its real
        bounds (measured in world space), so it sits correctly on its square
        regardless of the model's original origin/axis convention."""
        from direct.showbase.ShowBaseGlobal import base as _b
        from panda3d.core import Point3
        lo, hi = Point3(), Point3()
        model_entity.calcTightBounds(lo, hi, _b.render)
        cx = (lo.x + hi.x) / 2
        cz = (lo.z + hi.z) / 2
        # Shift so the model is centered horizontally and its base sits at y=0.
        model_entity.position = (
            model_entity.x - cx,
            model_entity.y - lo.y,
            model_entity.z - cz,
        )

    def move_to(self, row, col):
        """Instantly place the piece on (row, col) (no animation)."""
        self.row = row
        self.col = col
        self.position = world_pos(row, col)

    def start_animation(self, row, col):
        """Begin a smooth slide (with a slight hop) to (row, col).

        The engine board is already updated by the time this runs; this only
        moves the visual entity. Progress is advanced each frame by
        step_animation() and is complete when it returns True.
        """
        self._anim_start = self.position
        self._anim_end = world_pos(row, col)
        self._anim_elapsed = 0.0
        self.row = row
        self.col = col

    def step_animation(self, dt):
        """Advance an in-progress slide by dt seconds.

        Returns True when the animation has finished (piece is resting on its
        target square), False while it is still moving.
        """
        self._anim_elapsed += dt
        t = min(1.0, self._anim_elapsed / MOVE_ANIM_DURATION)
        # Ease in/out (smoothstep) so the piece accelerates and settles softly.
        eased = t * t * (3 - 2 * t)
        pos = self._anim_start + (self._anim_end - self._anim_start) * eased
        # A parabolic hop: 0 at both ends, peak at the midpoint.
        pos.y += MOVE_HOP_HEIGHT * (4 * t * (1 - t))
        self.position = pos
        if t >= 1.0:
            self.position = self._anim_end
            return True
        return False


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
            shader=PIECE_SHADER,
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

    def __init__(self, vs_computer=False, human_is_white=True, ai_level=3):
        self.gs = chess_engine.GameState()
        self.valid_moves = self.gs.get_valid_moves()
        self.selected = None                # (row, col) or None
        self.piece_entities = {}            # (row, col) -> Piece
        self.squares = {}                   # (row, col) -> Square
        self.pending_promotion = None       # Move awaiting a piece choice

        # ---- AI opponent state (initial config comes from the start menu) ----
        self.vs_computer = vs_computer      # toggle with M
        self.ai_level = ai_level            # difficulty 1-5, change with +/-
        self.ai = ChessAI(level=self.ai_level)
        self.human_is_white = human_is_white  # human's color (toggle with C)
        self._ai_pending = False            # defer AI move one frame (show status)

        # ---- Animation / AI pacing state ----
        # While a piece is sliding, input is ignored so the board can't change
        # mid-animation. The AI also waits out a short "thinking" timer first.
        self.animating_piece = None         # Piece currently sliding, or None
        self.captured_entity = None         # piece to remove when the slide lands
        self.ai_think_timer = 0.0           # counts down before the AI plays

        self._build_scene()
        self._spawn_pieces()
        self._make_ui()
        self._setup_camera()
        self._update_status()
        # If the human chose Black, the computer (White) opens the game.
        self._maybe_start_ai()

    def _human_to_move(self):
        """Is it a human's turn right now?"""
        if not self.vs_computer:
            return True
        # The human is to move when the side to move matches their color.
        return self.gs.white_to_move == self.human_is_white

    def _maybe_start_ai(self):
        """If it's the computer's turn (game not over), start its thinking
        timer so it moves after a short, deliberate delay."""
        if (self.vs_computer and not self.gs.checkmate
                and not self.gs.stalemate and not self._human_to_move()):
            self.ai_think_timer = AI_THINK_DELAY
            self.status_text.text = "Computer thinking..."

    # ---- scene setup ---- #
    def _build_scene(self):
        # Brushed-metal frame/base under the board (like the reference).
        Entity(
            model="cube",
            color=FRAME_COLOR,
            position=(0, -0.2, 0),
            scale=(9.6, 0.3, 9.6),
            shader=PIECE_SHADER,
        )
        for row in range(8):
            for col in range(8):
                self.squares[(row, col)] = Square(row, col, self.on_square_click)

        # Lighting drives the whole 3D look. A single warm key light from
        # above/side gives pieces their bright-top / dark-bottom gradient, and
        # a cool ambient fill keeps shadows from going pure black. These
        # settings were tuned against a screenshot to produce a visible
        # gradient without washing colors out to white.
        self.key_light = DirectionalLight()
        self.key_light.color = color.rgba32(255, 248, 235, 255)
        self.key_light.look_at(Vec3(1, -1.6, 1))
        self.ambient = AmbientLight(color=color.rgba32(105, 112, 130, 255))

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
            text="Click: move  Right-drag: orbit  U: undo  R: restart  "
                 "M: opponent  C: color  +/-: level",
            position=(-0.87, -0.46), scale=0.7, color=color.light_gray,
        )
        self._update_status()

    def _setup_camera(self):
        # Orbit the camera around the board center without reparenting it
        # (reparenting the Ursina camera is fragile across GPUs/drivers).
        # We store spherical coordinates and recompute the camera each frame.
        self.cam_target = Vec3(0, 0, 0)   # board center
        self.cam_yaw = 0.0                # horizontal angle, degrees
        # A lower default pitch shows off the standing 3D pieces (like the
        # Chess Titans reference) rather than looking straight down on them.
        self.cam_pitch = 32.0             # downward tilt, degrees
        self.cam_distance = 16.0          # zoom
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
    def is_busy(self):
        """True while a piece is animating or the AI is about to move. Board
        input is ignored during these windows so state can't change mid-slide."""
        return (self.animating_piece is not None
                or self._ai_pending
                or self.ai_think_timer > 0.0)

    def on_square_click(self, row, col):
        if self.pending_promotion is not None:
            return  # ignore board clicks until promotion is chosen
        if self.gs.checkmate or self.gs.stalemate:
            return
        if self.is_busy():
            return  # ignore clicks while a move is animating / AI is moving
        if not self._human_to_move():
            return  # ignore clicks while the computer is to move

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
        """Apply a move to the engine, then animate the piece sliding to its
        target square. Board state is updated immediately; the visual slide
        runs over the next frames and finishes in _finish_move()."""
        # Grab the moving piece entity BEFORE the engine mutates the board.
        mover = self.piece_entities.get((move.start_row, move.start_col))

        self.gs.make_move(move)
        self._clear_highlights()
        self.selected = None
        self.valid_moves = self.gs.get_valid_moves()

        # Special moves (castling, promotion, en passant) change more than one
        # square in ways the simple slide can't show, so just rebuild instantly
        # for those. The common case (normal move / straight capture) animates.
        if mover is None or move.is_castle or move.is_promotion:
            self._rebuild_pieces()
            self._after_move_settled()
            return

        # Identify a captured piece entity to remove once the slide lands so it
        # visibly "arrives" before the captured piece disappears.
        captured = None
        if move.is_enpassant:
            captured = self.piece_entities.get((move.start_row, move.end_col))
        elif move.piece_captured is not None:
            captured = self.piece_entities.get((move.end_row, move.end_col))

        # Re-key the moving entity to its destination in our lookup so clicks
        # and future moves resolve correctly even mid-animation.
        del self.piece_entities[(move.start_row, move.start_col)]
        # If a normal capture, the destination currently holds the victim; the
        # mover takes its slot. (Victim entity is tracked separately below.)
        self.piece_entities[(move.end_row, move.end_col)] = mover

        self.animating_piece = mover
        self.captured_entity = captured
        mover.start_animation(move.end_row, move.end_col)
        self._update_status()

    def _finish_move(self):
        """Called once a slide animation completes: remove any captured piece,
        resync the board, and hand off to post-move bookkeeping (AI turn etc.)."""
        if self.captured_entity is not None:
            destroy(self.captured_entity)
            self.captured_entity = None
        self.animating_piece = None
        # A full resync keeps the entity map authoritative and repairs any edge
        # cases (e.g. the victim entity slot) without a visible pop.
        self._rebuild_pieces()
        self._after_move_settled()

    def _after_move_settled(self):
        """Update status and, if it's now the computer's turn, start its
        thinking timer so the AI move feels deliberate rather than instant."""
        self._update_status()
        if (self.vs_computer and not self.gs.checkmate and not self.gs.stalemate
                and not self._human_to_move()):
            self.ai_think_timer = AI_THINK_DELAY
            self.status_text.text = "Computer thinking..."

    def step_animation(self):
        """Advance an in-progress slide (called every frame from update())."""
        if self.animating_piece is None:
            return
        # Clamp the step so the post-"thinking" frame's inflated time.dt can't
        # fast-forward the AI's slide. This makes the AI move slide at exactly
        # the same speed as a human move.
        dt = min(time.dt, MAX_ANIM_STEP)
        if self.animating_piece.step_animation(dt):
            self._finish_move()

    def _cancel_motion(self):
        """Clear any in-flight animation and AI pacing state. Used before undo,
        restart, or mode changes so a reset can't collide with a live slide.
        (Entities are recreated by the following _rebuild_pieces().)"""
        self.animating_piece = None
        self.captured_entity = None
        self.ai_think_timer = 0.0
        self._ai_pending = False

    def step_ai(self):
        """Called from update(): run the AI's turn in two phases.

        Phase 1: a short "thinking" delay counts down (ai_think_timer) so the
        computer doesn't reply instantly. Phase 2: it picks a move and plays it
        through _apply_move(), which animates the slide just like a human move.
        Nothing happens while a piece is still animating.
        """
        # Don't start (or continue) an AI turn while a slide is in progress.
        if self.animating_piece is not None:
            return

        # Phase 1: tick the thinking delay.
        if self.ai_think_timer > 0.0:
            self.ai_think_timer -= time.dt
            if self.ai_think_timer > 0.0:
                return
            self.ai_think_timer = 0.0
            self._ai_pending = True   # timer elapsed: move on this frame

        # Phase 2: compute and play the move (animated).
        if not self._ai_pending:
            return
        self._ai_pending = False
        if self.gs.checkmate or self.gs.stalemate or self._human_to_move():
            return
        move = self.ai.choose_move(self.gs)
        if move is not None:
            self._apply_move(move)   # animates like a human move
        else:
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
        if self.vs_computer:
            you = "White" if self.human_is_white else "Black"
            mode = f"vs Computer (Lv {self.ai_level})  -  You: {you}"
        else:
            mode = "2 Players"
        if self.gs.checkmate:
            winner = "Black" if self.gs.white_to_move else "White"
            self.status_text.text = f"{mode}\nCheckmate - {winner} wins!  (R to restart)"
        elif self.gs.stalemate:
            self.status_text.text = f"{mode}\nStalemate - draw  (R to restart)"
        else:
            turn = "White" if self.gs.white_to_move else "Black"
            msg = f"{mode}\n{turn} to move"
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
            # Against the computer, undo two half-moves to return to the human.
            self._cancel_motion()
            self.gs.undo_move()
            if self.vs_computer and self.gs.move_log:
                self.gs.undo_move()
            self.selected = None
            self._clear_highlights()
            self._rebuild_pieces()
            self.valid_moves = self.gs.get_valid_moves()
            self._update_status()
        elif key == "r":
            self._cancel_motion()
            self.gs = chess_engine.GameState()
            self.selected = None
            self.pending_promotion = None
            self._clear_highlights()
            self._rebuild_pieces()
            self.valid_moves = self.gs.get_valid_moves()
            self._update_status()
        elif key == "m":
            # Toggle opponent between hot-seat and computer.
            self._cancel_motion()
            self.vs_computer = not self.vs_computer
            self.selected = None
            self._clear_highlights()
            self._update_status()
            self._maybe_start_ai()   # if it's already the AI's turn, let it move
        elif key == "c":
            # Choose your color vs the computer. Switching sides restarts the
            # game (White always moves first, so as Black the AI opens).
            self._cancel_motion()
            self.human_is_white = not self.human_is_white
            self.gs = chess_engine.GameState()
            self.selected = None
            self.pending_promotion = None
            self._clear_highlights()
            self._rebuild_pieces()
            self.valid_moves = self.gs.get_valid_moves()
            self._update_status()
            self._maybe_start_ai()   # as Black, the AI (White) moves first
        elif key in ("+", "="):
            self.ai_level = min(5, self.ai_level + 1)
            self.ai.set_level(self.ai_level)
            self._update_status()
        elif key == "-":
            self.ai_level = max(1, self.ai_level - 1)
            self.ai.set_level(self.ai_level)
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


class MainMenu:
    """Start screen: choose opponent (human/computer), color, and difficulty.
    When the user clicks Start, it builds the game with the chosen settings
    and hides the menu."""

    def __init__(self, on_start):
        from ursina import Button, Text as UText
        self._on_start = on_start
        self.vs_computer = False
        self.human_is_white = True
        self.ai_level = 3
        self.entities = []          # everything we create, for teardown

        self.title = UText(
            "CHESS", scale=4, origin=(0, 0), y=0.38, color=color.white,
        )
        self.subtitle = UText(
            "Choose how to play", scale=1.3, origin=(0, 0), y=0.28,
            color=color.light_gray,
        )
        self.entities += [self.title, self.subtitle]

        # Opponent buttons.
        self.btn_human = Button(
            text="2 Players (hot-seat)", scale=(0.42, 0.09), y=0.12,
            color=color.rgb32(70, 90, 120),
        )
        self.btn_ai = Button(
            text="Play vs Computer", scale=(0.42, 0.09), y=0.0,
            color=color.rgb32(70, 90, 120),
        )
        self.btn_human.on_click = self._pick_human
        self.btn_ai.on_click = self._pick_ai
        self.entities += [self.btn_human, self.btn_ai]

        # Computer options (color + difficulty), shown only in "vs Computer".
        self.opt_label = UText(
            "", scale=1.1, origin=(0, 0), y=-0.13, color=color.azure,
        )
        self.btn_color = Button(
            text="You: White", scale=(0.30, 0.07), y=-0.2, x=-0.18,
            color=color.rgb32(90, 90, 100),
        )
        self.btn_level = Button(
            text="Level: 3", scale=(0.30, 0.07), y=-0.2, x=0.18,
            color=color.rgb32(90, 90, 100),
        )
        self.btn_start = Button(
            text="Start Game", scale=(0.42, 0.09), y=-0.31,
            color=color.rgb32(60, 140, 80),
        )
        self.btn_color.on_click = self._toggle_color
        self.btn_level.on_click = self._cycle_level
        self.btn_start.on_click = self._start
        self.entities += [self.opt_label, self.btn_color,
                          self.btn_level, self.btn_start]

        self._refresh()

    # ---- option handlers ----
    def _pick_human(self):
        self.vs_computer = False
        self._refresh()

    def _pick_ai(self):
        self.vs_computer = True
        self._refresh()

    def _toggle_color(self):
        self.human_is_white = not self.human_is_white
        self._refresh()

    def _cycle_level(self):
        self.ai_level = self.ai_level + 1 if self.ai_level < 5 else 1
        self._refresh()

    def _refresh(self):
        """Update button labels and show/hide the computer-only options."""
        # Highlight the selected opponent.
        self.btn_human.color = (color.rgb32(60, 140, 80) if not self.vs_computer
                                else color.rgb32(70, 90, 120))
        self.btn_ai.color = (color.rgb32(60, 140, 80) if self.vs_computer
                             else color.rgb32(70, 90, 120))
        show_opts = self.vs_computer
        self.opt_label.text = "Computer options:" if show_opts else ""
        self.btn_color.enabled = show_opts
        self.btn_level.enabled = show_opts
        self.btn_color.text = "You: White" if self.human_is_white else "You: Black"
        self.btn_level.text = f"Level: {self.ai_level}"

    def _start(self):
        self.destroy()
        self._on_start(self.vs_computer, self.human_is_white, self.ai_level)

    def destroy(self):
        for e in self.entities:
            destroy(e)
        self.entities = []


# The game/menu instances are created in run() and referenced by the module-level
# update()/input() hooks below. Ursina calls __main__.update() every frame and
# __main__.input(key) on each key event, so these must live at module scope.
GAME = None
MENU = None


def update():
    if GAME is not None:
        GAME.update_camera()
        GAME.step_animation()   # advance an in-progress slide first
        GAME.step_ai()          # then let the AI think/move (waits for slides)


def input(key):
    if key == "escape":
        application.quit()
        return
    # While the start menu is up, ignore game controls.
    if GAME is None:
        return
    if key == "scroll up":
        GAME.zoom(-1.5)
        return
    if key == "scroll down":
        GAME.zoom(1.5)
        return
    GAME.handle_key(key)


def _start_game(vs_computer, human_is_white, ai_level):
    """Called by the menu's Start button: build the game with chosen settings."""
    global GAME, MENU
    MENU = None
    GAME = ChessGame3D(vs_computer=vs_computer,
                       human_is_white=human_is_white,
                       ai_level=ai_level)


def run():
    global MENU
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
    # Show the start menu first; it builds the game when the user clicks Start.
    MENU = MainMenu(on_start=_start_game)
    app.run()


if __name__ == "__main__":
    run()
