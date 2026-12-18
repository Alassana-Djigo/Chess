from django.shortcuts import get_object_or_404, render

from core.choices import Outcome, Source
from matches.models import Match

from .replay import build_replay, format_time_control, move_pairs
from .services import CATEGORY_LABELS

RESULT_TEXT = {
    Outcome.WHITE_WINS: "1-0",
    Outcome.BLACK_WINS: "0-1",
    Outcome.DRAW: "½-½",
    Outcome.ONGOING: "*",
}


def _source_url(match: Match) -> str:
    if not match.external_id:
        return ""
    if match.source == Source.LICHESS and match.online:
        return f"https://lichess.org/{match.external_id}"
    if match.source == Source.CHESSCOM:
        return f"https://www.chess.com/game/live/{match.external_id}"
    return ""


def game_detail(request, pk):
    match = get_object_or_404(
        Match.objects.select_related("player_white", "player_black", "tournament"), pk=pk
    )
    replay = build_replay(match.pgn)
    context = {
        "match": match,
        "replay": replay,
        "pairs": move_pairs(replay["plies"]) if replay else [],
        "result": RESULT_TEXT[match.outcome],
        "category": CATEGORY_LABELS[match.time_category],
        "time_control": format_time_control(match.time_base, match.time_increment),
        "source_url": _source_url(match),
    }
    return render(request, "web/game.html", context)
