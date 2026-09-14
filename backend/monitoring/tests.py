from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError

from django.test import TestCase
from django.utils import timezone

from .external_services import (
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
from .models import InternetLine, InternetLineProbe, InternetLineState, Status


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

        self.assertEqual(payload["status"], Status.WARNING)
        self.assertEqual(payload["today"], 2)
        self.assertEqual(payload["summary"]["fiscalization"]["amount_today"], 2000)
        self.assertNotIn("guest_phone", str(payload))
        self.assertNotIn("+77000000000", str(payload))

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
        self.assertEqual(payload["stats"][0]["value"], "4 501 KZT")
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
