"""Read-only SMSC.kz history export. Does not load .env or send messages."""

import argparse
import csv
from datetime import date, datetime, timedelta, timezone
import getpass
import json
import os
from pathlib import Path
import re
import socket
import ssl
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


API_URL = "https://smsc.kz/sys/get.php"
KZ_TZ = timezone(timedelta(hours=5))
PAGE_SIZE = 1000
REQUEST_INTERVAL = 121
DELIVERED = {1, 2, 4}
FAILED = {3, 20, 21, 22, 23, 24, 25}
PENDING = {-1, 0}
GROUP_FIELDS = ["messages", "sms_parts", "delivered", "failed", "pending", "other"]
DETAIL_FIELDS = [
    "int_id", "id", "phone", "sent_at", "status_code", "status", "sms_parts", "error_code",
]


class ExportError(Exception):
    pass


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_page(login, password, start, end, cursor):
    params = {
        "get_messages": 1, "login": login, "psw": password,
        # API account dates can use another timezone; filter UNIX timestamps locally.
        "start": (start - timedelta(days=1)).strftime("%d.%m.%Y"),
        "end": (end + timedelta(days=1)).strftime("%d.%m.%Y"),
        "cnt": PAGE_SIZE, "fmt": 3, "format": 0, "charset": "utf-8",
    }
    if cursor is not None:
        params["prev_id"] = cursor
    request = Request(API_URL, data=urlencode(params).encode("utf-8"), method="POST")
    try:
        with build_opener(NoRedirects()).open(request, timeout=45) as response:
            payload = json.load(response)
    except HTTPError as exc:
        raise ExportError(f"SMSC.kz: HTTP {exc.code}. Export was not completed.") from None
    except (URLError, TimeoutError, OSError) as exc:
        reason = exc.reason if isinstance(exc, URLError) else exc
        if isinstance(reason, ssl.SSLCertVerificationError):
            description = (
                "TLS certificate verification failed in this Python installation. "
                "On Windows use the standard Python launcher instead of MSYS2: "
                "py -3 backend/export_smsc_kz.py --days 30"
            )
        elif isinstance(reason, socket.gaierror):
            description = "DNS lookup failed for smsc.kz; check your network and DNS settings"
        elif isinstance(reason, TimeoutError):
            description = "connection timed out; check network access to smsc.kz:443"
        elif isinstance(reason, ssl.SSLError):
            description = "TLS connection failed; check your Python installation and HTTPS proxy"
        else:
            description = f"connection failed ({type(reason).__name__}); check network access to smsc.kz:443"
        raise ExportError(f"SMSC.kz: {description}. Export was not completed.") from None
    except (ValueError, UnicodeError):
        raise ExportError("SMSC.kz returned invalid JSON.") from None
    if isinstance(payload, dict) and "error_code" in payload:
        code = payload["error_code"]
        if str(code) == "3":
            return []
        descriptions = {
            "1": "invalid parameters", "2": "check credentials and allowed IP addresses",
            "4": "IP address temporarily blocked", "9": "history request rate limit reached",
        }
        description = descriptions.get(str(code), "history request rejected")
        raise ExportError(f"SMSC.kz: {description}. Export was not completed.")
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ExportError("SMSC.kz returned an unexpected history response.")
    return payload


def integer(value, field, minimum=None):
    if isinstance(value, bool) or not re.fullmatch(r"-?\d+", str(value)):
        raise ExportError(f"Invalid or missing history field: {field}.")
    result = int(value)
    if minimum is not None and result < minimum:
        raise ExportError(f"Invalid history field: {field}.")
    return result


def normalize(row, start, end):
    try:
        sent_at = datetime.fromtimestamp(integer(row.get("send_timestamp"), "send_timestamp"), KZ_TZ)
    except (OverflowError, OSError, ValueError):
        raise ExportError("Invalid send_timestamp in history response.") from None
    if not start <= sent_at.date() <= end:
        return None
    # SMSC history can also contain calls, HLR queries and other channels.
    if integer(row.get("format"), "format") not in {0, 1}:
        return None
    phone = re.sub(r"[\s()+-]", "", str(row.get("phone", "")))
    if not re.fullmatch(r"\d{7,15}", phone):
        raise ExportError("Invalid or missing recipient phone in history response.")
    return {
        "int_id": str(integer(row.get("int_id"), "int_id", 1)),
        "id": str(row.get("id", "")),
        "phone": phone,
        "sent_at": sent_at.isoformat(),
        "status_code": integer(row.get("status"), "status"),
        "status": str(row.get("status_name") or ""),
        "sms_parts": integer(row.get("sms_cnt"), "sms_cnt", 0),
        "error_code": integer(row.get("err", 0), "err"),
    }


def fetch_history(login, password, start, end, *, fetch=request_page, wait=time.sleep,
                  clock=time.monotonic, progress=print):
    cursor = None
    records = {}
    last_request = None
    page_number = 0
    while True:
        if last_request is not None:
            remaining = REQUEST_INTERVAL - (clock() - last_request)
            if remaining > 0:
                progress(f"Waiting {remaining:.0f}s for the SMSC history API rate limit...")
            while remaining > 0:
                wait(min(remaining, 30))
                remaining = REQUEST_INTERVAL - (clock() - last_request)
        last_request = clock()
        page = fetch(login, password, start, end, cursor)
        page_number += 1
        if not page:
            break
        ids = [integer(row.get("int_id"), "int_id", 1) for row in page]
        if cursor is not None and min(ids) >= cursor:
            raise ExportError("SMSC pagination did not advance. Export was not completed.")
        for row in page:
            record = normalize(row, start, end)
            if record is not None:
                records[(record["int_id"], record["phone"])] = record
        progress(f"Page {page_number}: {len(records)} SMS records collected.")
        if len(page) < PAGE_SIZE:
            break
        cursor = min(ids)
    return sorted(records.values(), key=lambda r: (r["sent_at"], int(r["int_id"]), r["phone"]))


def counts():
    return dict.fromkeys(GROUP_FIELDS, 0)


def add_record(group, row):
    group["messages"] += 1
    group["sms_parts"] += row["sms_parts"]
    status = row["status_code"]
    bucket = "delivered" if status in DELIVERED else "failed" if status in FAILED else "pending" if status in PENDING else "other"
    group[bucket] += 1


def summarize(records, start, end):
    recipients = {}
    daily = {}
    day = start
    while day <= end:
        daily[day.isoformat()] = {"date": day.isoformat(), **counts(), "phones": set()}
        day += timedelta(days=1)
    for row in records:
        recipient = recipients.setdefault(row["phone"], {
            "phone": row["phone"], **counts(),
            "first_sent_at": row["sent_at"], "last_sent_at": row["sent_at"],
        })
        add_record(recipient, row)
        recipient["first_sent_at"] = min(recipient["first_sent_at"], row["sent_at"])
        recipient["last_sent_at"] = max(recipient["last_sent_at"], row["sent_at"])
        day_group = daily[row["sent_at"][:10]]
        add_record(day_group, row)
        day_group["phones"].add(row["phone"])
    for day_group in daily.values():
        day_group["recipients"] = len(day_group.pop("phones"))
    return sorted(recipients.values(), key=lambda r: (-r["messages"], r["phone"])), list(daily.values())


def csv_value(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fields, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows({key: csv_value(row.get(key, "")) for key in fields} for row in rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30, help="Calendar days including today (default: 30)")
    parser.add_argument("--start", type=date.fromisoformat, help="First day, YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, help="Last day, YYYY-MM-DD (inclusive)")
    parser.add_argument("--output", type=Path, help="New output directory; defaults to exports/smsc_kz_<timestamp>")
    args = parser.parse_args(argv)
    end = args.end or datetime.now(KZ_TZ).date()
    if not 1 <= args.days <= 180:
        parser.error("--days must be between 1 and 180")
    start = args.start or end - timedelta(days=args.days - 1)
    if not 0 <= (end - start).days < 180:
        parser.error("The period must contain 1 to 180 calendar days")
    output = args.output or Path(__file__).resolve().parents[1] / "exports" / f"smsc_kz_{datetime.now(KZ_TZ):%Y%m%d_%H%M%S}"
    if output.exists():
        parser.error("The output directory already exists; choose a new directory")
    login = os.environ.get("smsc_login_kz")
    password = os.environ.get("smsc_psw_kz")
    if not login or not password:
        if not sys.stdin.isatty():
            raise ExportError("Set smsc_login_kz and smsc_psw_kz in the process environment, or run interactively. .env files are not loaded.")
        login = login or getpass.getpass("SMSC KZ login (hidden): ")
        password = password or getpass.getpass("SMSC KZ password (hidden): ")
    if not login or not password:
        raise ExportError("SMSC credentials are required.")
    print(f"Read-only SMSC.kz export: {start} through {end}, timezone UTC+05:00.")
    records = fetch_history(login, password, start, end)
    recipients, daily = summarize(records, start, end)
    output.mkdir(parents=True, mode=0o700)
    write_csv(output / "messages.csv", DETAIL_FIELDS, records)
    write_csv(output / "recipients.csv", ["phone", *GROUP_FIELDS, "first_sent_at", "last_sent_at"], recipients)
    write_csv(output / "daily.csv", ["date", *GROUP_FIELDS, "recipients"], daily)
    metadata = {
        "source": API_URL, "start": start.isoformat(), "end": end.isoformat(),
        "timezone": "+05:00", "generated_at": datetime.now(KZ_TZ).isoformat(),
        "messages": len(records), "recipients": len(recipients),
        "sms_parts": sum(row["sms_parts"] for row in records),
        "complete": True, "message_text_included": False,
    }
    (output / "summary.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
    print(f"Complete: {len(records)} messages, {len(recipients)} recipients. Files: {output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ExportError as exc:
        print(f"Export error: {exc}", file=sys.stderr)
        raise SystemExit(1)
    except KeyboardInterrupt:
        print("Export interrupted; no complete report was created.", file=sys.stderr)
        raise SystemExit(130)
