"""Turn a PGN into the list of moves that the animated board plays."""

import io

import chess
import chess.pgn

MAX_PLIES = 600  # 300 full moves: longer lines are cut so the page stays light


def _clock(node) -> float | None:
    seconds = node.clock()
    return None if seconds is None else round(seconds, 1)


def _ply(board: chess.Board, node) -> dict:
    """Describe one move, as seen from the position `board` before it is played."""
    move = node.move
    piece = board.piece_at(move.from_square)
    captured = None
    if board.is_en_passant(move):  # the captured pawn is not on the destination square
        captured = chess.square(
            chess.square_file(move.to_square), chess.square_rank(move.from_square)
        )
    elif board.is_capture(move):
        captured = move.to_square

    rook = None
    if board.is_castling(move):
        kingside = chess.square_file(move.to_square) > chess.square_file(move.from_square)
        rank = chess.square_rank(move.from_square)
        rook = [
            chess.square_name(chess.square(7 if kingside else 0, rank)),
            chess.square_name(chess.square(5 if kingside else 3, rank)),
        ]

    return {
        "number": board.fullmove_number,
        "color": "w" if piece.color == chess.WHITE else "b",
        "san": board.san(move),
        "from": chess.square_name(move.from_square),
        "to": chess.square_name(move.to_square),
        "captured": None if captured is None else chess.square_name(captured),
        "rook": rook,
        "promotion": chess.piece_symbol(move.promotion).upper() if move.promotion else None,
        "clock": _clock(node),
    }


def build_replay(pgn: str) -> dict | None:
    """The main line of the game, ready for the board. None if there is nothing to play.

    Each ply says what moved and where, what was captured (the square matters for en passant),
    the rook that goes with a castling king, a promotion, and the clock left when the PGN has it.
    `fen` is only the piece placement after the move, which lets the page jump to any move.
    """
    if not pgn or not pgn.strip():
        return None
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is None:
            return None
        board = game.board()
    except (ValueError, KeyError):
        return None

    start = board.board_fen()
    plies = []
    for node in game.mainline():
        if len(plies) == MAX_PLIES:
            break
        plies.append(_ply(board, node))
        board.push(node.move)
        plies[-1]["fen"] = board.board_fen()
    if not plies:
        return None
    return {
        "start": start,
        "plies": plies,
        "incomplete": bool(game.errors) or len(plies) == MAX_PLIES,
    }


def move_pairs(plies: list[dict]) -> list[dict]:
    """The moves grouped by move number for the list next to the board: 1. e4 e5 2. Nf3 ..."""
    pairs = []
    for index, ply in enumerate(plies, start=1):
        entry = {"ply": index, "san": ply["san"]}
        if ply["color"] == "w":
            pairs.append({"number": ply["number"], "white": entry, "black": None})
        elif pairs and pairs[-1]["number"] == ply["number"] and pairs[-1]["black"] is None:
            pairs[-1]["black"] = entry
        else:  # a game that starts with Black to move
            pairs.append({"number": ply["number"], "white": None, "black": entry})
    return pairs


def format_clock(seconds: float | None) -> str:
    """h:mm:ss, m:ss or (under a minute) s.t, as chess clocks show it."""
    if seconds is None:
        return ""
    if seconds < 60:
        return f"{seconds:.1f}"
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def format_time_control(base: int | None, increment: int | None) -> str:
    """'3+2' for 180 seconds plus 2; seconds are used under a minute. Empty if unknown."""
    if base is None:
        return ""
    start = f"{base // 60}" if base % 60 == 0 else f"{base / 60:g}"
    if base < 60:
        start = f"{base}s"
    return f"{start}+{increment or 0}"
