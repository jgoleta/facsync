import os
from unittest import skipUnless

from django.conf import settings
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse

from .test_announcement_dismissals import announcement_fixture


@skipUnless(os.environ.get('DEPARTMENT_BROWSER_TESTS') == '1', 'Opt-in browser checks')
@override_settings(SESSION_ENGINE='django.contrib.sessions.backends.signed_cookies')
class StudentAnnouncementModalBrowserTests(StaticLiveServerTestCase):
    def test_dashboard_has_no_popup_and_home_lists_active_announcements(self):
        _, _, student, _ = announcement_fixture()
        self.client.force_login(student)
        from playwright.sync_api import expect, sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            try:
                context = browser.new_context()
                context.route('**/*', lambda route: route.continue_()
                    if route.request.url.startswith(self.live_server_url) else route.abort())
                context.add_cookies([{'name': settings.SESSION_COOKIE_NAME,
                    'value': self.client.cookies[settings.SESSION_COOKIE_NAME].value, 'url': self.live_server_url}])
                page = context.new_page()
                page.goto(self.live_server_url + reverse('students:dashboard'))
                expect(page.locator('#announcementModal')).to_have_count(0)
                page.goto(self.live_server_url + reverse('students:home'))
                expect(page.locator('#activeAnnouncementsModal')).to_have_count(0)
                expect(page.locator('.student-announcements-list')).to_contain_text('First announcement')
            finally:
                browser.close()
