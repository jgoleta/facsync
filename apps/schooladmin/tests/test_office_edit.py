from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.core.models import Office, School


class OfficeEditTests(TestCase):
    def setUp(self):
        users = get_user_model()
        system_admin = users.objects.create_user(username='office-edit-system', role='systemadmin')
        self.school = School(
            code='OFFEDIT', name='Office Edit School', educational_levels=['college', 'shs'],
        )
        self.school.save(actor=system_admin)
        self.admin = users.objects.create_user(
            username='office-edit-admin', role='superadmin', school=self.school,
        )
        self.office = Office.objects.create(
            school=self.school, code='OSA', name='Student Affairs', student_levels=['college'],
        )
        self.client.force_login(self.admin)
        self.url = reverse('superadmin:edit_office', args=[self.office.pk])

    def test_school_admin_can_edit_office_details_and_levels(self):
        response = self.client.post(self.url, {
            'name': 'Student Support Services',
            'code': 'CHANGED',
            'student_levels': ['college', 'shs'],
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()['success'])
        self.office.refresh_from_db()
        self.assertEqual(self.office.name, 'Student Support Services')
        self.assertEqual(self.office.code, 'OSA')
        self.assertEqual(self.office.student_levels, ['shs', 'college'])

    def test_manage_offices_uses_full_edit_modal(self):
        response = self.client.get(reverse('superadmin:manage_offices'))

        self.assertContains(response, 'Edit Office')
        self.assertContains(response, 'Office codes cannot be changed')
        self.assertContains(response, reverse('superadmin:edit_office', args=[self.office.pk]))
