import secrets
import calendar
import uuid
import logging
from datetime import date, datetime, time, timedelta
from hmac import compare_digest
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import requests
from django.conf import settings
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from apps.core.services import notify_faculty_status_subscribers

from apps.faculty.models import (
    ConsultationRequest,
    FacultyProfile,
    GoogleCalendarConnection,
    ScheduleEvent,
    StatusHistory,
)

from .schedule_conflicts import (
    eligible_schedule_events, schedule_intervals, occurrence_interval, occurs_on,
)


GOOGLE_AUTH_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
GOOGLE_TOKEN_URL = 'https://oauth2.googleapis.com/token'
GOOGLE_USERINFO_URL = 'https://www.googleapis.com/oauth2/v3/userinfo'
GOOGLE_CALENDAR_URL = 'https://www.googleapis.com/calendar/v3'
GOOGLE_CALENDAR_SCOPE = getattr(
    settings,
    'GOOGLE_CALENDAR_SCOPE',
    'https://www.googleapis.com/auth/calendar.events',
)
REQUIRED_CALENDAR_SCOPE = 'https://www.googleapis.com/auth/calendar.events'
logger = logging.getLogger(__name__)


def _diagnostic_scopes(value):
    """Only log recognized scope names, never arbitrary token-response values."""
    if not isinstance(value, str):
        return 'not_reported'
    allowed = {
        'openid', 'email', 'profile',
        'https://www.googleapis.com/auth/userinfo.email',
        'https://www.googleapis.com/auth/userinfo.profile',
        'https://www.googleapis.com/auth/calendar',
        'https://www.googleapis.com/auth/calendar.events',
        'https://www.googleapis.com/auth/calendar.readonly',
        'https://www.googleapis.com/auth/calendar.events.readonly',
    }
    return ','.join(sorted({scope if scope in allowed else 'other_scope'
                            for scope in value.split()})) or 'empty'


def _userinfo_error_reason(response):
    """Allowlist machine error codes; do not log bodies or error descriptions."""
    try:
        payload = response.json()
    except ValueError:
        return 'non_json_response'
    error = payload.get('error') if isinstance(payload, dict) else None
    candidates = [error] if isinstance(error, str) else []
    if isinstance(error, dict):
        candidates.append(error.get('status'))
        errors = error.get('errors')
        if isinstance(errors, list):
            candidates.extend(item.get('reason') for item in errors if isinstance(item, dict))
    allowed = {'invalid_token', 'invalid_credentials', 'insufficient_scope',
               'insufficientPermissions', 'authError', 'UNAUTHENTICATED',
               'PERMISSION_DENIED', 'rateLimitExceeded', 'backendError'}
    return next((value for value in candidates if isinstance(value, str) and value in allowed),
                'unclassified')


class GoogleCalendarError(Exception):
    pass


def _client_credentials():
    """Return configured Google OAuth client credentials or raise a clear error."""
    client_id = getattr(settings, 'GOOGLE_CLIENT_ID', '')
    client_secret = getattr(settings, 'GOOGLE_CLIENT_SECRET', '')
    if not client_id or not client_secret:
        raise GoogleCalendarError('Google Calendar credentials are not configured.')
    return client_id, client_secret


def _oauth_scopes():
    """Return the configured OAuth scopes with the Calendar scope guaranteed."""
    configured = GOOGLE_CALENDAR_SCOPE if isinstance(GOOGLE_CALENDAR_SCOPE, str) else ''
    scopes = list(dict.fromkeys(configured.split()))
    if REQUIRED_CALENDAR_SCOPE not in scopes:
        scopes.append(REQUIRED_CALENDAR_SCOPE)
    return scopes


def callback_url(request):
    """Return the configured OAuth callback URL for the current deployment."""
    configured_url = getattr(settings, 'GOOGLE_CALENDAR_REDIRECT_URI', '')
    if configured_url:
        return configured_url
    callback_path = reverse('faculty:calendar_connect')
    build_absolute_uri = getattr(request, 'build_absolute_uri', None)
    if callable(build_absolute_uri):
        return build_absolute_uri(callback_path)
    # Keep OAuth URL generation usable for non-request callers when an
    # explicit redirect URI was not configured.
    return f"{getattr(settings, 'SITE_URL', '').rstrip('/')}{callback_path}"


def start_oauth(request):
    """Build the Google consent URL and store a CSRF-resistant OAuth state value."""
    client_id, _ = _client_credentials()
    state = secrets.token_urlsafe(32)
    request.session['google_calendar_oauth_state'] = state
    params = {
        'client_id': client_id,
        'redirect_uri': callback_url(request),
        'response_type': 'code',
        'scope': ' '.join(_oauth_scopes()),
        'access_type': 'offline',
        'prompt': 'select_account consent',
        'login_hint': request.user.email,
        'include_granted_scopes': 'true',
        'state': state,
    }
    return f'{GOOGLE_AUTH_URL}?{urlencode(params)}'


def _token_request(data):
    """Send a token request to Google and convert failures to a service error."""
    try:
        response = requests.post(GOOGLE_TOKEN_URL, data=data, timeout=20)
    except requests.RequestException as exc:
        raise GoogleCalendarError('Unable to contact Google OAuth.') from exc
    if not response.ok:
        try:
            details = response.json()
        except ValueError:
            details = {}
        reason = details.get('error_description') or details.get('error')
        suffix = f': {reason}' if reason else ''
        raise GoogleCalendarError(f'Google OAuth token exchange failed{suffix}.')
    return response.json()


def finish_oauth(request, code, state):
    """Exchange an authorization code, validate the account, and save its tokens."""
    expected_state = request.session.pop('google_calendar_oauth_state', None)
    if not expected_state or not state or not compare_digest(expected_state, state):
        raise GoogleCalendarError('Invalid Google OAuth state.')

    client_id, client_secret = _client_credentials()
    token_data = _token_request({
        'code': code,
        'client_id': client_id,
        'client_secret': client_secret,
        'redirect_uri': callback_url(request),
        'grant_type': 'authorization_code',
    })
    access_token = token_data.get('access_token')
    if not access_token:
        raise GoogleCalendarError('Google did not return an access token.')

    diagnostic_id = secrets.token_hex(6)
    # Warning level makes these temporary diagnostics visible without DEBUG=True.
    logger.warning('calendar_oauth_diagnostic ref=%s stage=token_exchange requested_scopes=%s granted_scopes=%s',
                   diagnostic_id, _diagnostic_scopes(' '.join(_oauth_scopes())),
                   _diagnostic_scopes(token_data.get('scope')))
    granted_scopes = token_data.get('scope')
    if isinstance(granted_scopes, str) and REQUIRED_CALENDAR_SCOPE not in granted_scopes.split():
        raise GoogleCalendarError(
            'Google did not grant the Calendar scope. Select Allow on the Google consent screen '
            'and connect Google Calendar again.'
        )
    try:
        userinfo_response = requests.get(
            GOOGLE_USERINFO_URL,
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=20,
        )
    except requests.RequestException as exc:
        reason = 'timeout' if isinstance(exc, requests.Timeout) else 'request_error'
        logger.warning('calendar_oauth_diagnostic ref=%s stage=userinfo outcome=failed reason=%s',
                       diagnostic_id, reason)
        raise GoogleCalendarError('Unable to verify the Google account.') from exc
    if not userinfo_response.ok:
        logger.warning('calendar_oauth_diagnostic ref=%s stage=userinfo outcome=failed http_status=%s reason=%s',
                       diagnostic_id, userinfo_response.status_code,
                       _userinfo_error_reason(userinfo_response))
        raise GoogleCalendarError('Unable to verify the Google account.')

    logger.warning('calendar_oauth_diagnostic ref=%s stage=userinfo outcome=http_success http_status=%s',
                   diagnostic_id, userinfo_response.status_code)
    userinfo = userinfo_response.json()
    google_email = (userinfo.get('email') or '').casefold()
    local_email = (request.user.email or '').casefold()
    if not google_email or google_email != local_email:
        raise GoogleCalendarError('Connect the same Google account used for FacSync.')

    existing = GoogleCalendarConnection.objects.filter(user=request.user).first()
    refresh_token = token_data.get('refresh_token') or (existing.refresh_token if existing else '')
    expires_in = int(token_data.get('expires_in', 3600))
    connection, _ = GoogleCalendarConnection.objects.update_or_create(
        user=request.user,
        defaults={
            'google_user_id': userinfo.get('sub', ''),
            'calendar_id': existing.calendar_id if existing else 'primary',
            'access_token': access_token,
            'refresh_token': refresh_token,
            'token_expires_at': timezone.now() + timedelta(seconds=expires_in),
        },
    )
    return connection


def _refresh_access_token(connection):
    """Refresh an expired access token and persist the replacement token."""
    if not connection.refresh_token:
        raise GoogleCalendarError('Google authorization has expired. Reconnect Google Calendar.')
    client_id, client_secret = _client_credentials()
    token_data = _token_request({
        'client_id': client_id,
        'client_secret': client_secret,
        'refresh_token': connection.refresh_token,
        'grant_type': 'refresh_token',
    })
    if not token_data.get('access_token'):
        raise GoogleCalendarError('Google authorization has expired. Reconnect Google Calendar.')
    connection.access_token = token_data['access_token']
    connection.token_expires_at = timezone.now() + timedelta(
        seconds=int(token_data.get('expires_in', 3600))
    )
    connection.save(update_fields=['access_token', 'token_expires_at', 'updated_at'])
    return connection.access_token


def _access_token(connection, force_refresh=False):
    """Return a usable access token, refreshing it when it is near expiry."""
    if not force_refresh and connection.token_expires_at:
        if connection.token_expires_at > timezone.now() + timedelta(seconds=60):
            return connection.access_token
    if not force_refresh and connection.access_token and not connection.refresh_token:
        return connection.access_token
    return _refresh_access_token(connection)


def google_request(connection, method, path, **kwargs):
    """Make an authenticated Calendar API request with refresh and retry handling."""
    url = f'{GOOGLE_CALENDAR_URL}{path}'
    force_refresh = False
    for attempt in range(3):
        headers = kwargs.pop('headers', {}).copy()
        headers['Authorization'] = f'Bearer {_access_token(connection, force_refresh=force_refresh)}'
        try:
            response = requests.request(method, url, headers=headers, timeout=20, **kwargs)
        except requests.RequestException as exc:
            if attempt == 2:
                raise GoogleCalendarError('Unable to contact Google Calendar.') from exc
            continue
        if response.status_code == 401 and attempt == 0:
            force_refresh = True
            continue
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            continue
        if not response.ok:
            try:
                details = response.json()
            except ValueError:
                details = {}
            reason = (details.get('error') or {}).get('message') if isinstance(details.get('error'), dict) else details.get('error_description')
            if response.status_code == 403 and reason and 'insufficient authentication scopes' in reason.casefold():
                raise GoogleCalendarError(
                    'Google Calendar authorization is missing the Calendar scope. '
                    'Disconnect Google Calendar and connect it again.'
                )
            suffix = f': {reason}' if reason else ''
            raise GoogleCalendarError(
                f'Google Calendar request failed ({response.status_code}){suffix}.'
            )
        return response
    raise GoogleCalendarError('Google Calendar authorization failed.')


def list_google_events(connection, *, time_min=None, time_max=None):
    """Fetch events in explicit bounds, or the configured synchronization window."""
    events = []
    page_token = None
    while True:
        params = {
            'singleEvents': 'true',
            'showDeleted': 'false',
            'showHiddenInvitations': 'true',
            'maxResults': 2500,
            'orderBy': 'startTime',
            'timeZone': getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE),
            'timeMin': time_min or (
                timezone.now() - timedelta(
                    days=getattr(settings, 'GOOGLE_CALENDAR_SYNC_PAST_DAYS', 1)
                )
            ).isoformat(),
            'timeMax': time_max or (
                timezone.now() + timedelta(
                    days=getattr(settings, 'GOOGLE_CALENDAR_SYNC_FUTURE_DAYS', 60)
                )
            ).isoformat(),
        }
        if page_token:
            params['pageToken'] = page_token
        response = google_request(
            connection,
            'GET',
            f'/calendars/{connection.calendar_id}/events',
            params=params,
        )
        payload = response.json()
        events.extend(payload.get('items', []))
        page_token = payload.get('nextPageToken')
        if not page_token:
            return events


def _parse_google_datetime(value):
    """Parse a Google timestamp and convert it to the configured calendar timezone."""
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    calendar_timezone = ZoneInfo(
        getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
    )
    return timezone.localtime(parsed, calendar_timezone)


def _google_event_values(item, existing=None):
    """Map a Google event response into fields used by a local schedule event."""
    start = item.get('start') or {}
    end = item.get('end') or {}
    if start.get('date'):
        event_date = date.fromisoformat(start['date'])
        start_time = None
        end_time = None
    elif start.get('dateTime'):
        start_dt = _parse_google_datetime(start['dateTime'])
        end_dt = _parse_google_datetime(end['dateTime']) if end.get('dateTime') else None
        event_date = start_dt.date()
        start_time = start_dt.time().replace(tzinfo=None)
        end_time = end_dt.time().replace(tzinfo=None) if end_dt else None
    else:
        return None

    event_type = (existing.event_type if existing else None) or 'busy'
    if item.get('eventType') == 'outOfOffice':
        event_type = 'on-leave'
    return {
        'title': (item.get('summary') or 'Untitled event')[:128],
        'description': item.get('description') or '',
        'location': (item.get('location') or '')[:128],
        'event_type': event_type,
        'date': event_date,
        'start_time': start_time,
        'end_time': end_time,
    }


def google_event_payload(event):
    """Build the Google Calendar request body for a local schedule event."""
    payload = {
        'summary': event.title,
        'description': event.description or '',
    }
    if event.location:
        payload['location'] = event.location
    if event.pk:
        payload['extendedProperties'] = {
            'private': {
                'facsync_type': 'schedule',
                'facsync_id': str(event.pk),
            }
        }
    tz_name = getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
    event_date = event.date
    if not event_date and event.day_of_week and event.start_month and event.end_month:
        range_start = event.recurrence_start_date
        range_end = event.recurrence_end_date
        if not range_start or not range_end:
            today = timezone.localdate()
            start_year = today.year
            end_year = start_year + (1 if event.end_month < event.start_month else 0)
            range_start = date(start_year, event.start_month, 1)
            range_end = date(end_year, event.end_month, calendar.monthrange(end_year, event.end_month)[1])
            if range_end < today:
                range_start = range_start.replace(year=range_start.year + 1)
                range_end = range_end.replace(year=range_end.year + 1)
        weekday_index = dict(ScheduleEvent.WEEKDAY_CHOICES).keys()
        weekday_index = list(weekday_index).index(event.day_of_week)
        event_date = range_start + timedelta(days=(weekday_index - range_start.weekday()) % 7)
        if event_date > range_end:
            raise GoogleCalendarError('The recurring weekday does not occur in the selected month range.')
        google_weekday = ('MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU')[weekday_index]
        occurrence_count = ((range_end - event_date).days // 7) + 1
        payload['recurrence'] = [
            f'RRULE:FREQ=WEEKLY;BYDAY={google_weekday};COUNT={occurrence_count}'
        ]
        excluded_dates = event.recurrence_excluded_dates or []
        if excluded_dates:
            if event.event_type == 'on-leave' or not event.start_time:
                payload['recurrence'].append(
                    'EXDATE;VALUE=DATE:' + ','.join(
                        value.replace('-', '') for value in excluded_dates
                    )
                )
            else:
                payload['recurrence'].append(
                    f'EXDATE;TZID={tz_name}:' + ','.join(
                        f'{value.replace("-", "")}T{event.start_time.strftime("%H%M%S")}'
                        for value in excluded_dates
                    )
                )
    if not event_date:
        raise GoogleCalendarError('Google Calendar sync requires a date or recurring weekday with a month range.')
    if event.event_type == 'on-leave' or not event.start_time:
        payload['start'] = {'date': event_date.isoformat()}
        payload['end'] = {'date': (event_date + timedelta(days=1)).isoformat()}
        return payload

    start = datetime.combine(event_date, event.start_time)
    end_time = event.end_time or (event.start_time + timedelta(hours=1))
    end = datetime.combine(event_date, end_time)
    if end <= start:
        end += timedelta(days=1)
    current_timezone = ZoneInfo(tz_name)
    payload['start'] = {
        'dateTime': timezone.make_aware(start, current_timezone).isoformat(),
        'timeZone': tz_name,
    }
    payload['end'] = {
        'dateTime': timezone.make_aware(end, current_timezone).isoformat(),
        'timeZone': tz_name,
    }
    return payload


def create_google_event(connection, event):
    """Create a local schedule event in the faculty member's Google Calendar."""
    response = google_request(
        connection,
        'POST',
        f'/calendars/{connection.calendar_id}/events',
        json=google_event_payload(event),
    )
    return response.json()


def consultation_event_payload(consultation):
    """Build an organizer-only Calendar event for a consultation."""
    student_name = consultation.user.get_full_name() or consultation.user.email or 'Student'
    payload = {
        'summary': f'FacSync consultation with {student_name}',
        'attendees': [],
        'description': (
            f'Request ID: {consultation.request_id}\n'
            f'{consultation.faculty_note or "Consultation scheduled through FacSync."}'
        ),
    }
    if consultation.start_time:
        tz_name = getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
        start = datetime.combine(consultation.date, consultation.start_time)
        end = datetime.combine(consultation.date, consultation.end_time) if consultation.end_time else start + timedelta(hours=1)
        if end <= start:
            end += timedelta(days=1)
        current_timezone = ZoneInfo(tz_name)
        payload['start'] = {
            'dateTime': timezone.make_aware(start, current_timezone).isoformat(),
            'timeZone': tz_name,
        }
        payload['end'] = {
            'dateTime': timezone.make_aware(end, current_timezone).isoformat(),
            'timeZone': tz_name,
        }
    else:
        payload['start'] = {'date': consultation.date.isoformat()}
        payload['end'] = {'date': (consultation.date + timedelta(days=1)).isoformat()}
    payload['extendedProperties'] = {
        'private': {
            'facsync_type': 'consultation',
            'facsync_id': str(consultation.request_id),
        }
    }
    return payload


def consultation_conference_request():
    """Request a new Google Meet conference for a Calendar event."""
    return {
        'createRequest': {
            'requestId': uuid.uuid4().hex,
            'conferenceSolutionKey': {'type': 'hangoutsMeet'},
        },
    }


def create_consultation_event(connection, consultation):
    """Create or update the Calendar event for an approved consultation."""
    if consultation.google_event_id:
        return update_consultation_event(connection, consultation)
    payload = consultation_event_payload(consultation)
    if consultation.consultation_type == 'online':
        payload['conferenceData'] = consultation_conference_request()
    response = google_request(
        connection,
        'POST',
        f'/calendars/{connection.calendar_id}/events',
        params=(
            {'sendUpdates': 'none', 'conferenceDataVersion': 1}
            if consultation.consultation_type == 'online'
            else {'sendUpdates': 'none'}
        ),
        json=payload,
    )
    event = response.json()
    return event


def consultation_meet_link(google_event):
    """Extract the Meet URL returned by Google Calendar."""
    if not isinstance(google_event, dict):
        return ''
    if google_event.get('hangoutLink'):
        return google_event['hangoutLink']
    for entry_point in (google_event.get('conferenceData') or {}).get('entryPoints', []):
        if entry_point.get('entryPointType') == 'video' and entry_point.get('uri'):
            return entry_point['uri']
    return ''


def refresh_consultation_meet_link(connection, consultation):
    """Poll an approved consultation event and persist its Meet URL."""
    if (
        consultation.status != 'approved'
        or consultation.consultation_type != 'online'
        or not consultation.google_event_id
    ):
        return consultation.google_meet_link
    try:
        path = f'/calendars/{consultation.google_calendar_id or connection.calendar_id}/events/{consultation.google_event_id}'
        event = google_request(connection, 'GET', path).json()
        link = consultation_meet_link(event)
        if not link:
            create_request = (event.get('conferenceData') or {}).get('createRequest') or {}
            state = (create_request.get('status') or {}).get('statusCode')
            if state != 'pending':
                event = google_request(
                    connection,
                    'PATCH',
                    path,
                    params={'sendUpdates': 'none', 'conferenceDataVersion': 1},
                    json={'conferenceData': consultation_conference_request()},
                ).json()
                link = consultation_meet_link(event)
        if link and link != consultation.google_meet_link:
            consultation.google_meet_link = link
            consultation.calendar_sync_status = 'synced'
            consultation.calendar_sync_error = ''
            consultation.save(update_fields=[
                'google_meet_link', 'calendar_sync_status',
                'calendar_sync_error', 'updated_at',
            ])
    except GoogleCalendarError as exc:
        consultation.calendar_sync_status = 'failed'
        consultation.calendar_sync_error = str(exc)
        consultation.save(update_fields=['calendar_sync_status', 'calendar_sync_error', 'updated_at'])
    return consultation.google_meet_link


def update_consultation_event(connection, consultation):
    """Update the existing Google Calendar event for a consultation."""
    response = google_request(
        connection,
        'PATCH',
        f'/calendars/{connection.calendar_id}/events/{consultation.google_event_id}',
        params={'sendUpdates': 'none'},
        json=consultation_event_payload(consultation),
    )
    return response.json()


def delete_consultation_event(connection, consultation):
    """Delete a consultation event, treating an already-deleted event as complete."""
    if not consultation.google_event_id:
        return
    try:
        google_request(
            connection,
            'DELETE',
            f'/calendars/{consultation.google_calendar_id or connection.calendar_id}/events/{consultation.google_event_id}',
            params={'sendUpdates': 'none'},
        )
    except GoogleCalendarError as exc:
        # Google may report an event that was removed elsewhere as either 404
        # or 410. In both cases the requested end state is already satisfied.
        if not any(code in str(exc) for code in ('(404)', '(410)')):
            raise


def calendar_sync_enabled(user):
    """Return whether a faculty member has both an active connection and sync enabled."""
    faculty = FacultyProfile.objects.filter(user=user).first()
    return bool(faculty and GoogleCalendarConnection.objects.filter(user=user).exists())


def consultation_has_calendar_conflict(connection, consultation):
    """Return true when a non-transparent Google event overlaps the request."""
    if not consultation.start_time:
        return False
    start = datetime.combine(consultation.date, consultation.start_time)
    end = datetime.combine(consultation.date, consultation.end_time) if consultation.end_time else start + timedelta(hours=1)
    if end <= start:
        end += timedelta(days=1)
    tz_name = getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
    local_tz = ZoneInfo(tz_name)
    requested_start = timezone.make_aware(start, local_tz)
    requested_end = timezone.make_aware(end, local_tz)
    for item in list_google_events(connection):
        if item.get('status') == 'cancelled' or item.get('transparency') == 'transparent':
            continue
        if (
            item.get('extendedProperties', {}).get('private', {}).get('facsync_id')
            == str(consultation.request_id)
        ):
            continue
        values = _google_event_values(item)
        if not values or not values['start_time']:
            if values and values['date'] == consultation.date:
                return True
            continue
        event_start = timezone.make_aware(
            datetime.combine(values['date'], values['start_time']), local_tz
        )
        event_end = timezone.make_aware(
            datetime.combine(values['date'], values['end_time'] or values['start_time']),
            local_tz,
        )
        if event_end <= event_start:
            event_end += timedelta(days=1)
        if event_start < requested_end and requested_start < event_end:
            return True
    return False


def update_google_event(connection, event):
    """Update an existing local schedule event in Google Calendar."""
    response = google_request(
        connection,
        'PUT',
        f'/calendars/{connection.calendar_id}/events/{event.google_event_id}',
        json=google_event_payload(event),
    )
    return response.json()


def delete_google_event(connection, event):
    """Delete a local schedule event from Google Calendar when it still exists."""
    if not event.google_event_id:
        return
    try:
        google_request(
            connection,
            'DELETE',
            f'/calendars/{connection.calendar_id}/events/{event.google_event_id}',
        )
    except GoogleCalendarError as exc:
        # A record already deleted in Google is already in the desired state.
        if not any(code in str(exc) for code in ('(404)', '(410)')):
            raise


def delete_google_event_instance(connection, recurring_event_id, occurrence_date):
    """Delete one occurrence of a recurring Google Calendar event."""
    tz_name = getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
    calendar_timezone = ZoneInfo(tz_name)
    start = timezone.make_aware(datetime.combine(occurrence_date, time.min), calendar_timezone)
    end = start + timedelta(days=1)
    response = google_request(
        connection,
        'GET',
        f'/calendars/{connection.calendar_id}/events',
        params={
            'singleEvents': 'true',
            'showDeleted': 'false',
            'maxResults': 100,
            'timeMin': start.isoformat(),
            'timeMax': end.isoformat(),
            'timeZone': tz_name,
        },
    )
    for item in response.json().get('items', []):
        if item.get('recurringEventId') != recurring_event_id:
            continue
        item_start = item.get('start') or {}
        item_date = item_start.get('date')
        if not item_date and item_start.get('dateTime'):
            item_date = _parse_google_datetime(item_start['dateTime']).date().isoformat()
        if item_date != occurrence_date.isoformat():
            continue
        google_request(
            connection,
            'DELETE',
            f'/calendars/{connection.calendar_id}/events/{item["id"]}',
        )
        return True
    return False


def sync_google_calendar(user):
    """Pull calendar data, reconcile local records, update status, and record sync time."""
    connection = GoogleCalendarConnection.objects.filter(user=user).first()
    if connection is None:
        raise GoogleCalendarError('Connect Google Calendar before syncing.')
    faculty = FacultyProfile.objects.get(user=user)
    try:
        google_events = list_google_events(connection)
        seen_ids = set()
        imported_event_ids = set()
        consultation_event_ids = set()

        for item in google_events:
            if item.get('status') == 'cancelled' or not item.get('id'):
                continue
            event_id = item['id']
            recurring_event_id = item.get('recurringEventId')
            if recurring_event_id:
                # list_google_events() expands recurring Google events into
                # individual instances. FacSync already renders the local
                # recurring master, so importing each instance would show a
                # duplicate event on every matching day.
                recurring_master = ScheduleEvent.objects.filter(
                    faculty=faculty,
                    google_calendar_id=connection.calendar_id,
                    google_event_id=recurring_event_id,
                    date__isnull=True,
                    managed_by_facsync=True,
                ).first()
                if not recurring_master:
                    recurring_values = _google_event_values(item)
                    occurrence_date = recurring_values['date'] if recurring_values else None
                    if recurring_values and occurrence_date:
                        candidates = ScheduleEvent.objects.filter(
                            faculty=faculty,
                            is_csv_upload=True,
                            uploaded_by_id=faculty.user_id,
                            google_event_id__isnull=True,
                            date__isnull=True,
                            title=recurring_values['title'],
                            start_time=recurring_values['start_time'],
                            end_time=recurring_values['end_time'],
                        )
                        recurring_master = next(
                            (candidate for candidate in candidates if occurs_on(candidate, occurrence_date)),
                            None,
                        )
                        if recurring_master:
                            recurring_master.google_event_id = recurring_event_id
                            recurring_master.google_calendar_id = connection.calendar_id
                            recurring_master.sync_state = 'synced'
                            recurring_master.sync_error = ''
                            recurring_master.save(update_fields=[
                                'google_event_id', 'google_calendar_id', 'sync_state',
                                'sync_error', 'updated_at',
                            ])
                if recurring_master:
                    ScheduleEvent.objects.filter(
                        faculty=faculty,
                        google_calendar_id=connection.calendar_id,
                        google_event_id=event_id,
                    ).exclude(pk=recurring_master.pk).delete()
                    continue
            private = (item.get('extendedProperties') or {}).get('private') or {}
            event_kind = private.get('facsync_type')
            event = ScheduleEvent.objects.filter(
                faculty=faculty,
                google_calendar_id=connection.calendar_id,
                google_event_id=event_id,
            ).first()
            values = _google_event_values(item, existing=event)
            if values is None:
                continue

            if event is None:
                event = ScheduleEvent.objects.filter(
                    faculty=faculty,
                    is_csv_upload=True,
                    uploaded_by_id=faculty.user_id,
                    google_event_id__isnull=True,
                    date=values['date'],
                    title=values['title'],
                    start_time=values['start_time'],
                    end_time=values['end_time'],
                    location=values['location'],
                ).first()
            if event is not None and event.is_csv_upload:
                # A prior sync may have imported this same Google event as a
                # separate local row before the CSV row could be matched.
                ScheduleEvent.objects.filter(
                    faculty=faculty,
                    google_calendar_id=connection.calendar_id,
                    google_event_id=event_id,
                ).exclude(pk=event.pk).delete()

            if event_kind == 'consultation':
                consultation_id = private.get('facsync_id')
                consultation = ConsultationRequest.objects.filter(
                    request_id=consultation_id,
                    faculty=faculty,
                ).first()
                if consultation:
                    consultation_event_ids.add(event_id)
                    if consultation.status not in {'approved', 'cancellation_requested'}:
                        continue
                    # Manual edits to a FacSync event are intentionally
                    # reconciled back into the consultation record on poll.
                    consultation.date = values['date']
                    consultation.start_time = values['start_time']
                    consultation.end_time = values['end_time']
                    consultation.google_event_id = event_id
                    consultation.google_calendar_id = connection.calendar_id
                    consultation.calendar_sync_status = 'synced'
                    consultation.calendar_sync_error = ''
                    meeting_link = consultation_meet_link(item)
                    if meeting_link:
                        consultation.google_meet_link = meeting_link
                    consultation.last_calendar_sync_at = timezone.now()
                    consultation.save(update_fields=[
                        'date', 'start_time', 'end_time', 'google_event_id',
                        'google_calendar_id', 'calendar_sync_status',
                        'calendar_sync_error', 'last_calendar_sync_at',
                        'google_meet_link',
                    ])
                    continue

            seen_ids.add(event_id)
            if event:
                values['google_event_id'] = event_id
                values['google_calendar_id'] = connection.calendar_id
                values['sync_state'] = 'synced'
                values['sync_error'] = ''
                for field, value in values.items():
                    setattr(event, field, value)
                event.save(update_fields=list(values.keys()) + ['updated_at'])
            else:
                ScheduleEvent.objects.create(
                    faculty=faculty,
                    google_event_id=event_id,
                    google_calendar_id=connection.calendar_id,
                    sync_state='synced',
                    **values,
                )
            imported_event_ids.add(event_id)

        # Only reconcile records in the configured time window. Events outside
        # it were not fetched and must not be treated as deleted.
        window_start = timezone.localtime(
            timezone.now() - timedelta(days=getattr(settings, 'GOOGLE_CALENDAR_SYNC_PAST_DAYS', 1)),
            ZoneInfo(getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)),
        ).date()
        window_end = timezone.localtime(
            timezone.now() + timedelta(days=getattr(settings, 'GOOGLE_CALENDAR_SYNC_FUTURE_DAYS', 60)),
            ZoneInfo(getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)),
        ).date()
        tracked_events = ScheduleEvent.objects.filter(
            faculty=faculty,
            google_calendar_id=connection.calendar_id,
            google_event_id__isnull=False,
            date__gte=window_start,
            date__lte=window_end,
        )
        for event in tracked_events:
            if event.google_event_id in imported_event_ids:
                continue
            if event.managed_by_facsync and faculty.sync_enabled:
                try:
                    replacement = create_google_event(connection, event)
                    event.google_event_id = replacement.get('id')
                    event.sync_state = 'synced'
                    event.sync_error = ''
                    event.save(update_fields=['google_event_id', 'sync_state', 'sync_error', 'updated_at'])
                except GoogleCalendarError as exc:
                    event.sync_state = 'out_of_sync'
                    event.sync_error = str(exc)
                    event.save(update_fields=['sync_state', 'sync_error', 'updated_at'])
            else:
                event.sync_state = 'out_of_sync'
                event.sync_error = 'Event no longer exists in Google Calendar.'
                event.save(update_fields=['sync_state', 'sync_error', 'updated_at'])

        consultations = ConsultationRequest.objects.filter(
            faculty=faculty,
            google_calendar_id=connection.calendar_id,
            google_event_id__isnull=False,
            date__gte=window_start,
            date__lte=window_end,
            status__in=['approved', 'cancellation_requested'],
        )
        for consultation in consultations:
            if consultation.google_event_id in consultation_event_ids:
                continue
            if faculty.sync_enabled:
                try:
                    replacement = create_consultation_event(connection, consultation)
                    consultation.google_event_id = replacement.get('id')
                    consultation.calendar_sync_status = 'synced'
                    consultation.google_meet_link = consultation_meet_link(replacement)
                    consultation.calendar_sync_error = ''
                except GoogleCalendarError as exc:
                    consultation.calendar_sync_status = 'out_of_sync'
                    consultation.calendar_sync_error = str(exc)
                consultation.last_calendar_sync_at = timezone.now()
                consultation.save(update_fields=[
                    'google_event_id', 'google_meet_link', 'calendar_sync_status', 'calendar_sync_error',
                    'last_calendar_sync_at',
                ])

        _update_status_from_calendar(faculty, google_events)
        now = timezone.now()
        connection.last_synced_at = now
        connection.last_sync_error = ''
        connection.save(update_fields=['last_synced_at', 'last_sync_error', 'updated_at'])
        faculty.last_calendar_sync_at = now
        faculty.save(update_fields=['last_calendar_sync_at'])
        return connection
    except GoogleCalendarError as exc:
        error_text = str(exc)
        connection.last_sync_error = error_text
        connection.save(update_fields=['last_sync_error', 'updated_at'])
        fallback_status = models.Case(
            models.When(daily_check_in_override_until__gt=timezone.now(), then=models.Value('unavailable')),
            default=models.F('manual_status'),
        )
        if any(marker in error_text.casefold() for marker in ('401', 'authorization has expired', 'invalid_grant')):
            FacultyProfile.objects.filter(pk=faculty.pk).update(current_status=fallback_status, sync_enabled=True)
            ConsultationRequest.objects.filter(
                faculty=faculty,
                google_calendar_id=connection.calendar_id,
            ).update(
                google_event_id=None,
                google_calendar_id=None,
                calendar_sync_status='not_configured',
            )
            connection.delete()
        else:
            FacultyProfile.objects.filter(pk=faculty.pk).update(current_status=fallback_status)
        raise


def refresh_faculty_status(faculty, google_events=None, *, immediate_email=False):
    """Serialize transitions across page requests and scheduled checks."""
    with transaction.atomic():
        # School scoping adds a join through the related user. Lock only the
        # profile row; locking the joined core_user row can deadlock with
        # requests that acquire the user lock before the faculty profile lock.
        locked = FacultyProfile.objects.select_for_update(of=('self',)).get(pk=faculty.pk)
        result = _refresh_faculty_status_locked(locked, google_events, immediate_email=immediate_email)
        for field in ('current_status', 'status_updated_at', 'manual_status',
                      'manual_status_override', 'manual_status_expires_at', 'status_note',
                      'daily_check_in_override_until'):
            setattr(faculty, field, getattr(locked, field))
        return result


def _refresh_faculty_status_locked(faculty, google_events=None, *, immediate_email=False):
    """Derive status from local, synced, and approved consultation records."""
    if (faculty.daily_check_in_override_until
            and faculty.daily_check_in_override_until <= timezone.now()):
        faculty.daily_check_in_override_until = None
        faculty.save(update_fields=['daily_check_in_override_until'])
    # A temporary manual status always falls back to Not Set when its
    # deadline passes. Keeping the resulting Not Set status as a manual
    # override prevents an active calendar event from immediately replacing it.
    if (
        faculty.manual_status_override
        and faculty.manual_status_expires_at
        and faculty.manual_status_expires_at <= timezone.now()
    ):
        faculty.manual_status = 'not_set'
        faculty.status_note = ''
        faculty.manual_status_expires_at = None
        faculty.save(update_fields=[
            'manual_status', 'status_note', 'manual_status_expires_at',
        ])

    now = timezone.localtime(
        timezone.now(),
        ZoneInfo(getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)),
    )
    active_status = None
    calendar_events = eligible_schedule_events().filter(faculty=faculty)
    status_priority = {'busy': 1, 'virtual_only': 2, 'unavailable': 3, 'on_leave': 4}
    local_now = now.replace(tzinfo=None)

    def consider_interval(interval, candidate):
        nonlocal active_status
        start, end = interval
        if start <= local_now < end and (
            active_status is None or status_priority[candidate] > status_priority[active_status]
        ):
            active_status = candidate

    def event_status(event_type):
        return {
            'busy': 'busy',
            'unavailable': 'unavailable',
            'on-leave': 'on_leave',
            'virtual': 'virtual_only',
        }.get(event_type, 'busy')

    for event in calendar_events:
        for interval in schedule_intervals(event, now.date()):
            consider_interval(interval, event_status(event.event_type))

    # Approved consultations remain commitments even before calendar sync.
    for consultation in ConsultationRequest.objects.filter(
        faculty=faculty, date__in=[now.date() - timedelta(days=1), now.date()],
        status__in=['approved', 'cancellation_requested'],
    ):
        consider_interval(occurrence_interval(
            consultation.date, consultation.start_time, consultation.end_time,
        ), 'busy')

    for item in google_events or []:
        if item.get('status') == 'cancelled' or item.get('transparency') == 'transparent':
            continue
        values = _google_event_values(item)
        if values:
            consider_interval(occurrence_interval(
                values['date'], values['start_time'], values['end_time'],
            ), event_status(values['event_type']))

    # Auto-update mode has no status when there is no active calendar event.
    # Do not reuse the previous manual status as that makes an expired event
    # appear to remain active indefinitely.
    next_status = faculty.manual_status if faculty.manual_status_override else (active_status or 'not_set')
    if faculty.daily_check_in_override_until:
        next_status = 'unavailable'
    if faculty.current_status != next_status:
        changed_at = timezone.now()
        faculty.current_status = next_status
        faculty.status_updated_at = changed_at
        faculty.save(update_fields=['current_status', 'status_updated_at'])
        history = StatusHistory.objects.create(
            history_id=secrets.token_hex(16),
            faculty=faculty,
            status=next_status,
            changed_at=changed_at,
        )
        notify_faculty_status_subscribers(
            faculty, next_status, history=history,
            deferred=getattr(settings, 'AUTOMATIC_STATUS_EMAIL_QUEUE_ENABLED', False) and not immediate_email,
        )
    return next_status


def _update_status_from_calendar(faculty, google_events=None):
    """Backward-compatible wrapper for calendar sync callers."""
    return refresh_faculty_status(faculty, google_events=google_events)


def disconnect_google_calendar(user):
    """Revoke Google access, disable sync, clear local links, and remove the connection."""
    connection = GoogleCalendarConnection.objects.filter(user=user).first()
    if not connection:
        return

    try:
        token = _access_token(connection)
        requests.post(
            'https://oauth2.googleapis.com/revoke',
            params={'token': token},
            timeout=20,
        )
    except (GoogleCalendarError, requests.RequestException):
        # Local disconnect must still work if Google is temporarily unavailable.
        pass

    faculty = FacultyProfile.objects.filter(user=user).first()
    if faculty:
        faculty.sync_enabled = False
        faculty.last_calendar_sync_at = None
        faculty.save(update_fields=['sync_enabled', 'last_calendar_sync_at'])
        ScheduleEvent.objects.filter(
            faculty=faculty,
            google_calendar_id=connection.calendar_id,
            google_event_id__isnull=False,
        ).delete()
        ConsultationRequest.objects.filter(
            faculty=faculty,
            google_calendar_id=connection.calendar_id,
            google_event_id__isnull=False,
        ).update(
            google_event_id=None,
            google_calendar_id=None,
            calendar_sync_status='not_configured',
            calendar_sync_error='',
            last_calendar_sync_at=None,
        )
    connection.delete()
