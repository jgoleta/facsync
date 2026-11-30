import os
from unittest import skipUnless
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse

from apps.core.models import School, SchoolDomain, User


@skipUnless(os.environ.get('DEPARTMENT_BROWSER_TESTS') == '1', 'Opt-in browser checks')
@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.signed_cookies')
class SuperAdminValidationBrowserTests(StaticLiveServerTestCase):
    def test_filters_actions_and_domain_validation_feedback(self):
        operator = User.objects.create_user(username='system-browser-operator', role='systemadmin')
        first = School(name='A school', code='ABROWSER'); first.save(actor=operator)
        second = School(name='Z school', code='ZBROWSER'); second.save(actor=operator)
        SchoolDomain(school=first, domain='browservalidation.edu.ph').save(actor=operator)
        User.objects.create_user(username='first-browser-admin', role='superadmin', school=first)
        for index in range(11):
            User.objects.create_user(username=f'system-browser-{index}', email=f'admin{index}@browser.edu.ph',
                role='superadmin', school=second)
        self.client.force_login(operator)
        from playwright.sync_api import expect, sync_playwright
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                context = browser.new_context()
                context.route('**/*', lambda route: route.continue_()
                    if route.request.url.startswith(self.live_server_url) else route.abort())
                context.add_cookies([{'name':settings.SESSION_COOKIE_NAME,
                    'value':self.client.cookies[settings.SESSION_COOKIE_NAME].value, 'url':self.live_server_url}])
                page = context.new_page()
                errors=[]; page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(self.live_server_url + reverse('systemadmin:manage_schooladmins'))
                page.locator('#system-school-filter').select_option(str(second.pk))
                expect(page.locator('#system-school-filter')).to_have_value(str(second.pk))
                expect(page.locator('tr[data-directory-row]')).to_have_count(10)
                self.assertEqual(parse_qs(urlsplit(page.url).query)['school'], [str(second.pk)])
                page.get_by_label('Next Registered School Admins page', exact=True).click()
                expect(page.locator('tr[data-directory-row]')).to_have_count(1)
                page.get_by_role('button', name='Deactivate', exact=True).click()
                expect(page.locator('.system-toast')).to_contain_text('School Admin deactivated.')
                expect(page.locator('#system-school-filter')).to_have_value(str(second.pk))
                expect(page.locator('tr[data-directory-row]')).to_have_count(1)
                expect(page.get_by_role('button', name='Reactivate', exact=True)).to_be_visible()
                self.assertEqual(parse_qs(urlsplit(page.url).query)['accounts_page'], ['2'])

                page.goto(self.live_server_url + reverse('systemadmin:manage_school'))
                page.locator(f'a[href="{reverse("systemadmin:school_edit", args=[first.pk])}"]').click()
                field = page.locator('#system-modal-body input[name="domains"]')
                expect(field).to_have_value('browservalidation.edu.ph')
                field.fill('gmail.com')
                confirmations=[]
                page.on('dialog', lambda dialog: (confirmations.append(dialog.message), dialog.accept()))
                page.locator('#system-modal-body button[type="submit"]').click()
                expect(page.locator('#system-modal-body .errorlist')).to_contain_text('Personal email')
                expect(page.locator('.system-toast.error')).to_be_visible()
                expect(page.locator('#system-modal-body form')).to_have_attribute('data-current-domain', 'browservalidation.edu.ph')
                self.assertEqual(len(confirmations), 1)
                page.locator('#system-modal-body input[name="domains"]').fill('correctedbrowser.edu.ph')
                page.locator('#system-modal-body button[type="submit"]').click()
                expect(page.locator('#system-form-modal')).not_to_be_visible()
                expect(page.locator('[data-system-directory]')).to_contain_text('correctedbrowser.edu.ph')
                self.assertEqual(len(confirmations), 2)
                expect(page.locator('.system-toast').filter(has_text='School updated.')).to_be_visible()

                page.goto(self.live_server_url + reverse('systemadmin:school_requests') + '?stage=approved&status=rejected')
                page.locator('#inquiry-stage').select_option('rejected')
                expect(page.locator('#inquiry-stage')).to_have_value('rejected')
                expect(page.locator('#request-status')).to_have_value('rejected')
                page.locator('#request-status').select_option('all')
                expect(page.locator('#request-status')).to_have_value('all')
                expect(page.locator('#inquiry-stage')).to_have_value('rejected')
                self.assertEqual(errors, [])
            finally:
                browser.close()
