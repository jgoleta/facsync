import os
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse

from apps.core.models import School, User


@skipUnless(os.environ.get('DEPARTMENT_BROWSER_TESTS') == '1', 'Opt-in browser checks')
@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.signed_cookies')
class SchoolSettingsToastBrowserTests(StaticLiveServerTestCase):
    def test_locked_levels_are_preserved_and_bypassing_lock_shows_error_toast(self):
        operator = User.objects.create_user(username='toast-operator', role='systemadmin')
        school = School(code='TOAST', name='Toast School', educational_levels=['college', 'shs'])
        school.save(actor=operator)
        admin = User.objects.create_user(username='toast-admin', role='superadmin', school=school)
        User.objects.create_user(username='toast-student', role='student', school=school,
                                 educational_level='college')
        self.client.force_login(admin)
        from playwright.sync_api import expect, sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                context = browser.new_context()
                context.route('**/*', lambda route: route.continue_()
                              if route.request.url.startswith(self.live_server_url) else route.abort())
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME,
                                     'value': self.client.cookies[settings.SESSION_COOKIE_NAME].value,
                                     'url': self.live_server_url}])
                page = context.new_page()
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                url = self.live_server_url + reverse('superadmin:school_settings')
                page.goto(url)
                college = page.locator('input[type="checkbox"][name="educational_levels"][value="college"]')
                shs = page.locator('input[type="checkbox"][name="educational_levels"][value="shs"]')
                expect(college).to_be_checked()
                expect(college).to_be_disabled()
                expect(shs).to_be_enabled()
                expect(page.get_by_text('Cannot remove: students are assigned to this level.', exact=True)).to_be_visible()
                self.assertIn('college', college.evaluate(
                    '(input) => new FormData(input.form).getAll("educational_levels")'))
                # Simulate a stale or tampered page: server validation must still reject removal.
                college.evaluate('(input) => input.disabled = false')
                page.locator('input[type="hidden"][name="educational_levels"][value="college"]').evaluate('(input) => input.remove()')
                college.uncheck()
                with page.expect_response(lambda response: response.url == url
                                          and response.request.method == 'POST') as response:
                    page.get_by_role('button', name='Save Educational Levels', exact=True).click()
                self.assertEqual(response.value.status, 400)
                toast = page.locator('.management-toast.error')
                expect(toast).to_have_text(
                    'A level cannot be removed while students are assigned to it. '
                    'This does not change existing student profiles.'
                )
                expect(toast).to_be_visible()
                # Visibility alone does not catch a toast hidden by opacity: 0.
                expect(toast).to_have_css('opacity', '1')
                expect(page.get_by_role('button', name='Save Educational Levels', exact=True)).to_be_enabled()
                self.assertEqual(errors, [])
                page.reload()
                expect(college).to_be_checked()
                expect(college).to_be_disabled()
                shs.uncheck()
                with page.expect_response(lambda response: response.url == url
                                          and response.request.method == 'POST') as response:
                    page.get_by_role('button', name='Save Educational Levels', exact=True).click()
                self.assertEqual(response.value.status, 200)
                page.reload()
                expect(college).to_be_checked()
                expect(college).to_be_disabled()
                expect(shs).not_to_be_checked()
                self.assertEqual(errors, [])
            finally:
                browser.close()
