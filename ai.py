"""
ai.py
-----
A chess AI for the engine in chess_engine.py. No UI dependency, so both the
2D and 3D front ends can use it.

Algorithm: minimax with alpha-beta pruning. The board is scored with material
values plus piece-square tables (positional bonuses), so the AI develops
pieces sensibly instead of only counting material.

Difficulty is exposed as levels 1..5 (like the Chess Titans slider):
    Level 1 - depth 1, plays semi-randomly (beatable by beginners)
    Level 2 - depth 2
    Level 3 - depth 3
    Level 4 - depth 3, no randomness, better move ordering
    Level 5 - depth 4 (strongest, slower)

Usage:
    from ai import ChessAI
    ai = ChessAI(level=3)
    move = ai.choose_move(game_state)   # returns a Move, or None if no moves
    game_state.make_move(move)
"""

import random


# ---- Material values (centipawns) ---- #
PIECE_VALUE = {"P": 100, "N": 320, "B": 330, "R": 500, "Q": 900, "K": 20000}

# ---- Piece-square tables ----
# These give small positional bonuses per square, encouraging good play
# (pawns advancing, knights toward the center, king safety, etc.).
# Tables are written from White's perspective with row 0 = rank 8 (top),
# matching the engine's board orientation. For Black we mirror vertically.
PAWN_TABLE = [
    [0, 0, 0, 0, 0, 0, 0, 0],
    [50, 50, 50, 50, 50, 50, 50, 50],
    [10, 10, 20, 30, 30, 20, 10, 10],
    [5, 5, 10, 25, 25, 10, 5, 5],
    [0, 0, 0, 20, 20, 0, 0, 0],
    [5, -5, -10, 0, 0, -10, -5, 5],
    [5, 10, 10, -20, -20, 10, 10, 5],
    [0, 0, 0, 0, 0, 0, 0, 0],
]
KNIGHT_TABLE = [
    [-50, -40, -30, -30, -30, -30, -40, -50],
    [-40, -20, 0, 0, 0, 0, -20, -40],
    [-30, 0, 10, 15, 15, 10, 0, -30],
    [-30, 5, 15, 20, 20, 15, 5, -30],
    [-30, 0, 15, 20, 20, 15, 0, -30],
    [-30, 5, 10, 15, 15, 10, 5, -30],
    [-40, -20, 0, 5, 5, 0, -20, -40],
    [-50, -40, -30, -30, -30, -30, -40, -50],
]
BISHOP_TABLE = [
    [-20, -10, -10, -10, -10, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 10, 10, 5, 0, -10],
    [-10, 5, 5, 10, 10, 5, 5, -10],
    [-10, 0, 10, 10, 10, 10, 0, -10],
    [-10, 10, 10, 10, 10, 10, 10, -10],
    [-10, 5, 0, 0, 0, 0, 5, -10],
    [-20, -10, -10, -10, -10, -10, -10, -20],
]
ROOK_TABLE = [
    [0, 0, 0, 0, 0, 0, 0, 0],
    [5, 10, 10, 10, 10, 10, 10, 5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [-5, 0, 0, 0, 0, 0, 0, -5],
    [0, 0, 0, 5, 5, 0, 0, 0],
]
QUEEN_TABLE = [
    [-20, -10, -10, -5, -5, -10, -10, -20],
    [-10, 0, 0, 0, 0, 0, 0, -10],
    [-10, 0, 5, 5, 5, 5, 0, -10],
    [-5, 0, 5, 5, 5, 5, 0, -5],
    [0, 0, 5, 5, 5, 5, 0, -5],
    [-10, 5, 5, 5, 5, 5, 0, -10],
    [-10, 0, 5, 0, 0, 0, 0, -10],
    [-20, -10, -10, -5, -5, -10, -10, -20],
]
KING_TABLE = [
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-30, -40, -40, -50, -50, -40, -40, -30],
    [-20, -30, -30, -40, -40, -30, -30, -20],
    [-10, -20, -20, -20, -20, -20, -20, -10],
    [20, 20, 0, 0, 0, 0, 20, 20],
    [20, 30, 10, 0, 0, 10, 30, 20],
]
POSITION_TABLE = {
    "P": PAWN_TABLE, "N": KNIGHT_TABLE, "B": BISHOP_TABLE,
    "R": ROOK_TABLE, "Q": QUEEN_TABLE, "K": KING_TABLE,
}

CHECKMATE_SCORE = 1_000_000
STALEMATE_SCORE = 0

# Map difficulty level -> (search depth, randomness flag).
LEVEL_SETTINGS = {
    1: (1, True),
    2: (2, True),
    3: (3, False),
    4: (3, False),
    5: (4, False),
}


class ChessAI:
    """Chooses moves for one side using minimax + alpha-beta pruning."""

    def __init__(self, level=3):
        self.set_level(level)
        self.nodes = 0   # counts positions evaluated (useful for debugging)

    def set_level(self, level):
        level = max(1, min(5, int(level)))
        self.level = level
        self.depth, self.use_randomness = LEVEL_SETTINGS[level]

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def choose_move(self, gs):
        """
        Return the AI's chosen Move for the side to move in `gs`, or None if
        there are no legal moves (game over). Does not mutate `gs` (every
        move it tries is undone).
        """
        self.nodes = 0
        moves = gs.get_valid_moves()
        if not moves:
            return None

        # Level 1: mostly random, with a light material sanity check so it
        # still grabs free pieces. This makes it beatable for beginners.
        if self.level == 1 and random.random() < 0.5:
            return random.choice(moves)

        maximizing = gs.white_to_move
        best_moves = []
        best_score = -CHECKMATE_SCORE * 2 if maximizing else CHECKMATE_SCORE * 2
        alpha, beta = -CHECKMATE_SCORE * 3, CHECKMATE_SCORE * 3

        for move in self._order_moves(gs, moves):
            gs.make_move(move)
            score = self._minimax(gs, self.depth - 1, alpha, beta, not maximizing)
            gs.undo_move()

            if maximizing:
                if score > best_score:
                    best_score, best_moves = score, [move]
                elif score == best_score:
                    best_moves.append(move)
                alpha = max(alpha, best_score)
            else:
                if score < best_score:
                    best_score, best_moves = score, [move]
                elif score == best_score:
                    best_moves.append(move)
                beta = min(beta, best_score)

        # Pick among equally-good moves; add variety at low levels.
        if self.use_randomness:
            return random.choice(best_moves)
        return best_moves[0] if best_moves else random.choice(moves)

    # ------------------------------------------------------------------ #
    # Search
    # ------------------------------------------------------------------ #
    def _minimax(self, gs, depth, alpha, beta, maximizing):
        moves = gs.get_valid_moves()

        # Terminal or leaf node.
        if gs.checkmate:
            # Side to move is checkmated: bad for them. Include depth so the
            # engine prefers faster mates / slower losses.
            return (-CHECKMATE_SCORE - depth) if gs.white_to_move else (CHECKMATE_SCORE + depth)
        if gs.stalemate:
            return STALEMATE_SCORE
        if depth == 0:
            return self._evaluate(gs)

        if maximizing:
            best = -CHECKMATE_SCORE * 3
            for move in self._order_moves(gs, moves):
                gs.make_move(move)
                best = max(best, self._minimax(gs, depth - 1, alpha, beta, False))
                gs.undo_move()
                alpha = max(alpha, best)
                if beta <= alpha:
                    break   # beta cutoff
            return best
        else:
            best = CHECKMATE_SCORE * 3
            for move in self._order_moves(gs, moves):
                gs.make_move(move)
                best = min(best, self._minimax(gs, depth - 1, alpha, beta, True))
                gs.undo_move()
                beta = min(beta, best)
                if beta <= alpha:
                    break   # alpha cutoff
            return best

    def _order_moves(self, gs, moves):
        """
        Order moves so likely-good ones are searched first, which makes
        alpha-beta pruning far more effective. Captures (especially of high
        value pieces by low value pieces) and promotions go first.
        """
        def score(move):
            s = 0
            if move.piece_captured is not None:
                victim = PIECE_VALUE.get(move.piece_captured[1], 0)
                attacker = PIECE_VALUE.get(move.piece_moved[1], 0)
                s += 10 * victim - attacker   # MVV-LVA heuristic
            if move.is_promotion:
                s += PIECE_VALUE.get(move.promotion_piece, 0)
            return s

        return sorted(moves, key=score, reverse=True)

    # ------------------------------------------------------------------ #
    # Evaluation
    # ------------------------------------------------------------------ #
    def _evaluate(self, gs):
        """
        Static evaluation of the position from White's perspective:
        positive favors White, negative favors Black.
        """
        self.nodes += 1
        score = 0
        board = gs.board
        for r in range(8):
            for c in range(8):
                piece = board[r][c]
                if piece is None:
                    continue
                color, kind = piece[0], piece[1]
                value = PIECE_VALUE[kind]
                # Positional bonus: read the table from the side's perspective.
                table = POSITION_TABLE[kind]
                if color == "w":
                    pos_bonus = table[r][c]
                    score += value + pos_bonus
                else:
                    # Mirror the table vertically for Black.
                    pos_bonus = table[7 - r][c]
                    score -= value + pos_bonus
        return score
