from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Сообщает, что опрос AvaTracker отключён."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Повторять опрос постоянно.")
        parser.add_argument("--interval", type=int, default=300, help="Интервал между опросами, сек.")

    def handle(self, *args, **options):
        self.stdout.write("Опрос AvaTracker отключён. В мониторинге используется AvaPass.")
