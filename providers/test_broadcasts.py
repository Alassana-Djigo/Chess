from datetime import date

from django.test import SimpleTestCase

from core.choices import Outcome, TimeCategory

from .broadcasts import (
    LichessBroadcastClient,
    parse_broadcast_pgn,
    parse_target,
)
from .lichess import LichessError, LichessNotFound
from .testing import FakeResponse, FakeSession
from .testing_broadcasts import broadcast_game, broadcast_pgn


class ParseTargetTests(SimpleTestCase):
    def test_a_tournament_address(self):
        url = "https://lichess.org/broadcast/candidates-2026/AbCdEf12"
        self.assertEqual(parse_target(url), ("tournament", "AbCdEf12"))

    def test_a_round_address_with_or_without_a_game(self):
        url = "https://lichess.org/broadcast/candidates-2026/round-3/Zz9Yy8Xx"
        self.assertEqual(parse_target(url), ("round", "Zz9Yy8Xx"))
        self.assertEqual(parse_target(url + "/gameid12?x=1#y"), ("round", "Zz9Yy8Xx"))

    def test_the_scheme_and_www_are_optional(self):
        self.assertEqual(
            parse_target("www.lichess.org/broadcast/a-b/AbCdEf12"), ("tournament", "AbCdEf12")
        )

    def test_a_bare_id(self):
        self.assertEqual(parse_target(" AbCdEf12 "), ("tournament", "AbCdEf12"))
        self.assertEqual(parse_target("AbCdEf12", is_round=True), ("round", "AbCdEf12"))

    def test_anything_else_is_refused(self):
        for bad in (
            "",
            "short",
            "AbCdEf123",
            "https://example.com/broadcast/a/AbCdEf12",
            "https://lichess.org/broadcast/only-a-slug",
            "AbCd Ef1",
        ):
            with self.subTest(target=bad), self.assertRaises(ValueError):
                parse_target(bad)


class BroadcastClientTests(SimpleTestCase):
    def make_client(self, *responses):
        session = FakeSession(*responses)
        return LichessBroadcastClient(session=session, sleep=lambda s: None), session

    def test_the_tournament_pgn_is_read_as_text(self):
        client, session = self.make_client(FakeResponse(lines=[b'[Event "x"]', b"", b"1. e4 *"]))
        self.assertEqual(client.get_broadcast_pgn("AbCdEf12"), '[Event "x"]\n\n1. e4 *\n')
        call = session.calls[0]
        self.assertEqual(call["url"], "https://lichess.org/api/broadcast/AbCdEf12.pgn")
        self.assertEqual(call["headers"]["Accept"], "application/x-chess-pgn")

    def test_the_round_pgn_address(self):
        client, session = self.make_client(FakeResponse(lines=[b"1. e4 *"]))
        client.get_round_pgn("Zz9Yy8Xx")
        self.assertEqual(
            session.calls[0]["url"], "https://lichess.org/api/broadcast/round/Zz9Yy8Xx.pgn"
        )

    def test_bad_ids_are_refused_before_any_request(self):
        client, session = self.make_client()
        for call in (client.get_broadcast_pgn, client.get_round_pgn):
            with self.subTest(call=call.__name__), self.assertRaises(LichessError):
                call("../etc/passwd")
        self.assertEqual(session.calls, [])

    def test_an_unknown_broadcast_is_not_found(self):
        client, _ = self.make_client(FakeResponse(status_code=404))
        with self.assertRaises(LichessNotFound):
            client.get_broadcast_pgn("AbCdEf12")

    def test_an_interrupted_download_is_an_error(self):
        client, _ = self.make_client(
            FakeResponse(lines=[b"1. e4"], stream_error=ConnectionError("cut"))
        )
        with self.assertRaises(Exception) as caught:
            client.get_broadcast_pgn("AbCdEf12")
        self.assertIn("cut", str(caught.exception))

    def test_the_official_list(self):
        items = [{"tour": {"id": "AbCdEf12", "name": "One"}}, {"tour": {"id": "Zz9Yy8Xx"}}]
        client, session = self.make_client(FakeResponse(lines=[*items, b""]))
        self.assertEqual(client.list_official(2), items)
        self.assertEqual(session.calls[0]["params"], {"nb": 2})
        self.assertEqual(session.calls[0]["headers"]["Accept"], "application/x-ndjson")


class ParseBroadcastPgnTests(SimpleTestCase):
    def one(self, **kwargs):
        games, unusable = parse_broadcast_pgn(broadcast_game(**kwargs))
        self.assertEqual(unusable, 0)
        return games[0]

    def test_a_complete_game(self):
        game = self.one()
        self.assertEqual(game.id, "xyZ12345")
        self.assertEqual(
            (game.white.name, game.white.fide_id, game.white.title, game.white.elo),
            ("Carlsen, Magnus", 1503014, "GM", 2830),
        )
        self.assertEqual(
            (game.black.name, game.black.fide_id, game.black.elo),
            ("Nakamura, Hikaru", 2016192, 2800),
        )
        self.assertEqual(game.outcome, Outcome.WHITE_WINS)
        self.assertEqual(game.played_on, date(2026, 4, 1))
        self.assertEqual((game.eco, game.opening), ("C60", "Ruy Lopez"))
        self.assertEqual((game.event_slug, game.event_name), ("candidates-2026", "Candidates 2026"))
        self.assertEqual(game.round_number, 1)
        self.assertIn("1. e4", game.pgn)
        self.assertIn("[%clk 1:30:00]", game.pgn)  # the clocks travel with the moves

    def test_many_games_in_one_text(self):
        text = broadcast_pgn(
            broadcast_game("aaaaaaaa"), broadcast_game("bbbbbbbb", result="1/2-1/2")
        )
        games, unusable = parse_broadcast_pgn(text)
        self.assertEqual([g.id for g in games], ["aaaaaaaa", "bbbbbbbb"])
        self.assertEqual(games[1].outcome, Outcome.DRAW)
        self.assertEqual(unusable, 0)

    def test_results(self):
        for result, expected in (
            ("1-0", Outcome.WHITE_WINS),
            ("0-1", Outcome.BLACK_WINS),
            ("1/2-1/2", Outcome.DRAW),
            ("*", Outcome.ONGOING),
        ):
            with self.subTest(result=result):
                self.assertEqual(self.one(result=result).outcome, expected)

    def test_time_controls(self):
        cases = {
            "5400+30": (5400, 30, TimeCategory.CLASSICAL),
            "40/7200:1800+30": (7200, 30, TimeCategory.CLASSICAL),
            "900+10": (900, 10, TimeCategory.RAPID),
            "180+2": (180, 2, TimeCategory.BLITZ),
            "300": (300, 0, TimeCategory.BLITZ),
        }
        for header, expected in cases.items():
            with self.subTest(time_control=header):
                game = self.one(time_control=header)
                self.assertEqual(
                    (game.time_base, game.time_increment, game.time_category), expected
                )

    def test_without_a_time_control_the_name_decides_and_classical_is_the_default(self):
        self.assertEqual(
            self.one(time_control=None, name="World Blitz Championship").time_category,
            TimeCategory.BLITZ,
        )
        self.assertEqual(
            self.one(time_control="-", name="World Rapid 2026").time_category, TimeCategory.RAPID
        )
        game = self.one(time_control=None)
        self.assertEqual((game.time_base, game.time_category), (None, TimeCategory.CLASSICAL))

    def test_the_time_control_beats_the_name(self):
        self.assertEqual(
            self.one(time_control="5400+30", name="Blitz Cup").time_category, TimeCategory.CLASSICAL
        )

    def test_missing_optional_headers(self):
        game = self.one(
            white_fide=None, white_elo=None, white_title=None, round_=None, eco=None, opening=None
        )
        self.assertEqual((game.white.fide_id, game.white.elo, game.white.title), (None, None, ""))
        self.assertEqual((game.round_number, game.eco, game.opening), (None, "", ""))

    def test_a_round_written_as_round_dot_board(self):
        self.assertEqual(self.one(round_="7.3").round_number, 7)

    def test_women_titles_go_to_their_own_field(self):
        game = self.one(white_title="WGM")
        self.assertEqual((game.white.title, game.white.women_title), ("", "WGM"))

    def test_a_bad_date_falls_back_to_the_date_header_or_today(self):
        self.assertEqual(
            self.one(day="2026.04.01", UTCDate="????.??.??").played_on, date(2026, 4, 1)
        )
        self.assertEqual(self.one(day="????.??.??", UTCDate=None).played_on, date.today())

    def test_unusable_games_are_counted_and_the_rest_are_kept(self):
        text = broadcast_pgn(
            broadcast_game("aaaaaaaa"),
            broadcast_game(None),  # no GameURL: nothing to tell it apart by
            broadcast_game("cccccccc", white="?"),
            broadcast_game("dddddddd", Variant="Chess960"),
            broadcast_game("eeeeeeee", moves="1. e4 e5 2. Ke4"),  # an illegal move
            broadcast_game("ffffffff"),
        )
        with self.assertLogs("chess.pgn", level="ERROR"):
            games, unusable = parse_broadcast_pgn(text)
        self.assertEqual([g.id for g in games], ["aaaaaaaa", "ffffffff"])
        self.assertEqual(unusable, 4)

    def test_empty_text(self):
        self.assertEqual(parse_broadcast_pgn(""), ([], 0))

    def test_the_event_slug_comes_from_the_broadcast_address(self):
        self.assertEqual(self.one(slug="my-open-2026").event_slug, "my-open-2026")
