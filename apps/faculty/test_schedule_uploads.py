import csv
import io
import inspect
import json
from unittest.mock import Mock, patch
from datetime import date, time

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, RequestFactory
from apps.core.models import User
from apps.faculty.models import FacultyProfile, ScheduleEvent
from apps.faculty.services.schedule_uploads import (
    save_uploaded_schedule, ScheduleUploadConfirmationRequired, ScheduleUploadConflict,
)
from apps.faculty.views import _parse_schedule_csv, SCHEDULE_CSV_HEADERS
from apps.faculty.views import _event_values
from apps.faculty.services.event_validation import text_errors


class InputLimitTests(TestCase):
    def test_boundaries_and_required_values(self):
        self.assertEqual(text_errors('T' * 40, 'D' * 200, 'R' * 20), [])
        self.assertEqual(len(text_errors('T' * 41, 'D' * 201, 'R' * 21)), 3)
        self.assertEqual(len(text_errors(' ', '', ' ')), 2)

    def test_import_edit_and_conversion(self):
        event = ScheduleEvent(title='T' * 80, description='D' * 300, location='',
                              date=date(2026, 12, 1), google_event_id='google', managed_by_facsync=False)
        self.assertEqual(_event_values({}, existing=event)['title'], event.title)
        with self.assertRaises(ValueError):
            _event_values({'sync_to_google': True}, existing=event)
        with self.assertRaises(ValueError):
            _event_values({'sync_to_google': False}, existing=event)

    def test_any_invalid_row_rejects_entire_csv(self):
        def upload(titles):
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=SCHEDULE_CSV_HEADERS)
            writer.writeheader()
            for index, title in enumerate(titles):
                writer.writerow(dict(OFFERING_ID=str(index), SUBJECT_TITLE=title, SUBJ_CODE='CS',
                    ROOM='101', RECURRING_DAY='Monday', DAYFROM='2026-01-01', DAYTO='2026-06-30',
                    TIMEFROM='09:00', TIMETO='10:00'))
            return _parse_schedule_csv(SimpleUploadedFile('test.csv', stream.getvalue().encode()))
        with self.assertRaises(ValueError) as result:
            upload(['T' * 41, 'Valid'])
        self.assertIn('Row 2:', result.exception.args[0][0])
        with self.assertRaises(ValueError):
            upload(['T' * 41])
        self.assertEqual(len(upload(['Valid'])), 1)

    def test_legacy_mixed_rows_are_rejected(self):
        from apps.faculty.views import _parse_older_schedule_csv
        valid = dict(event_title='Class', short_description='', room_location='101',
                     recurring_day='Monday', start_month='1', end_month='6',
                     start_time='09:00', end_time='10:00', status_type='Class')
        with self.assertRaises(ValueError) as result:
            _parse_older_schedule_csv([valid, {**valid, 'room_location': 'R' * 21}])
        self.assertTrue(any('Row 3:' in error for error in result.exception.args[0]))


class ScheduleUploadTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='upload-test', role='faculty')
        self.faculty = FacultyProfile.objects.create(user=self.user, faculty_id='UPLOAD1', college_id='')
        self.row = dict(offering_id='A', title='Math', subject_code='M', section='1', units='3',
            lecture='3', lab='0', description='M 1', date=None, day_of_week='monday',
            start_month=1, end_month=6, recurrence_start_date=date(2026,1,1),
            recurrence_end_date=date(2026,6,30), start_time=time(9), end_time=time(10),
            room='101', status='Class', event_type='busy', extra_attributes={'NOTE':'original'})

    def preview(self, rows, **kwargs):
        with self.assertRaises(ScheduleUploadConfirmationRequired) as result:
            save_uploaded_schedule(self.faculty, rows, self.user, **kwargs)
        return result.exception

    def apply(self, rows):
        preview = self.preview(rows)
        return save_uploaded_schedule(self.faculty, rows, self.user, confirm=True, token=preview.token)

    def test_preview_does_not_write(self):
        self.preview([self.row])
        self.assertFalse(ScheduleEvent.objects.exists())

    def test_invalid_upload_does_not_save_or_sync(self):
        from apps.faculty import views
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=SCHEDULE_CSV_HEADERS)
        writer.writeheader()
        for index, title in enumerate(['Math', 'T' * 41]):
            writer.writerow(dict(OFFERING_ID=str(index), SUBJECT_TITLE=title, SUBJ_CODE='CS',
                ROOM='101', RECURRING_DAY='Monday', DAYFROM='2026-01-01', DAYTO='2026-06-30',
                TIMEFROM='09:00', TIMETO='10:00'))
        request = RequestFactory().post('/upload/', {
            'file': SimpleUploadedFile('test.csv', stream.getvalue().encode()),
            'confirm_upload': 'true', 'sync_to_google': 'true',
        })
        request.user = self.user
        with patch.object(views, '_faculty_for_request', return_value=self.faculty), \
             patch.object(views, '_faculty_schedule_template', return_value=None), \
             patch.object(views, '_save_uploaded_schedule') as save, \
             patch.object(views, 'create_google_event') as sync:
            response = inspect.unwrap(views.upload_schedule)(request)
        self.assertEqual(response.status_code, 400)
        self.assertIn('Row 3:', json.loads(response.content)['errors'][0])
        save.assert_not_called()
        sync.assert_not_called()
        self.assertFalse(ScheduleEvent.objects.exists())

    def test_template_save_blocked_for_either_uploader(self):
        from apps.depthead import views
        from apps.faculty.views import schedule_template_columns
        self.apply([self.row])
        request = RequestFactory().post('/template/', {'template_columns':json.dumps(schedule_template_columns())})
        request.user = self.user
        request.managed_scope = ''
        target = Mock()
        other = User.objects.create(username='admin-uploader', role='depthead')
        for uploader in (self.user, other):
            event = ScheduleEvent.objects.get()
            event.uploaded_by = uploader
            event.save()
            with patch.object(views, '_managed_unit', return_value=target), patch.object(views, 'has_role', return_value=False), patch.object(views.messages, 'error') as error:
                response = inspect.unwrap(views.save_schedule_template)(request)
                self.assertEqual(response.status_code, 302)
                error.assert_called_once_with(request, views.TEMPLATE_UPLOAD_LOCK_MESSAGE)
            target.save.assert_not_called()

    def test_manual_events_do_not_lock_template(self):
        from apps.depthead.views import _has_uploaded_schedules
        request = RequestFactory().get('/template/')
        request.managed_scope = ''
        self.apply([self.row])
        self.assertTrue(_has_uploaded_schedules(request))
        event = ScheduleEvent.objects.get()
        event.is_csv_upload = False
        event.save()
        self.assertFalse(_has_uploaded_schedules(request))

    def test_identical_upload_preserves_record(self):
        self.apply([self.row])
        before = ScheduleEvent.objects.values().get()
        saved, skipped = self.apply([self.row])
        self.assertEqual(saved, [])
        self.assertEqual(skipped, 1)
        self.assertEqual(ScheduleEvent.objects.values().get(), before)

    def test_update_preserves_id_and_uploader(self):
        self.apply([self.row])
        original = ScheduleEvent.objects.get()
        self.apply([{**self.row, 'room':'202', 'extra_attributes':{'NOTE':'updated'}}])
        changed = ScheduleEvent.objects.get()
        self.assertEqual(changed.pk, original.pk)
        self.assertEqual(changed.uploaded_by_id, original.uploaded_by_id)
        self.assertEqual(changed.extra_attributes, {'NOTE':'updated'})

    def test_stale_preview_rejected(self):
        first = self.preview([self.row])
        self.apply([{**self.row, 'room':'202'}])
        with self.assertRaises(ScheduleUploadConflict):
            save_uploaded_schedule(self.faculty, [self.row], self.user, confirm=True, token=first.token)
        self.assertEqual(ScheduleEvent.objects.get().location, '202')

    def test_missing_rows_kept(self):
        self.apply([self.row])
        self.apply([{**self.row, 'offering_id':'B', 'start_time':time(11), 'end_time':time(12)}])
        self.assertEqual(ScheduleEvent.objects.count(), 2)

    def test_changed_template_requires_new_preview(self):
        preview = self.preview([self.row], template={'version':1})
        with self.assertRaises(ScheduleUploadConflict):
            save_uploaded_schedule(self.faculty, [self.row], self.user,
                confirm=True, token=preview.token, template={'version':2})
        self.assertFalse(ScheduleEvent.objects.exists())

    def test_confirmation_cannot_be_reused_by_other_uploader(self):
        preview = self.preview([self.row])
        other = User.objects.create(username='other-uploader', role='depthead')
        with self.assertRaises(ScheduleUploadConflict):
            save_uploaded_schedule(self.faculty, [self.row], other, confirm=True, token=preview.token)
        self.assertFalse(ScheduleEvent.objects.exists())

    def test_linked_event_change_is_non_destructive(self):
        self.apply([self.row])
        event = ScheduleEvent.objects.get()
        event.google_event_id = 'linked'
        event.save()
        with self.assertRaises(ScheduleUploadConflict):
            self.apply([{**self.row, 'room':'new room'}])
        event.refresh_from_db()
        self.assertEqual(event.location, '101')
        self.assertEqual(event.google_event_id, 'linked')

    def test_edited_occurrences_protected(self):
        self.apply([self.row])
        event = ScheduleEvent.objects.get()
        event.recurrence_excluded_dates = ['2026-01-05']
        event.save()
        with self.assertRaises(ScheduleUploadConflict):
            self.apply([{**self.row, 'start_time':time(8)}])
        event.refresh_from_db()
        self.assertEqual(event.start_time, time(9))

    def test_custom_label_retains_value(self):
        columns = [{'key': key, 'label':key} for key in SCHEDULE_CSV_HEADERS if key != 'LAB']
        columns.append({'key':'CUSTOM_NOTE', 'label':'Renamed note'})
        data = dict(OFFERING_ID='A', SUBJ_CODE='M', SECTION='1', SUBJECT_TITLE='Math',
            DAYFROM='2026-01-01', DAYTO='2026-06-30', TIMEFROM='09:00', TIMETO='10:00',
            RECURRING_DAY='Monday', ROOM='101', CUSTOM_NOTE='retained')
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow([c['label'] for c in columns])
        writer.writerow([data.get(c['key'], '') for c in columns])
        parsed = _parse_schedule_csv(SimpleUploadedFile('test.csv', stream.getvalue().encode()), {'columns':columns})
        self.assertEqual(parsed[0]['extra_attributes'], {'NOTE':'retained'})
