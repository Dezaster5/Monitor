from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .external_services import (
    access_control_failure_reason,
    build_access_control_payload,
    build_bigdata_payload,
    build_bitrix_reviews_payload,
    build_kso_payload,
    build_mobile_app_payload,
    build_mobile_kassa_payload,
    build_nps_payload,
    build_smsc_payload,
    bigdata_cash_register_url,
    bigdata_order_url,
    bigdata_read_order_url,
    mobile_analytics_url,
    probe_http,
    smsc_uz_send_url,
)
from .internet_lines import build_internet_lines_payload
from .models import (
    InternetLine,
    InternetLineProbe,
    InternetLineState,
    MonitoredService,
    PollStatus,
    ServicePollLog,
    ServiceSnapshot,
    ServiceType,
    Status,
)


class InternetLinesPayloadTests(TestCase):
    def setUp(self):
        self.checked_at = timezone.now()
        self.primary = self.create_line("test-primary", "Primary", 10)
        self.backup = self.create_line("test-backup", "Backup", 11)

    def create_line(self, code, provider, sort_order):
        return InternetLine.objects.create(
            code=code,
            location_code="test-office",
            location_name="Test Office",
            provider=provider,
            host=f"192.0.2.{sort_order}",
            sort_order=sort_order,
        )

    def set_state(self, line, is_online):
        line.last_state = InternetLineState.ONLINE if is_online else InternetLineState.OFFLINE
        line.last_checked_at = self.checked_at
        line.last_success_at = self.checked_at if is_online else None
        line.last_latency_ms = 10 if is_online else None
        line.last_packet_loss_percent = 0 if is_online else 100
        line.last_error = "" if is_online else "timeout"
        line.save()
        InternetLineProbe.objects.create(
            line=line,
            checked_at=self.checked_at,
            is_online=is_online,
            latency_ms=10 if is_online else None,
            packet_loss_percent=0 if is_online else 100,
            error_message=line.last_error,
        )

    def test_redundant_line_failure_is_warning(self):
        self.set_state(self.primary, True)
        self.set_state(self.backup, False)

        payload = build_internet_lines_payload([self.primary, self.backup], self.checked_at)

        self.assertEqual(payload["status"], Status.WARNING)
        self.assertEqual(payload["summary"]["online_lines"], 1)
        self.assertEqual(payload["summary"]["online_percent"], 50.0)
        self.assertEqual(payload["locations"][0]["status"], Status.WARNING)

    def test_all_location_lines_offline_is_down(self):
        self.set_state(self.primary, False)
        self.set_state(self.backup, False)

        payload = build_internet_lines_payload([self.primary, self.backup], self.checked_at)

        self.assertEqual(payload["status"], Status.DOWN)
        self.assertEqual(payload["summary"]["online_lines"], 0)
        self.assertEqual(payload["locations"][0]["status"], Status.DOWN)


class BitrixReviewsPayloadTests(TestCase):
    def test_reviews_are_split_by_source_and_park_without_raw_text(self):
        today = timezone.localdate()
        period = [today - timedelta(days=index) for index in reversed(range(7))]
        service = SimpleNamespace(config={
            "rating_field": "UF_CRM_1764681576366",
            "review_date_field": "UF_CRM_1764681627030",
            "organization_field": "UF_CRM_1764682170302",
            "negative_rating_max": 3,
            "new_stage": "C14:NEW",
        })
        reviews = [
            {
                "STAGE_ID": "C14:NEW",
                "UF_CRM_1764681576366": "2",
                "UF_CRM_1764681627030": today.isoformat(),
                "UF_CRM_1764682170302": "70000001067380312",
                "COMMENTS": "must not be persisted",
            },
            {
                "STAGE_ID": "C14:WON",
                "UF_CRM_1764681576366": "5",
                "UF_CRM_1764681627030": today.isoformat(),
                "UF_CRM_1764682170302": "46605966532",
                "COMMENTS": "must not be persisted",
            },
        ]

        payload = build_bitrix_reviews_payload(reviews, service, period, timezone.now())

        self.assertEqual(payload["today"], 2)
        self.assertEqual(payload["summary"]["sources"], {"2gis": 1, "yandex": 1})
        self.assertEqual(payload["summary"]["parks"]["Almaty Rock World"]["negative"], 1)
        self.assertNotIn("COMMENTS", str(payload))


class ExternalBusinessPayloadTests(TestCase):
    def setUp(self):
        self.checked_at = timezone.now()
        self.period = [
            timezone.localdate(self.checked_at) - timedelta(days=index)
            for index in reversed(range(7))
        ]

    def test_bigdata_uses_real_order_counts_and_freshness(self):
        payload = build_bigdata_payload(
            self.period,
            [1, 2, 3, 4, 5, 6, 7],
            self.checked_at - timedelta(minutes=5),
            180,
            self.checked_at,
            48,
        )

        self.assertEqual(payload["status"], Status.WORKING)
        self.assertEqual(payload["today"], 7)
        self.assertEqual(payload["week"], 28)
        self.assertEqual(payload["summary"]["data_lag_seconds"], 300)

    def test_mobile_app_combines_analytics_and_fiscalization_without_pii(self):
        today_stamp = self.checked_at.isoformat()
        orders = [
            {
                "status": 2,
                "fact_sum": "1200.50",
                "c_created": today_stamp,
                "guest_phone": "+77000000000",
            },
            {"status": 2, "fact_sum": "799.50", "c_created": today_stamp},
            {"status": 1, "fact_sum": "500", "c_created": today_stamp},
        ]
        payload = build_mobile_app_payload(
            orders,
            self.period,
            {
                "active_parks": 8,
                "active_achievements": 12,
                "completed_today": 3,
                "completed_week": 19,
                "claimed_today": 2,
                "claimed_week": 10,
            },
            self.checked_at,
            {},
        )

        # status=1 orders are real receipts too, so all three count and nothing warns.
        self.assertEqual(payload["status"], Status.WORKING)
        self.assertEqual(payload["today"], 3)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["summary"]["fiscalization"]["amount_today"]["KZT"], 2500)
        self.assertNotIn("guest_phone", str(payload))
        self.assertNotIn("+77000000000", str(payload))

    def test_mobile_app_keeps_som_amounts_out_of_the_tenge_total(self):
        stamp = timezone.localtime(self.checked_at).isoformat()
        orders = [
            {"park": 5, "status": 1, "fact_sum": "1000", "c_created": stamp},
            {"park": 5000013, "status": 1, "fact_sum": "250000", "c_created": stamp},
        ]

        payload = build_mobile_app_payload(
            orders,
            self.period,
            {},
            self.checked_at,
            {},
            park_names={5: "Almaty Rock World", 5000013: "Tashkent Rock World"},
        )

        fiscalization = payload["summary"]["fiscalization"]
        self.assertEqual(payload["today"], 2)
        self.assertEqual(fiscalization["amount_today"], {"KZT": 1000, "UZS": 250000})
        self.assertEqual(payload["stats"][0], {"label": "сумма KZ, ₸", "value": "1 000", "tone": "ok"})
        self.assertEqual(payload["stats"][1], {"label": "сумма UZ, сум", "value": "250 000"})

    def test_mobile_kassa_combines_payment_health_and_filtered_orders_without_pii(self):
        today_stamp = self.checked_at.isoformat()
        payload = build_mobile_kassa_payload(
            [
                {
                    "status": 2,
                    "fact_sum": "1200.50",
                    "c_created": today_stamp,
                    "guest_phone": "+77000000000",
                },
                {"status": 1, "fact_sum": "500", "c_created": today_stamp},
            ],
            self.period,
            [{"id": 5, "name": "Almaty Rock World"}],
            {"id": 5000266, "park": 5, "name": "Мобильная касса ИП Абзал"},
            5000266,
            self.checked_at,
            {},
        )

        self.assertEqual(payload["status"], Status.WARNING)
        self.assertEqual(payload["today"], 1)
        self.assertEqual(payload["summary"]["fiscalization"]["amount_today"], 1200.5)
        self.assertEqual(payload["summary"]["park"]["name"], "Almaty Rock World")
        self.assertNotIn("guest_phone", str(payload))
        self.assertNotIn("ИП Абзал", str(payload))

    def test_nps_is_split_by_park_as_sent_and_responded_pairs(self):
        park_metrics = {
            "Almaty Rock World": [
                {
                    "date": day.isoformat(),
                    "sent": index + 10,
                    "responded": index + 2,
                    "failed": 0,
                    "response_rate": 20,
                }
                for index, day in enumerate(self.period)
            ],
        }

        payload = build_nps_payload(park_metrics, self.period, self.checked_at)

        self.assertEqual(payload["type"], "park-table")
        self.assertEqual(payload["unit"], "пришло/ответили")
        self.assertEqual(payload["rows"][0]["values"][-1], [16, 8])
        self.assertEqual(payload["summary"]["today"], {"sent": 16, "responded": 8, "failed": 0})
        self.assertNotIn("phone_number", str(payload))

    def test_nps_lists_tashkent_as_ninth_park(self):
        payload = build_nps_payload({}, self.period, self.checked_at)

        parks = [row["park"] for row in payload["rows"]]
        self.assertEqual(len(parks), 9)
        self.assertEqual(parks[-1], "Tashkent Rock World")

    def test_kso_counts_every_order_and_lists_only_parks_with_kiosks(self):
        stamp = timezone.localtime(self.checked_at).isoformat()
        orders = [
            {"park": 5, "status": 1, "c_created": stamp},
            {"park": 5, "status": 2, "c_created": stamp},
            {"park": 5000013, "status": 1, "c_created": stamp},
        ]
        park_names = {5: "Almaty Rock World", 5000013: "Tashkent Rock World"}

        payload = build_kso_payload(orders, park_names, self.period, self.checked_at)

        self.assertEqual([row["park"] for row in payload["rows"]], ["Almaty Rock World", "Tashkent Rock World"])
        self.assertEqual(payload["today"], 3)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["status"], Status.WORKING)

    def test_smsc_warns_on_low_balance_and_records_read_only_probe(self):
        payload = build_smsc_payload(
            4500.6,
            "KZT",
            120,
            180,
            {},
            self.checked_at,
            5000,
        )

        self.assertEqual(payload["status"], Status.WARNING)
        self.assertEqual(payload["today"], 2)
        self.assertEqual(payload["stats"][0], {"label": "баланс KZ, KZT", "value": "4 501", "tone": "warn"})
        self.assertEqual(payload["summary"]["kz"]["balance"], 4501)
        self.assertFalse(payload["summary"]["uz"]["sms_sent"])
        self.assertEqual(payload["summary"]["uz"]["probe_method"], "GET")

    def test_integration_urls_accept_base_and_full_endpoint(self):
        self.assertEqual(
            bigdata_order_url("https://api.avatariya.com"),
            "https://api.avatariya.com/api/v1/order/",
        )
        self.assertEqual(
            bigdata_order_url("https://api.avatariya.com/api/v1/order/read/"),
            "https://api.avatariya.com/api/v1/order/read/",
        )
        self.assertEqual(
            bigdata_read_order_url("https://api.avatariya.com"),
            "https://api.avatariya.com/api/v1/order/read/",
        )
        self.assertEqual(
            bigdata_read_order_url("https://api.avatariya.com/api/v1/order/"),
            "https://api.avatariya.com/api/v1/order/read/",
        )
        self.assertEqual(
            bigdata_cash_register_url("https://api.avatariya.com", 5000266),
            "https://api.avatariya.com/api/v1/cash_register/5000266/",
        )
        self.assertEqual(
            mobile_analytics_url("https://app.avatariya.com/api/achievements/analytics/"),
            "https://app.avatariya.com/api/achievements/analytics/",
        )
        self.assertEqual(
            smsc_uz_send_url("https://send.smsxabar.uz/broker-api"),
            "https://send.smsxabar.uz/broker-api/send",
        )

    @patch("monitoring.external_services.urlopen")
    def test_uz_health_probe_never_posts_sms(self, mocked_urlopen):
        captured = {}

        def reject_get(request, timeout):
            captured["method"] = request.get_method()
            captured["body"] = request.data
            raise HTTPError(request.full_url, 405, "Method Not Allowed", None, None)

        mocked_urlopen.side_effect = reject_get

        status, _ = probe_http(
            "https://send.smsxabar.uz/broker-api/send",
            basic_auth=("login", "password"),
        )

        self.assertEqual(status, 405)
        self.assertEqual(captured, {"method": "GET", "body": None})


class HistoryPruningTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def create_service(self, service_id):
        return MonitoredService.objects.create(
            service_id=service_id,
            name=service_id,
            endpoint_slug=service_id,
            service_type=ServiceType.APP,
        )

    def create_snapshot(self, service, days_ago):
        stamp = self.now - timedelta(days=days_ago)
        return ServiceSnapshot.objects.create(
            service=service,
            business_date=stamp.date(),
            snapshot_at=stamp,
            status=Status.WORKING,
        )

    def test_prunes_old_history_but_keeps_each_services_newest_snapshot(self):
        active = self.create_service("active")
        silent = self.create_service("silent")
        self.create_snapshot(active, 20)
        recent_snapshot = self.create_snapshot(active, 1)
        # A service that stopped being polled keeps its last known state.
        silent_snapshot = self.create_snapshot(silent, 40)
        ServicePollLog.objects.create(
            service=active, status=PollStatus.SUCCESS, started_at=self.now - timedelta(days=20)
        )
        recent_log = ServicePollLog.objects.create(
            service=active, status=PollStatus.SUCCESS, started_at=self.now - timedelta(days=1)
        )
        line = InternetLine.objects.create(
            code="probe-line", location_code="office", location_name="Office", provider="ISP", host="192.0.2.1"
        )
        InternetLineProbe.objects.create(line=line, checked_at=self.now - timedelta(days=15), is_online=True)
        recent_probe = InternetLineProbe.objects.create(
            line=line, checked_at=self.now - timedelta(hours=1), is_online=True
        )

        call_command("prune_monitoring_history", days=14, incident_days=90, stdout=StringIO())

        self.assertEqual(
            set(ServiceSnapshot.objects.values_list("pk", flat=True)),
            {recent_snapshot.pk, silent_snapshot.pk},
        )
        self.assertEqual(list(ServicePollLog.objects.values_list("pk", flat=True)), [recent_log.pk])
        self.assertEqual(list(InternetLineProbe.objects.values_list("pk", flat=True)), [recent_probe.pk])


class AccessControlPayloadTests(TestCase):
    def setUp(self):
        self.checked_at = timezone.now()
        self.period = [
            timezone.localdate(self.checked_at) - timedelta(days=index)
            for index in reversed(range(7))
        ]

    def test_unreachable_park_shows_a_short_reason_and_no_fake_zeros(self):
        today = self.period[-1].isoformat()
        results = [
            {
                "park": "Almaty Ice World", "url": "http://a:8000", "ok": True,
                "reason": "", "latency_ms": 5, "days": {today: [97, 35]},
            },
            {
                "park": "Karaganda Rock World", "url": "http://b:8000", "ok": False,
                "reason": "Таймаут /health/ (8 с)", "latency_ms": None, "days": {},
            },
        ]

        payload = build_access_control_payload(results, self.period, self.checked_at)

        self.assertEqual(payload["status"], Status.WARNING)
        self.assertEqual(payload["today"], {"in": 97, "out": 35})
        self.assertEqual(payload["errors"], 1)
        karaganda = payload["rows"][1]
        self.assertEqual(karaganda["values"][-1], [None, None])
        self.assertEqual(karaganda["states"][6], "down")
        self.assertIn(
            "Karaganda Rock World: Таймаут /health/ (8 с)",
            [issue["text"] for issue in payload["issues"]],
        )

    def test_failure_reasons_are_short_and_specific(self):
        self.assertEqual(
            access_control_failure_reason(TimeoutError("timed out"), "/health/", 8),
            "Таймаут /health/ (8 с)",
        )
        self.assertEqual(
            access_control_failure_reason(URLError(ConnectionRefusedError(111, "refused")), "/health/", 8),
            "Не достучаться до /health/: порт закрыт",
        )
        self.assertEqual(
            access_control_failure_reason(URLError(OSError(113, "No route to host")), "/health/", 8),
            "Не достучаться до /health/: нет маршрута до сервера",
        )
        self.assertEqual(
            access_control_failure_reason(HTTPError("http://x", 404, "Not Found", {}, None), "/stats/passes/", 8),
            "/stats/passes/ ответил HTTP 404",
        )


class DashboardAuthTests(TestCase):
    def setUp(self):
        cache.clear()  # throttle counters live in the cache
        self.api = APIClient(enforce_csrf_checks=True)
        get_user_model().objects.create_user("tv", password="correct-horse-battery")

    def login(self, password):
        self.api.get("/api/v1/auth/session/")
        token = self.api.cookies["csrftoken"].value
        return self.api.post(
            "/api/v1/auth/login/",
            {"username": "tv", "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=token,
        )

    def test_dashboard_requires_login_but_health_stays_open(self):
        self.assertEqual(self.api.get("/api/v1/monitoring/dashboard/").status_code, 403)
        self.assertEqual(self.api.get("/api/v1/monitoring/services/").status_code, 403)
        self.assertEqual(self.api.get("/api/v1/health/").status_code, 200)

    def test_only_the_right_password_opens_the_dashboard(self):
        self.assertEqual(self.login("wrong-password").status_code, 400)
        self.assertEqual(self.api.get("/api/v1/monitoring/dashboard/").status_code, 403)

        self.assertEqual(self.login("correct-horse-battery").status_code, 200)
        self.assertEqual(self.api.get("/api/v1/monitoring/dashboard/").status_code, 200)

    def test_login_without_csrf_token_is_rejected(self):
        response = self.api.post(
            "/api/v1/auth/login/",
            {"username": "tv", "password": "correct-horse-battery"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
