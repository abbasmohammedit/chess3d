"""
main.py
-------
Pygame front end for the chess engine: rendering, input, and the game loop.
All chess rules live in chess_engine.py; this file only deals with UI.

Run:
    python main.py

Controls:
    - Click a piece to select it; legal destinations are highlighted.
    - Click a highlighted square to move.
    - On promotion, press Q / R / B / N to choose the piece.
    - Press U to undo, R to restart (also restarts after game over).
    - Press M to toggle opponent: 2-player (hot-seat) vs computer.
    - Press C to choose your color vs the computer (restarts the game).
      White always moves first, so if you pick Black the computer opens.
    - Press + / - to raise / lower the computer's difficulty (levels 1-5).
"""

import sys
import pygame

import chess_engine
from ai import ChessAI

# ---- Layout constants ---- #
BOARD_SIZE = 640                      # board is 640x640 px
DIMENSION = 8                         # 8x8 squares
SQUARE = BOARD_SIZE // DIMENSION      # size of one square
PANEL_WIDTH = 220                     # side panel for status text
WIDTH = BOARD_SIZE + PANEL_WIDTH
HEIGHT = BOARD_SIZE
FPS = 60

# ---- Colors ---- #
LIGHT = (240, 217, 181)
DARK = (181, 136, 99)
HIGHLIGHT_SELECT = (246, 246, 105)    # selected square
HIGHLIGHT_MOVE = (124, 192, 214)      # legal destination markers
CHECK_COLOR = (231, 76, 60)           # king in check
PANEL_BG = (40, 44, 52)
TEXT_COLOR = (236, 240, 241)

# Unicode chess glyphs, drawn with a system font so no image assets are needed.
PIECE_UNICODE = {
    "wK": "\u2654", "wQ": "\u2655", "wR": "\u2656",
    "wB": "\u2657", "wN": "\u2658", "wP": "\u2659",
    "bK": "\u265A", "bQ": "\u265B", "bR": "\u265C",
    "bB": "\u265D", "bN": "\u265E", "bP": "\u265F",
}


def draw_board(screen):
    """Draw the 64 alternating squares."""
    for r in range(DIMENSION):
        for c in range(DIMENSION):
            color = LIGHT if (r + c) % 2 == 0 else DARK
            pygame.draw.rect(
                screen, color, (c * SQUARE, r * SQUARE, SQUARE, SQUARE)
            )


def draw_pieces(screen, board, piece_font):
    """Draw each piece as a Unicode glyph centered in its square."""
    for r in range(DIMENSION):
        for c in range(DIMENSION):
            piece = board[r][c]
            if piece is None:
                continue
            glyph = PIECE_UNICODE[piece]
            # Outline effect: draw a dark glyph behind a light one for contrast.
            back = "black" if piece[0] == "w" else "black"
            fore = (250, 250, 250) if piece[0] == "w" else (20, 20, 20)
            text = piece_font.render(glyph, True, fore)
            outline = piece_font.render(glyph, True, back)
            rect = text.get_rect(center=(c * SQUARE + SQUARE // 2, r * SQUARE + SQUARE // 2))
            for ox, oy in [(-2, 0), (2, 0), (0, -2), (0, 2)]:
                screen.blit(outline, rect.move(ox, oy))
            screen.blit(text, rect)


def highlight_squares(screen, gs, selected, valid_moves):
    """Highlight the selected piece and its legal destinations."""
    # King in check gets a red tint.
    if gs.in_check():
        kr, kc = gs.white_king if gs.white_to_move else gs.black_king
        s = pygame.Surface((SQUARE, SQUARE))
        s.set_alpha(150)
        s.fill(CHECK_COLOR)
        screen.blit(s, (kc * SQUARE, kr * SQUARE))

    if selected is None:
        return
    r, c = selected
    # Selected square.
    s = pygame.Surface((SQUARE, SQUARE))
    s.set_alpha(150)
    s.fill(HIGHLIGHT_SELECT)
    screen.blit(s, (c * SQUARE, r * SQUARE))

    # Destination markers: a dot for a quiet move, a ring for a capture.
    for m in valid_moves:
        if m.start_row == r and m.start_col == c:
            cx = m.end_col * SQUARE + SQUARE // 2
            cy = m.end_row * SQUARE + SQUARE // 2
            if m.piece_captured is not None or m.is_enpassant:
                pygame.draw.circle(screen, HIGHLIGHT_MOVE, (cx, cy), SQUARE // 2, 5)
            else:
                pygame.draw.circle(screen, HIGHLIGHT_MOVE, (cx, cy), SQUARE // 6)


def draw_panel(screen, gs, font, big_font, vs_computer=False, ai_level=3,
               ai_thinking=False, human_is_white=True):
    """Draw the side panel with turn info, opponent mode, and game status."""
    pygame.draw.rect(screen, PANEL_BG, (BOARD_SIZE, 0, PANEL_WIDTH, HEIGHT))
    x = BOARD_SIZE + 16
    y = 24

    title = big_font.render("Chess", True, TEXT_COLOR)
    screen.blit(title, (x, y))
    y += 56

    # Opponent mode line.
    if vs_computer:
        mode_line = f"vs Computer (Lv {ai_level})"
    else:
        mode_line = "2 Players (hot-seat)"
    screen.blit(font.render(mode_line, True, (180, 200, 160)), (x, y))
    y += 30

    # Which color the human plays (only meaningful vs the computer).
    if vs_computer:
        you = "White" if human_is_white else "Black"
        screen.blit(font.render(f"You play: {you}", True, (180, 200, 160)), (x, y))
        y += 30
    else:
        y += 10

    if gs.checkmate:
        winner = "Black" if gs.white_to_move else "White"
        lines = ["Checkmate!", f"{winner} wins.", "", "Press R to restart"]
    elif gs.stalemate:
        lines = ["Stalemate.", "Draw.", "", "Press R to restart"]
    else:
        turn = "White" if gs.white_to_move else "Black"
        lines = [f"Turn: {turn}"]
        if gs.in_check():
            lines.append("Check!")
        if ai_thinking:
            lines.append("Computer thinking...")

    for line in lines:
        surface = font.render(line, True, TEXT_COLOR)
        screen.blit(surface, (x, y))
        y += 32

    # Controls hint at the bottom.
    y = HEIGHT - 190
    hints = ["Controls:", "Click to move", "U = undo", "R = restart",
             "M = toggle opponent", "C = choose color", "+/- = difficulty"]
    for hint in hints:
        surface = font.render(hint, True, (150, 160, 170))
        screen.blit(surface, (x, y))
        y += 28


def get_square_under_mouse(pos):
    """Convert a pixel position to (row, col), or None if off the board."""
    x, y = pos
    if x >= BOARD_SIZE or y >= BOARD_SIZE:
        return None
    return (y // SQUARE, x // SQUARE)


def choose_promotion(screen, font):
    """Block until the user presses a key to choose a promotion piece."""
    prompt = font.render("Promote: Q R B N", True, TEXT_COLOR)
    box = prompt.get_rect(center=(BOARD_SIZE // 2, BOARD_SIZE // 2))
    bg = box.inflate(40, 30)
    pygame.draw.rect(screen, PANEL_BG, bg)
    pygame.draw.rect(screen, TEXT_COLOR, bg, 2)
    screen.blit(prompt, box)
    pygame.display.flip()

    mapping = {
        pygame.K_q: "Q", pygame.K_r: "R",
        pygame.K_b: "B", pygame.K_n: "N",
    }
    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pygame.KEYDOWN and event.key in mapping:
                return mapping[event.key]


def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Chess")
    clock = pygame.time.Clock()

    # Fonts. The default pygame font renders the chess glyphs on all platforms.
    piece_font = pygame.font.SysFont("DejaVu Sans", int(SQUARE * 0.7))
    ui_font = pygame.font.SysFont("DejaVu Sans", 22)
    big_font = pygame.font.SysFont("DejaVu Sans", 40, bold=True)

    gs = chess_engine.GameState()
    valid_moves = gs.get_valid_moves()

    selected = None           # (row, col) of the currently selected piece
    move_made = False         # recompute valid moves only when needed

    # ---- AI opponent state ----
    vs_computer = False       # False = 2-player hot-seat; True = play the computer
    ai_level = 3              # difficulty 1-5
    ai = ChessAI(level=ai_level)
    human_is_white = True     # which color the human plays vs the computer
    ai_thinking = False       # true for one frame so we can render "thinking..."

    def human_to_move():
        """Is it a human's turn right now?"""
        if not vs_computer:
            return True
        # The human is to move when the side to move matches their color.
        return gs.white_to_move == human_is_white

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if gs.checkmate or gs.stalemate:
                    continue
                if not human_to_move():
                    continue   # ignore clicks while the computer is to move
                square = get_square_under_mouse(pygame.mouse.get_pos())
                if square is None:
                    continue
                r, c = square

                if selected is None:
                    # Select only your own piece.
                    piece = gs.board[r][c]
                    if piece is not None and (piece[0] == "w") == gs.white_to_move:
                        selected = (r, c)
                else:
                    # Try to make a move from selected -> clicked square.
                    chosen = None
                    for m in valid_moves:
                        if (
                            m.start_row == selected[0]
                            and m.start_col == selected[1]
                            and m.end_row == r
                            and m.end_col == c
                        ):
                            chosen = m
                            break

                    if chosen is not None:
                        if chosen.is_promotion:
                            chosen.promotion_piece = choose_promotion(screen, big_font)
                        gs.make_move(chosen)
                        move_made = True
                        selected = None
                    else:
                        # Reselect if you clicked another of your pieces.
                        piece = gs.board[r][c]
                        if piece is not None and (piece[0] == "w") == gs.white_to_move:
                            selected = (r, c)
                        else:
                            selected = None

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_u:
                    # Undo. Against the computer, undo two half-moves so it
                    # comes back to the human's turn.
                    gs.undo_move()
                    if vs_computer and gs.move_log:
                        gs.undo_move()
                    selected = None
                    move_made = True
                elif event.key == pygame.K_r:
                    gs = chess_engine.GameState()
                    selected = None
                    move_made = True
                elif event.key == pygame.K_m:
                    # Toggle opponent between hot-seat and computer.
                    vs_computer = not vs_computer
                    selected = None
                    ai_thinking = False
                elif event.key == pygame.K_c:
                    # Choose your color vs the computer. Switching sides
                    # restarts the game (White always moves first).
                    human_is_white = not human_is_white
                    gs = chess_engine.GameState()
                    valid_moves = gs.get_valid_moves()
                    selected = None
                    ai_thinking = False
                elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    ai_level = min(5, ai_level + 1)
                    ai.set_level(ai_level)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    ai_level = max(1, ai_level - 1)
                    ai.set_level(ai_level)

        if move_made:
            valid_moves = gs.get_valid_moves()
            move_made = False

        # ---- Computer's turn ----
        # If playing the computer and it's the AI's move (game not over),
        # render a "thinking" frame first, then compute and play its move.
        if (vs_computer and not gs.checkmate and not gs.stalemate
                and not human_to_move()):
            if not ai_thinking:
                ai_thinking = True   # let one frame draw the "thinking" note
            else:
                ai_move = ai.choose_move(gs)
                if ai_move is not None:
                    gs.make_move(ai_move)
                    valid_moves = gs.get_valid_moves()
                selected = None
                ai_thinking = False

        # ---- Render ---- #
        draw_board(screen)
        highlight_squares(screen, gs, selected, valid_moves)
        draw_pieces(screen, gs.board, piece_font)
        draw_panel(screen, gs, ui_font, big_font,
                   vs_computer=vs_computer, ai_level=ai_level,
                   ai_thinking=ai_thinking, human_is_white=human_is_white)

        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
