import os
import time
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.db import close_old_connections, connection
from django.utils import timezone

from monitoring.models import (
    IncidentStatus,
    InternetLineProbe,
    MonitoredService,
    ServiceIncident,
    ServicePollLog,
    ServiceSnapshot,
)

DEFAULT_DAYS = 90
DEFAULT_BATCH = 2000


class Command(BaseCommand):
    help = (
        "Удаляет историю мониторинга старше указанного срока. "
        "Метрики по паркам и проверки компонентов удаляются каскадом вместе со снимками."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=int(os.environ.get("HISTORY_RETENTION_DAYS", DEFAULT_DAYS)),
            help=f"Сколько дней истории оставить (по умолчанию {DEFAULT_DAYS}).",
        )
        parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH, help="Размер пачки удаления.")
        parser.add_argument("--dry-run", action="store_true", help="Только показать, сколько будет удалено.")
        parser.add_argument("--vacuum", action="store_true", help="Выполнить VACUUM после очистки.")
        parser.add_argument("--watch", action="store_true", help="Повторять очистку постоянно.")
        parser.add_argument("--interval", type=int, default=86400, help="Интервал между очистками, сек.")

    def handle(self, *args, **options):
        interval = max(300, options["interval"])

        while True:
            started = time.monotonic()
            close_old_connections()
            self.prune(options)
            close_old_connections()

            if not options["watch"]:
                return

            elapsed = time.monotonic() - started
            time.sleep(max(1, interval - elapsed))

    def prune(self, options):
        days = max(1, options["days"])
        cutoff = timezone.now() - timedelta(days=days)
        dry_run = options["dry_run"]
        batch_size = max(100, options["batch_size"])

        prefix = "[dry-run] " if dry_run else ""
        self.stdout.write(f"{prefix}Очистка истории старше {days} дн. (до {cutoff:%Y-%m-%d %H:%M})")

        removed = 0
        removed += self.prune_queryset(
            ServiceSnapshot.objects.filter(snapshot_at__lt=cutoff).exclude(pk__in=self.protected_snapshots()),
            "снимки",
            batch_size,
            dry_run,
        )
        removed += self.prune_queryset(
            ServicePollLog.objects.filter(started_at__lt=cutoff), "логи опросов", batch_size, dry_run
        )
        removed += self.prune_queryset(
            InternetLineProbe.objects.filter(checked_at__lt=cutoff), "проверки линий", batch_size, dry_run
        )
        removed += self.prune_queryset(
            ServiceIncident.objects.filter(
                last_seen_at__lt=cutoff,
                status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED],
            ),
            "закрытые инциденты",
            batch_size,
            dry_run,
        )

        self.stdout.write(f"{prefix}Итого записей: {removed:,}".replace(",", " "))

        if options["vacuum"] and not dry_run and removed:
            self.stdout.write("VACUUM...")
            with connection.cursor() as cursor:
                cursor.execute("VACUUM")
            self.stdout.write("VACUUM завершён")

    def protected_snapshots(self) -> list[int]:
        """Newest snapshot of every service, kept regardless of age.

        The dashboard renders whatever the last snapshot says, so dropping it
        for a service that stopped being polled would make the service vanish
        from the screen instead of showing its last known state.
        """
        keep = []
        for service_id in MonitoredService.objects.values_list("id", flat=True):
            newest = (
                ServiceSnapshot.objects
                .filter(service_id=service_id)
                .order_by("-snapshot_at")
                .values_list("pk", flat=True)
                .first()
            )
            if newest:
                keep.append(newest)
        return keep

    def prune_queryset(self, queryset, label, batch_size, dry_run) -> int:
        pending = queryset.count()
        if not pending:
            self.stdout.write(f"  {label}: нечего удалять")
            return 0

        if dry_run:
            self.stdout.write(f"  {label}: {pending:,}".replace(",", " "))
            return pending

        model = queryset.model
        removed = 0
        # Delete in batches so a single statement never holds the write lock
        # long enough to starve the pollers sharing this SQLite file.
        while True:
            batch = list(queryset.values_list("pk", flat=True)[:batch_size])
            if not batch:
                break
            model.objects.filter(pk__in=batch).delete()
            removed += len(batch)
            close_old_connections()

        self.stdout.write(f"  {label}: удалено {removed:,}".replace(",", " "))
        return removed
