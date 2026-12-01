from django.db import migrations, models


def separate_check_in_overrides(apps, schema_editor):
    faculty = apps.get_model('faculty', 'FacultyProfile')
    faculty.objects.using(schema_editor.connection.alias).filter(
        status_note='Automatic check-in: Faculty member will not be at the office today.',
        manual_status_override=True,
        manual_status='unavailable',
    ).update(
        daily_check_in_override_until=models.F('manual_status_expires_at'),
        manual_status='not_set', manual_status_override=False,
        manual_status_expires_at=None, status_note='',
    )


class Migration(migrations.Migration):
    dependencies = [('faculty', '0042_facultyconsultationhide')]
    operations = [
        migrations.AddField(
            model_name='facultyprofile', name='daily_check_in_override_until',
            field=models.DateTimeField(null=True, blank=True),
        ),
        migrations.RunPython(separate_check_in_overrides, migrations.RunPython.noop),
    ]
