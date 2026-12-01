from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone

from apps.core.announcement_cleanup import cleanup_expired_announcements
from apps.core.models import CollegeAnnouncement, School, User
from apps.core.school_scope import school_scope
from apps.faculty.services.status_scheduler import run_status_scheduler
from apps.students.models import AnnouncementDismissal


class AnnouncementCleanupTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='announcement-author', role='faculty')

    def announcement(self, expiry):
        return CollegeAnnouncement.objects.create(
            posted_by=self.user, college='', message='Notice', expiry=expiry,
        )

    def test_retention_boundary_uses_expiry_and_cascades_dismissals(self):
        now = timezone.now()
        cutoff = now - timedelta(days=60)
        old = self.announcement(cutoff - timedelta(seconds=1))
        boundary = self.announcement(cutoff)
        recent = self.announcement(cutoff + timedelta(seconds=1))
        active = self.announcement(now + timedelta(days=1))
        student = User.objects.create(username='reader', role='student')
        AnnouncementDismissal.objects.create(student=student, announcement=old)
        with patch('django.utils.timezone.now', return_value=now):
            self.assertEqual(cleanup_expired_announcements(), 2)
            self.assertEqual(cleanup_expired_announcements(), 0)
        self.assertSetEqual(set(CollegeAnnouncement.objects.values_list('pk', flat=True)),
                            {recent.pk, active.pk})
        self.assertFalse(AnnouncementDismissal.objects.exists())

    def test_cleanup_is_bounded_and_drains_on_subsequent_runs(self):
        for _ in range(3):
            self.announcement(timezone.now() - timedelta(days=61))
        self.assertEqual(cleanup_expired_announcements(limit=2), 2)
        self.assertEqual(cleanup_expired_announcements(limit=2), 1)

    def test_scheduler_runs_cleanup(self):
        self.announcement(timezone.now() - timedelta(days=60, seconds=1))
        self.assertEqual(run_status_scheduler()['announcements_deleted'], 1)
        self.assertFalse(CollegeAnnouncement.objects.exists())

    def test_cleanup_failure_does_not_stop_status_processing(self):
        with patch('apps.faculty.services.status_scheduler.cleanup_expired_announcements', side_effect=RuntimeError):
            result = run_status_scheduler()
        self.assertTrue(result['announcement_cleanup_failed'])
        self.assertEqual(result['checked'], 0)
        self.assertEqual(result['email_claimed'], 0)

    def test_cleanup_respects_school_scope(self):
        school = School.objects.first()
        author = User.objects.create(username='school-author', role='faculty', school=school)
        expiry = timezone.now() - timedelta(days=61)
        other = self.announcement(expiry)
        scoped = CollegeAnnouncement.objects.create(posted_by=author, school=school,
                                                    college='', message='Scoped notice', expiry=expiry)
        with school_scope(school):
            self.assertEqual(cleanup_expired_announcements(), 1)
        self.assertTrue(CollegeAnnouncement.objects.filter(pk=other.pk).exists())
        self.assertFalse(CollegeAnnouncement.objects.filter(pk=scoped.pk).exists())
