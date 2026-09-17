from django.db import migrations


def rename_hr_tech(apps, schema_editor):
    MonitoredService = apps.get_model("monitoring", "MonitoredService")
    ServiceSnapshot = apps.get_model("monitoring", "ServiceSnapshot")

    MonitoredService.objects.filter(service_id="hr_mobile_app").update(name="HR Tech")
    for snapshot in ServiceSnapshot.objects.filter(
        service__service_id="hr_mobile_app"
    ).iterator():
        payload = dict(snapshot.display_payload or {})
        payload["name"] = "HR Tech"
        snapshot.display_payload = payload
        snapshot.save(update_fields=["display_payload"])


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0003_rename_mobile_apps"),
    ]

    operations = [
        migrations.RunPython(rename_hr_tech, migrations.RunPython.noop),
    ]
