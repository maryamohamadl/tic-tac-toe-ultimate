"""
ai_engine.py
A fast, tournament-oriented Ultimate Tic Tac Toe agent using:
- legal move generation with active-board constraints
- negamax alpha-beta with iterative deepening + time budget
- IN-PLACE apply/undo (no full-board copies per node)
- transposition table with bounds (EXACT/LOWER/UPPER) + best-move
- TT is kept across moves with size cap (LRU-ish eviction)
- lightweight heuristic evaluation (global + local boards)

State format (matches server/client):
{
  "board": 3x3 list of small boards (each small board is list of 9 strings: "", "X", "O"),
  "active_board": (br, bc) or (-1, -1),
  "current_player": "X" or "O",
  "winner": None or "X"/"O"/"DRAW"
}
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import List, Tuple, Optional
import time

import numpy as np
import math
from collections import OrderedDict

Move = Tuple[int, int, int, int]  # (big_r, big_c, local_r, local_c)

WINS_3 = (
    (0, 1, 2), (3, 4, 5), (6, 7, 8),
    (0, 3, 6), (1, 4, 7), (2, 5, 8),
    (0, 4, 8), (2, 4, 6),
)

# ---------------- Core rules helpers ----------------

def opponent(p: str) -> str:
    return "O" if p == "X" else "X"

def small_winner(sb: List[str]) -> Optional[str]:
    for a, b, c in WINS_3:
        if sb[a] and sb[a] == sb[b] == sb[c]:
            return sb[a]
    return None

def small_blocked(sb: List[str]) -> bool:
    return small_winner(sb) is not None or all(sb)

# ---------------- Heuristic ----------------
# Lightweight + fast. Keep cheap because tournament tie-break uses total time spent.

LOCAL_TWO_IN_ROW   = 7
LOCAL_ONE_IN_ROW   = 2
LOCAL_CENTER       = 2
LOCAL_CORNER       = 1
LOCAL_FORK_BONUS   = 8

SMALL_WIN_VALUE    = 40

BIG_WIN            = 220
BIG_TWO_IN_ROW     = 90
BIG_ONE_IN_ROW     = 18
BIG_CENTER         = 6
BIG_CORNER         = 3

GLOBAL_WIN_VALUE   = 10**8

def _line_score(cells: List[str], me: str) -> int:
    them = opponent(me)
    m = sum(1 for x in cells if x == me)
    t = sum(1 for x in cells if x == them)
    e = 3 - m - t
    if m == 3: return 9999
    if t == 3: return -9999
    if m > 0 and t > 0: return 0
    if m == 2 and e == 1: return LOCAL_TWO_IN_ROW
    if m == 1 and e == 2: return LOCAL_ONE_IN_ROW
    if t == 2 and e == 1: return -LOCAL_TWO_IN_ROW
    if t == 1 and e == 2: return -LOCAL_ONE_IN_ROW
    return 0

def _count_two_in_row_threats(sb: List[str], who: str) -> int:
    threats = 0
    for a, b, c in WINS_3:
        line = [sb[a], sb[b], sb[c]]
        if line.count(who) == 2 and line.count("") == 1:
            threats += 1
    return threats

def eval_small(sb: List[str], me: str) -> int:
    w = small_winner(sb)
    if w == me:
        return SMALL_WIN_VALUE
    if w == opponent(me):
        return -SMALL_WIN_VALUE

    score = 0

    if sb[4] == me: score += LOCAL_CENTER
    if sb[4] == opponent(me): score -= LOCAL_CENTER
    for i in (0, 2, 6, 8):
        if sb[i] == me: score += LOCAL_CORNER
        if sb[i] == opponent(me): score -= LOCAL_CORNER

    for a, b, c in WINS_3:
        score += _line_score([sb[a], sb[b], sb[c]], me)

    my_th = _count_two_in_row_threats(sb, me)
    op_th = _count_two_in_row_threats(sb, opponent(me))
    if my_th >= 2:
        score += LOCAL_FORK_BONUS * (my_th - 1)
    if op_th >= 2:
        score -= LOCAL_FORK_BONUS * (op_th - 1)

    return score

def eval_global(board_3x3: List[List[List[str]]], me: str, active_board: Tuple[int, int] | None = None) -> int:
    big = [""] * 9

    for i in range(9):
        br, bc = divmod(i, 3)
        w = small_winner(board_3x3[br][bc])
        if w:
            big[i] = w
        else:
            big[i] = ""

    score = 0

    for i in range(9):
        if big[i] == me:
            score += BIG_WIN
        elif big[i] == opponent(me):
            score -= BIG_WIN

    if big[4] == me: score += BIG_CENTER
    if big[4] == opponent(me): score -= BIG_CENTER
    for i in (0, 2, 6, 8):
        if big[i] == me: score += BIG_CORNER
        if big[i] == opponent(me): score -= BIG_CORNER

    for a, b, c in WINS_3:
        cells = [big[a], big[b], big[c]]
        m = sum(1 for x in cells if x == me)
        t = sum(1 for x in cells if x == opponent(me))
        e = 3 - m - t
        if m == 3: score += 100000
        elif t == 3: score -= 100000
        elif m == 2 and e == 1 and t == 0: score += BIG_TWO_IN_ROW
        elif m == 1 and e == 2 and t == 0: score += BIG_ONE_IN_ROW
        elif t == 2 and e == 1 and m == 0: score -= BIG_TWO_IN_ROW
        elif t == 1 and e == 2 and m == 0: score -= BIG_ONE_IN_ROW

    for br in range(3):
        for bc in range(3):
            if not small_blocked(board_3x3[br][bc]):
                mul = 1.0
                if (br, bc) == (1, 1): mul = 1.35
                elif (br, bc) in ((0, 0), (0, 2), (2, 0), (2, 2)): mul = 1.15
                score += int(mul * eval_small(board_3x3[br][bc], me))

    if active_board is not None and active_board != (-1, -1):
        abr, abc = active_board
        sb = board_3x3[abr][abc]
        if not small_blocked(sb):
            score += int(0.4 * eval_small(sb, me))

    return score

# ---------------- Zobrist hashing (deterministic) ----------------

def _splitmix64(x: int) -> int:
    x = (x + 0x9E3779B97F4A7C15) & ((1 << 64) - 1)
    z = x
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9 & ((1 << 64) - 1)
    z = (z ^ (z >> 27)) * 0x94D049BB133111EB & ((1 << 64) - 1)
    return (z ^ (z >> 31)) & ((1 << 64) - 1)

class Zobrist:
    """
    Keys:
      - 81 cells x 2 players (X/O)
      - active_board mapped: (br,bc) in {-1..2} -> 4*4
      - side to move (X)
    """
    def __init__(self, seed: int = 0xC0FFEE):
        self.seed = seed
        self.cell_key = [[[0, 0] for _ in range(9)] for __ in range(9)]  # [big_idx][cell_idx][XO]
        self.ab_key = [[0 for _ in range(4)] for __ in range(4)]  # [-1..2] -> [0..3]
        self.side_x = 0
        self._init()

    def _init(self):
        s = self.seed
        for big in range(9):
            for cell in range(9):
                s = _splitmix64(s); self.cell_key[big][cell][0] = s  # X
                s = _splitmix64(s); self.cell_key[big][cell][1] = s  # O
        for r in range(4):
            for c in range(4):
                s = _splitmix64(s); self.ab_key[r][c] = s
        s = _splitmix64(s); self.side_x = s

    @staticmethod
    def _ab_index(ab: Tuple[int, int]) -> Tuple[int, int]:
        return (ab[0] + 1, ab[1] + 1)

    def hash_position(self, board_3x3: List[List[List[str]]], active_board: Tuple[int, int], side_to_move: str) -> int:
        h = 0
        for br in range(3):
            for bc in range(3):
                big = br * 3 + bc
                sb = board_3x3[br][bc]
                for idx, v in enumerate(sb):
                    if not v:
                        continue
                    xo = 0 if v == "X" else 1
                    h ^= self.cell_key[big][idx][xo]
        ar, ac = self._ab_index(active_board)
        h ^= self.ab_key[ar][ac]
        if side_to_move == "X":
            h ^= self.side_x
        return h

    def toggle_cell(self, h: int, br: int, bc: int, idx: int, who: str) -> int:
        big = br * 3 + bc
        xo = 0 if who == "X" else 1
        return h ^ self.cell_key[big][idx][xo]

    def toggle_ab(self, h: int, old_ab: Tuple[int, int], new_ab: Tuple[int, int]) -> int:
        orr, occ = self._ab_index(old_ab)
        nrr, ncc = self._ab_index(new_ab)
        return h ^ self.ab_key[orr][occ] ^ self.ab_key[nrr][ncc]

    def toggle_side(self, h: int) -> int:
        return h ^ self.side_x

# ---------------- Search + TT ----------------

@dataclass
class SearchConfig:
    time_limit_sec: float = 0.30
    max_depth: int = 8
    free_choice_depth_cap: int = 6
    tt_max_entries: int = 200_000
    aspiration_window: int = 60

class Timeout(Exception):
    pass

EXACT = 0
LOWER = 1
UPPER = 2

@dataclass
class TTEntry:
    depth: int
    value: int
    flag: int
    best_move: Optional[Move]

class UltimateTTTAI:
    think_times: list[float] = []

    def __init__(self, config: SearchConfig | None = None):
        self.cfg = config or SearchConfig()
        self.tt: "OrderedDict[int, TTEntry]" = OrderedDict()
        self._deadline = 0.0
        self._me = "X"
        self._z = Zobrist()

    # -------- Time management --------

    def _dynamic_budget(self, game_state: dict, my_symbol: str) -> float:
        max_budget = float(self.cfg.time_limit_sec)

        board = game_state.get("board")
        filled = 0
        if board:
            for br in range(3):
                for bc in range(3):
                    sb = board[br][bc]
                    filled += sum(1 for c in sb if c)

        if filled < 12:
            base = min(max_budget, 0.12)
        elif filled < 30:
            base = min(max_budget, 0.20)
        else:
            base = min(max_budget, 0.30)

        ab = tuple(game_state.get("active_board", (-1, -1)))
        if ab == (-1, -1):
            base = min(base, 0.18)

        try:
            if ab != (-1, -1) and board:
                sb = board[ab[0]][ab[1]]
                opp = opponent(my_symbol)
                if _count_two_in_row_threats(sb, opp) >= 1:
                    base = max(base, min(max_budget, 0.25))
        except Exception:
            pass

        return max(0.05, min(max_budget, base))

    def _check_time(self):
        if time.time() >= self._deadline:
            raise Timeout()

    # -------- Move generation / ordering --------

    def legal_moves(self, board: List[List[List[str]]], active_board: Tuple[int, int]) -> List[Move]:
        moves: List[Move] = []
        if active_board == (-1, -1):
            boards_to_check = [(r, c) for r in range(3) for c in range(3)]
        else:
            boards_to_check = [active_board]

        for br, bc in boards_to_check:
            sb = board[br][bc]
            if small_blocked(sb):
                continue
            for lr in range(3):
                for lc in range(3):
                    idx = lr * 3 + lc
                    if sb[idx] == "":
                        moves.append((br, bc, lr, lc))
        return moves

    def _quick_move_score(self, board: List[List[List[str]]], move: Move, me: str) -> int:
        br, bc, lr, lc = move
        idx = lr * 3 + lc
        sb = board[br][bc]

        score = 0
        if idx == 4: score += 3
        if idx in (0, 2, 6, 8): score += 2

        tmp = sb[:]  # 9 cells
        tmp[idx] = me
        if small_winner(tmp) == me:
            score += 30

        tmp2 = sb[:]
        tmp2[idx] = opponent(me)
        if small_winner(tmp2) == opponent(me):
            score += 20

        return score

    def _order_moves(self, board: List[List[List[str]]], moves: List[Move], me: str,
                     tt_best: Optional[Move], pv_move: Optional[Move]) -> List[Move]:
        picked: List[Move] = []
        seen = set()

        def push(m: Optional[Move]):
            if m is None:
                return
            if m in seen:
                return
            if m in moves:
                picked.append(m)
                seen.add(m)

        push(pv_move)
        push(tt_best)

        rest = [m for m in moves if m not in seen]
        rest.sort(key=lambda m: self._quick_move_score(board, m, me), reverse=True)
        return picked + rest

    # -------- In-place apply/undo --------

    def _global_winner_from_board(self, board: List[List[List[str]]]) -> Optional[str]:
        big = [None] * 9
        for i in range(9):
            br, bc = divmod(i, 3)
            big[i] = small_winner(board[br][bc])
        for a, b, c in WINS_3:
            if big[a] and big[a] == big[b] == big[c]:
                return big[a]
        return None

    def _apply_inplace(self, board: List[List[List[str]]],
                       active_board: Tuple[int, int],
                       move: Move,
                       player: str,
                       h: int) -> Tuple[Tuple[int, int], Optional[str], int, Tuple[int, int]]:
        br, bc, lr, lc = move
        idx = lr * 3 + lc

        board[br][bc][idx] = player
        h = self._z.toggle_cell(h, br, bc, idx, player)

        old_ab = active_board
        next_ab = (lr, lc)
        if small_blocked(board[next_ab[0]][next_ab[1]]):
            next_ab = (-1, -1)

        h = self._z.toggle_ab(h, old_ab, next_ab)
        h = self._z.toggle_side(h)

        w = self._global_winner_from_board(board)
        return next_ab, w, h, old_ab

    def _undo_inplace(self, board: List[List[List[str]]],
                      active_board_after: Tuple[int, int],
                      move: Move,
                      player: str,
                      h: int,
                      old_ab: Tuple[int, int]) -> Tuple[Tuple[int, int], int]:
        br, bc, lr, lc = move
        idx = lr * 3 + lc

        h = self._z.toggle_side(h)
        h = self._z.toggle_ab(h, active_board_after, old_ab)

        board[br][bc][idx] = ""
        h = self._z.toggle_cell(h, br, bc, idx, player)

        return old_ab, h

    # -------- TT helpers --------

    def _tt_get(self, key: int) -> Optional[TTEntry]:
        e = self.tt.get(key)
        if e is not None:
            self.tt.move_to_end(key)
        return e

    def _tt_put(self, key: int, entry: TTEntry) -> None:
        self.tt[key] = entry
        self.tt.move_to_end(key)
        if len(self.tt) > self.cfg.tt_max_entries:
            self.tt.popitem(last=False)

    # -------- Public API --------

    def choose_move(self, game_state: dict, my_symbol: str) -> Optional[Move]:
        _t_start = time.time()

        board_in = game_state["board"]
        active_board = tuple(game_state.get("active_board", (-1, -1)))
        winner = game_state.get("winner")
        if winner and winner not in (None, ""):
            return None

        # One copy per move; search is in-place
        board = [[sb[:] for sb in row] for row in board_in]

        self._me = my_symbol
        self._deadline = time.time() + self._dynamic_budget(game_state, my_symbol)

        # initial hash
        h = self._z.hash_position(board, active_board, my_symbol)

        moves = self.legal_moves(board, active_board)
        if not moves:
            return None

        tt_best = None
        e0 = self._tt_get(h)
        if e0 and e0.best_move in moves:
            tt_best = e0.best_move

        best_move = tt_best if tt_best is not None else moves[0]
        pv_move = best_move

        depth_cap = self.cfg.max_depth
        if active_board == (-1, -1):
            depth_cap = min(depth_cap, self.cfg.free_choice_depth_cap)

        prev_score = 0
        try:
            for depth in range(1, depth_cap + 1):
                self._check_time()

                ordered = self._order_moves(board, moves, my_symbol, tt_best, pv_move)

                aw = self.cfg.aspiration_window
                alpha = prev_score - aw
                beta = prev_score + aw

                score, move = self._search_root(board, active_board, my_symbol, depth, ordered, h, alpha, beta)
                if score <= alpha or score >= beta:
                    score, move = self._search_root(board, active_board, my_symbol, depth, ordered, h, -math.inf, math.inf)

                if move is not None:
                    best_move = move
                    pv_move = move
                    prev_score = score

        except Timeout:
            pass

        duration = time.time() - _t_start
        UltimateTTTAI.think_times.append(duration)
        return best_move


    # -------- Search --------

    def _search_root(self,
                     board: List[List[List[str]]],
                     active_board: Tuple[int, int],
                     player: str,
                     depth: int,
                     ordered_moves: List[Move],
                     h: int,
                     alpha: float,
                     beta: float) -> Tuple[int, Optional[Move]]:
        self._check_time()

        best_score = -math.inf
        best_move: Optional[Move] = None
        a0 = alpha

        for m in ordered_moves:
            self._check_time()

            next_ab, w, h2, old_ab = self._apply_inplace(board, active_board, m, player, h)
            try:
                if w == self._me:
                    score = GLOBAL_WIN_VALUE
                elif w == opponent(self._me):
                    score = -GLOBAL_WIN_VALUE
                else:
                    score = -self._alphabeta(board, next_ab, opponent(player), depth - 1, -beta, -alpha, h2)
            finally:
                active_board, h = self._undo_inplace(board, next_ab, m, player, h2, old_ab)

            if score > best_score:
                best_score = score
                best_move = m

            alpha = max(alpha, score)
            if alpha >= beta:
                break

        flag = EXACT
        if best_score <= a0:
            flag = UPPER
        elif best_score >= beta:
            flag = LOWER

        self._tt_put(h, TTEntry(depth=depth, value=int(best_score), flag=flag, best_move=best_move))
        return int(best_score), best_move

    def _alphabeta(self,
                   board: List[List[List[str]]],
                   active_board: Tuple[int, int],
                   player: str,
                   depth: int,
                   alpha: float,
                   beta: float,
                   h: int) -> int:
        self._check_time()

        w = self._global_winner_from_board(board)
        if w == self._me:
            return GLOBAL_WIN_VALUE
        if w == opponent(self._me):
            return -GLOBAL_WIN_VALUE

        if depth <= 0:
            return eval_global(board, self._me, active_board)

        # TT probe
        tt_entry = self._tt_get(h)
        tt_best = tt_entry.best_move if tt_entry else None
        if tt_entry and tt_entry.depth >= depth:
            v = tt_entry.value
            if tt_entry.flag == EXACT:
                return v
            if tt_entry.flag == LOWER:
                alpha = max(alpha, v)
            elif tt_entry.flag == UPPER:
                beta = min(beta, v)
            if alpha >= beta:
                return v

        moves = self.legal_moves(board, active_board)
        if not moves:
            return eval_global(board, self._me, active_board)

        ordered = self._order_moves(board, moves, player, tt_best, None)

        a0 = alpha
        best = -math.inf
        best_move: Optional[Move] = None

        for m in ordered:
            self._check_time()

            next_ab, w2, h2, old_ab = self._apply_inplace(board, active_board, m, player, h)
            try:
                if w2 == self._me:
                    val = GLOBAL_WIN_VALUE // 10
                elif w2 == opponent(self._me):
                    val = -GLOBAL_WIN_VALUE // 10
                else:
                    val = -self._alphabeta(board, next_ab, opponent(player), depth - 1, -beta, -alpha, h2)
            finally:
                active_board, h = self._undo_inplace(board, next_ab, m, player, h2, old_ab)

            if val > best:
                best = val
                best_move = m

            alpha = max(alpha, val)
            if alpha >= beta:
                break

        flag = EXACT
        if best <= a0:
            flag = UPPER
        elif best >= beta:
            flag = LOWER

        self._tt_put(h, TTEntry(depth=depth, value=int(best), flag=flag, best_move=best_move))
        return int(best)

# ---------------- Optional compatibility helper ----------------

def get_ai_move(game_state: dict, symbol: str, ai_instance: Optional[UltimateTTTAI] = None) -> Optional[Move]:
    _ai = ai_instance if ai_instance is not None else UltimateTTTAI()
    return _ai.choose_move(game_state, symbol)


def print_time_stats():
    t = np.array(UltimateTTTAI.think_times)
    if t.size == 0:
        return
    print("Total time:", t.sum())
    print("Mean time:", t.mean())
    print("Std time:", t.std())
