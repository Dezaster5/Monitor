import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from monitoring.external_services import poll_all_external_services


class Command(BaseCommand):
    help = (
        "Опрашивает AvaPass, Restaurant QR, KSO, СКУД, NPS, отзывы Bitrix24, "
        "BigData, мобильное приложение, мобильную кассу и SMSC."
    )

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Повторять опрос постоянно.")
        parser.add_argument("--interval", type=int, default=300, help="Интервал между опросами, сек.")

    def handle(self, *args, **options):
        interval = max(60, options["interval"])
        while True:
            started = time.monotonic()
            close_old_connections()
            for payload in poll_all_external_services():
                self.stdout.write(
                    f"{payload['updated']} · {payload['name']} · {payload['status']} · {payload.get('today', 0)}"
                )
            close_old_connections()
            if not options["watch"]:
                return
            time.sleep(max(1, interval - (time.monotonic() - started)))
