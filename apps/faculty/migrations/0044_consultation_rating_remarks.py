from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('faculty', '0043_daily_check_in_override'),
    ]

    operations = [
        migrations.AddField(
            model_name='consultationrequest',
            name='rating_remarks',
            field=models.TextField(blank=True, default='', max_length=500),
        ),
    ]
