"""Preview-bound, serialized CSV updates shared by faculty and department heads."""
import hashlib
import json

from django.core import signing
from django.db import transaction
from django.utils import timezone

from apps.core.models import User
from apps.faculty.models import ScheduleEvent


class ScheduleUploadConfirmationRequired(Exception):
    def __init__(self, changes, token):
        self.changes = changes
        self.token = token


class ScheduleUploadConflict(Exception):
    pass


FIELDS = ('title', 'offering_id', 'subject_code', 'section', 'units', 'lecture',
          'lab', 'extra_attributes', 'description', 'date', 'day_of_week',
          'start_month', 'end_month', 'recurrence_start_date', 'recurrence_end_date',
          'start_time', 'end_time', 'event_type')


def values_for(row):
    values = {field: row.get(field, {} if field == 'extra_attributes' else '') for field in FIELDS}
    values.update(location=row['room'], schedule_status=row['status'])
    return values


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def summary(values):
    return {key: str(values.get(key) or '') for key in (
        'offering_id', 'title', 'subject_code', 'section', 'date', 'day_of_week',
        'recurrence_start_date', 'recurrence_end_date', 'start_time', 'end_time', 'location')}


@transaction.atomic
def save_uploaded_schedule(faculty, rows, uploader, *, confirm=False, token='', template=None):
    # Serialize uploads against each other and student booking operations.
    User.objects.select_for_update().get(pk=faculty.user_id)
    all_events = list(ScheduleEvent.objects.select_for_update().filter(faculty=faculty).order_by('pk'))
    existing = [event for event in all_events if event.is_csv_upload and not event.recurring_parent_id]
    by_id = {event.offering_id: event for event in existing}
    incoming = {row['offering_id']: values_for(row) for row in rows}
    placement_fields = ('date', 'day_of_week', 'start_month', 'end_month',
                        'recurrence_start_date', 'recurrence_end_date', 'start_time', 'end_time')
    manual_placements = {tuple(getattr(e, field) for field in placement_fields)
                         for e in all_events if not e.is_csv_upload}
    if any(tuple(values.get(field) for field in placement_fields) in manual_placements
           for values in incoming.values()):
        raise ScheduleUploadConflict('A CSV entry matches an existing manual calendar placement. Review it before uploading.')
    if len(by_id) != len(existing) or len(incoming) != len(rows):
        raise ScheduleUploadConflict('Offering IDs are ambiguous. Review duplicate entries before uploading; no schedules were changed.')
    changes = {key: [] for key in ('added', 'updated', 'removed', 'unchanged')}
    for key, values in incoming.items():
        event = by_id.get(key)
        before = {field: getattr(event, field) for field in values} if event else None
        category = 'added' if event is None else 'unchanged' if before == values else 'updated'
        changes[category].append({'before': summary(before) if before else None,
                                  'after': summary(values), 'offering_id': key,
                                  'fields': [field for field in values if before and before[field] != values[field]],
                                  'details': [{'field':field, 'before':str(before[field]), 'after':str(values[field])}
                                              for field in values if before and before[field] != values[field]]})
    for key, event in by_id.items():
        if key not in incoming:
            changes['removed'].append({'before': summary(event.__dict__), 'after': None, 'offering_id': key})

    # Bind approval to actor, file content, template and all current event state.
    fingerprint = digest({'actor': uploader.pk, 'faculty': faculty.pk, 'rows': rows,
                          'template': template, 'events': [
                              {field.attname: getattr(event, field.attname) for field in event._meta.concrete_fields}
                              for event in all_events]})
    if not confirm:
        raise ScheduleUploadConfirmationRequired(changes, signing.dumps(fingerprint, salt='schedule-upload'))
    try:
        approved = signing.loads(token, salt='schedule-upload', max_age=900)
    except signing.BadSignature:
        raise ScheduleUploadConflict('Upload preview expired or is invalid. Choose the CSV again to review it.')
    if approved != fingerprint:
        raise ScheduleUploadConflict('The schedule, file, or template changed after preview. Choose the CSV again to review the latest changes.')

    # Missing rows are retained. A partial CSV must not remove prior classes.
    changed = changes['updated']
    if any(by_id[item['offering_id']].google_event_id for item in changed):
        raise ScheduleUploadConflict('A changed entry is linked to Google Calendar. Review it in the calendar before uploading. No schedules were changed.')
    for item in changed:
        event = by_id[item['offering_id']]
        if event.recurrence_excluded_dates or any(e.recurring_parent_id == event.pk for e in all_events):
            raise ScheduleUploadConflict('A changed class has edited occurrences. Review those edits before changing its uploaded schedule. No schedules were changed.')
    saved = []
    for item in changes['added'] + changed:
        key = item['offering_id']
        values = incoming[key]
        event = by_id.get(key)
        if event:
            for field, value in values.items():
                setattr(event, field, value)
            event.save(update_fields=[*values, 'updated_at'])
        else:
            event = ScheduleEvent.objects.create(faculty=faculty, uploaded_by=uploader,
                is_csv_upload=True, managed_by_facsync=True, sync_state='local', **values)
        saved.append(event)
    if saved:
        faculty.schedule_last_updated_at = timezone.now()
        faculty.save(update_fields=['schedule_last_updated_at'])
    return saved, len(changes['unchanged'])
