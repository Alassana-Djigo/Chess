"""Write broadcast games into the database: tournaments, players and over-the-board matches."""

from dataclasses import dataclass, field

from core.choices import Outcome, Source
from matches.models import Match
from matches.pgn import analyse_pgn
from player.models import Player
from tournaments.models import Format, Tournament, TournamentStatus

from .broadcasts import BroadcastGame, BroadcastPlayer


@dataclass
class SyncReport:
    new: int = 0
    known: int = 0
    skipped: int = 0
    players_found: set = field(default_factory=set)  # ids of players that already existed
    players_created: set = field(default_factory=set)
    by_fide_id: set = field(default_factory=set)  # ids of players tied through their FIDE id
    with_elo: int = 0
    tournaments: dict = field(default_factory=dict)  # slug -> Tournament


def _find_or_create(side: BroadcastPlayer, cache: dict, report: SyncReport) -> Player:
    """The player behind a name in the PGN, tied through the FIDE id whenever there is one."""
    key = side.fide_id or side.name.lower()
    if key in cache:
        return cache[key]
    if side.fide_id:
        player = Player.objects.filter(fide_id=side.fide_id).first()
    else:
        player = Player.objects.filter(name=side.name, fide_id__isnull=True).first()
    if player is None:
        player = Player.objects.create(
            name=side.name,
            fide_id=side.fide_id,
            title=side.title,
            women_title=side.women_title,
        )
        report.players_created.add(player.pk)
    else:
        report.players_found.add(player.pk)
    if side.fide_id:
        report.by_fide_id.add(player.pk)
    cache[key] = player
    return player


def infer_format(players: int, rounds: int | None) -> str:
    """A guess from the shape of the event: the PGN does not say how it was paired."""
    if players == 2:
        return Format.MATCH
    if rounds and rounds >= players - 1:
        return Format.ROUND_ROBIN
    return Format.SWISS


def _upsert_tournament(slug: str, games: list[BroadcastGame], complete: bool) -> Tournament:
    days = [game.played_on for game in games]
    people = {
        game_side.fide_id or game_side.name for g in games for game_side in (g.white, g.black)
    }
    rounds = max((g.round_number or 0 for g in games), default=0) or None
    finished = all(g.outcome != Outcome.ONGOING for g in games)
    tournament, created = Tournament.objects.get_or_create(
        source=Source.LICHESS,
        external_id=slug,
        defaults={
            "name": games[0].event_name or slug,
            "format": infer_format(len(people), rounds),
            "start_date": min(days),
            "end_date": max(days),
            "rounds": rounds,
            "status": (
                TournamentStatus.FINISHED if complete and finished else TournamentStatus.ONGOING
            ),
        },
    )
    if not created:  # the format is only guessed once: a single round would guess it badly
        tournament.start_date = min(tournament.start_date, min(days))
        tournament.end_date = max(tournament.end_date or max(days), max(days))
        tournament.rounds = max(tournament.rounds or 0, rounds or 0) or None
        if complete:
            tournament.status = TournamentStatus.FINISHED if finished else TournamentStatus.ONGOING
        tournament.save(update_fields=["start_date", "end_date", "rounds", "status"])
    return tournament


def sync_broadcast_games(games: list[BroadcastGame], *, complete: bool = True) -> SyncReport:
    """Upsert the games (and their tournaments and players). Safe to repeat.

    `complete` says the games are a whole tournament, so its status may be decided from them.
    """
    report = SyncReport()
    cache: dict = {}
    by_event: dict[str, list[BroadcastGame]] = {}
    for game in games:
        by_event.setdefault(game.event_slug or game.event_name or "broadcast", []).append(game)

    for slug, event_games in by_event.items():
        tournament = _upsert_tournament(slug, event_games, complete)
        report.tournaments[slug] = tournament
        for game in event_games:
            white = _find_or_create(game.white, cache, report)
            black = _find_or_create(game.black, cache, report)
            if white.pk == black.pk:
                report.skipped += 1
                continue
            stats = analyse_pgn(game.pgn)
            _, created = Match.objects.update_or_create(
                source=Source.LICHESS,
                external_id=game.id,
                defaults={
                    "player_white": white,
                    "player_black": black,
                    "tournament": tournament,
                    "outcome": game.outcome,
                    "time_category": game.time_category,
                    "time_base": game.time_base,
                    "time_increment": game.time_increment,
                    "online": False,
                    "date": game.played_on,
                    "pgn": game.pgn,
                    "eco": game.eco,
                    "opening": game.opening,
                    "white_elo": game.white.elo,
                    "black_elo": game.black.elo,
                    "plies": stats[0] if stats else None,
                    "checkmate": stats[1] if stats else False,
                },
            )
            report.new += created
            report.known += not created
            report.with_elo += game.white.elo is not None and game.black.elo is not None
    return report
