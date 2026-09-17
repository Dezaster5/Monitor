import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from monitoring.avatracker import poll_avatracker


class Command(BaseCommand):
    help = "Получает агрегированные отметки из AvaTracker API и сохраняет историю."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Повторять опрос постоянно.")
        parser.add_argument("--interval", type=int, default=300, help="Интервал между опросами, сек.")

    def handle(self, *args, **options):
        interval = max(60, options["interval"])
        while True:
            started = time.monotonic()
            close_old_connections()
            payload = poll_avatracker()
            summary = payload.get("summary", {})
            self.stdout.write(
                f"{payload['updated']} · {payload['status']} · "
                f"{summary.get('marks_today', 0)} отметок · "
                f"{summary.get('staff_active_today', 0)}/{summary.get('staff_total', 0)} сотрудников"
            )
            close_old_connections()
            if not options["watch"]:
                return
            time.sleep(max(1, interval - (time.monotonic() - started)))
