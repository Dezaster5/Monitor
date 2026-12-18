from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from .external_services import (
    AVAPASS_HEALTH_URL,
    AVAPASS_STATS_URL,
    ExternalPollError,
    disable_removed_services,
    poll_avapass,
)
from .models import MonitoredService, ServicePollLog, ServiceType, Status
from .repository import get_service_by_endpoint


class AvaPassTests(TestCase):
    def sample_stats(self):
        return {
            "generatedAt": timezone.now().isoformat(),
            "kids": {
                "total": 794, "active": 794, "registeredToday": 0, "registeredYesterday": 43,
                "under120": 132, "over120": 662, "heightUnknown": 0, "withParent": 429,
                "withoutParent": 365, "syncedWithBigData": 783, "notSyncedWithBigData": 11,
                "internal_field": "private-test-value",
            },
            "avapasses": {"active": 792, "revoked": 30},
            "shift": {"employeesOnShift": 2, "forgottenOpenShifts": 0},
        }

    @patch.dict("os.environ", {"AVAPASS_API_TOKEN": "test-token"})
    @patch("monitoring.external_services.request_json")
    def test_counts_ignore_print_queue(self, request_json):
        stats = self.sample_stats()
        stats["printQueue"] = {"pending": 23, "failed": 2, "oldestPendingSeconds": 2147498}
        request_json.side_effect = [({"status": "ok"}, 200), (stats, 200)]

        payload = poll_avapass()

        self.assertEqual(payload["status"], Status.WORKING)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual((payload["today"], payload["secondaryValue"], payload["week"]), (0, 43, None))
        self.assertEqual([x["label"] for x in payload["checks"]], ["Health-check", "Смены прошлых дней"])
        self.assertNotIn("printQueue", payload["summary"])
        self.assertEqual([x["value"] for x in payload["stats"]], ["792", "2", "11"])
        self.assertNotIn("private-test-value", str(ServicePollLog.objects.get().response_payload))
        self.assertNotIn("test-token", str(ServicePollLog.objects.get().request_payload))
        self.assertEqual(get_service_by_endpoint("avapass")["totals"]["registered_yesterday"], 43)
        self.assertEqual(request_json.call_args_list[0].args, (AVAPASS_HEALTH_URL,))
        self.assertNotIn("bearer_token", request_json.call_args_list[0].kwargs)
        self.assertEqual(request_json.call_args_list[1].args, (AVAPASS_STATS_URL,))
        self.assertEqual(request_json.call_args_list[1].kwargs["bearer_token"], "test-token")
        self.assertFalse(request_json.call_args_list[1].kwargs["allow_redirects"])

    @patch.dict("os.environ", {"AVAPASS_API_TOKEN": ""})
    @patch("monitoring.external_services.request_json", return_value=({"status": "ok"}, 200))
    def test_health_works_without_token(self, request_json):
        payload = poll_avapass()

        request_json.assert_called_once()
        self.assertEqual(payload["status"], Status.NO_DATA)
        self.assertIsNone(payload["today"])
        self.assertEqual(payload["checks"][0]["state"], "ok")
        self.assertEqual(payload["checks"][1]["value"], "Нет токена")

    @patch.dict("os.environ", {"AVAPASS_API_TOKEN": "test-token"})
    @patch("monitoring.external_services.request_json")
    def test_bad_or_stale_stats_are_warnings(self, request_json):
        stale = self.sample_stats()
        stale["generatedAt"] = (timezone.now() - timedelta(hours=1)).isoformat()
        for stats, expected_count in (({}, None), (stale, 0)):
            with self.subTest(expected_count=expected_count):
                request_json.side_effect = [({"status": "ok"}, 200), (stats, 200)]
                payload = poll_avapass()
                self.assertEqual(payload["status"], Status.WARNING)
                self.assertEqual(payload["today"], expected_count)

    @patch("monitoring.external_services.request_json")
    def test_failed_health_does_not_request_stats(self, request_json):
        request_json.side_effect = ExternalPollError("Timeout", code="EXTERNAL_TIMEOUT")

        payload = poll_avapass()

        request_json.assert_called_once()
        self.assertEqual(payload["status"], Status.DOWN)
        self.assertEqual(payload["checks"][0]["value"], "Таймаут")

    def test_avatracker_is_disabled_without_deleting_its_record(self):
        tracker = MonitoredService.objects.create(
            service_id="avatracker", name="AvaTracker", endpoint_slug="avatracker", service_type=ServiceType.APP,
        )

        disable_removed_services()

        tracker.refresh_from_db()
        self.assertFalse(tracker.is_active)
        self.assertIsNone(get_service_by_endpoint("avatracker"))
