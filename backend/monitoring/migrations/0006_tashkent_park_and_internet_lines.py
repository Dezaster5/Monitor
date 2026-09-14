from django.db import migrations


TASHKENT_PARK = {
    "code": "tashkent_rock_world",
    "name": "Tashkent Rock World",
    "city": "Tashkent",
    "sort_order": 9,
}

# Mirrors the additions to DEFAULT_INTERNET_LINES; migrations keep their own
# copy so later edits to the app constant cannot change what this one applied.
NEW_INTERNET_LINES = [
    ("almaty-rw-freedom", "almaty-rw", "Rock world Almaty", "Freedom", "128.127.102.154", 50, 100),
    ("almaty-rw-smartnet", "almaty-rw", "Rock world Almaty", "SmartNet", "151.236.194.194", 51, 100),
    ("karaganda-line-1", "karaganda", "Rock world Karaganda", "Канал 1", "195.245.99.54", 60, 100),
    ("karaganda-line-2", "karaganda", "Rock world Karaganda", "Канал 2", "185.217.188.151", 61, 100),
    ("shymkent-line-1", "shymkent", "Winter world Shymkent", "Канал 1", "91.132.148.130", 70, 100),
    ("shymkent-line-2", "shymkent", "Winter world Shymkent", "Канал 2", "2.135.236.58", 71, 100),
    ("tashkent-isp-1", "tashkent", "Rock world Tashkent", "ISP 1", "91.240.13.61", 80, 200),
    ("tashkent-isp-2", "tashkent", "Rock world Tashkent", "ISP 2", "94.158.55.109", 81, 200),
]


def add_tashkent_and_lines(apps, schema_editor):
    Park = apps.get_model("monitoring", "Park")
    InternetLine = apps.get_model("monitoring", "InternetLine")

    Park.objects.update_or_create(
        code=TASHKENT_PARK["code"],
        defaults={
            "name": TASHKENT_PARK["name"],
            "city": TASHKENT_PARK["city"],
            "sort_order": TASHKENT_PARK["sort_order"],
            "is_active": True,
        },
    )

    for code, location_code, location_name, provider, host, sort_order, warning_ms in NEW_INTERNET_LINES:
        InternetLine.objects.update_or_create(
            code=code,
            defaults={
                "location_code": location_code,
                "location_name": location_name,
                "provider": provider,
                "host": host,
                "sort_order": sort_order,
                "is_active": True,
                "ping_count": 3,
                "timeout_seconds": 2,
                "warning_latency_ms": warning_ms,
            },
        )


def remove_tashkent_and_lines(apps, schema_editor):
    Park = apps.get_model("monitoring", "Park")
    InternetLine = apps.get_model("monitoring", "InternetLine")
    InternetLine.objects.filter(code__in=[line[0] for line in NEW_INTERNET_LINES]).delete()
    Park.objects.filter(code=TASHKENT_PARK["code"], metrics__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0005_nps_parks_and_internet_names"),
    ]

    operations = [
        migrations.RunPython(add_tashkent_and_lines, remove_tashkent_and_lines),
    ]
