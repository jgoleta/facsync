from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('students', '0005_studentwalkinrestriction'),
    ]

    operations = [
        migrations.CreateModel(
            name='FacultyFavorite',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('faculty', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='student_favorites', to='faculty.facultyprofile')),
                ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='faculty_favorites', to='core.user')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('student', 'faculty'), name='unique_student_faculty_favorite')],
            },
        ),
    ]
