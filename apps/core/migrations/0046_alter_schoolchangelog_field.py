from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('core', '0045_school_identifier_lengths')]

    operations = [
        migrations.AlterField(
            model_name='schoolchangelog', name='field',
            field=models.CharField(
                choices=[
                    ('name', 'Name'), ('domains', 'Domains'), ('is_active', 'Active'),
                    ('educational_levels', 'Educational levels'),
                    ('student_id_length', 'Student ID length'),
                    ('faculty_id_length', 'Faculty ID length'),
                ], max_length=24,
            ),
        ),
    ]
