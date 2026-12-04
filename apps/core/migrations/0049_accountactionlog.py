from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('core', '0048_schooladmin_role')]
    operations = [
        migrations.CreateModel(
            name='AccountActionLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('actor_label', models.CharField(max_length=150)),
                ('action', models.CharField(max_length=40)),
                ('target_type', models.CharField(max_length=100)),
                ('target_id', models.CharField(max_length=64)),
                ('target_label', models.CharField(max_length=150)),
                ('before', models.JSONField(default=dict)),
                ('after', models.JSONField(default=dict)),
                ('details', models.JSONField(blank=True, default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('actor', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='account_action_logs', to=settings.AUTH_USER_MODEL)),
                ('school', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='account_action_logs', to='core.school')),
            ],
            options={'ordering': ['-created_at', '-pk']},
        ),
        migrations.AddIndex(model_name='accountactionlog', index=models.Index(fields=['school', '-created_at'], name='core_accoun_school__e3ed99_idx')),
        migrations.AddIndex(model_name='accountactionlog', index=models.Index(fields=['target_type', 'target_id'], name='core_accoun_target__fb7b95_idx')),
    ]
