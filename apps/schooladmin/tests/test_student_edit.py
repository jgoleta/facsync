from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.core.models import College, Department, School


class StudentEditTests(TestCase):
    def setUp(self):
        users = get_user_model()
        system_admin = users.objects.create_user(
            username='student-edit-system-admin', role='systemadmin',
        )
        self.school = School(
            code='STUDENTEDIT', name='Student Edit School',
            educational_levels=['shs', 'college'],
        )
        self.school.save(actor=system_admin)
        college = College.objects.create(
            school=self.school, code='SCI', name='Science',
        )
        self.department = Department.objects.create(
            school=self.school, college=college, code='BIO', name='Biology',
            student_levels=['college'],
        )
        self.shs_department = Department.objects.create(
            school=self.school, code='SHS-GEN', name='Senior High Department',
            student_levels=['shs'],
        )
        self.admin = users.objects.create_user(
            username='student-edit-admin', role='superadmin', school=self.school,
        )
        self.student = users.objects.create_user(
            username='student-edit-target', role='student', school=self.school,
            first_name='Old', last_name='Name', email='old@example.com',
            student_id='OLD-1', educational_level='college', year_level='1',
            department=self.department, college='SCI', profile_completed=True,
        )
        self.client.force_login(self.admin)
        self.url = reverse('superadmin:edit_student_superadmin', args=[self.student.pk])

    def test_school_admin_can_edit_student_profile(self):
        response = self.client.post(self.url, {
            'first_name': 'Updated',
            'last_name': 'Student',
            'email': 'updated@example.com',
            'student_id': 'NEW-1',
            'educational_level': 'college',
            'year_level': '2',
            'department': str(self.department.pk),
        })

        self.assertRedirects(response, reverse('superadmin:manage_students'))
        self.student.refresh_from_db()
        self.assertEqual(self.student.get_full_name(), 'Updated Student')
        self.assertEqual(self.student.email, 'updated@example.com')
        self.assertEqual(self.student.student_id, 'NEW-1')
        self.assertEqual(self.student.year_level, '2')

    def test_school_admin_cannot_edit_student_from_another_school(self):
        users = get_user_model()
        other_system_admin = users.objects.create_user(
            username='student-edit-other-system-admin', role='systemadmin',
        )
        other_school = School(code='OTHEREDIT', name='Other Edit School')
        other_school.save(actor=other_system_admin)
        other_student = users.objects.create_user(
            username='other-edit-target', role='student', school=other_school,
        )

        response = self.client.get(reverse(
            'superadmin:edit_student_superadmin', args=[other_student.pk],
        ))

        self.assertEqual(response.status_code, 404)

    def test_school_admin_can_assign_senior_high_department(self):
        response = self.client.post(self.url, {
            'first_name': 'Updated',
            'last_name': 'Senior High',
            'email': 'updated-shs@example.com',
            'student_id': 'SHS-1',
            'educational_level': 'shs',
            'year_level': '11',
            'department': str(self.shs_department.pk),
        })

        self.assertRedirects(response, reverse('superadmin:manage_students'))
        self.student.refresh_from_db()
        self.assertEqual(self.student.educational_level, 'shs')
        self.assertEqual(self.student.department_id, self.shs_department.pk)

    def test_school_admin_pages_are_not_cached(self):
        response = self.client.get(reverse('superadmin:manage_students'))
        self.assertEqual(response['Cache-Control'], 'private, no-store')

        self.client.logout()
        response = self.client.get(reverse('superadmin:manage_students'))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Cache-Control'], 'private, no-store')

    def test_manage_students_searches_student_id_and_uses_ascending_order(self):
        response = self.client.get(reverse('superadmin:manage_students'), {
            'student_search': self.student.student_id,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.student.student_id)
        self.assertNotContains(response, 'name="student_id_order"')

    def test_school_admin_can_update_profile_id_requirements(self):
        response = self.client.post(reverse('superadmin:school_settings'), {
            'action': 'identifier_lengths',
            'student_id_length': '8',
            'faculty_id_length': '10',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.school.refresh_from_db()
        self.assertEqual(self.school.student_id_length, 8)
        self.assertEqual(self.school.faculty_id_length, 10)
