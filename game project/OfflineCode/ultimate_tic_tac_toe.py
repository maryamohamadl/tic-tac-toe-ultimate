# NOTE: This is the course-required entry script. Organized copies live in online/ and offline/.

import pygame
import sys
import time

pygame.init()

# ---------------- CONFIG ----------------
BOARD_PIX = 360
HEADER_HEIGHT = 60
WIDTH = BOARD_PIX
HEIGHT = BOARD_PIX + HEADER_HEIGHT

CELL = BOARD_PIX // 9          # 40
BOARD = BOARD_PIX // 3         # 120

screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Ultimate Tic Tac Toe (Offline)")

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED   = (200, 0, 0)
BLUE  = (0, 0, 200)
GRAY  = (220, 220, 220)
X_BG  = (255, 200, 200)
O_BG  = (200, 200, 255)

FONT = pygame.font.SysFont(None, 26)
BIG_FONT = pygame.font.SysFont(None, 44)

# ---------------- GAME STATE ----------------
board = [[[""]*9 for _ in range(3)] for _ in range(3)]  # 3x3 small boards, each 9 cells
active_board = (-1, -1)   # (-1,-1) = free choice
current_player = "X"
winner = None  # "X", "O", or "DRAW"

# time spent by each player (seconds) + turn start time
timers = {"X": 0.0, "O": 0.0}
turn_start_time = time.time()

# session stats (for tournament / repeated play)
stats = {
    "X": {"W": 0, "L": 0, "D": 0},
    "O": {"W": 0, "L": 0, "D": 0},
}

# ---------------- RULES / CHECKS ----------------
WINS_3 = [
    (0,1,2),(3,4,5),(6,7,8),
    (0,3,6),(1,4,7),(2,5,8),
    (0,4,8),(2,4,6),
]

def check_small_win(sb):
    for a,b,c in WINS_3:
        if sb[a] and sb[a] == sb[b] == sb[c]:
            return sb[a]
    return None

def small_board_blocked(board_state, br, bc):
    sb = board_state[br][bc]
    return check_small_win(sb) is not None or all(sb)

def check_global_win():
    big = [None] * 9
    for i in range(9):
        br, bc = divmod(i, 3)
        big[i] = check_small_win(board[br][bc])

    for a,b,c in WINS_3:
        if big[a] and big[a] == big[b] == big[c]:
            return big[a]
    return None

def any_legal_move(board_state, active):
    abr, abc = active
    if abr == -1:
        for br in range(3):
            for bc in range(3):
                if small_board_blocked(board_state, br, bc):
                    continue
                if "" in board_state[br][bc]:
                    return True
        return False
    # must play inside active board unless it is blocked/filled
    if not small_board_blocked(board_state, abr, abc) and "" in board_state[abr][abc]:
        return True
    # otherwise free choice
    for br in range(3):
        for bc in range(3):
            if small_board_blocked(board_state, br, bc):
                continue
            if "" in board_state[br][bc]:
                return True
    return False

# ---------------- UI HELPERS ----------------
def _format_time(t: float) -> str:
    mins = int(t // 60)
    secs = int(t % 60)
    return f"{mins:02d}:{secs:02d}"

def _effective_times():
    # include current running turn time for the player whose turn it is
    now = time.time()
    elapsed = now - turn_start_time
    x_t = timers["X"] + (elapsed if current_player == "X" and not winner else 0)
    o_t = timers["O"] + (elapsed if current_player == "O" and not winner else 0)
    return x_t, o_t

def draw_header():
    # Color the header based on whose turn it is (requested UI cue):
    # X -> red-tinted, O -> blue-tinted. Keep neutral when game is over.
    if winner:
        header_bg = (240, 240, 240)
    else:
        header_bg = X_BG if current_player == "X" else O_BG

    pygame.draw.rect(screen, header_bg, (0, 0, WIDTH, HEADER_HEIGHT))
    x_t, o_t = _effective_times()

    turn_txt = f"Turn: {current_player}" if not winner else "Game Over"
    ab_txt = "Active: ANY" if active_board == (-1, -1) else f"Active: {active_board[0]},{active_board[1]}"

    left = FONT.render(f"X time {_format_time(x_t)}", True, BLACK)
    right = FONT.render(f"O time {_format_time(o_t)}", True, BLACK)
    mid = FONT.render(turn_txt + "   |   " + ab_txt, True, BLACK)

    screen.blit(left, (10, 10))
    screen.blit(mid, (10, 32))
    screen.blit(right, (WIDTH - right.get_width() - 10, 10))

def draw_board():
    # background
    screen.fill(WHITE)
    draw_header()

    OFFSET_Y = HEADER_HEIGHT

    # draw small board backgrounds based on winner
    for br in range(3):
        for bc in range(3):
            sb = board[br][bc]
            sw = check_small_win(sb)
            ox = bc * BOARD
            oy = OFFSET_Y + br * BOARD
            if sw == "X":
                pygame.draw.rect(screen, X_BG, (ox, oy, BOARD, BOARD))
            elif sw == "O":
                pygame.draw.rect(screen, O_BG, (ox, oy, BOARD, BOARD))
            elif small_board_blocked(board, br, bc):
                pygame.draw.rect(screen, GRAY, (ox, oy, BOARD, BOARD))

    # active board highlight
    if not winner and active_board != (-1, -1):
        br, bc = active_board
        pygame.draw.rect(
            screen, (255, 255, 0),
            (bc*BOARD, OFFSET_Y + br*BOARD, BOARD, BOARD),
            4
        )

    # grid lines
    # thin cell lines
    for i in range(10):
        pygame.draw.line(screen, BLACK, (i*CELL, OFFSET_Y), (i*CELL, OFFSET_Y + BOARD_PIX), 1)
        pygame.draw.line(screen, BLACK, (0, OFFSET_Y + i*CELL), (BOARD_PIX, OFFSET_Y + i*CELL), 1)

    # thick board separators
    for i in range(4):
        pygame.draw.line(screen, BLACK, (i*BOARD, OFFSET_Y), (i*BOARD, OFFSET_Y + BOARD_PIX), 3)
        pygame.draw.line(screen, BLACK, (0, OFFSET_Y + i*BOARD), (BOARD_PIX, OFFSET_Y + i*BOARD), 3)

    # X/O marks
    for br in range(3):
        for bc in range(3):
            ox = bc * BOARD
            oy = OFFSET_Y + br * BOARD
            sb = board[br][bc]
            for idx, val in enumerate(sb):
                if not val:
                    continue
                r, c = divmod(idx, 3)
                txt = FONT.render(val, True, RED if val == "X" else BLUE)
                screen.blit(txt, txt.get_rect(center=(ox + c*CELL + CELL//2, oy + r*CELL + CELL//2)))

def _finalize_turn_time():
    global turn_start_time
    now = time.time()
    timers[current_player] += (now - turn_start_time)
    turn_start_time = now

def _apply_result_stats(result: str):
    # result: "X" / "O" / "DRAW"
    if result == "DRAW":
        stats["X"]["D"] += 1
        stats["O"]["D"] += 1
        return
    loser = "O" if result == "X" else "X"
    stats[result]["W"] += 1
    stats[loser]["L"] += 1

def draw_winner_overlay():
    if not winner:
        return

    # lock-in final turn time once (if not already)
    # (we call _finalize_turn_time() at the moment winner is set, but this is a safety)
    x_t = timers["X"]
    o_t = timers["O"]

    s = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
    s.fill((255, 255, 255, 190))
    screen.blit(s, (0, 0))

    if winner == "DRAW":
        title = "DRAW"
        detail = f"X {_format_time(x_t)}   |   O {_format_time(o_t)}"
        t1 = BIG_FONT.render(title, True, BLACK)
        t2 = FONT.render(detail, True, BLACK)
        screen.blit(t1, t1.get_rect(center=(WIDTH//2, HEIGHT//2 - 20)))
        screen.blit(t2, t2.get_rect(center=(WIDTH//2, HEIGHT//2 + 20)))
    else:
        title = f"{winner} WINS"
        loser = "O" if winner == "X" else "X"
        detail = f"Winner time {_format_time(timers[winner])}   |   Loser time {_format_time(timers[loser])}"
        t1 = BIG_FONT.render(title, True, BLACK)
        t2 = FONT.render(detail, True, BLACK)
        screen.blit(t1, t1.get_rect(center=(WIDTH//2, HEIGHT//2 - 20)))
        screen.blit(t2, t2.get_rect(center=(WIDTH//2, HEIGHT//2 + 20)))

    # session stats
    sx = stats["X"]; so = stats["O"]
    s3 = FONT.render(f"Stats  X: W{sx['W']} L{sx['L']} D{sx['D']}   |   O: W{so['W']} L{so['L']} D{so['D']}", True, BLACK)
    s4 = FONT.render("Press R to restart (keep stats)  |  Esc to quit", True, BLACK)
    screen.blit(s3, s3.get_rect(center=(WIDTH//2, HEIGHT//2 + 60)))
    screen.blit(s4, s4.get_rect(center=(WIDTH//2, HEIGHT//2 + 90)))

# ---------------- INPUT / MOVE LOGIC ----------------
def _pixel_to_move(pos):
    x, y = pos
    y -= HEADER_HEIGHT
    if y < 0 or x < 0 or x >= BOARD_PIX or y >= BOARD_PIX:
        return None
    br = y // BOARD
    bc = x // BOARD
    lr = (y % BOARD) // CELL
    lc = (x % BOARD) // CELL
    return int(br), int(bc), int(lr), int(lc)

def handle_click(pos):
    global current_player, active_board, winner

    if winner:
        return

    m = _pixel_to_move(pos)
    if m is None:
        return

    br, bc, lr, lc = m
    idx = lr*3 + lc

    # must follow active board constraint
    if active_board != (-1, -1) and (br, bc) != active_board:
        return

    # can't play in blocked board
    if small_board_blocked(board, br, bc):
        return

    # cell must be empty
    if board[br][bc][idx] != "":
        return

    # place
    board[br][bc][idx] = current_player

    # compute next active board
    next_active = (lr, lc)
    if small_board_blocked(board, *next_active):
        active_board = (-1, -1)
    else:
        active_board = next_active

    # check end conditions
    w = check_global_win()
    if w:
        _finalize_turn_time()
        winner = w
        _apply_result_stats(winner)
        return

    if not any_legal_move(board, active_board):
        _finalize_turn_time()
        winner = "DRAW"
        _apply_result_stats(winner)
        return

    # switch player and start next timer
    _finalize_turn_time()
    current_player = "O" if current_player == "X" else "X"

def reset_game(keep_stats=True):
    global board, active_board, current_player, winner, timers, turn_start_time, stats
    board = [[[""]*9 for _ in range(3)] for _ in range(3)]
    active_board = (-1, -1)
    current_player = "X"
    winner = None
    timers = {"X": 0.0, "O": 0.0}
    turn_start_time = time.time()
    if not keep_stats:
        stats = {"X": {"W": 0, "L": 0, "D": 0}, "O": {"W": 0, "L": 0, "D": 0}}

# ---------------- MAIN LOOP ----------------
def main():
    clock = pygame.time.Clock()

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                sys.exit()
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    pygame.quit()
                    sys.exit()
                if event.key == pygame.K_r:
                    reset_game(keep_stats=True)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                handle_click(event.pos)

        draw_board()
        draw_winner_overlay()

        pygame.display.flip()
        clock.tick(60)

if __name__ == "__main__":
    main()
