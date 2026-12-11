# NOTE: This is the course-required entry script. Organized copies live in online/ and offline/.

import pygame
import sys
import socket
import pickle
import threading
import time

# ---------------- CONFIG ----------------
WIDTH = 360
# Board is 360px; keep a compact header similar to the offline UI.
HEADER_HEIGHT = 60
HEIGHT = 360 + HEADER_HEIGHT
CELL = 40
BOARD = 120
SERVER_IP = '127.0.0.1'  # Use localhost when server runs on same PC
PORT = 5555

pygame.init()

screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Ultimate Tic Tac Toe Client")

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
RED   = (200, 0, 0)
BLUE  = (0, 0, 200)
GRAY  = (220, 220, 220)
X_BG  = (255, 200, 200)
O_BG  = (200, 200, 255)
GREEN = (0, 200, 0)

FONT = pygame.font.SysFont(None, 26)
BIG_FONT = pygame.font.SysFont(None, 44)
UI_FONT = pygame.font.SysFont(None, 24)

# Local, display-only session stats (server does not keep these).
session_stats = {
    "X": {"W": 0, "L": 0, "D": 0},
    "O": {"W": 0, "L": 0, "D": 0},
}

# Freeze timers at game-over once, so time doesn't keep running and last-turn time is counted.
_frozen_times = None  # dict like {"X": seconds, "O": seconds}
_last_winner_seen = None

# ---------------- STATE ----------------
client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
my_symbol = None
game_state = None
connected = False

# ---------------- NETWORK THREAD ----------------
def receive_data():
    global my_symbol, game_state, connected
    try:
        client.connect((SERVER_IP, PORT))
        connected = True
        
        # First message is identification
        init_data = pickle.loads(client.recv(2048))
        my_symbol = init_data["symbol"]
        print(f"Connected as Player {my_symbol}")

        while True:
            try:
                data = pickle.loads(client.recv(4096*4))
                game_state = data
            except:
                break
    except Exception as e:
        print(f"Connection error: {e}")

threading.Thread(target=receive_data, daemon=True).start()

# ---------------- LOGIC HELPERS ----------------
def check_small_win(b):
    wins = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]
    for a,b1,c in wins:
        if b[a] and b[a] == b[b1] == b[c]:
            return b[a]
    return None

def small_board_locked(board_state, br, bc):
    sb = board_state[br][bc]
    return check_small_win(sb) is not None or all(sb)

# ---------------- UI HELPERS (ported from offline) ----------------
WINS_3 = [(0,1,2),(3,4,5),(6,7,8),(0,3,6),(1,4,7),(2,5,8),(0,4,8),(2,4,6)]

def _format_time(t: float) -> str:
    mins = int(t // 60)
    secs = int(t % 60)
    return f"{mins:02d}:{secs:02d}"

def _check_global_win(board_state):
    big = [None] * 9
    for i in range(9):
        br, bc = divmod(i, 3)
        big[i] = check_small_win(board_state[br][bc])
    for a, b, c in WINS_3:
        if big[a] and big[a] == big[b] == big[c]:
            return big[a]
    return None

def _compute_display_times(gs):
    """Return (x_time, o_time) where last turn is counted once at game-over."""
    global _frozen_times, _last_winner_seen
    timers = gs.get('timers', {'X': 0.0, 'O': 0.0})
    turn = gs.get('current_player', 'X')
    turn_start = gs.get('turn_start_time')
    winner_now = gs.get('winner')

    # If game ended, freeze times once and include the last running turn.
    if winner_now and _last_winner_seen != winner_now:
        _last_winner_seen = winner_now
        x_t, o_t = float(timers.get('X', 0.0)), float(timers.get('O', 0.0))
        if turn_start:
            last_elapsed = max(0.0, time.time() - float(turn_start))
            if turn == 'X':
                x_t += last_elapsed
            elif turn == 'O':
                o_t += last_elapsed
        _frozen_times = {'X': x_t, 'O': o_t}

        # Update local session stats (display only).
        if winner_now == 'DRAW':
            session_stats['X']['D'] += 1
            session_stats['O']['D'] += 1
        else:
            loser = 'O' if winner_now == 'X' else 'X'
            session_stats[winner_now]['W'] += 1
            session_stats[loser]['L'] += 1

    if winner_now and _frozen_times:
        return _frozen_times['X'], _frozen_times['O']

    # Ongoing game: include current elapsed for the active player.
    x_t, o_t = float(timers.get('X', 0.0)), float(timers.get('O', 0.0))
    if turn_start:
        elapsed = max(0.0, time.time() - float(turn_start))
        if turn == 'X':
            x_t += elapsed
        elif turn == 'O':
            o_t += elapsed
    return x_t, o_t

# ---------------- DRAWING ----------------
def draw_ui():
    screen.fill(WHITE)

    # Header (turn-colored): X -> red-tinted, O -> blue-tinted.
    # Keep neutral when waiting or game is over.
    header_bg = (240, 240, 240)
    if game_state:
        w = game_state.get('winner')
        t = game_state.get('current_player', 'X')
        if not w:
            header_bg = X_BG if t == 'X' else O_BG
    pygame.draw.rect(screen, header_bg, (0, 0, WIDTH, HEADER_HEIGHT))
    if not game_state:
        txt = UI_FONT.render("Waiting for players...", True, BLACK)
        screen.blit(txt, txt.get_rect(center=(WIDTH // 2, HEADER_HEIGHT // 2)))
        return

    board = game_state['board']
    active_board = tuple(game_state.get('active_board', (-1, -1)))
    winner = game_state.get('winner')
    turn = game_state.get('current_player', 'X')

    x_t, o_t = _compute_display_times(game_state)
    turn_txt = f"Turn: {turn}" if not winner else "Game Over"
    ab_txt = "Active: ANY" if active_board == (-1, -1) else f"Active: {active_board[0]},{active_board[1]}"

    left = UI_FONT.render(f"X time {_format_time(x_t)}", True, BLACK)
    right = UI_FONT.render(f"O time {_format_time(o_t)}", True, BLACK)
    mid = UI_FONT.render(turn_txt + "   |   " + ab_txt, True, BLACK)

    screen.blit(left, (10, 8))
    screen.blit(mid, (10, 32))
    screen.blit(right, (WIDTH - right.get_width() - 10, 8))

    # Board
    OFFSET_Y = HEADER_HEIGHT

    # draw small board backgrounds based on winner/blocked
    for br in range(3):
        for bc in range(3):
            sb = board[br][bc]
            sw = check_small_win(sb)
            ox, oy = bc * BOARD, OFFSET_Y + br * BOARD
            if sw == "X":
                pygame.draw.rect(screen, X_BG, (ox, oy, BOARD, BOARD))
            elif sw == "O":
                pygame.draw.rect(screen, O_BG, (ox, oy, BOARD, BOARD))
            elif small_board_locked(board, br, bc):
                pygame.draw.rect(screen, GRAY, (ox, oy, BOARD, BOARD))

    # active board highlight (border)
    if not winner and active_board != (-1, -1):
        br, bc = active_board
        pygame.draw.rect(screen, (255, 255, 0), (bc*BOARD, OFFSET_Y + br*BOARD, BOARD, BOARD), 4)

    # thin cell grid lines
    for i in range(10):
        pygame.draw.line(screen, BLACK, (i*CELL, OFFSET_Y), (i*CELL, OFFSET_Y + 360), 1)
        pygame.draw.line(screen, BLACK, (0, OFFSET_Y + i*CELL), (360, OFFSET_Y + i*CELL), 1)

    # thick big-board separators
    for i in range(4):
        pygame.draw.line(screen, BLACK, (i*BOARD, OFFSET_Y), (i*BOARD, OFFSET_Y + 360), 3)
        pygame.draw.line(screen, BLACK, (0, OFFSET_Y + i*BOARD), (360, OFFSET_Y + i*BOARD), 3)

    # marks
    for br in range(3):
        for bc in range(3):
            ox, oy = bc * BOARD, OFFSET_Y + br * BOARD
            sb = board[br][bc]
            for idx, val in enumerate(sb):
                if not val:
                    continue
                r, c = divmod(idx, 3)
                txt = FONT.render(val, True, RED if val == "X" else BLUE)
                screen.blit(txt, txt.get_rect(center=(ox + c*CELL + CELL//2, oy + r*CELL + CELL//2)))

    # Winner / draw overlay (ported from offline)
    if winner:
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((255, 255, 255, 190))
        screen.blit(overlay, (0, 0))

        if winner == "DRAW":
            title = "DRAW"
            detail = f"X {_format_time(x_t)}   |   O {_format_time(o_t)}"
        else:
            title = f"{winner} WINS"
            loser = "O" if winner == "X" else "X"
            detail = f"Winner time {_format_time({'X': x_t, 'O': o_t}[winner])}   |   Loser time {_format_time({'X': x_t, 'O': o_t}[loser])}"

        t1 = BIG_FONT.render(title, True, BLACK)
        t2 = UI_FONT.render(detail, True, BLACK)
        screen.blit(t1, t1.get_rect(center=(WIDTH//2, HEIGHT//2 - 20)))
        screen.blit(t2, t2.get_rect(center=(WIDTH//2, HEIGHT//2 + 20)))

        # session stats
        sx, so = session_stats['X'], session_stats['O']
        s3 = UI_FONT.render(f"Stats  X: W{sx['W']} L{sx['L']} D{sx['D']}   |   O: W{so['W']} L{so['L']} D{so['D']}", True, BLACK)
        s4 = UI_FONT.render("Esc to quit (restart by restarting server)", True, BLACK)
        screen.blit(s3, s3.get_rect(center=(WIDTH//2, HEIGHT//2 + 60)))
        screen.blit(s4, s4.get_rect(center=(WIDTH//2, HEIGHT//2 + 90)))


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
            
            if event.type == pygame.MOUSEBUTTONDOWN and game_state:
                if game_state['winner']:
                    continue
                
                # Only allow move if it's my turn
                if my_symbol != game_state['current_player']:
                    continue

                mx, my = event.pos
                
                # Adjust coordinates for header offset
                my -= HEADER_HEIGHT
                
                # Check bounds
                if my < 0: 
                    continue # Clicked in header area

                br, bc = my // BOARD, mx // BOARD
                lr, lc = (my % BOARD) // CELL, (mx % BOARD) // CELL
                
                # Validate indices
                if 0 <= br < 3 and 0 <= bc < 3 and 0 <= lr < 3 and 0 <= lc < 3:
                    move = (br, bc, lr, lc)
                    try:
                        client.send(pickle.dumps({"type": "MOVE", "move": move}))
                    except:
                        pass

        draw_ui()
        pygame.display.flip()
        clock.tick(60)

if __name__ == "__main__":
    main()