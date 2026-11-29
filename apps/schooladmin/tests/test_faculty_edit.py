from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.core.models import College, Department, School
from apps.faculty.models import FacultyProfile


class FacultyEditTests(TestCase):
    def setUp(self):
        users = get_user_model()
        system_admin = users.objects.create_user(username='faculty-edit-system', role='systemadmin')
        self.school = School(code='FACEDIT', name='Faculty Edit School')
        self.school.save(actor=system_admin)
        college = College.objects.create(school=self.school, code='SCI', name='Science')
        department = Department.objects.create(
            school=self.school, college=college, code='BIO', name='Biology',
            student_levels=['college', 'shs'],
        )
        self.admin = users.objects.create_user(
            username='faculty-edit-admin', role='superadmin', school=self.school,
        )
        self.faculty_user = users.objects.create_user(
            username='faculty-edit-target', role='faculty', school=self.school,
            first_name='Old', last_name='Faculty', email='old-faculty@example.com',
            department=department, college='SCI',
        )
        self.faculty = FacultyProfile.objects.create(
            user=self.faculty_user, faculty_id='FAC-EDIT-1', college_id='SCI',
            office_location='Old Room',
        )
        self.client.force_login(self.admin)
        self.url = reverse('superadmin:edit_faculty_superadmin', args=[self.faculty_user.pk])

    def test_school_admin_can_edit_faculty_profile(self):
        response = self.client.post(self.url, {
            'faculty_id': self.faculty.faculty_id,
            'first_name': 'Updated',
            'last_name': 'Faculty',
            'email': 'updated-faculty@example.com',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.faculty_user.refresh_from_db()
        self.faculty.refresh_from_db()
        self.assertEqual(self.faculty_user.get_full_name(), 'Updated Faculty')
        self.assertEqual(self.faculty.office_location, 'Old Room')

    def test_manage_faculty_searches_faculty_id(self):
        response = self.client.get(reverse('superadmin:manage_faculty'), {
            'faculty_search': self.faculty.faculty_id,
        })

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.faculty.faculty_id)
