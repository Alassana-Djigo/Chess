import os
import time

from django.core.management.base import BaseCommand, CommandError

from providers.broadcast_sync import sync_broadcast_games
from providers.broadcasts import (
    LichessBroadcastClient,
    parse_broadcast_pgn,
    parse_target,
)
from providers.lichess import LichessError

PAUSE = 1.0  # seconds between two broadcasts, to be gentle with Lichess


class Command(BaseCommand):
    help = "Import over-the-board games from Lichess broadcasts (live relays of real tournaments)."

    def add_arguments(self, parser):
        parser.add_argument(
            "target",
            nargs="?",
            help="A Lichess broadcast address, or an 8-character broadcast tournament id.",
        )
        parser.add_argument(
            "--round", action="store_true", help="The bare id given is a round, not a tournament."
        )
        parser.add_argument(
            "--official",
            type=int,
            metavar="N",
            help="Import the latest N official broadcasts instead of a single one.",
        )

    def make_client(self) -> LichessBroadcastClient:
        return LichessBroadcastClient(
            token=os.environ.get("LICHESS_API_TOKEN", ""), notify=self.stdout.write
        )

    def handle(self, *args, **options):
        target, official = options["target"], options["official"]
        if bool(target) == bool(official):
            raise CommandError("Give either a broadcast address/id or --official N, not both.")
        if official is not None and official < 1:
            raise CommandError("--official must be at least 1.")

        client = self.make_client()
        try:
            if official:
                self.import_official(client, official)
            else:
                try:
                    kind, identifier = parse_target(target, is_round=options["round"])
                except ValueError as error:
                    raise CommandError(str(error)) from error
                if kind == "round":
                    text = client.get_round_pgn(identifier)
                else:
                    text = client.get_broadcast_pgn(identifier)
                self.import_text(text, complete=kind == "tournament")
        except LichessError as error:
            raise CommandError(str(error)) from error

    def import_official(self, client, count):
        broadcasts = client.list_official(count)
        if not broadcasts:
            raise CommandError("Lichess listed no official broadcasts.")
        for position, item in enumerate(broadcasts):
            if position:
                time.sleep(PAUSE)
            tour = item.get("tour") or {}
            self.stdout.write(f"{tour.get('name', '?')}:")
            self.import_text(client.get_broadcast_pgn(tour["id"]), complete=True)

    def import_text(self, text, *, complete):
        games, unusable = parse_broadcast_pgn(text)
        if not games:
            self.stdout.write(
                self.style.WARNING(f"  No usable games ({unusable} could not be used).")
            )
            return
        report = sync_broadcast_games(games, complete=complete)
        for tournament in report.tournaments.values():
            self.stdout.write(f"  {tournament.name} ({tournament.get_format_display()}).")
        self.stdout.write(
            self.style.SUCCESS(
                f"  Games: {report.new} new, {report.known} already known, "
                f"{report.skipped + unusable} skipped."
            )
        )
        found, created = len(report.players_found), len(report.players_created)
        self.stdout.write(
            f"  Players: {found} already in the database, {created} created; "
            f"{len(report.by_fide_id)} tied through their FIDE id."
        )
        self.stdout.write(f"  Ratings in the PGN: {report.with_elo} of {len(games)} games.")
        if not report.by_fide_id:
            self.stdout.write(
                self.style.WARNING("  No FIDE ids in this PGN: players were matched by name only.")
            )
