from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [('core', '0046_alter_schoolchangelog_field')]

    operations = [
        migrations.RenameField(
            model_name='school', old_name='student_id_min_length', new_name='student_id_length',
        ),
        migrations.RenameField(
            model_name='school', old_name='faculty_id_min_length', new_name='faculty_id_length',
        ),
    ]
