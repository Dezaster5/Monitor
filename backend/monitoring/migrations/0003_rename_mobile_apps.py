from django.db import migrations


SERVICE_NAMES = {
    "mobile_app": "Avatariya МП",
    "hr_mobile_app": "HR МП",
}


def rename_mobile_apps(apps, schema_editor):
    MonitoredService = apps.get_model("monitoring", "MonitoredService")
    ServiceSnapshot = apps.get_model("monitoring", "ServiceSnapshot")

    for service_id, name in SERVICE_NAMES.items():
        MonitoredService.objects.filter(service_id=service_id).update(name=name)
        for snapshot in ServiceSnapshot.objects.filter(service__service_id=service_id).iterator():
            payload = dict(snapshot.display_payload or {})
            payload["name"] = name
            snapshot.display_payload = payload
            snapshot.save(update_fields=["display_payload"])


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0002_internet_lines"),
    ]

    operations = [
        migrations.RunPython(rename_mobile_apps, migrations.RunPython.noop),
    ]
