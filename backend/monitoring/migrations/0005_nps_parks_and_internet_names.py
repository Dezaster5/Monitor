from django.db import migrations


LOCATION_NAMES = {
    "almaty-vm": "Water world Almaty",
    "almaty-zm": "Winter world Almaty",
    "astana": "Water world Astana",
    "duman": "Magic forest Almaty",
}


def update_monitoring_layout(apps, schema_editor):
    InternetLine = apps.get_model("monitoring", "InternetLine")
    MonitoredService = apps.get_model("monitoring", "MonitoredService")

    for location_code, location_name in LOCATION_NAMES.items():
        InternetLine.objects.filter(location_code=location_code).update(
            location_name=location_name
        )

    MonitoredService.objects.filter(service_id="nps").update(
        service_type="park-table",
        unit="пришло/ответили",
        has_park_breakdown=True,
    )


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0004_rename_hr_tech"),
    ]

    operations = [
        migrations.RunPython(update_monitoring_layout, migrations.RunPython.noop),
    ]
