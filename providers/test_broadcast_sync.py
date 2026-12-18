from datetime import date
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase

from core.choices import Outcome, Source, TimeCategory
from matches.models import Match
from player.models import Player
from tournaments.models import Format, Tournament, TournamentStatus

from .broadcast_sync import infer_format, sync_broadcast_games
from .broadcasts import parse_broadcast_pgn
from .lichess import LichessError
from .testing_broadcasts import broadcast_game, broadcast_pgn

MATE = "1. f3 e5 2. g4 Qh4#"
LIVE = "1. e4 e5 2. Nf3"
LONGER = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6"


def sync(*games, complete=True):
    parsed, unusable = parse_broadcast_pgn(broadcast_pgn(*games))
    assert unusable == 0
    return sync_broadcast_games(parsed, complete=complete)


class PlayersTests(TestCase):
    def test_a_player_is_found_through_the_fide_id_whatever_the_name(self):
        magnus = Player.objects.create(name="Carlsen, Magnus Henrik", fide_id=1503014)
        report = sync(broadcast_game())
        self.assertEqual(Match.objects.get().player_white, magnus)
        self.assertEqual(report.players_found, {magnus.pk})
        self.assertIn(magnus.pk, report.by_fide_id)

    def test_an_unknown_fide_id_creates_the_player_with_title_and_id(self):
        report = sync(broadcast_game(white_title="WGM", white="Ju, Wenjun", white_fide="8603677"))
        ju = Player.objects.get(fide_id=8603677)
        self.assertEqual((ju.name, ju.women_title, ju.title), ("Ju, Wenjun", "WGM", ""))
        self.assertIn(ju.pk, report.players_created)

    def test_without_a_fide_id_a_stub_is_matched_by_name_only(self):
        stub = Player.objects.create(name="Smith, John")
        sync(broadcast_game(white="Smith, John", white_fide=None))
        self.assertEqual(Match.objects.get().player_white, stub)

    def test_a_name_never_ties_a_game_to_a_player_who_has_a_fide_id(self):
        official = Player.objects.create(name="Smith, John", fide_id=123456)
        report = sync(broadcast_game(white="Smith, John", white_fide=None))
        self.assertNotEqual(Match.objects.get().player_white, official)
        self.assertEqual(Player.objects.filter(name="Smith, John").count(), 2)
        self.assertEqual(report.by_fide_id, {Match.objects.get().player_black_id})

    def test_the_same_player_in_two_games_is_one_player(self):
        sync(
            broadcast_game("aaaaaaaa"),
            broadcast_game("bbbbbbbb", black="Caruana, Fabiano", black_fide="2020009"),
        )
        self.assertEqual(Player.objects.filter(fide_id=1503014).count(), 1)
        self.assertEqual(Player.objects.count(), 3)

    def test_a_player_against_themselves_is_skipped(self):
        report = sync(broadcast_game(black_fide="1503014", black="Carlsen, Magnus"))
        self.assertEqual((report.skipped, report.new, Match.objects.count()), (1, 0, 0))


class MatchesTests(TestCase):
    def test_the_game_is_stored_as_an_over_the_board_match(self):
        sync(broadcast_game(moves=MATE, result="0-1"))
        match = Match.objects.get()
        self.assertEqual(
            (match.source, match.external_id, match.online), (Source.LICHESS, "xyZ12345", False)
        )
        self.assertEqual(match.outcome, Outcome.BLACK_WINS)
        self.assertEqual((match.white_elo, match.black_elo), (2830, 2800))
        self.assertEqual(
            (match.time_category, match.time_base, match.time_increment),
            (TimeCategory.CLASSICAL, 5400, 30),
        )
        self.assertEqual(
            (match.date, match.eco, match.opening), (date(2026, 4, 1), "C60", "Ruy Lopez")
        )
        self.assertEqual((match.plies, match.checkmate), (4, True))
        self.assertEqual(match.tournament.external_id, "candidates-2026")

    def test_repeating_updates_instead_of_duplicating(self):
        first = sync(broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb"))
        again = sync(broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb"))
        self.assertEqual((first.new, first.known, again.new, again.known), (2, 0, 0, 2))
        self.assertEqual(
            (Match.objects.count(), Player.objects.count(), Tournament.objects.count()), (2, 2, 1)
        )

    def test_a_live_game_is_brought_up_to_date_including_its_length(self):
        sync(broadcast_game(moves=LIVE, result="*"))
        live = Match.objects.get()
        self.assertEqual((live.outcome, live.plies), (Outcome.ONGOING, 3))

        sync(broadcast_game(moves=LONGER, result="1-0"))
        done = Match.objects.get()
        self.assertEqual((done.outcome, done.plies), (Outcome.WHITE_WINS, 8))
        self.assertIn("Ba4", done.pgn)
        self.assertEqual(Match.objects.count(), 1)

    def test_the_report_counts_games_with_both_ratings(self):
        report = sync(broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb", white_elo=None))
        self.assertEqual(report.with_elo, 1)

    def test_online_games_with_the_same_site_are_not_touched(self):
        online = Match.objects.create(
            player_white=Player.objects.create(name="a"),
            player_black=Player.objects.create(name="b"),
            outcome=Outcome.DRAW,
            time_category=TimeCategory.BLITZ,
            online=True,
            date=date(2026, 1, 1),
            source=Source.LICHESS,
            external_id="otherid1",
        )
        sync(broadcast_game("aaaaaaaa"))
        online.refresh_from_db()
        self.assertTrue(online.online)
        self.assertEqual(Match.objects.count(), 2)


class TournamentTests(TestCase):
    def test_created_from_the_games(self):
        sync(
            broadcast_game("aaaaaaaa", day="2026.04.01", round_="1.1"),
            broadcast_game("bbbbbbbb", day="2026.04.03", round_="3.1"),
        )
        tournament = Tournament.objects.get()
        self.assertEqual(
            (tournament.name, tournament.external_id, tournament.source),
            ("Candidates 2026", "candidates-2026", Source.LICHESS),
        )
        self.assertEqual(
            (tournament.start_date, tournament.end_date, tournament.rounds),
            (date(2026, 4, 1), date(2026, 4, 3), 3),
        )
        self.assertEqual(tournament.status, TournamentStatus.FINISHED)

    def test_two_players_make_a_match(self):
        sync(broadcast_game())
        self.assertEqual(Tournament.objects.get().format, Format.MATCH)

    def test_a_game_still_being_played_keeps_it_ongoing(self):
        sync(broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb", result="*"))
        self.assertEqual(Tournament.objects.get().status, TournamentStatus.ONGOING)

    def test_a_single_round_never_marks_it_finished(self):
        sync(broadcast_game(), complete=False)
        self.assertEqual(Tournament.objects.get().status, TournamentStatus.ONGOING)

    def test_two_events_in_one_text_make_two_tournaments(self):
        sync(
            broadcast_game("aaaaaaaa"),
            broadcast_game("bbbbbbbb", slug="other-open", name="Other Open"),
        )
        self.assertEqual(
            sorted(Tournament.objects.values_list("external_id", flat=True)),
            ["candidates-2026", "other-open"],
        )

    def test_a_later_round_extends_the_dates_and_keeps_the_format(self):
        sync(broadcast_game("aaaaaaaa", day="2026.04.02", round_="2.1"))
        Tournament.objects.update(format=Format.SWISS)  # decided by hand: must survive
        sync(broadcast_game("bbbbbbbb", day="2026.04.05", round_="5.1"), complete=False)
        tournament = Tournament.objects.get()
        self.assertEqual(
            (tournament.start_date, tournament.end_date, tournament.rounds),
            (date(2026, 4, 2), date(2026, 4, 5), 5),
        )
        self.assertEqual(tournament.format, Format.SWISS)

    def test_the_whole_tournament_decides_the_status(self):
        sync(broadcast_game("aaaaaaaa", result="*"))
        sync(broadcast_game("aaaaaaaa", result="1-0"))
        self.assertEqual(Tournament.objects.get().status, TournamentStatus.FINISHED)


class InferFormatTests(SimpleTestCase):
    def test_shapes(self):
        self.assertEqual(infer_format(2, 6), Format.MATCH)
        self.assertEqual(infer_format(8, 7), Format.ROUND_ROBIN)
        self.assertEqual(infer_format(8, 14), Format.ROUND_ROBIN)  # double round robin
        self.assertEqual(infer_format(100, 9), Format.SWISS)
        self.assertEqual(infer_format(8, None), Format.SWISS)


class FakeBroadcasts:
    """Stands in for LichessBroadcastClient."""

    def __init__(self, tournament_pgn="", round_pgn="", official=None, error=None):
        self.tournament_pgn, self.round_pgn, self.official, self.error = (
            tournament_pgn,
            round_pgn,
            official or [],
            error,
        )
        self.calls = []

    def get_broadcast_pgn(self, tournament_id):
        self.calls.append(("tournament", tournament_id))
        if self.error:
            raise self.error
        return self.tournament_pgn

    def get_round_pgn(self, round_id):
        self.calls.append(("round", round_id))
        return self.round_pgn

    def list_official(self, limit):
        self.calls.append(("official", limit))
        return self.official


class SyncBroadcastCommandTests(TestCase):
    target = "player.management.commands.sync_broadcast"
    PGN = broadcast_pgn(broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb", result="1/2-1/2"))

    def run_command(self, fake, *args):
        out = StringIO()
        with (
            mock.patch(f"{self.target}.LichessBroadcastClient", return_value=fake),
            mock.patch(f"{self.target}.time.sleep"),
        ):
            call_command("sync_broadcast", *args, stdout=out)
        return out.getvalue()

    def test_a_tournament_address_imports_every_round(self):
        fake = FakeBroadcasts(tournament_pgn=self.PGN)
        output = self.run_command(fake, "https://lichess.org/broadcast/candidates-2026/AbCdEf12")
        self.assertEqual(fake.calls, [("tournament", "AbCdEf12")])
        self.assertIn("Games: 2 new, 0 already known, 0 skipped.", output)
        self.assertIn("2 created", output)
        self.assertIn("2 tied through their FIDE id", output)
        self.assertIn("Ratings in the PGN: 2 of 2 games.", output)
        self.assertIn("Candidates 2026 (Match)", output)
        self.assertEqual(Tournament.objects.get().status, TournamentStatus.FINISHED)

    def test_a_round_address_imports_one_round_and_does_not_finish_the_tournament(self):
        fake = FakeBroadcasts(round_pgn=self.PGN)
        self.run_command(fake, "https://lichess.org/broadcast/candidates-2026/round-1/Zz9Yy8Xx")
        self.assertEqual(fake.calls, [("round", "Zz9Yy8Xx")])
        self.assertEqual(Tournament.objects.get().status, TournamentStatus.ONGOING)

    def test_a_bare_id_and_the_round_flag(self):
        fake = FakeBroadcasts(round_pgn=self.PGN, tournament_pgn=self.PGN)
        self.run_command(fake, "AbCdEf12")
        self.run_command(fake, "AbCdEf12", "--round")
        self.assertEqual(fake.calls, [("tournament", "AbCdEf12"), ("round", "AbCdEf12")])

    def test_official_imports_the_latest_broadcasts(self):
        official = [
            {"tour": {"id": "AbCdEf12", "name": "One"}},
            {"tour": {"id": "Zz9Yy8Xx", "name": "Two"}},
        ]
        fake = FakeBroadcasts(tournament_pgn=self.PGN, official=official)
        output = self.run_command(fake, "--official", "2")
        self.assertEqual(
            fake.calls, [("official", 2), ("tournament", "AbCdEf12"), ("tournament", "Zz9Yy8Xx")]
        )
        self.assertIn("One:", output)
        self.assertIn("Two:", output)
        self.assertEqual(Match.objects.count(), 2)  # the second import found the same games

    def test_running_twice_finds_everything_known(self):
        fake = FakeBroadcasts(tournament_pgn=self.PGN)
        self.run_command(fake, "AbCdEf12")
        self.assertIn("Games: 0 new, 2 already known", self.run_command(fake, "AbCdEf12"))

    def test_it_warns_when_the_pgn_has_no_fide_ids(self):
        pgn = broadcast_pgn(broadcast_game(white_fide=None, black_fide=None))
        output = self.run_command(FakeBroadcasts(tournament_pgn=pgn), "AbCdEf12")
        self.assertIn("No FIDE ids in this PGN", output)

    def test_it_says_when_nothing_is_usable(self):
        pgn = broadcast_game(None)
        output = self.run_command(FakeBroadcasts(tournament_pgn=pgn), "AbCdEf12")
        self.assertIn("No usable games (1 could not be used).", output)
        self.assertEqual(Match.objects.count(), 0)

    def test_invalid_arguments(self):
        fake = FakeBroadcasts()
        for args in (
            (),
            ("AbCdEf12", "--official", "2"),
            ("--official", "0"),
            ("nonsens",),
            ("https://example.com/x/AbCdEf12",),
        ):
            with self.subTest(args=args), self.assertRaises(CommandError):
                self.run_command(fake, *args)
        self.assertEqual(fake.calls, [])

    def test_lichess_problems_become_clear_errors(self):
        fake = FakeBroadcasts(error=LichessError("Lichess is down"))
        with self.assertRaisesMessage(CommandError, "Lichess is down"):
            self.run_command(fake, "AbCdEf12")

    def test_no_official_broadcasts(self):
        with self.assertRaisesMessage(CommandError, "no official broadcasts"):
            self.run_command(FakeBroadcasts(official=[]), "--official", "3")
