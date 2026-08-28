"""
chess_engine.py
---------------
Pure chess logic: board representation, move generation, and rules.
No UI, no pygame. This makes the engine easy to test and reuse
(e.g. for an AI opponent later).

Board representation
--------------------
The board is an 8x8 grid stored as a list of 8 rows, each row a list of 8
squares. Row 0 is the top of the screen (rank 8), row 7 is the bottom (rank 1).
Column 0 is file 'a', column 7 is file 'h'.

Each square holds either None (empty) or a 2-character string:
    first char : color  -> 'w' (white) or 'b' (black)
    second char: piece  -> 'P','N','B','R','Q','K'
Example: 'wP' is a white pawn, 'bK' is a black king.
"""

from copy import deepcopy


class Move:
    """A single move. Stores enough info to render, apply, and describe it."""

    def __init__(self, start, end, board, is_enpassant=False, is_castle=False):
        self.start_row, self.start_col = start
        self.end_row, self.end_col = end
        self.piece_moved = board[self.start_row][self.start_col]
        self.piece_captured = board[self.end_row][self.end_col]

        # Special-move flags
        self.is_enpassant = is_enpassant
        self.is_castle = is_castle
        if is_enpassant:
            # Captured pawn sits on the moving pawn's start row, end column
            self.piece_captured = board[self.start_row][self.end_col]

        # Pawn promotion: a pawn reaching the far rank
        self.is_promotion = (
            self.piece_moved is not None
            and self.piece_moved[1] == "P"
            and (self.end_row == 0 or self.end_row == 7)
        )
        # Which piece to promote to (set by the UI/AI); default queen.
        self.promotion_piece = "Q"

    def __eq__(self, other):
        return (
            isinstance(other, Move)
            and self.start_row == other.start_row
            and self.start_col == other.start_col
            and self.end_row == other.end_row
            and self.end_col == other.end_col
        )

    def __hash__(self):
        return hash((self.start_row, self.start_col, self.end_row, self.end_col))

    def chess_notation(self):
        """Return a simple coordinate string like 'e2e4' (not full SAN)."""
        return self._sq(self.start_row, self.start_col) + self._sq(
            self.end_row, self.end_col
        )

    @staticmethod
    def _sq(row, col):
        files = "abcdefgh"
        ranks = "87654321"
        return files[col] + ranks[row]


class GameState:
    """Holds the board and everything needed to generate and apply moves."""

    def __init__(self):
        # Standard starting position.
        self.board = [
            ["bR", "bN", "bB", "bQ", "bK", "bB", "bN", "bR"],
            ["bP", "bP", "bP", "bP", "bP", "bP", "bP", "bP"],
            [None, None, None, None, None, None, None, None],
            [None, None, None, None, None, None, None, None],
            [None, None, None, None, None, None, None, None],
            [None, None, None, None, None, None, None, None],
            ["wP", "wP", "wP", "wP", "wP", "wP", "wP", "wP"],
            ["wR", "wN", "wB", "wQ", "wK", "wB", "wN", "wR"],
        ]
        self.white_to_move = True
        self.move_log = []

        # King positions, updated as kings move.
        self.white_king = (7, 4)
        self.black_king = (0, 4)

        self.checkmate = False
        self.stalemate = False

        # En passant target square (row, col) that a pawn could capture into,
        # valid only for the immediately following move. None if unavailable.
        self.enpassant_square = None

        # Castling rights. Set to False once the relevant king/rook moves.
        self.castle_rights = {
            "wK": True,  # white kingside
            "wQ": True,  # white queenside
            "bK": True,  # black kingside
            "bQ": True,  # black queenside
        }
        # History of the above, so undo can restore them.
        self.enpassant_log = [self.enpassant_square]
        self.castle_rights_log = [dict(self.castle_rights)]

    # ------------------------------------------------------------------ #
    # Applying and undoing moves
    # ------------------------------------------------------------------ #
    def make_move(self, move):
        """Apply a validated move to the board and update all state."""
        self.board[move.start_row][move.start_col] = None
        self.board[move.end_row][move.end_col] = move.piece_moved
        self.move_log.append(move)

        # Track king location.
        if move.piece_moved == "wK":
            self.white_king = (move.end_row, move.end_col)
        elif move.piece_moved == "bK":
            self.black_king = (move.end_row, move.end_col)

        # Pawn promotion.
        if move.is_promotion:
            color = move.piece_moved[0]
            self.board[move.end_row][move.end_col] = color + move.promotion_piece

        # En passant capture removes the pawn that sits beside the mover.
        if move.is_enpassant:
            self.board[move.start_row][move.end_col] = None

        # Update en passant target: only set when a pawn advances two squares.
        if move.piece_moved[1] == "P" and abs(move.start_row - move.end_row) == 2:
            self.enpassant_square = ((move.start_row + move.end_row) // 2, move.start_col)
        else:
            self.enpassant_square = None

        # Castling: move the rook to the other side of the king.
        if move.is_castle:
            if move.end_col - move.start_col == 2:  # kingside
                self.board[move.end_row][move.end_col - 1] = self.board[move.end_row][7]
                self.board[move.end_row][7] = None
            else:  # queenside
                self.board[move.end_row][move.end_col + 1] = self.board[move.end_row][0]
                self.board[move.end_row][0] = None

        self._update_castle_rights(move)

        self.enpassant_log.append(self.enpassant_square)
        self.castle_rights_log.append(dict(self.castle_rights))

        self.white_to_move = not self.white_to_move

    def undo_move(self):
        """Reverse the last move. Restores captured pieces and all state."""
        if not self.move_log:
            return
        move = self.move_log.pop()
        self.board[move.start_row][move.start_col] = move.piece_moved
        self.board[move.end_row][move.end_col] = move.piece_captured

        if move.piece_moved == "wK":
            self.white_king = (move.start_row, move.start_col)
        elif move.piece_moved == "bK":
            self.black_king = (move.start_row, move.start_col)

        # Undo en passant: the captured pawn goes back beside the mover,
        # and the landing square becomes empty.
        if move.is_enpassant:
            self.board[move.end_row][move.end_col] = None
            self.board[move.start_row][move.end_col] = move.piece_captured

        # Undo castling: put the rook back in its corner.
        if move.is_castle:
            if move.end_col - move.start_col == 2:  # kingside
                self.board[move.end_row][7] = self.board[move.end_row][move.end_col - 1]
                self.board[move.end_row][move.end_col - 1] = None
            else:  # queenside
                self.board[move.end_row][0] = self.board[move.end_row][move.end_col + 1]
                self.board[move.end_row][move.end_col + 1] = None

        # Restore en passant and castling state from history.
        self.enpassant_log.pop()
        self.enpassant_square = self.enpassant_log[-1]
        self.castle_rights_log.pop()
        self.castle_rights = dict(self.castle_rights_log[-1])

        self.white_to_move = not self.white_to_move
        self.checkmate = False
        self.stalemate = False

    def _update_castle_rights(self, move):
        """Revoke castling rights when a king or rook moves or is captured."""
        p = move.piece_moved
        if p == "wK":
            self.castle_rights["wK"] = False
            self.castle_rights["wQ"] = False
        elif p == "bK":
            self.castle_rights["bK"] = False
            self.castle_rights["bQ"] = False
        elif p == "wR":
            if (move.start_row, move.start_col) == (7, 0):
                self.castle_rights["wQ"] = False
            elif (move.start_row, move.start_col) == (7, 7):
                self.castle_rights["wK"] = False
        elif p == "bR":
            if (move.start_row, move.start_col) == (0, 0):
                self.castle_rights["bQ"] = False
            elif (move.start_row, move.start_col) == (0, 7):
                self.castle_rights["bK"] = False

        # A rook captured on its home square also removes that right.
        for (r, c, key) in [
            (7, 0, "wQ"), (7, 7, "wK"), (0, 0, "bQ"), (0, 7, "bK")
        ]:
            if (move.end_row, move.end_col) == (r, c):
                self.castle_rights[key] = False

    # ------------------------------------------------------------------ #
    # Legal move generation
    # ------------------------------------------------------------------ #
    def get_valid_moves(self):
        """
        All fully legal moves for the side to move: pseudo-legal moves
        filtered so the mover is not left in check.
        """
        moves = self._get_all_possible_moves()

        # Add castling separately (it depends on check state).
        if self.white_to_move:
            self._get_castle_moves(self.white_king[0], self.white_king[1], moves)
        else:
            self._get_castle_moves(self.black_king[0], self.black_king[1], moves)

        legal = []
        for move in moves:
            self.make_move(move)
            # After making our move it is the opponent's turn, so flip back
            # to check whether *we* are in check.
            self.white_to_move = not self.white_to_move
            if not self.in_check():
                legal.append(move)
            self.white_to_move = not self.white_to_move
            self.undo_move()

        if not legal:
            if self.in_check():
                self.checkmate = True
            else:
                self.stalemate = True
        else:
            self.checkmate = False
            self.stalemate = False

        return legal

    def in_check(self):
        """Is the side to move currently in check?"""
        if self.white_to_move:
            return self._square_attacked(*self.white_king)
        return self._square_attacked(*self.black_king)

    def _square_attacked(self, row, col):
        """Is (row, col) attacked by the side NOT to move?"""
        self.white_to_move = not self.white_to_move
        opp_moves = self._get_all_possible_moves()
        self.white_to_move = not self.white_to_move
        for m in opp_moves:
            if m.end_row == row and m.end_col == col:
                return True
        return False

    def _get_all_possible_moves(self):
        """Pseudo-legal moves (ignores leaving own king in check)."""
        moves = []
        for r in range(8):
            for c in range(8):
                piece = self.board[r][c]
                if piece is None:
                    continue
                color = piece[0]
                if (color == "w") != self.white_to_move:
                    continue
                kind = piece[1]
                if kind == "P":
                    self._pawn_moves(r, c, moves)
                elif kind == "N":
                    self._knight_moves(r, c, moves)
                elif kind == "B":
                    self._bishop_moves(r, c, moves)
                elif kind == "R":
                    self._rook_moves(r, c, moves)
                elif kind == "Q":
                    self._queen_moves(r, c, moves)
                elif kind == "K":
                    self._king_moves(r, c, moves)
        return moves

    # ---- per-piece move generators ---- #
    def _pawn_moves(self, r, c, moves):
        if self.white_to_move:
            direction, start_row, enemy = -1, 6, "b"
        else:
            direction, start_row, enemy = 1, 1, "w"

        # Forward one.
        if self._in_bounds(r + direction, c) and self.board[r + direction][c] is None:
            moves.append(Move((r, c), (r + direction, c), self.board))
            # Forward two from the start row.
            if r == start_row and self.board[r + 2 * direction][c] is None:
                moves.append(Move((r, c), (r + 2 * direction, c), self.board))

        # Captures (including en passant).
        for dc in (-1, 1):
            nr, nc = r + direction, c + dc
            if not self._in_bounds(nr, nc):
                continue
            target = self.board[nr][nc]
            if target is not None and target[0] == enemy:
                moves.append(Move((r, c), (nr, nc), self.board))
            elif self.enpassant_square == (nr, nc):
                moves.append(Move((r, c), (nr, nc), self.board, is_enpassant=True))

    def _knight_moves(self, r, c, moves):
        for dr, dc in [
            (-2, -1), (-2, 1), (-1, -2), (-1, 2),
            (1, -2), (1, 2), (2, -1), (2, 1),
        ]:
            self._add_if_ok(r, c, r + dr, c + dc, moves)

    def _king_moves(self, r, c, moves):
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == 0 and dc == 0:
                    continue
                self._add_if_ok(r, c, r + dr, c + dc, moves)

    def _bishop_moves(self, r, c, moves):
        self._slide(r, c, [(-1, -1), (-1, 1), (1, -1), (1, 1)], moves)

    def _rook_moves(self, r, c, moves):
        self._slide(r, c, [(-1, 0), (1, 0), (0, -1), (0, 1)], moves)

    def _queen_moves(self, r, c, moves):
        self._slide(
            r, c,
            [(-1, -1), (-1, 1), (1, -1), (1, 1), (-1, 0), (1, 0), (0, -1), (0, 1)],
            moves,
        )

    def _slide(self, r, c, directions, moves):
        """Sliding pieces: keep going until blocked or off board."""
        own = "w" if self.white_to_move else "b"
        for dr, dc in directions:
            nr, nc = r + dr, c + dc
            while self._in_bounds(nr, nc):
                target = self.board[nr][nc]
                if target is None:
                    moves.append(Move((r, c), (nr, nc), self.board))
                elif target[0] != own:
                    moves.append(Move((r, c), (nr, nc), self.board))
                    break
                else:
                    break
                nr, nc = nr + dr, nc + dc

    def _add_if_ok(self, r, c, nr, nc, moves):
        """Add a single-step move if the target is empty or an enemy."""
        if not self._in_bounds(nr, nc):
            return
        own = "w" if self.white_to_move else "b"
        target = self.board[nr][nc]
        if target is None or target[0] != own:
            moves.append(Move((r, c), (nr, nc), self.board))

    def _get_castle_moves(self, r, c, moves):
        """Add castling moves if legal (rights, empty path, no check)."""
        color = "w" if self.white_to_move else "b"
        home_row = 7 if color == "w" else 0

        # Castling is only possible from the king's original square. This also
        # guards the fixed column arithmetic below from ever going off-board.
        if (r, c) != (home_row, 4):
            return
        if self._square_attacked(r, c):
            return  # cannot castle out of check

        # Kingside: squares f and g empty, rook on h, path not attacked.
        if self.castle_rights[color + "K"]:
            if (
                self.board[r][5] is None
                and self.board[r][6] is None
                and self.board[r][7] == color + "R"
            ):
                if not self._square_attacked(r, 5) and not self._square_attacked(r, 6):
                    moves.append(Move((r, c), (r, 6), self.board, is_castle=True))
        # Queenside: squares b, c, d empty, rook on a, path not attacked.
        if self.castle_rights[color + "Q"]:
            if (
                self.board[r][1] is None
                and self.board[r][2] is None
                and self.board[r][3] is None
                and self.board[r][0] == color + "R"
            ):
                if not self._square_attacked(r, 2) and not self._square_attacked(r, 3):
                    moves.append(Move((r, c), (r, 2), self.board, is_castle=True))

    @staticmethod
    def _in_bounds(r, c):
        return 0 <= r < 8 and 0 <= c < 8
