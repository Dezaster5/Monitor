import os
import time
from datetime import timedelta

from django.contrib.sessions.models import Session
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

DEFAULT_HISTORY_DAYS = 14
DEFAULT_INCIDENT_DAYS = 90
DEFAULT_BATCH = 2000
AUTO_VACUUM_INCREMENTAL = 2


def env_days(name: str, default: int) -> int:
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


class Command(BaseCommand):
    help = (
        "Удаляет историю мониторинга старше срока хранения. Метрики по паркам и "
        "проверки компонентов удаляются каскадом вместе со снимками. Это единственное "
        "место, где чистится история: поллеры сами ничего не удаляют."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=env_days("HISTORY_RETENTION_DAYS", DEFAULT_HISTORY_DAYS),
            help=(
                "Сколько дней хранить снимки, логи опросов и проверки линий "
                f"(HISTORY_RETENTION_DAYS, по умолчанию {DEFAULT_HISTORY_DAYS})."
            ),
        )
        parser.add_argument(
            "--incident-days",
            type=int,
            default=env_days("INCIDENT_RETENTION_DAYS", DEFAULT_INCIDENT_DAYS),
            help=(
                "Сколько дней хранить закрытые инциденты "
                f"(INCIDENT_RETENTION_DAYS, по умолчанию {DEFAULT_INCIDENT_DAYS})."
            ),
        )
        parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH, help="Размер пачки удаления.")
        parser.add_argument("--dry-run", action="store_true", help="Только показать, сколько будет удалено.")
        parser.add_argument(
            "--vacuum",
            action="store_true",
            help=(
                "Разовый полный VACUUM: сжимает файл и включает incremental auto_vacuum, "
                "после чего место возвращается автоматически. Блокирует базу на время работы."
            ),
        )
        parser.add_argument("--watch", action="store_true", help="Повторять очистку постоянно.")
        parser.add_argument("--interval", type=int, default=3600, help="Интервал между очистками, сек.")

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
        now = timezone.now()
        days = max(1, options["days"])
        incident_days = max(1, options["incident_days"])
        history_cutoff = now - timedelta(days=days)
        incident_cutoff = now - timedelta(days=incident_days)
        dry_run = options["dry_run"]
        batch_size = max(100, options["batch_size"])

        prefix = "[dry-run] " if dry_run else ""
        self.stdout.write(
            f"{prefix}Очистка: история старше {days} дн. (до {history_cutoff:%Y-%m-%d %H:%M}), "
            f"закрытые инциденты старше {incident_days} дн."
        )

        removed = 0
        removed += self.prune_queryset(
            ServiceSnapshot.objects.filter(snapshot_at__lt=history_cutoff).exclude(pk__in=self.protected_snapshots()),
            "снимки",
            batch_size,
            dry_run,
        )
        removed += self.prune_queryset(
            ServicePollLog.objects.filter(started_at__lt=history_cutoff), "логи опросов", batch_size, dry_run
        )
        removed += self.prune_queryset(
            InternetLineProbe.objects.filter(checked_at__lt=history_cutoff), "проверки линий", batch_size, dry_run
        )
        removed += self.prune_queryset(
            ServiceIncident.objects.filter(
                last_seen_at__lt=incident_cutoff,
                status__in=[IncidentStatus.RESOLVED, IncidentStatus.IGNORED],
            ),
            "закрытые инциденты",
            batch_size,
            dry_run,
        )
        removed += self.prune_queryset(
            Session.objects.filter(expire_date__lt=now), "истёкшие сессии входа", batch_size, dry_run
        )

        self.stdout.write(f"{prefix}Итого записей: {removed:,}".replace(",", " "))

        if dry_run:
            return
        if options["vacuum"]:
            self.full_vacuum()
        elif removed:
            self.reclaim_free_pages()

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

    def reclaim_free_pages(self):
        # Deleted rows only mark pages free; without this the file never
        # shrinks. Works once the database is in incremental auto_vacuum mode,
        # which the one-off --vacuum run switches on.
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA auto_vacuum")
            if cursor.fetchone()[0] != AUTO_VACUUM_INCREMENTAL:
                return
            cursor.execute("PRAGMA freelist_count")
            free_pages = cursor.fetchone()[0]
            cursor.execute("PRAGMA incremental_vacuum")
            cursor.fetchall()
        self.stdout.write(f"  возвращено страниц файла: {free_pages:,}".replace(",", " "))

    def full_vacuum(self):
        self.stdout.write("VACUUM (база заблокирована на время работы)...")
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA auto_vacuum = INCREMENTAL")
            cursor.execute("VACUUM")
            cursor.execute("PRAGMA auto_vacuum")
            mode = cursor.fetchone()[0]
        self.stdout.write(f"VACUUM завершён, auto_vacuum={mode}")
