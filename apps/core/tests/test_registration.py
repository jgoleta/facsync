from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.conf import settings
from django.contrib.messages import get_messages
from django.contrib.messages.storage.fallback import FallbackStorage
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.core.adapters import FacSyncSocialAdapter
from apps.core.forms import FacultyProfileSetupForm, StudentProfileForm
from apps.core.models import DeptHeadInvite, FacultyInvite, School, User


class RegistrationTests(TestCase):
    def make_login(self, role=None, user=None):
        request = RequestFactory().get('/accounts/google/login/callback/')
        request.session = {} if role is None else {'registration_role': role}
        request._messages = FallbackStorage(request)
        user = user or User(email='new@example.com')
        sociallogin = SocialLogin(
            user=user,
            account=SocialAccount(
                provider='google', uid='google-registration-test',
                extra_data={'email': user.email, 'name': 'Test Faculty'},
            ),
        )
        return request, sociallogin

    def test_retired_faculty_urls_return_404_for_get_and_post(self):
        for url in (
            '/register/faculty/',
            '/register/faculty/pending/',
            '/register/faculty/pending-approval/',
        ):
            for method in ('get', 'post'):
                with self.subTest(url=url, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 404)

    def test_registration_page_offers_only_student_registration(self):
        response = self.client.get(reverse('core:register'))
        self.assertContains(response, reverse('core:register_student'))
        self.assertNotContains(response, '/register/faculty/')
        self.assertNotContains(response, '<h3>Faculty</h3>')

    def test_student_registration_still_starts_google_login(self):
        response = self.client.get(reverse('core:register_student'))
        self.assertRedirects(response, reverse('google_login'), fetch_redirect_response=False)
        self.assertEqual(self.client.session['registration_role'], 'student')

    def test_student_profile_setup_shows_only_levels_offered_by_school(self):
        operator = User.objects.create_user(username='level-test-operator', role='systemadmin')
        school = School(code='LEVEL_TEST', name='Level Test School', educational_levels=['shs', 'college'])
        school.save(actor=operator)
        student = User.objects.create_user(username='level-test-student', role='student', school=school)
        self.client.force_login(student)
        session = self.client.session
        session['student_profile_setup_allowed'] = True
        session.save()
        self.client.cookies[settings.SESSION_COOKIE_NAME] = session.session_key
        self.assertFalse(student.profile_completed)
        self.assertTrue(self.client.session.get('student_profile_setup_allowed'))

        response = self.client.get(reverse('core:student_profile_setup'))

        self.assertEqual(response.status_code, 200, getattr(response, 'url', ''))
        self.assertContains(response, 'value="shs"')
        self.assertContains(response, 'value="college"')
        self.assertNotContains(response, 'value="elementary"')
        self.assertNotContains(response, 'value="jhs"')

    def test_student_setup_requires_all_profile_fields(self):
        operator = User.objects.create_user(username='required-student-operator', role='systemadmin')
        school = School(code='REQUIRED_STUDENT', name='Required Student School', educational_levels=['shs'])
        school.save(actor=operator)
        student = User.objects.create_user(username='required-student', role='student', school=school)

        form = StudentProfileForm(data={}, instance=student, school=school)

        self.assertTrue(form.fields['student_id'].required)
        self.assertTrue(form.fields['educational_level'].required)
        self.assertTrue(form.fields['year_level'].required)
        self.assertFalse(form.is_valid())
        self.assertIn('student_id', form.errors)
        self.assertIn('educational_level', form.errors)
        self.assertIn('year_level', form.errors)

    def test_faculty_setup_rejects_blank_and_whitespace_fields(self):
        form = FacultyProfileSetupForm(data={'faculty_id': '   ', 'office_location': '   '})

        self.assertFalse(form.is_valid())
        self.assertIn('faculty_id', form.errors)
        self.assertIn('office_location', form.errors)

    def test_profile_setup_identifiers_reject_symbols(self):
        operator = User.objects.create_user(username='identifier-test-operator', role='systemadmin')
        school = School(code='IDENTIFIER_TEST', name='Identifier Test School', educational_levels=['college'])
        school.save(actor=operator)
        student = User.objects.create_user(username='identifier-test-student', role='student', school=school)

        student_form = StudentProfileForm(data={
            'student_id': 'STU-001', 'educational_level': 'college',
            'year_level': '1', 'department': '',
        }, instance=student, school=school)
        faculty_form = FacultyProfileSetupForm(data={
            'faculty_id': 'FAC_001', 'office_location': 'Room 1',
        })

        self.assertFalse(student_form.is_valid())
        self.assertIn('letters and numbers only', student_form.errors['student_id'][0])
        self.assertFalse(faculty_form.is_valid())
        self.assertIn('letters and numbers only', faculty_form.errors['faculty_id'][0])

    def test_completed_student_setup_redirects_but_incomplete_setup_is_resumable(self):
        operator = User.objects.create_user(username='profile-guard-operator', role='systemadmin')
        school = School(code='PROFILE_GUARD', name='Profile Guard School', educational_levels=['college'])
        school.save(actor=operator)
        student = User.objects.create_user(username='profile-guard-student', role='student', school=school)
        self.client.force_login(student)

        response = self.client.get(reverse('core:student_profile_setup'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Complete your profile')

        student.profile_completed = True
        student.save(update_fields=['profile_completed'])
        response = self.client.get(reverse('core:student_profile_setup'))

        self.assertRedirects(response, reverse('students:profile'), fetch_redirect_response=False)

    def test_assigned_faculty_can_resume_profile_setup_without_session_flag(self):
        operator = User.objects.create_user(username='faculty-guard-operator', role='systemadmin')
        school = School(code='FACULTY_GUARD', name='Faculty Guard School', educational_levels=['college'])
        school.save(actor=operator)
        faculty = User.objects.create_user(username='uninvited-faculty', role='faculty', school=school)
        self.client.force_login(faculty)

        response = self.client.get(reverse('core:faculty_profile_setup'))

        self.assertEqual(response.status_code, 200)

    def test_student_adapter_registration_remains_active(self):
        request, sociallogin = self.make_login(role='student')
        FacSyncSocialAdapter().pre_social_login(request, sociallogin)
        self.assertEqual(sociallogin.user.role, 'student')
        self.assertEqual(sociallogin.user.account_status, 'active')
        self.assertNotIn('registration_role', request.session)

    def test_stale_faculty_session_is_rejected_with_specific_message(self):
        request, sociallogin = self.make_login(role='faculty')
        request.session.update({
            'pending_faculty_email': 'new@example.com',
            'pending_faculty_name': 'Test Faculty',
            'pending_faculty_uid': 'google-registration-test',
        })
        with self.assertRaises(ImmediateHttpResponse) as caught:
            FacSyncSocialAdapter().pre_social_login(request, sociallogin)
        self.assertEqual(caught.exception.response.status_code, 302)
        self.assertEqual(caught.exception.response.url, reverse('core:register'))
        self.assertEqual([str(message) for message in get_messages(request)], [
            'Faculty self-registration is no longer available. If you were invited by a College Head or Super Admin, please check your email for an activation link, or contact them for an invite.'
        ])
        self.assertEqual(request.session, {})
        self.assertIsNone(sociallogin.user.pk)
        self.assertFalse(User.objects.exists())
        self.assertFalse(SocialAccount.objects.exists())

    def test_missing_or_invalid_registration_role_is_rejected(self):
        for role in (None, '', 'depthead', 'superadmin'):
            with self.subTest(role=role):
                request, sociallogin = self.make_login(role=role)
                with self.assertRaises(ImmediateHttpResponse) as caught:
                    FacSyncSocialAdapter().pre_social_login(request, sociallogin)
                self.assertEqual(caught.exception.response.url, reverse('core:register'))
                self.assertIsNone(sociallogin.user.pk)

    def test_unused_invites_activate_before_session_fallback(self):
        for model, role in ((FacultyInvite, 'faculty'), (DeptHeadInvite, 'depthead')):
            for session_role in (None, 'student', 'faculty'):
                with self.subTest(invite_role=role, session_role=session_role):
                    details = {'title': 'dean'} if role == 'depthead' else {}
                    invite = model.objects.create(
                        email='NEW@example.com', college='CCS', **details,
                    )
                    request, sociallogin = self.make_login(role=session_role)
                    FacSyncSocialAdapter().pre_social_login(request, sociallogin)
                    self.assertEqual(sociallogin.user.role, role)
                    self.assertEqual(sociallogin.user.account_status, 'active')
                    self.assertEqual(sociallogin.user.college, 'CCS')
                    if role == 'depthead':
                        self.assertEqual(sociallogin.user.title, 'dean')
                    self.assertFalse(model.objects.filter(pk=invite.pk).exists())
                    self.assertNotIn('registration_role', request.session)
                    self.assertEqual(list(get_messages(request)), [])

    def test_existing_pending_account_redirects_to_working_login_page(self):
        user = User.objects.create_user(
            username='pending-faculty', email='pending@example.com',
            role='faculty', account_status='pending',
        )
        request, sociallogin = self.make_login(user=user)
        with self.assertRaises(ImmediateHttpResponse) as caught:
            FacSyncSocialAdapter().pre_social_login(request, sociallogin)
        self.assertEqual(caught.exception.response.url, reverse('core:login'))
        self.assertEqual(self.client.get(caught.exception.response.url).status_code, 200)
        self.assertEqual([str(message) for message in get_messages(request)], [
            'Your registration is pending review. Please contact your College Head.'
        ])
        user.refresh_from_db()
        self.assertEqual(user.account_status, 'pending')


    def test_existing_declined_account_remains_blocked(self):
        user = User.objects.create_user(
            username='declined-faculty', email='declined@example.com',
            role='faculty', account_status='declined',
        )
        request, sociallogin = self.make_login(user=user)
        with self.assertRaises(ImmediateHttpResponse) as caught:
            FacSyncSocialAdapter().pre_social_login(request, sociallogin)
        self.assertEqual(caught.exception.response.url, reverse('core:login'))
        self.assertEqual([str(message) for message in get_messages(request)], [
            'Your registration was declined. Please contact your College Head.'
        ])
        user.refresh_from_db()
        self.assertEqual(user.account_status, 'declined')
