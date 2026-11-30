from datetime import timedelta

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Notification, School, User
from apps.faculty.models import ConsultationRequest, FacultyProfile, StatusHistory


@override_settings(CONSULTATION_EMAILS_ENABLED=False, AUTOMATIC_STATUS_EMAIL_QUEUE_ENABLED=False)
class StatusValidationTests(TestCase):
    def setUp(self):
        operator = User.objects.create_user(username='status-operator', role='systemadmin')
        school = School(code='STATUS', name='Status validation school')
        school.save(actor=operator)
        faculty_user = User.objects.create_user(username='status-faculty', role='faculty', school=school)
        student = User.objects.create_user(username='status-student', role='student', school=school)
        self.faculty = FacultyProfile.objects.create(user=faculty_user, faculty_id='status-faculty')
        self.consultation = ConsultationRequest.objects.create(
            request_id='status-consultation', user=student, faculty=self.faculty,
            date=timezone.localdate() + timedelta(days=1),
        )
        self.client.force_login(faculty_user)
        self.status_url = reverse('faculty:update_status')
        self.consultation_url = reverse('faculty:api_consultation', args=[self.consultation.pk])

    def test_invalid_status_values_return_400_without_changing_records(self):
        before_faculty = FacultyProfile.objects.filter(pk=self.faculty.pk).values().get()
        before_consultation = ConsultationRequest.objects.filter(pk=self.consultation.pk).values().get()
        before_notifications = Notification.objects.count()
        before_history = StatusHistory.objects.count()
        for url in (self.status_url, self.consultation_url):
            for status in ([], ['available'], {}, {'value': 'approved'}, None, 1, 1.5, True, '', 'unknown'):
                with self.subTest(url=url, status=status):
                    response = self.client.post(url, {'status': status}, content_type='application/json')
                    self.assertEqual(response.status_code, 400)
                    self.assertIn('error', response.json())
                    self.assertEqual(FacultyProfile.objects.filter(pk=self.faculty.pk).values().get(), before_faculty)
                    self.assertEqual(ConsultationRequest.objects.filter(pk=self.consultation.pk).values().get(), before_consultation)
                    self.assertEqual(Notification.objects.count(), before_notifications)
                    self.assertEqual(StatusHistory.objects.count(), before_history)

    def test_faculty_statuses_and_aliases_remain_accepted(self):
        statuses = {value: value for value, _ in FacultyProfile.STATUS_CHOICES}
        statuses.update({'virtual': 'virtual_only', 'on-leave': 'on_leave'})
        for submitted, expected in statuses.items():
            with self.subTest(status=submitted):
                response = self.client.post(self.status_url, {'status': submitted}, content_type='application/json')
                self.assertEqual(response.status_code, 200)
                self.faculty.refresh_from_db()
                self.assertEqual(self.faculty.manual_status, expected)

    def test_omitted_faculty_status_preserves_default_and_existing_status(self):
        for existing in ('not_set', 'available'):
            with self.subTest(existing=existing):
                self.faculty.manual_status = existing
                self.faculty.save(update_fields=['manual_status'])
                response = self.client.post(self.status_url, {}, content_type='application/json')
                self.assertEqual(response.status_code, 200)
                self.faculty.refresh_from_db()
                self.assertEqual(self.faculty.manual_status, existing)

    def test_consultation_approval_and_completion_remain_accepted(self):
        for status in ('approved', 'completed'):
            response = self.client.post(self.consultation_url, {'status': status}, content_type='application/json')
            self.assertEqual(response.status_code, 200)
            self.consultation.refresh_from_db()
            self.assertEqual(self.consultation.status, status)

    def test_consultation_does_not_accept_not_set_or_omitted_status(self):
        for payload in ({'status': 'not_set'}, {}):
            with self.subTest(payload=payload):
                response = self.client.post(self.consultation_url, payload, content_type='application/json')
                self.assertEqual(response.status_code, 400)
                self.consultation.refresh_from_db()
                self.assertEqual(self.consultation.status, 'pending')
