import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import School
from apps.faculty.models import FacultyProfile, WalkInQueue
from apps.students.models import StudentWalkInRestriction


class WalkInCancellationBanTests(TestCase):
    def setUp(self):
        User = get_user_model()
        system_admin = User.objects.create_user(
            username='walk-in-ban-system-admin', password='password', role='systemadmin',
            school=None,
        )
        self.school = School(name='Walk-in Test School', code='WIBAN')
        self.school.save(actor=system_admin)
        self.student = User.objects.create_user(
            username='walk-in-ban-student', password='password', role='student',
            school=self.school, profile_completed=True,
        )
        self.faculty_users = [
            User.objects.create_user(
                username=f'walk-in-ban-faculty-{index}', password='password',
                role='faculty', school=self.school,
            )
            for index in range(2)
        ]
        self.faculty = [
            FacultyProfile.objects.create(
                faculty_id=f'walk-in-ban-{index}', user=user, college_id='CCS',
            )
            for index, user in enumerate(self.faculty_users)
        ]
        self.client.force_login(self.student)

    def _queue(self, index):
        return WalkInQueue.objects.create(
            queue_id=f'walk-in-ban-queue-{index}', faculty=self.faculty[index % 2],
            user=self.student, position=1, joined_at=timezone.now(),
        )

    def _cancel(self, queue):
        return self.client.post(
            reverse('faculty:api_walk_in_detail', args=[queue.queue_id]),
            data=json.dumps({'action': 'cancel'}), content_type='application/json',
        )

    def test_three_cancellations_start_global_one_hour_cooldown(self):
        for index in range(3):
            self.assertEqual(self._cancel(self._queue(index)).status_code, 200)

        restriction = StudentWalkInRestriction.objects.get(student=self.student)
        self.assertGreater(restriction.banned_until, timezone.now())

        response = self._cancel(self._queue(3))
        self.assertEqual(response.status_code, 429)
        self.assertIn('one-hour cooldown', response.json()['error'])

        restriction.banned_until = timezone.now() - timedelta(seconds=1)
        restriction.save(update_fields=['banned_until'])
        self.assertEqual(self._cancel(self._queue(4)).status_code, 200)
