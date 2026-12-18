from datetime import date

from django.test import TestCase
from django.urls import reverse

from core.choices import Outcome, Source, TimeCategory
from matches.models import Match
from player.models import Player


class LichessLinksOnlyForOnlineGamesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Player.objects.create(name="Carlsen, Magnus", is_active=True)
        cls.b = Player.objects.create(name="Nakamura, Hikaru", is_active=True)

    def game(self, *, online):
        return Match.objects.create(
            player_white=self.a,
            player_black=self.b,
            outcome=Outcome.DRAW,
            time_category=TimeCategory.CLASSICAL,
            date=date(2026, 4, 1),
            source=Source.LICHESS,
            external_id="abcd1234",
            online=online,
        )

    def pages(self, match):
        return {
            "player": self.client.get(reverse("player_detail", args=[self.a.pk])),
            "game": self.client.get(reverse("game_detail", args=[match.pk])),
            "versus": self.client.get(reverse("versus", args=[self.a.pk, self.b.pk])),
        }

    def test_online_games_keep_their_link_on_every_page(self):
        for name, response in self.pages(self.game(online=True)).items():
            with self.subTest(page=name):
                self.assertContains(response, "https://lichess.org/abcd1234")

    def test_over_the_board_games_have_no_link(self):
        for name, response in self.pages(self.game(online=False)).items():
            with self.subTest(page=name):
                self.assertNotContains(response, "lichess.org/abcd1234")
