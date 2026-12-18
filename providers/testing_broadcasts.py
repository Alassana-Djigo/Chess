"""Builders for broadcast tests. The headers follow the Lichess API documentation."""

DEFAULT_MOVES = "1. e4 {[%clk 1:30:00]} e5 {[%clk 1:30:00]} 2. Nf3 Nc6 3. Bb5 a6"


def broadcast_game(
    game_id="xyZ12345",
    *,
    white="Carlsen, Magnus",
    black="Nakamura, Hikaru",
    result="1-0",
    white_fide="1503014",
    black_fide="2016192",
    white_elo="2830",
    black_elo="2800",
    white_title="GM",
    black_title="GM",
    time_control="5400+30",
    day="2026.04.01",
    round_="1.1",
    slug="candidates-2026",
    name="Candidates 2026",
    eco="C60",
    opening="Ruy Lopez",
    moves=DEFAULT_MOVES,
    **extra,
):
    """One game as the broadcast PGN serves it. A header set to None is left out."""
    headers = {
        "Event": name,
        "Site": f"https://lichess.org/broadcast/{slug}/round-1/AbCdEf12",
        "Date": day,
        "Round": round_,
        "White": white,
        "Black": black,
        "Result": result,
        "WhiteElo": white_elo,
        "BlackElo": black_elo,
        "WhiteTitle": white_title,
        "BlackTitle": black_title,
        "WhiteFideId": white_fide,
        "BlackFideId": black_fide,
        "TimeControl": time_control,
        "UTCDate": day,
        "UTCTime": "14:00:00",
        "ECO": eco,
        "Opening": opening,
        "GameURL": f"https://lichess.org/broadcast/{slug}/round-1/AbCdEf12/{game_id}"
        if game_id
        else None,
        "BroadcastName": name,
        "BroadcastURL": f"https://lichess.org/broadcast/{slug}/round-1/AbCdEf12",
    }
    headers.update(extra)
    lines = [f'[{key} "{value}"]' for key, value in headers.items() if value is not None]
    return "\n".join(lines) + f"\n\n{moves} {result}\n"


def broadcast_pgn(*games):
    return "\n".join(games)
