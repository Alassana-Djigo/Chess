from django.core.management.base import BaseCommand

from matches.models import Match
from matches.pgn import analyse_pgn

BATCH = 500


class Command(BaseCommand):
    help = "Count the moves of stored games, and whether they ended in checkmate, for the records."

    def handle(self, *args, **options):
        pending = Match.objects.filter(plies__isnull=True).exclude(pgn="")
        total = pending.count()
        counted = unreadable = 0
        batch = []
        for match in pending.only("id", "pgn").iterator(chunk_size=BATCH):
            stats = analyse_pgn(match.pgn)
            if stats is None:
                unreadable += 1
                continue
            match.plies, match.checkmate = stats
            batch.append(match)
            counted += 1
            if len(batch) >= BATCH:
                Match.objects.bulk_update(batch, ["plies", "checkmate"])
                batch = []
        if batch:
            Match.objects.bulk_update(batch, ["plies", "checkmate"])
        summary = f"{counted} game(s) counted, {unreadable} could not be read, of {total} waiting."
        self.stdout.write(self.style.SUCCESS(f"Done: {summary}"))
