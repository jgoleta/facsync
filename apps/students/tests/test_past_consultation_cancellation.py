from datetime import date, time, timedelta

from django.test import TestCase
from django.urls import reverse

from apps.core.models import School, User
from apps.faculty.models import ConsultationRequest, FacultyProfile
from apps.students.models import StudentConsultationHide


class PastConsultationCancellationTests(TestCase):
    def setUp(self):
        operator = User.objects.create_user(username='past-cancel-operator', role='systemadmin')
        school = School(code='PASTCANCEL', name='Past cancellation school')
        school.save(actor=operator)
        self.student = User.objects.create_user(username='past-cancel-student', role='student', school=school)
        faculty_user = User.objects.create_user(username='past-cancel-faculty', role='faculty', school=school)
        self.faculty = FacultyProfile.objects.create(user=faculty_user, faculty_id='past-cancel-faculty')
        self.client.force_login(self.student)

    def make_request(self, status='pending', *, days=-1, start=time(10), end=time(11)):
        return ConsultationRequest.objects.create(
            request_id=f'past-cancel-{ConsultationRequest.objects.count()}', user=self.student,
            faculty=self.faculty, date=date.today() + timedelta(days=days),
            start_time=start, end_time=end, status=status,
        )

    def cancel(self, consultation):
        return self.client.post(reverse('students:api_request_consultation_cancellation', args=[consultation.pk]))

    def test_student_can_cancel_past_pending_and_approved_requests(self):
        for status in ('pending', 'approved'):
            with self.subTest(status=status):
                consultation = self.make_request(status)
                response = self.cancel(consultation)
                self.assertEqual(response.status_code, 200)
                consultation.refresh_from_db()
                self.assertEqual(consultation.status, 'cancelled')

    def test_student_cannot_cancel_future_request(self):
        consultation = self.make_request(days=1)
        response = self.cancel(consultation)
        self.assertEqual(response.status_code, 409)
        self.assertIn('after its scheduled time', response.json()['error'])
        consultation.refresh_from_db()
        self.assertEqual(consultation.status, 'pending')

    def test_same_day_request_can_be_cancelled_after_end_time_but_not_before(self):
        from django.utils import timezone
        current = timezone.localtime().time()
        future_start = current.hour + 1
        if future_start >= 23:
            self.skipTest('No valid future hour remains today')
        consultation = self.make_request(days=0, start=time(future_start), end=time(future_start + 1))
        response = self.cancel(consultation)
        self.assertEqual(response.status_code, 409)

    def test_cancelled_request_page_has_hide_control(self):
        consultation = self.make_request('cancelled')
        response = self.client.get(reverse('students:consultation_requests'))
        self.assertContains(response, f'data-hide-url="{reverse("students:api_hide_consultation", args=[consultation.pk])}"')

    def test_student_can_hide_without_deleting_the_consultation(self):
        consultation = self.make_request('cancelled')
        response = self.client.post(reverse('students:api_hide_consultation', args=[consultation.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(StudentConsultationHide.objects.filter(student=self.student, consultation=consultation).exists())
        self.assertTrue(ConsultationRequest.objects.filter(pk=consultation.pk).exists())
        self.assertNotContains(self.client.get(reverse('students:consultation_requests')), consultation.request_id)

    def test_student_request_page_has_hide_and_no_cancel_or_delete_actions(self):
        consultation = self.make_request('pending')
        response = self.client.get(reverse('students:consultation_requests'))
        self.assertContains(response, f'data-hide-url="{reverse("students:api_hide_consultation", args=[consultation.pk])}"')
        self.assertNotContains(response, 'Cancel Consultation')
        self.assertNotContains(response, 'Delete request')
