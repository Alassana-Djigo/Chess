"""Records over the games in the database: the fastest mates, the longest games and so on."""

from dataclasses import dataclass

from django.db.models import Case, F, IntegerField, Value, When

from core.choices import Outcome
from matches.models import Match

from .services import CATEGORY_LABELS

RITMOS = ("todos", "classical", "rapid", "blitz", "bullet")
MODOS = ("todos", "presencial", "online")
MODO_LABELS = {"todos": "Presencial + online", "presencial": "Presencial", "online": "Online"}
LIMIT = 10


@dataclass(frozen=True)
class RecordRow:
    match_id: int
    figure: str
    caption: str
    title: str
    detail: str


def ritmo_label(ritmo: str) -> str:
    return "Todos os ritmos" if ritmo == "todos" else CATEGORY_LABELS[ritmo]


def filtered_games(ritmo: str, modo: str):
    """Finished games matching the filters, with both players loaded."""
    games = Match.objects.exclude(outcome=Outcome.ONGOING).select_related(
        "player_white", "player_black"
    )
    if ritmo != "todos":
        games = games.filter(time_category=ritmo)
    if modo == "online":
        games = games.filter(online=True)
    elif modo == "presencial":
        games = games.filter(online=False)
    return games


def _where(match: Match) -> str:
    mode = "online" if match.online else "presencial"
    return f"{match.date:%d/%m/%Y} · {CATEGORY_LABELS[match.time_category]} · {mode}"


def _names(match: Match) -> str:
    return f"{match.player_white.display_name} × {match.player_black.display_name}"


def _lances(count: int) -> str:
    return "lance" if count == 1 else "lances"


def fastest_mates(games) -> list[RecordRow]:
    mates = games.filter(checkmate=True, plies__isnull=False).order_by("plies", "-date", "-id")
    rows = []
    for match in mates[:LIMIT]:
        side = "brancas" if match.outcome == Outcome.WHITE_WINS else "pretas"
        rows.append(
            RecordRow(
                match.pk,
                str(match.full_moves),
                _lances(match.full_moves),
                _names(match),
                f"Mate das {side} · {_where(match)}",
            )
        )
    return rows


def longest_games(games) -> list[RecordRow]:
    return [
        RecordRow(
            match.pk,
            str(match.full_moves),
            _lances(match.full_moves),
            _names(match),
            _where(match),
        )
        for match in games.filter(plies__isnull=False).order_by("-plies", "-date", "-id")[:LIMIT]
    ]


def biggest_upsets(games) -> list[RecordRow]:
    """Wins by the lower rated player, by how many points the opponent was above."""
    gap = Case(
        When(outcome=Outcome.WHITE_WINS, then=F("black_elo") - F("white_elo")),
        When(outcome=Outcome.BLACK_WINS, then=F("white_elo") - F("black_elo")),
        default=Value(0),
        output_field=IntegerField(),
    )
    upsets = (
        games.filter(white_elo__isnull=False, black_elo__isnull=False)
        .annotate(gap=gap)
        .filter(gap__gt=0)
        .order_by("-gap", "-date", "-id")[:LIMIT]
    )
    rows = []
    for match in upsets:
        white_won = match.outcome == Outcome.WHITE_WINS
        winner, loser = (
            (match.player_white, match.player_black)
            if white_won
            else (match.player_black, match.player_white)
        )
        winner_elo, loser_elo = (
            (match.white_elo, match.black_elo) if white_won else (match.black_elo, match.white_elo)
        )
        rows.append(
            RecordRow(
                match.pk,
                f"+{match.gap}",
                "pontos",
                f"{winner.display_name} venceu {loser.display_name}",
                f"{winner_elo} contra {loser_elo} · {_where(match)}",
            )
        )
    return rows


def highest_rated_games(games) -> list[RecordRow]:
    """The games in which both players had the highest ratings (by their average)."""
    top = (
        games.filter(white_elo__isnull=False, black_elo__isnull=False)
        .annotate(total=F("white_elo") + F("black_elo"))
        .order_by("-total", "-date", "-id")[:LIMIT]
    )
    return [
        RecordRow(
            match.pk,
            str(match.total // 2),
            "rating médio",
            _names(match),
            f"{match.white_elo} e {match.black_elo} · {_where(match)}",
        )
        for match in top
    ]
