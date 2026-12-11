# NOTE: This is the course-required entry script. Organized copies live in online/ and offline/.

import socket
import threading
import pickle
import time

# ---------------- CONFIG ----------------
HOST = '0.0.0.0'
PORT = 5555

# ---------------- LOGIC ----------------
def check_small_win(b):
    wins = [
        (0,1,2),(3,4,5),(6,7,8),
        (0,3,6),(1,4,7),(2,5,8),
        (0,4,8),(2,4,6)
    ]
    for a,b1,c in wins:
        if b[a] and b[a] == b[b1] == b[c]:
            return b[a]
    return None

def small_board_blocked(board_state, br, bc):
    sb = board_state[br][bc]
    return check_small_win(sb) is not None or all(sb)

def any_legal_move(board, active_board):
    abr, abc = active_board
    def sb_blocked(br, bc):
        return small_board_blocked(board, br, bc)
    if abr == -1:
        for br in range(3):
            for bc in range(3):
                if sb_blocked(br, bc):
                    continue
                if "" in board[br][bc]:
                    return True
        return False
    if not sb_blocked(abr, abc) and "" in board[abr][abc]:
        return True
    for br in range(3):
        for bc in range(3):
            if sb_blocked(br, bc):
                continue
            if "" in board[br][bc]:
                return True
    return False

def check_global_win(board_state):
    big = [None] * 9
    for i in range(9):
        br, bc = divmod(i, 3)
        big[i] = check_small_win(board_state[br][bc])

    wins = [
        (0,1,2),(3,4,5),(6,7,8),
        (0,3,6),(1,4,7),(2,5,8),
        (0,4,8),(2,4,6)
    ]
    for a,b,c in wins:
        if big[a] and big[a] == big[b] == big[c]:
            return big[a]
    return None
# ---------------- SERVER CLASS (UPDATED) ----------------
class GameServer:
    def __init__(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        
        # FIX 1: Allow address reuse to prevent binding errors
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        # FIX 2: Bind to '' (all interfaces) instead of '127.0.0.1' 
        # This avoids IPv4/IPv6 mapping issues that cause "Invalid argument"
        try:
            self.server.bind(('', PORT))
        except socket.error as e:
            print(f"Binding error: {str(e)}")
            return

        self.server.listen(2)
        print(f"Server started, listening on port {PORT}...")

        self.board = [[[""] * 9 for _ in range(3)] for _ in range(3)]
        self.active_board = (-1, -1)
        self.current_player = "X"
        self.winner = None
        
        # Timing
        self.timers = {"X": 0.0, "O": 0.0}
        self.turn_start_time = None 
        self.lock = threading.Lock()

        self.clients = []
        self.player_symbols = []

    def get_game_state(self):
        return {
            "board": self.board,
            "active_board": self.active_board,
            "current_player": self.current_player,
            "winner": self.winner,
            "timers": self.timers,
            "turn_start_time": self.turn_start_time
        }

    def broadcast(self):
        state = self.get_game_state()
        for client in self.clients:
            try:
                client.send(pickle.dumps(state))
            except:
                pass

    def handle_move(self, move, player_symbol):
        with self.lock:
            if self.winner or self.current_player != player_symbol:
                return

            br, bc, lr, lc = move
            idx = lr * 3 + lc


            # If forced active board is already full/blocked, free the move (prevents game getting stuck)
            if self.active_board != (-1, -1) and small_board_blocked(self.board, *self.active_board):
                self.active_board = (-1, -1)
            # Active board enforcement
            if self.active_board != (-1, -1) and (br, bc) != self.active_board:
                return

            # Blocked boards check
            if small_board_blocked(self.board, br, bc):
                return

            # Cell check
            if self.board[br][bc][idx] != "":
                return

            # Place mark
            self.board[br][bc][idx] = self.current_player

            # Check win
            self.winner = check_global_win(self.board)
            if self.winner:
                self.broadcast()
                return

            # Switch logic
            self.timers[self.current_player] += time.time() - self.turn_start_time
            self.current_player = "O" if self.current_player == "X" else "X"
            self.turn_start_time = time.time()

            # Decide next active board
            next_board = (lr, lc)
            if small_board_blocked(self.board, *next_board):
                self.active_board = (-1, -1)
            else:
                self.active_board = next_board



            # Draw: no legal moves remain
            if not any_legal_move(self.board, self.active_board):
                self.winner = 'DRAW'
            self.broadcast()

    def client_handler(self, conn, p_id):
        # Send initial symbol identification
        symbol = "X" if p_id == 0 else "O"
        conn.send(pickle.dumps({"type": "IDENTIFY", "symbol": symbol}))
        
        # Wait for both players to start
        while len(self.clients) < 2:
            time.sleep(0.1)

        with self.lock:
            if self.turn_start_time is None:
                self.turn_start_time = time.time()
        
        self.broadcast()

        while True:
            try:
                data = pickle.loads(conn.recv(2048))
                if not data:
                    break
                
                if data["type"] == "MOVE":
                    self.handle_move(data["move"], symbol)

            except Exception as e:
                print(f"Error with Player {p_id}: {e}")
                break

        print(f"Player {p_id} disconnected")
        conn.close()

    def run(self):
        p_id = 0
        while True:
            conn, addr = self.server.accept()
            print(f"Connected to: {addr}")
            self.clients.append(conn)
            
            thread = threading.Thread(target=self.client_handler, args=(conn, p_id))
            thread.start()
            p_id += 1
            
if __name__ == "__main__":
    server = GameServer()
    server.run()
# --- Tournament & Result Extensions ---
scores = {"X":0, "O":0, "draw":0}

def report_result(winner):
    if winner in scores:
        scores[winner]+=1
    else:
        scores["draw"]+=1
    return scores
