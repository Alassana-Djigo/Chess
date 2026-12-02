from datetime import date

from django.test import TestCase
from django.urls import reverse

from core.choices import Outcome, Source, TimeCategory
from matches.models import Match
from player.models import Player

LONG_OPENING = "Reti Opening Nimzowitsch Larsen Attack Four Knights Variation With A Very Long Name"


class RecentGamesTableTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.hero = Player.objects.create(name="Nakamura, Hikaru", is_active=True)
        cls.rival = Player.objects.create(name="Carnivoras")
        cls.game = Match.objects.create(
            player_white=cls.hero,
            player_black=cls.rival,
            outcome=Outcome.WHITE_WINS,
            time_category=TimeCategory.BLITZ,
            date=date(2026, 11, 19),
            eco="A06",
            opening=LONG_OPENING,
            source=Source.LICHESS,
            external_id="abcd1234",
            online=True,
        )

    def html(self):
        return self.client.get(reverse("player_detail", args=[self.hero.pk])).content.decode()

    def test_the_game_link_is_the_date_in_the_first_column(self):
        link = reverse("game_detail", args=[self.game.pk])
        self.assertIn(
            f'<td><a href="{link}" title="Ver a partida">19/11/2026</a></td>', self.html()
        )

    def test_the_link_comes_before_the_long_opening_so_it_is_never_pushed_out_of_view(self):
        link = reverse("game_detail", args=[self.game.pk])
        row = next(part for part in self.html().split("<tr") if link in part)
        self.assertLess(row.index(link), row.index(LONG_OPENING))

    def test_the_opening_cell_may_wrap(self):
        self.assertIn('<td class="opening">', self.html())

    def test_the_external_link_stays_in_the_last_column(self):
        self.assertIn("https://lichess.org/abcd1234", self.html())
