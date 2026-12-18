"""Over-the-board games from Lichess broadcasts: the API and the PGN that it serves.

A broadcast is a tournament played over the board and relayed live by Lichess. Its PGN carries,
for each game, the FIDE id of the players when the organisers know it, which is what lets the
games be tied to the right player without guessing from names.
"""

import io
import json
import re
from dataclasses import dataclass
from datetime import date, datetime

import chess.pgn
import requests

from core.choices import Outcome, TimeCategory
from core.timecontrol import categorize_time_control
from player.fide import split_titles

from .lichess import LichessClient, LichessError

ID_RE = re.compile(r"^[A-Za-z0-9]{8}$")
URL_RE = re.compile(r"^(?:https?://)?(?:www\.)?lichess\.org/broadcast/(.+)$")
SLUG_IN_URL_RE = re.compile(r"/broadcast/([^/?#]+)/")
TIME_CONTROL_RE = re.compile(r"^(?:\d+/)?(\d+)(?::\d+)?(?:\+(\d+))?")
RESULTS = {"1-0": Outcome.WHITE_WINS, "0-1": Outcome.BLACK_WINS, "1/2-1/2": Outcome.DRAW}
PGN_TYPE = "application/x-chess-pgn"


class LichessBroadcastClient(LichessClient):
    """The Lichess client plus the three broadcast calls the importer needs."""

    def _pgn(self, path: str) -> str:
        with self._get(path, accept=PGN_TYPE, stream=True) as response:
            try:
                lines = [line.decode("utf-8") for line in response.iter_lines()]
            except (requests.RequestException, UnicodeDecodeError) as error:
                raise LichessError(f"The PGN download was interrupted: {error}") from error
        return "\n".join(lines) + "\n"

    def get_broadcast_pgn(self, tournament_id: str) -> str:
        """Every round of a broadcast tournament, as one PGN."""
        if not ID_RE.match(tournament_id):
            raise LichessError(f"'{tournament_id}' is not a broadcast tournament id.")
        return self._pgn(f"/api/broadcast/{tournament_id}.pgn")

    def get_round_pgn(self, round_id: str) -> str:
        """One round of a broadcast, as PGN."""
        if not ID_RE.match(round_id):
            raise LichessError(f"'{round_id}' is not a broadcast round id.")
        return self._pgn(f"/api/broadcast/round/{round_id}.pgn")

    def list_official(self, limit: int) -> list[dict]:
        """The latest official broadcasts, each with its tournament and rounds."""
        items = []
        with self._get(
            "/api/broadcast", {"nb": limit}, accept="application/x-ndjson", stream=True
        ) as response:
            for line in response.iter_lines():
                if line:
                    items.append(json.loads(line))
        return items


def parse_target(target: str, *, is_round: bool = False) -> tuple[str, str]:
    """('tournament' or 'round', id) from a Lichess address or a bare 8-character id."""
    target = target.strip()
    match = URL_RE.match(target)
    if match:
        path = re.split(r"[?#]", match.group(1))[0].strip("/")
        segments = path.split("/")
        if len(segments) == 2:  # /broadcast/<slug>/<tournament id>
            kind, identifier = "tournament", segments[1]
        elif len(segments) >= 3:  # /broadcast/<slug>/<round slug>/<round id>[/<game id>]
            kind, identifier = "round", segments[2]
        else:
            raise ValueError(f"Cannot find a broadcast id in '{target}'.")
    else:
        kind, identifier = ("round" if is_round else "tournament"), target
    if not ID_RE.match(identifier):
        raise ValueError(
            f"'{target}' is not a Lichess broadcast address or an 8-character broadcast id."
        )
    return kind, identifier


@dataclass(frozen=True)
class BroadcastPlayer:
    name: str
    fide_id: int | None
    title: str
    women_title: str
    elo: int | None


@dataclass(frozen=True)
class BroadcastGame:
    id: str
    white: BroadcastPlayer
    black: BroadcastPlayer
    outcome: Outcome
    played_on: date
    time_base: int | None
    time_increment: int | None
    time_category: TimeCategory
    eco: str
    opening: str
    round_number: int | None
    event_slug: str
    event_name: str
    pgn: str


def _number(value: str | None) -> int | None:
    return int(value) if value and value.isdigit() else None


def _player(headers, side: str) -> BroadcastPlayer | None:
    name = (headers.get(side) or "").strip()
    if not name or name == "?":
        return None
    title, women_title = split_titles(headers.get(f"{side}Title") or "", "")
    return BroadcastPlayer(
        name=name,
        fide_id=_number(headers.get(f"{side}FideId")),
        title=title,
        women_title=women_title,
        elo=_number(headers.get(f"{side}Elo")),
    )


def _day(headers) -> date:
    for key in ("UTCDate", "Date"):
        try:
            return datetime.strptime(headers.get(key, ""), "%Y.%m.%d").date()
        except ValueError:
            continue
    return date.today()


def _time(headers, event_name: str) -> tuple[int | None, int | None, TimeCategory]:
    match = TIME_CONTROL_RE.match(headers.get("TimeControl", ""))
    if match:
        base, increment = int(match.group(1)), int(match.group(2) or 0)
        return base, increment, categorize_time_control(base, increment)
    lowered = event_name.lower()
    if "blitz" in lowered:
        return None, None, TimeCategory.BLITZ
    if "rapid" in lowered:
        return None, None, TimeCategory.RAPID
    return None, None, TimeCategory.CLASSICAL


def _parse_game(game: chess.pgn.Game) -> BroadcastGame | None:
    headers = game.headers
    if game.errors or headers.get("Variant", "Standard") not in ("Standard", "From Position"):
        return None
    white, black = _player(headers, "White"), _player(headers, "Black")
    game_id = (headers.get("GameURL") or "").rstrip("/").rsplit("/", 1)[-1]
    if white is None or black is None or not game_id:
        return None

    url = headers.get("BroadcastURL", "")
    slug_match = SLUG_IN_URL_RE.search(url)
    event_name = (headers.get("BroadcastName") or headers.get("Event") or "").strip()
    base, increment, category = _time(headers, event_name)
    round_match = re.match(r"\d+", headers.get("Round", ""))
    exporter = chess.pgn.StringExporter(headers=True, variations=False, comments=True)
    return BroadcastGame(
        id=game_id,
        white=white,
        black=black,
        outcome=RESULTS.get(headers.get("Result", ""), Outcome.ONGOING),
        played_on=_day(headers),
        time_base=base,
        time_increment=increment,
        time_category=category,
        eco=headers.get("ECO", "")[:3] if re.match(r"^[A-E]\d\d$", headers.get("ECO", "")) else "",
        opening=(headers.get("Opening") or "")[:120],
        round_number=int(round_match.group()) if round_match else None,
        event_slug=slug_match.group(1) if slug_match else "",
        event_name=event_name,
        pgn=game.accept(exporter),
    )


def parse_broadcast_pgn(text: str) -> tuple[list[BroadcastGame], int]:
    """(the usable games, how many games in the text could not be used)."""
    handle = io.StringIO(text)
    games, unusable = [], 0
    while (game := chess.pgn.read_game(handle)) is not None:
        parsed = _parse_game(game)
        if parsed is None:
            unusable += 1
        else:
            games.append(parsed)
    return games, unusable
