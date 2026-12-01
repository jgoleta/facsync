import inspect
import importlib
import json
from datetime import datetime, time, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import RequestFactory, TestCase
from django.apps import apps
from django.db import connection
from django.utils import timezone

from apps.core.models import School, User
from apps.faculty.models import FacultyProfile, ScheduleEvent
from apps.faculty.services.google_calendar import refresh_faculty_status
from apps.faculty.services.status_scheduler import run_status_scheduler
from apps.faculty.views import daily_check_in, update_status


class DailyCheckInTests(TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 1, 10, tzinfo=ZoneInfo('Asia/Manila'))
        self.clock = patch('django.utils.timezone.now', return_value=self.now)
        self.clock.start()
        self.addCleanup(self.clock.stop)
        notifier = patch('apps.faculty.services.google_calendar.notify_faculty_status_subscribers')
        notifier.start()
        self.addCleanup(notifier.stop)
        self.user = User.objects.create(username='check-in', role='faculty',
                                        school=School.objects.first(), account_status='active')
        self.faculty = FacultyProfile.objects.create(user=self.user, faculty_id='CHECKIN', college_id='')
        for day in (self.now.date(), self.now.date() + timedelta(days=1)):
            ScheduleEvent.objects.create(faculty=self.faculty, title='Class', date=day,
                                         start_time=time(9), end_time=time(11), event_type='busy')

    def post(self, view, data):
        request = RequestFactory().post('/', data=json.dumps(data), content_type='application/json')
        request.user = self.user
        response = inspect.unwrap(view)(request)
        self.assertEqual(response.status_code, 200)
        self.faculty.refresh_from_db()
        return json.loads(response.content)

    def test_no_then_next_day_yes_resumes_schedule(self):
        self.assertEqual(self.post(daily_check_in, {'at_office': False})['status'], 'unavailable')
        self.assertFalse(self.faculty.manual_status_override)
        self.assertEqual(timezone.localtime(self.faculty.daily_check_in_override_until).hour, 0)
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(days=1)):
            self.assertEqual(refresh_faculty_status(self.faculty), 'busy')
            self.assertIsNone(self.faculty.daily_check_in_override_until)
            self.assertEqual(self.post(daily_check_in, {'at_office': True})['status'], 'busy')
        self.assertFalse(self.faculty.manual_status_override)

    def test_yes_before_expiry_resumes_schedule(self):
        self.post(daily_check_in, {'at_office': False})
        self.assertEqual(self.post(daily_check_in, {'at_office': True})['status'], 'busy')

    def test_exact_midnight_releases_absence_and_later_class_updates(self):
        self.post(daily_check_in, {'at_office': False})
        deadline = self.faculty.daily_check_in_override_until
        with patch('django.utils.timezone.now', return_value=deadline - timedelta(seconds=1)):
            self.assertEqual(refresh_faculty_status(self.faculty), 'unavailable')
        with patch('django.utils.timezone.now', return_value=deadline):
            self.assertEqual(refresh_faculty_status(self.faculty), 'not_set')
            self.assertFalse(self.faculty.manual_status_override)
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(days=1)):
            self.assertEqual(refresh_faculty_status(self.faculty), 'busy')

    def test_migration_converts_legacy_absence_without_converting_manual_statuses(self):
        deadline = self.now + timedelta(hours=14)
        self.faculty.manual_status = 'unavailable'
        self.faculty.manual_status_override = True
        self.faculty.manual_status_expires_at = deadline
        self.faculty.status_note = 'Automatic check-in: Faculty member will not be at the office today.'
        self.faculty.save()
        migration = importlib.import_module('apps.faculty.migrations.0043_daily_check_in_override')
        migration.separate_check_in_overrides(apps, connection.schema_editor())
        self.faculty.refresh_from_db()
        self.assertEqual(self.faculty.daily_check_in_override_until, deadline)
        self.assertFalse(self.faculty.manual_status_override)
        self.assertEqual(refresh_faculty_status(self.faculty), 'unavailable')
        self.post(update_status, {'status': 'unavailable', 'note': 'Personal appointment'})
        migration.separate_check_in_overrides(apps, connection.schema_editor())
        self.faculty.refresh_from_db()
        self.assertTrue(self.faculty.manual_status_override)
        self.assertIsNone(self.faculty.daily_check_in_override_until)

    def test_no_active_event_returns_not_set_with_automatic_mode_enabled(self):
        ScheduleEvent.objects.all().delete()
        self.post(daily_check_in, {'at_office': False})
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(days=1)):
            self.assertEqual(refresh_faculty_status(self.faculty), 'not_set')
        self.assertFalse(self.faculty.manual_status_override)

    def test_saved_manual_status_survives_check_in(self):
        self.faculty.manual_status = 'on_leave'
        self.faculty.manual_status_override = True
        self.faculty.status_note = 'Annual leave'
        self.faculty.save()
        self.post(daily_check_in, {'at_office': False})
        self.assertEqual(self.faculty.manual_status, 'on_leave')
        self.assertEqual(self.post(daily_check_in, {'at_office': True})['status'], 'on_leave')
        self.assertEqual(self.faculty.status_note, 'Annual leave')

    def test_explicit_status_change_cancels_daily_absence(self):
        self.post(daily_check_in, {'at_office': False})
        self.assertEqual(self.post(update_status, {'status': 'available'})['status'], 'available')
        self.assertIsNone(self.faculty.daily_check_in_override_until)

    def test_automatic_toggle_holds_current_status_then_resumes_schedule(self):
        self.assertEqual(refresh_faculty_status(self.faculty), 'busy')
        response = self.post(update_status, {
            'status': 'busy', 'manual_override': True, 'expires_at': None,
        })
        self.assertTrue(response['manual_override'])
        ScheduleEvent.objects.all().delete()
        self.assertEqual(refresh_faculty_status(self.faculty), 'busy')
        response = self.post(update_status, {
            'status': 'busy', 'manual_override': False, 'expires_at': None,
        })
        self.assertFalse(response['manual_override'])
        self.assertEqual(response['status'], 'not_set')

    def test_ordinary_manual_expiry_keeps_existing_behavior(self):
        self.faculty.manual_status = 'available'
        self.faculty.manual_status_override = True
        self.faculty.manual_status_expires_at = self.now - timedelta(seconds=1)
        self.faculty.save()
        self.assertEqual(refresh_faculty_status(self.faculty), 'not_set')
        self.assertTrue(self.faculty.manual_status_override)

    def test_scheduler_expires_absence_even_with_saved_manual_override(self):
        self.faculty.manual_status = 'on_leave'
        self.faculty.manual_status_override = True
        self.faculty.save()
        self.post(daily_check_in, {'at_office': False})
        with patch('django.utils.timezone.now', return_value=self.now + timedelta(days=1)):
            result = run_status_scheduler()
        self.faculty.refresh_from_db()
        self.assertEqual(result['checked'], 1)
        self.assertEqual(self.faculty.current_status, 'on_leave')
        self.assertIsNone(self.faculty.daily_check_in_override_until)
