import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from monitoring.internet_lines import poll_internet_lines


class Command(BaseCommand):
    help = "Проверяет интернет-линии по ICMP и сохраняет историю доступности."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Повторять проверку постоянно.")
        parser.add_argument("--interval", type=int, default=60, help="Интервал между проверками, сек.")

    def handle(self, *args, **options):
        interval = max(10, options["interval"])
        while True:
            started = time.monotonic()
            close_old_connections()
            payload = poll_internet_lines()
            summary = payload["summary"]
            self.stdout.write(
                f"{payload['updated']} · {payload['status']} · "
                f"{summary['online_lines']}/{summary['total_lines']} линий · "
                f"{summary['online_percent']:.2f}% сейчас"
            )
            close_old_connections()

            if not options["watch"]:
                return

            elapsed = time.monotonic() - started
            time.sleep(max(1, interval - elapsed))
