from django.db import migrations, models


def migrate_school_admin_roles(apps, schema_editor):
    User = apps.get_model('core', 'User')
    UserRole = apps.get_model('core', 'UserRole')
    User.objects.filter(role='superadmin').update(role='schooladmin')
    UserRole.objects.filter(role='superadmin').update(role='schooladmin')


def restore_superadmin_roles(apps, schema_editor):
    User = apps.get_model('core', 'User')
    UserRole = apps.get_model('core', 'UserRole')
    User.objects.filter(role='schooladmin').update(role='superadmin')
    UserRole.objects.filter(role='schooladmin').update(role='superadmin')


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0047_rename_school_identifier_lengths'),
    ]

    operations = [
        migrations.AlterField(
            model_name='user',
            name='role',
            field=models.CharField(choices=[
                ('student', 'Student'), ('faculty', 'Faculty'), ('depthead', 'College Head'),
                ('officeadmin', 'Office Admin'), ('schooladmin', 'School Admin'), ('systemadmin', 'Super Admin'),
            ], default='student', max_length=20),
        ),
        migrations.AlterField(
            model_name='userrole',
            name='role',
            field=models.CharField(choices=[
                ('student', 'Student'), ('faculty', 'Faculty'), ('depthead', 'College Head'),
                ('officeadmin', 'Office Admin'), ('schooladmin', 'School Admin'), ('systemadmin', 'Super Admin'),
            ], max_length=20),
        ),
        migrations.RunPython(migrate_school_admin_roles, restore_superadmin_roles),
    ]
