from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.core.models import CollegeAnnouncement, Department, School, User
from apps.students.models import AnnouncementDismissal


def announcement_fixture():
    operator = User.objects.create_user(username='announcement-operator', role='systemadmin')
    school = School(code='ANNOUNCE', name='Announcement School', educational_levels=['shs', 'college'])
    school.save(actor=operator)
    admin = User.objects.create_user(username='announcement-admin', role='superadmin', school=school)
    student = User.objects.create_user(username='announcement-student', role='student', school=school,
        educational_level='shs', year_level='11', student_id='1', profile_completed=True)
    announcement = CollegeAnnouncement.objects.create(school=school, posted_by=admin, college='CCS',
        audience='students', student_levels=['shs'], message='First announcement',
        expiry=timezone.now() + timedelta(days=1))
    return school, admin, student, announcement


class AnnouncementDismissalTests(TestCase):
    def setUp(self):
        self.school, self.admin, self.student, self.announcement = announcement_fixture()
        self.client.force_login(self.student)
        self.feed = reverse('students:active_announcements')
        self.dismiss = reverse('students:dismiss_announcements')

    def post_ids(self, ids):
        return self.client.post(self.dismiss, {'announcement_ids': ids}, content_type='application/json')

    def test_dismissal_survives_new_session_and_keeps_active_history(self):
        self.assertEqual(len(self.client.get(self.feed, {'unseen': '1'}).json()['announcements']), 1)
        self.assertEqual(AnnouncementDismissal.objects.count(), 0)
        self.assertEqual(self.post_ids([self.announcement.pk]).status_code, 200)
        self.client.logout()
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(self.feed, {'unseen': '1'}).json()['announcements'], [])
        self.assertEqual(len(self.client.get(self.feed).json()['announcements']), 1)
        self.assertContains(self.client.get(reverse('students:home')), 'First announcement')
        self.assertEqual(self.post_ids([self.announcement.pk]).status_code, 200)
        self.assertEqual(AnnouncementDismissal.objects.count(), 1)

    def test_new_announcement_and_other_student_are_independent(self):
        self.post_ids([self.announcement.pk])
        other = CollegeAnnouncement.objects.create(school=self.school, posted_by=self.admin, college='CCS',
            audience='students', student_levels=['shs'], message='Second announcement',
            expiry=timezone.now() + timedelta(days=1))
        self.assertEqual([a['id'] for a in self.client.get(self.feed, {'unseen': '1'}).json()['announcements']], [other.pk])
        student = User.objects.create_user(username='other-student', role='student', school=self.school, educational_level='shs')
        self.client.force_login(student)
        self.assertEqual(len(self.client.get(self.feed, {'unseen': '1'}).json()['announcements']), 2)

    def test_ineligible_ids_are_rejected_without_partial_dismissal(self):
        for changes in ({'audience': 'faculty'}, {'student_levels': ['college']},
                        {'expiry': timezone.now() - timedelta(days=1)}):
            with self.subTest(changes=changes):
                data = dict(school=self.school, posted_by=self.admin, college='CCS', audience='students',
                    student_levels=['shs'], message='Not eligible', expiry=timezone.now() + timedelta(days=1))
                data.update(changes)
                other = CollegeAnnouncement.objects.create(**data)
                self.assertEqual(self.post_ids([self.announcement.pk, other.pk]).status_code, 404)
                self.assertEqual(AnnouncementDismissal.objects.count(), 0)
                self.assertNotIn(other.pk, [a['id'] for a in self.client.get(self.feed).json()['announcements']])

    def test_cross_school_and_cross_department_are_not_accessible(self):
        operator = User.objects.get(username='announcement-operator')
        other_school = School(code='OTHERANN', name='Other School', educational_levels=['shs'])
        other_school.save(actor=operator)
        author = User.objects.create_user(username='other-admin', role='superadmin', school=other_school)
        other = CollegeAnnouncement.objects.create(school=other_school, posted_by=author, college='CCS',
            audience='students', student_levels=['shs'], message='Other school', expiry=timezone.now() + timedelta(days=1))
        self.assertEqual(self.post_ids([other.pk]).status_code, 404)
        first = Department.objects.create(school=self.school, code='FIRST', name='First', student_levels=['college'])
        second = Department.objects.create(school=self.school, code='SECOND', name='Second', student_levels=['college'])
        self.student.educational_level = 'college'
        self.student.year_level = '1'
        self.student.department = first
        self.student.save()
        self.announcement.department = second
        self.announcement.student_levels = ['college']
        self.announcement.save()
        self.assertEqual(self.post_ids([self.announcement.pk]).status_code, 404)
        self.assertEqual(self.client.get(self.feed).json()['announcements'], [])

    def test_invalid_payloads_and_method(self):
        for ids in (None, [], [True], ['1'], [-1], {}, [1.5]):
            with self.subTest(ids=ids):
                self.assertEqual(self.post_ids(ids).status_code, 400)
        self.assertEqual(self.client.get(self.dismiss).status_code, 405)
        self.assertEqual(self.client.post(self.dismiss, '{', content_type='application/json').status_code, 400)

    def test_requires_student_authentication_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.student)
        self.assertEqual(client.post(self.dismiss, {'announcement_ids': [self.announcement.pk]},
            content_type='application/json').status_code, 403)
        self.client.force_login(self.admin)
        self.assertEqual(self.post_ids([self.announcement.pk]).status_code, 403)
        self.client.logout()
        self.assertEqual(self.post_ids([self.announcement.pk]).status_code, 302)

    def test_expiry_hides_dismissed_announcements_from_history(self):
        self.post_ids([self.announcement.pk])
        self.announcement.expiry = timezone.now() - timedelta(seconds=1)
        self.announcement.save()
        self.assertEqual(self.client.get(self.feed).json()['announcements'], [])
        self.assertNotContains(self.client.get(reverse('students:home')), 'First announcement')
