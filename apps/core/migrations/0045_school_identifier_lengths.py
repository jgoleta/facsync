from django.db import migrations, models
from django.core.validators import MaxValueValidator, MinValueValidator


class Migration(migrations.Migration):
    dependencies = [('core', '0044_office_invite_optional_faculty')]

    operations = [
        migrations.AddField(
            model_name='school', name='student_id_min_length',
            field=models.PositiveSmallIntegerField(
                default=1, validators=[MinValueValidator(1), MaxValueValidator(20)],
            ),
        ),
        migrations.AddField(
            model_name='school', name='faculty_id_min_length',
            field=models.PositiveSmallIntegerField(
                default=1, validators=[MinValueValidator(1), MaxValueValidator(64)],
            ),
        ),
    ]
