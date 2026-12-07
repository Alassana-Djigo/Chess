from datetime import date, timedelta

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from core.choices import Outcome, TimeCategory
from matches.models import Match
from player.models import Player

from .records import (
    LIMIT,
    biggest_upsets,
    fastest_mates,
    filtered_games,
    highest_rated_games,
    longest_games,
)


class RecordsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alba = Player.objects.create(name="Silva, Alba")
        cls.bruno = Player.objects.create(name="Costa, Bruno")
        cls.counter = 0

    def game(self, **kwargs):
        type(self).counter += 1
        data = {
            "player_white": self.alba,
            "player_black": self.bruno,
            "outcome": Outcome.WHITE_WINS,
            "time_category": TimeCategory.BLITZ,
            "online": True,
            "date": date(2026, 11, 3) + timedelta(days=self.counter),
        }
        data.update(kwargs)
        return Match.objects.create(**data)

    def ids(self, rows):
        return [row.match_id for row in rows]

    def everything(self):
        return filtered_games("todos", "todos")


class FastestMatesTests(RecordsTestCase):
    def test_only_checkmates_shortest_first(self):
        slow = self.game(plies=40, checkmate=True)
        fast = self.game(plies=7, checkmate=True)
        self.game(plies=3, checkmate=False)  # resignation: not a mate
        self.game(plies=None, checkmate=True)  # never counted
        self.assertEqual(self.ids(fastest_mates(self.everything())), [fast.pk, slow.pk])

    def test_the_figure_is_in_full_moves_and_the_side_is_named(self):
        self.game(plies=7, checkmate=True, outcome=Outcome.WHITE_WINS)
        self.game(plies=2, checkmate=True, outcome=Outcome.BLACK_WINS)
        newest, oldest = fastest_mates(self.everything())
        self.assertEqual((newest.figure, newest.caption), ("1", "lance"))
        self.assertIn("Mate das pretas", newest.detail)
        self.assertEqual((oldest.figure, oldest.caption), ("4", "lances"))
        self.assertIn("Mate das brancas", oldest.detail)
        self.assertEqual(newest.title, "Alba Silva × Bruno Costa")

    def test_ties_go_to_the_newest_game(self):
        old = self.game(plies=10, checkmate=True)
        new = self.game(plies=10, checkmate=True)
        self.assertEqual(self.ids(fastest_mates(self.everything())), [new.pk, old.pk])


class LongestGamesTests(RecordsTestCase):
    def test_longest_first_and_uncounted_games_left_out(self):
        short = self.game(plies=30)
        long = self.game(plies=201)
        self.game(plies=None)
        rows = longest_games(self.everything())
        self.assertEqual(self.ids(rows), [long.pk, short.pk])
        self.assertEqual((rows[0].figure, rows[0].caption), ("101", "lances"))

    def test_the_list_has_a_limit(self):
        for n in range(LIMIT + 4):
            self.game(plies=20 + n)
        self.assertEqual(len(longest_games(self.everything())), LIMIT)


class UpsetsTests(RecordsTestCase):
    def test_only_wins_by_the_lower_rated_player_biggest_gap_first(self):
        small = self.game(white_elo=2500, black_elo=2600, outcome=Outcome.WHITE_WINS)  # +100
        favourite = self.game(white_elo=2400, black_elo=2800, outcome=Outcome.WHITE_WINS)  # +400
        upset = self.game(white_elo=2900, black_elo=2300, outcome=Outcome.BLACK_WINS)  # +600
        self.game(white_elo=2400, black_elo=2800, outcome=Outcome.BLACK_WINS)  # the favourite won
        self.game(white_elo=2700, black_elo=2300, outcome=Outcome.WHITE_WINS)  # the favourite won
        self.game(white_elo=2300, black_elo=2900, outcome=Outcome.DRAW)
        self.game(white_elo=2300, black_elo=2900, outcome=Outcome.ONGOING)
        self.game(white_elo=None, black_elo=2900, outcome=Outcome.WHITE_WINS)
        rows = biggest_upsets(self.everything())
        self.assertEqual(self.ids(rows), [upset.pk, favourite.pk, small.pk])

    def test_the_row_names_the_winner_and_the_ratings(self):
        self.game(white_elo=2900, black_elo=2300, outcome=Outcome.BLACK_WINS)
        (row,) = biggest_upsets(self.everything())
        self.assertEqual((row.figure, row.caption), ("+600", "pontos"))
        self.assertEqual(row.title, "Bruno Costa venceu Alba Silva")
        self.assertTrue(row.detail.startswith("2300 contra 2900"))


class HighestRatedTests(RecordsTestCase):
    def test_ordered_by_the_two_ratings_together(self):
        low = self.game(white_elo=2000, black_elo=2100)
        high = self.game(white_elo=3300, black_elo=3200)
        self.game(white_elo=None, black_elo=3900)
        rows = highest_rated_games(self.everything())
        self.assertEqual(self.ids(rows), [high.pk, low.pk])
        self.assertEqual((rows[0].figure, rows[0].caption), ("3250", "rating médio"))
        self.assertIn("3300 e 3200", rows[0].detail)


class FiltersTests(RecordsTestCase):
    def test_pace_and_mode(self):
        blitz_online = self.game(plies=50, time_category=TimeCategory.BLITZ, online=True)
        rapid_online = self.game(plies=60, time_category=TimeCategory.RAPID, online=True)
        classical_otb = self.game(plies=70, time_category=TimeCategory.CLASSICAL, online=False)

        def found(ritmo, modo):
            return set(self.ids(longest_games(filtered_games(ritmo, modo))))

        everything = {blitz_online.pk, rapid_online.pk, classical_otb.pk}
        self.assertEqual(found("todos", "todos"), everything)
        self.assertEqual(found("blitz", "todos"), {blitz_online.pk})
        self.assertEqual(found("classical", "todos"), {classical_otb.pk})
        self.assertEqual(found("todos", "online"), {blitz_online.pk, rapid_online.pk})
        self.assertEqual(found("todos", "presencial"), {classical_otb.pk})
        self.assertEqual(found("rapid", "presencial"), set())

    def test_unfinished_games_never_count(self):
        self.game(plies=500, outcome=Outcome.ONGOING)
        self.assertEqual(longest_games(self.everything()), [])


class RecordsPageTests(RecordsTestCase):
    def page(self, **params):
        return self.client.get(reverse("records"), params)

    def test_empty_database(self):
        response = self.page()
        self.assertContains(response, "Recordes")
        self.assertContains(response, "há 0 partidas")
        self.assertContains(response, "Ainda não há partidas para este recorde", count=4)

    def test_the_four_sections_and_their_rows(self):
        game = self.game(plies=9, checkmate=True, white_elo=2300, black_elo=2900)
        response = self.page()
        for heading in (
            "Xeque-mates mais rápidos",
            "Partidas mais longas",
            "Maiores surpresas",
            "Ratings mais altos",
        ):
            self.assertContains(response, heading)
        self.assertContains(response, reverse("game_detail", args=[game.pk]))
        self.assertContains(response, "há 1 partida na base de dados")

    def test_the_filters_are_marked_and_applied(self):
        self.game(plies=50, time_category=TimeCategory.BLITZ, online=True)
        self.game(plies=60, time_category=TimeCategory.RAPID, online=True)
        response = self.page(ritmo="blitz", modo="online")
        self.assertContains(response, "há 1 partida na base de dados")
        marked = '<a href="?ritmo=blitz&amp;modo=online" aria-current="page">'
        self.assertContains(response, marked + "Blitz</a>")
        self.assertContains(response, marked + "Online</a>")
        self.assertContains(response, 'href="?ritmo=rapid&amp;modo=online"')

    def test_unknown_filters_fall_back_to_everything(self):
        self.game(plies=50)
        response = self.page(ritmo="<script>", modo="x")
        self.assertContains(response, "há 1 partida")
        self.assertNotContains(response, "<script>")

    def test_it_says_when_games_are_waiting_to_be_counted(self):
        self.game(pgn="garbage")  # has a PGN but it cannot be counted
        self.assertContains(self.page(), "fill_match_stats")

    def test_no_such_hint_when_everything_is_counted(self):
        self.game(plies=50)
        self.assertNotContains(self.page(), "fill_match_stats")

    def test_the_navigation_links_to_the_records(self):
        self.assertContains(self.client.get(reverse("home")), reverse("records"))
        self.assertContains(self.client.get(reverse("versus_form")), reverse("records"))

    def test_the_number_of_queries_does_not_grow_with_the_games(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.page()
            return len(queries)

        for n in range(3):
            self.game(plies=30 + n, checkmate=True, white_elo=2500, black_elo=2600)
        before = count()
        for n in range(15):
            self.game(plies=50 + n, checkmate=True, white_elo=2000 + n, black_elo=2900 - n)
        self.assertEqual(count(), before)
        self.assertLessEqual(before, 8)
