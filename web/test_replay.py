from datetime import date

from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from core.choices import Outcome, Source, TimeCategory
from matches.models import Match
from player.models import Player
from tournaments.models import Format, Tournament

from .replay import MAX_PLIES, build_replay, format_clock, format_time_control, move_pairs

HARD_GAME = """[Event "Live Chess"]
[White "Alba"]
[Black "Bruno"]

1. e4 {[%clk 0:03:00]} a6 {[%clk 0:03:00]} 2. e5 {[%clk 0:02:58.5]}
d5 {[%clk 0:02:59.1]} 3. exd6 Nf6
4. dxc7 Qxd2+ 5. Bxd2 Bd7 6. cxb8=Q Rxb8 7. Nf3 e6 8. Be2 Be7 9. O-O O-O *
"""
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"


class BuildReplayTests(SimpleTestCase):
    def setUp(self):
        self.replay = build_replay(HARD_GAME)
        self.plies = self.replay["plies"]

    def ply(self, number):
        return self.plies[number - 1]

    def test_the_whole_game_is_read(self):
        self.assertEqual(len(self.plies), 18)
        self.assertEqual(self.replay["start"], START)
        self.assertFalse(self.replay["incomplete"])
        self.assertEqual(self.plies[-1]["fen"], "1r3rk1/1p1bbppp/p3pn2/8/8/5N2/PPPBBPPP/RN1Q1RK1")

    def test_an_ordinary_move(self):
        first = self.ply(1)
        self.assertEqual(
            (first["san"], first["from"], first["to"], first["color"], first["number"]),
            ("e4", "e2", "e4", "w", 1),
        )
        self.assertEqual((first["captured"], first["rook"], first["promotion"]), (None, None, None))
        self.assertEqual(self.ply(2)["color"], "b")
        self.assertEqual(self.ply(3)["number"], 2)

    def test_en_passant_captures_on_a_different_square_from_the_destination(self):
        move = self.ply(5)  # exd6 e.p.
        self.assertEqual((move["san"], move["to"], move["captured"]), ("exd6", "d6", "d5"))

    def test_an_ordinary_capture(self):
        move = self.ply(7)  # dxc7
        self.assertEqual((move["to"], move["captured"]), ("c7", "c7"))

    def test_promotion_with_capture_and_check(self):
        move = self.ply(11)
        self.assertEqual((move["san"], move["promotion"], move["captured"]), ("cxb8=Q+", "Q", "b8"))
        self.assertTrue(self.ply(8)["san"].endswith("+"))

    def test_both_castlings_bring_their_rook(self):
        self.assertEqual((self.ply(17)["from"], self.ply(17)["to"]), ("e1", "g1"))
        self.assertEqual(self.ply(17)["rook"], ["h1", "f1"])
        self.assertEqual(self.ply(18)["rook"], ["h8", "f8"])

    def test_queenside_castling(self):
        pgn = "1. d4 d5 2. Nc3 Nc6 3. Bf4 Bf5 4. Qd2 Qd7 5. O-O-O O-O-O *"
        plies = build_replay(pgn)["plies"]
        self.assertEqual((plies[8]["to"], plies[8]["rook"]), ("c1", ["a1", "d1"]))
        self.assertEqual((plies[9]["to"], plies[9]["rook"]), ("c8", ["a8", "d8"]))

    def test_clocks_come_from_the_pgn_when_present(self):
        self.assertEqual([self.ply(n)["clock"] for n in (1, 2, 3, 4)], [180.0, 180.0, 178.5, 179.1])
        self.assertIsNone(self.ply(5)["clock"])

    def test_nothing_to_play(self):
        for pgn in (None, "", "   \n", '[Event "x"]\n\n*'):
            with self.subTest(pgn=pgn):
                self.assertIsNone(build_replay(pgn))

    def test_an_illegal_move_keeps_what_was_read_and_says_so(self):
        with self.assertLogs("chess.pgn", level="ERROR") as logged:
            replay = build_replay("1. e4 e5 2. Ke4 Nc6 *")
        self.assertIn("illegal san", logged.output[0])
        self.assertEqual([p["san"] for p in replay["plies"]], ["e4", "e5"])
        self.assertTrue(replay["incomplete"])

    def test_very_long_games_are_cut(self):
        shuffle = "Nf3 Nf6 Ng1 Ng8 " * 160
        replay = build_replay(f"1. {shuffle}*".replace("1. Nf3", "1. Nf3", 1))
        self.assertEqual(len(replay["plies"]), MAX_PLIES)
        self.assertTrue(replay["incomplete"])

    def test_a_game_that_starts_from_a_position(self):
        pgn = '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 b - - 0 7"]\n\n7... Kd8 8. e4 *'
        replay = build_replay(pgn)
        self.assertEqual(replay["start"], "4k3/8/8/8/8/8/4P3/4K3")
        self.assertEqual([(p["color"], p["number"]) for p in replay["plies"]], [("b", 7), ("w", 8)])


class MovePairsTests(SimpleTestCase):
    def test_moves_are_grouped_by_number(self):
        pairs = move_pairs(build_replay(HARD_GAME)["plies"])
        self.assertEqual(len(pairs), 9)
        self.assertEqual(
            pairs[0],
            {"number": 1, "white": {"ply": 1, "san": "e4"}, "black": {"ply": 2, "san": "a6"}},
        )

    def test_an_odd_number_of_plies_leaves_black_empty(self):
        pairs = move_pairs(build_replay("1. e4 e5 2. Nf3 *")["plies"])
        self.assertEqual((pairs[-1]["number"], pairs[-1]["black"]), (2, None))

    def test_a_game_that_starts_with_black_has_no_white_in_the_first_pair(self):
        replay = build_replay(
            '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 b - - 0 7"]\n\n7... Kd8 8. e4 *'
        )
        pairs = move_pairs(replay["plies"])
        self.assertEqual((pairs[0]["number"], pairs[0]["white"]), (7, None))
        self.assertEqual(pairs[0]["black"]["san"], "Kd8")
        self.assertEqual(pairs[1]["white"]["san"], "e4")


class FormatTests(SimpleTestCase):
    def test_clock(self):
        cases = {None: "", 5.04: "5.0", 59.9: "59.9", 60: "1:00", 298.3: "4:58", 3725: "1:02:05"}
        for seconds, expected in cases.items():
            with self.subTest(seconds=seconds):
                self.assertEqual(format_clock(seconds), expected)

    def test_time_control(self):
        cases = {
            (180, 2): "3+2",
            (600, 0): "10+0",
            (30, 0): "30s+0",
            (90, 0): "1.5+0",
            (None, None): "",
        }
        for (base, increment), expected in cases.items():
            with self.subTest(base=base):
                self.assertEqual(format_time_control(base, increment), expected)
        self.assertEqual(format_time_control(300, None), "5+0")


class GamePageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.white = Player.objects.create(name="Carlsen, Magnus")
        cls.black = Player.objects.create(name="Nakamura, Hikaru")
        cls.event = Tournament.objects.create(
            name="Titled Tuesday Blitz", format=Format.SWISS, start_date=date(2026, 11, 3)
        )

    def match(self, **kwargs):
        data = {
            "player_white": self.white,
            "player_black": self.black,
            "outcome": Outcome.WHITE_WINS,
            "time_category": TimeCategory.BLITZ,
            "date": date(2026, 11, 3),
            "pgn": HARD_GAME,
            "time_base": 180,
            "time_increment": 0,
            "online": True,
            "white_elo": 3290,
            "black_elo": 3310,
        }
        data.update(kwargs)
        return Match.objects.create(**data)

    def page(self, match):
        return self.client.get(reverse("game_detail", args=[match.pk]))

    def test_the_page_shows_the_game(self):
        response = self.page(
            self.match(eco="B90", opening="Sicilian Najdorf", tournament=self.event)
        )
        self.assertContains(response, "Magnus Carlsen")
        self.assertContains(response, "Hikaru Nakamura")
        self.assertContains(response, "1-0")
        self.assertContains(response, "03/11/2026")
        self.assertContains(response, "Blitz 3+0")
        self.assertContains(response, "online")
        self.assertContains(response, "B90 Sicilian Najdorf")
        self.assertContains(response, "Titled Tuesday Blitz")
        self.assertContains(response, "3290")
        self.assertContains(response, "3310")

    def test_the_moves_are_listed_and_handed_to_the_board(self):
        response = self.page(self.match())
        self.assertContains(response, 'data-ply="18"')
        self.assertNotContains(response, 'data-ply="19"')
        self.assertContains(response, "cxb8=Q+")
        self.assertContains(response, 'id="replay-data"')
        self.assertContains(response, "replay.js")
        self.assertContains(response, "pieces.svg")
        self.assertContains(response, 'data-base="180"')

    def test_results(self):
        for outcome, text in (
            (Outcome.WHITE_WINS, "1-0"),
            (Outcome.BLACK_WINS, "0-1"),
            (Outcome.DRAW, "½-½"),
            (Outcome.ONGOING, "*"),
        ):
            with self.subTest(outcome=outcome):
                self.assertContains(
                    self.page(self.match(outcome=outcome)), f'class="result">{text}<'
                )

    def test_a_link_to_the_site_of_origin(self):
        lichess = self.page(self.match(source=Source.LICHESS, external_id="abcd1234"))
        chesscom = self.page(self.match(source=Source.CHESSCOM, external_id="777"))
        manual = self.page(self.match(source=Source.MANUAL, external_id="x"))
        self.assertContains(lichess, "https://lichess.org/abcd1234")
        self.assertContains(chesscom, "https://www.chess.com/game/live/777")
        self.assertNotContains(manual, "ver no site de origem")

    def test_a_game_without_moves_says_so(self):
        for pgn in ("", "garbage"):
            with self.subTest(pgn=pgn):
                response = self.page(self.match(pgn=pgn))
                self.assertContains(response, "não tem lances guardados")
                self.assertNotContains(response, "replay.js")

    def test_a_game_that_could_only_be_partly_read_says_so(self):
        with self.assertLogs("chess.pgn", level="ERROR"):
            response = self.page(self.match(pgn="1. e4 e5 2. Ke4 *"))
        self.assertContains(response, "Só estão aqui os lances que foi possível ler")

    def test_unknown_game_is_a_404(self):
        self.assertEqual(self.client.get(reverse("game_detail", args=[99999])).status_code, 404)

    def test_names_and_openings_cannot_inject_html(self):
        evil = Player.objects.create(name="<b>x</b>, <script>alert(1)</script>")
        match = self.match(player_white=evil, opening="<script>alert(2)</script>")
        response = self.page(match)
        self.assertNotContains(response, "<script>alert")
        self.assertNotContains(response, "<b>x</b>")

    def test_the_page_costs_a_fixed_number_of_queries(self):
        match = self.match(tournament=self.event)
        with self.assertNumQueries(1):
            self.page(match)


class GameLinksTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Player.objects.create(name="Carlsen, Magnus", is_active=True)
        cls.b = Player.objects.create(name="Nakamura, Hikaru", is_active=True)
        cls.game = Match.objects.create(
            player_white=cls.a,
            player_black=cls.b,
            outcome=Outcome.DRAW,
            time_category=TimeCategory.BLITZ,
            date=date(2026, 11, 3),
            source=Source.LICHESS,
            external_id="abcd1234",
            online=True,
            pgn=HARD_GAME,
        )

    def test_the_player_page_links_each_game(self):
        response = self.client.get(reverse("player_detail", args=[self.a.pk]))
        self.assertContains(response, reverse("game_detail", args=[self.game.pk]))
        self.assertContains(response, "https://lichess.org/abcd1234")  # the old link stays

    def test_the_comparison_links_the_games_between_the_two(self):
        response = self.client.get(reverse("versus", args=[self.a.pk, self.b.pk]))
        self.assertContains(response, reverse("game_detail", args=[self.game.pk]))
        self.assertContains(response, "Ver partida")
