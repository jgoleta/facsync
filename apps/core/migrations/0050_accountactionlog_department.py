from django.db import migrations, models
import django.db.models.deletion


def backfill_unambiguous_departments(apps, schema_editor):
    Log = apps.get_model('core', 'AccountActionLog')
    User = apps.get_model('core', 'User')
    FacultyInvite = apps.get_model('core', 'FacultyInvite')
    Department = apps.get_model('core', 'Department')
    alias = schema_editor.connection.alias

    for log in Log.objects.using(alias).filter(department__isnull=True):
        department_id = None
        try:
            target_id = int(log.target_id)
        except (TypeError, ValueError):
            continue

        if log.target_type == 'core.user':
            department_id = User.objects.using(alias).filter(pk=target_id).values_list(
                'department_id', flat=True
            ).first()
        elif log.target_type == 'core.facultyinvite':
            department_id = FacultyInvite.objects.using(alias).filter(pk=target_id).values_list(
                'department_id', flat=True
            ).first()
        elif log.target_type == 'core.department':
            department_id = Department.objects.using(alias).filter(pk=target_id).values_list(
                'pk', flat=True
            ).first()

        if department_id and Department.objects.using(alias).filter(
            pk=department_id, school_id=log.school_id
        ).exists():
            Log.objects.using(alias).filter(pk=log.pk).update(department_id=department_id)


class Migration(migrations.Migration):
    dependencies = [('core', '0049_accountactionlog')]

    operations = [
        migrations.AddField(
            model_name='accountactionlog',
            name='department',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='account_action_logs',
                to='core.department',
            ),
        ),
        migrations.RunPython(backfill_unambiguous_departments, migrations.RunPython.noop),
        migrations.AddIndex(
            model_name='accountactionlog',
            index=models.Index(fields=['department', '-created_at'], name='core_accoun_departm_48ef49_idx'),
        ),
    ]
