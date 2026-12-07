from datetime import date
from io import StringIO

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from core.choices import Outcome, TimeCategory
from player.models import Player

from .models import Match
from .pgn import analyse_pgn

FOOLS_MATE = "1. f3 e5 2. g4 Qh4# 0-1"
UNFINISHED = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 *"


class AnalysePgnTests(SimpleTestCase):
    def test_a_checkmate(self):
        self.assertEqual(analyse_pgn(FOOLS_MATE), (4, True))

    def test_a_game_that_did_not_end_in_mate(self):
        self.assertEqual(analyse_pgn(UNFINISHED), (6, False))
        self.assertEqual(analyse_pgn("1. e4 e5 2. Nf3 Nc6 1/2-1/2"), (4, False))

    def test_headers_and_clock_comments_do_not_matter(self):
        pgn = '[Event "Live Chess"]\n[White "A"]\n\n1. e4 {[%clk 0:03:00]} e5 {[%clk 0:03:00]} *'
        self.assertEqual(analyse_pgn(pgn), (2, False))

    def test_nothing_reliable_gives_none(self):
        for pgn in (None, "", "  \n", '[Event "x"]\n\n*', "garbage"):
            with self.subTest(pgn=pgn):
                self.assertIsNone(analyse_pgn(pgn))

    def test_a_game_with_an_unreadable_move_gives_none_instead_of_a_wrong_length(self):
        with self.assertLogs("chess.pgn", level="ERROR"):
            self.assertIsNone(analyse_pgn("1. e4 e5 2. Ke4 Nc6 *"))


class MatchStatsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.white = Player.objects.create(name="Alba")
        cls.black = Player.objects.create(name="Bruno")

    def make(self, **kwargs):
        data = {
            "player_white": self.white,
            "player_black": self.black,
            "outcome": Outcome.WHITE_WINS,
            "time_category": TimeCategory.BLITZ,
            "date": date(2026, 11, 3),
        }
        data.update(kwargs)
        return Match.objects.create(**data)

    def test_the_length_and_the_mate_are_counted_when_the_game_is_saved(self):
        match = self.make(pgn=FOOLS_MATE, outcome=Outcome.BLACK_WINS)
        match.refresh_from_db()
        self.assertEqual((match.plies, match.checkmate), (4, True))

    def test_without_a_pgn_nothing_is_counted(self):
        match = self.make()
        self.assertEqual((match.plies, match.checkmate), (None, False))

    def test_an_unreadable_pgn_is_left_uncounted(self):
        match = self.make(pgn="garbage")
        self.assertEqual((match.plies, match.checkmate), (None, False))

    def test_a_value_that_is_already_there_is_not_overwritten(self):
        match = self.make(pgn=UNFINISHED, plies=99)
        self.assertEqual(match.plies, 99)

    def test_full_moves_count_a_turn_of_each_side_as_one_move(self):
        for plies, moves in ((None, None), (1, 1), (2, 1), (4, 2), (5, 3)):
            with self.subTest(plies=plies):
                self.assertEqual(Match(plies=plies).full_moves, moves)


class FillMatchStatsCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.white = Player.objects.create(name="Alba")
        cls.black = Player.objects.create(name="Bruno")

    def make(self, pgn, **kwargs):
        match = Match.objects.create(
            player_white=self.white,
            player_black=self.black,
            outcome=Outcome.WHITE_WINS,
            time_category=TimeCategory.BLITZ,
            date=date(2026, 11, 3),
            pgn=pgn,
            **kwargs,
        )
        Match.objects.filter(pk=match.pk).update(plies=None, checkmate=False)  # a "legacy" row
        return match

    def run_command(self):
        out = StringIO()
        call_command("fill_match_stats", stdout=out)
        return out.getvalue()

    def stats(self, match):
        return Match.objects.values_list("plies", "checkmate").get(pk=match.pk)

    def test_it_counts_the_games_that_are_waiting(self):
        mate, plain = self.make(FOOLS_MATE), self.make(UNFINISHED)
        output = self.run_command()
        self.assertIn("2 game(s) counted, 0 could not be read, of 2 waiting", output)
        self.assertEqual(self.stats(mate), (4, True))
        self.assertEqual(self.stats(plain), (6, False))

    def test_unreadable_games_are_reported_and_games_without_moves_are_ignored(self):
        self.make("garbage")
        self.make("")
        output = self.run_command()
        self.assertIn("0 game(s) counted, 1 could not be read, of 1 waiting", output)

    def test_running_it_again_finds_nothing_to_do(self):
        self.make(FOOLS_MATE)
        self.run_command()
        self.assertIn("0 game(s) counted, 0 could not be read, of 0 waiting", self.run_command())
