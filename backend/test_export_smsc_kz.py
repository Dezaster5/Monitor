import csv
from datetime import date, datetime
import tempfile
from pathlib import Path
import socket
import ssl
import unittest
from unittest.mock import MagicMock, patch
from urllib.error import URLError

from export_smsc_kz import (
    DETAIL_FIELDS, ExportError, KZ_TZ, fetch_history, normalize, request_page, summarize, write_csv,
)


START = date(2026, 9, 23)
END = date(2026, 10, 22)


def message(int_id=100, phone="70000000000", status=1, parts=1, **overrides):
    return {
        "int_id": str(int_id), "id": int_id, "phone": phone,
        "send_timestamp": int(datetime(2026, 10, 21, 23, 30, tzinfo=KZ_TZ).timestamp()),
        "status": status, "status_name": "delivered", "sms_cnt": parts,
        "err": 0, "format": 0, "message": "private SMS text",
        **overrides,
    }


class SMSCExportTests(unittest.TestCase):
    def test_pagination_deduplicates_and_keeps_other_recipient_of_same_id(self):
        pages = [
            [message(103), message(102, "70000000001")],
            [message(102), message(101)],
            [message(100, "70000000001")],
        ]
        cursors = []
        now = [0]

        def fetch(login, password, start, end, cursor):
            cursors.append(cursor)
            return pages.pop(0)

        def wait(seconds):
            self.assertLessEqual(seconds, 30)
            now[0] += seconds

        with patch("export_smsc_kz.PAGE_SIZE", 2):
            rows = fetch_history("x", "y", START, END, fetch=fetch,
                                 wait=wait, clock=lambda: now[0], progress=lambda _: None)
        self.assertEqual(cursors, [None, 102, 101])
        self.assertEqual(len(rows), 5)
        self.assertEqual(now[0], 242)

    def test_stuck_pagination_fails_instead_of_returning_partial_data(self):
        with patch("export_smsc_kz.PAGE_SIZE", 1), patch("export_smsc_kz.REQUEST_INTERVAL", 0):
            with self.assertRaisesRegex(ExportError, "did not advance"):
                fetch_history("x", "y", START, END, fetch=lambda *args: [message()],
                              clock=lambda: 0, wait=lambda _: None,
                              progress=lambda _: None)

    def test_summary_counts_messages_separately_from_parts_and_zero_days(self):
        rows = [normalize(message(1, parts=3), START, END),
                normalize(message(2, status=20), START, END),
                normalize(message(3, status=0), START, END),
                normalize(message(4, status=99), START, END)]
        recipients, daily = summarize(rows, START, END)
        self.assertEqual(len(daily), 30)
        self.assertEqual(daily[0]["messages"], 0)
        group = recipients[0]
        self.assertEqual(group["messages"], 4)
        self.assertEqual(group["sms_parts"], 6)
        self.assertEqual([group[k] for k in ("delivered", "failed", "pending", "other")], [1, 1, 1, 1])

    def test_timezone_boundaries_and_non_sms_channels(self):
        midnight = int(datetime(2026, 9, 23, tzinfo=KZ_TZ).timestamp())
        self.assertIsNone(normalize(message(send_timestamp=midnight-1), START, END))
        self.assertTrue(normalize(message(send_timestamp=midnight), START, END)["sent_at"].endswith("+05:00"))
        self.assertIsNone(normalize(message(format=9), START, END))

    def test_export_drops_text_and_escapes_spreadsheet_formulas(self):
        row = normalize(message(status_name="=1+1"), START, END)
        self.assertNotIn("message", row)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "messages.csv"
            write_csv(path, DETAIL_FIELDS, [row])
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
            with path.open(encoding="utf-8-sig", newline="") as source:
                exported = list(csv.DictReader(source, delimiter=";"))[0]
            self.assertEqual(exported["status"], "'=1+1")
            self.assertNotIn("private SMS text", path.read_text(encoding="utf-8-sig"))

    def test_requests_only_read_history_and_handles_empty_and_rate_limited_responses(self):
        from urllib.parse import parse_qs

        opener = MagicMock()
        with patch("export_smsc_kz.build_opener", return_value=opener):
            with patch("export_smsc_kz.json.load", return_value={"error_code": 3}):
                self.assertEqual(request_page("login", "secret", START, END, 123), [])
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://smsc.kz/sys/get.php")
            self.assertEqual(request.method, "POST")
            params = parse_qs(request.data.decode())
            self.assertEqual(params["get_messages"], ["1"])
            self.assertEqual(params["prev_id"], ["123"])
            self.assertEqual(params["start"], ["22.09.2026"])
            self.assertEqual(params["end"], ["23.10.2026"])
            with patch("export_smsc_kz.json.load", return_value={"error_code": 9, "error": "secret"}):
                with self.assertRaisesRegex(ExportError, "rate limit") as error:
                    request_page("login", "secret", START, END, None)
                self.assertNotIn("secret", str(error.exception))

    def test_certificate_failures_explain_how_to_use_standard_windows_python(self):
        failure = ssl.SSLCertVerificationError(1, "self-signed certificate in certificate chain")
        for error in (failure, URLError(failure)):
            with self.subTest(error_type=type(error).__name__):
                opener = MagicMock()
                opener.open.side_effect = error
                with patch("export_smsc_kz.build_opener", return_value=opener):
                    with self.assertRaisesRegex(ExportError, "py -3 backend/export_smsc_kz.py"):
                        request_page("login", "secret", START, END, None)

    def test_network_failures_have_distinct_diagnostics_without_raw_error_details(self):
        for error, diagnostic in (
            (URLError(socket.gaierror(-2, "secret")), "DNS lookup failed"),
            (TimeoutError("secret"), "connection timed out"),
            (URLError(ConnectionRefusedError("secret")), "ConnectionRefusedError"),
        ):
            with self.subTest(diagnostic=diagnostic):
                opener = MagicMock()
                opener.open.side_effect = error
                with patch("export_smsc_kz.build_opener", return_value=opener):
                    with self.assertRaisesRegex(ExportError, diagnostic) as caught:
                        request_page("login", "secret", START, END, None)
                self.assertNotIn("secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
