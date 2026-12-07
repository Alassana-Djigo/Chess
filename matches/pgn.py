"""Facts about a game that the records need, read from its PGN."""

import io

import chess
import chess.pgn


def analyse_pgn(pgn: str) -> tuple[int, bool] | None:
    """(number of plies in the main line, whether it ends in checkmate); None if unreliable.

    A game with no moves, or one whose moves could not all be read, gives None: a half-read game
    would show up in the records with the wrong length.
    """
    if not pgn or not pgn.strip():
        return None
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
        if game is None or game.errors:
            return None
        board = game.board()
        plies = 0
        for move in game.mainline_moves():
            board.push(move)
            plies += 1
    except (ValueError, KeyError):
        return None
    if plies == 0:
        return None
    return plies, board.is_checkmate()
