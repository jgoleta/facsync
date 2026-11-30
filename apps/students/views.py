import json
import uuid
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from apps.core.models import OfficeClosure, Office, College, User
from apps.core.department_access import unit_closures, faculty_closed
from apps.core.student_access import StudentEligibility, student_profile_required, profile_ready, profile_response
from apps.core.services import create_notification, get_active_announcements, active_announcement_queryset
from apps.core.consultation_emails import queue_consultation_email

from django.contrib.auth.decorators import login_required
from apps.core.decorators import role_required
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_protect

from apps.core.colleges import get_college_label
from apps.faculty.models import ConsultationRequest, FacultyProfile, ScheduleEvent, WalkInQueue
from apps.faculty.services.calendar_events import serialize_consultation_event, serialize_schedule_event
from .models import AnnouncementDismissal, FacultyStatusSubscription, StudentConsultationHide, StudentWalkInRestriction
from .availability_browser import QUESTIONS, availability_answer
from apps.core.department_updates import UPDATE_QUESTIONS
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from apps.faculty.services.google_calendar import refresh_faculty_status
from apps.faculty.services.google_calendar import (
    GoogleCalendarError,
    delete_consultation_event,
    refresh_consultation_meet_link,
)
from apps.faculty.constants import (
    CONSULTATION_NOTE_LIMIT_ERROR,
    CONSULTATION_NOTE_MAX_LENGTH,
)
from apps.faculty.models import GoogleCalendarConnection
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import ensure_csrf_cookie


def _json_body(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (TypeError, ValueError, UnicodeDecodeError):
        raise ValueError('Invalid JSON')
    if not isinstance(payload, dict):
        raise ValueError('Invalid JSON')
    return payload


def _walk_in_json(queue):
    return {
        'queue_id': queue.queue_id,
        'faculty_id': queue.faculty.faculty_id,
        'status': queue.status,
        'position': queue.position,
        'joined_at': queue.joined_at.isoformat(),
        'notified_at': queue.notified_at.isoformat() if queue.notified_at else None,
        'served_at': queue.served_at.isoformat() if queue.served_at else None,
        'faculty_note': queue.faculty_note,
    }

def _closed_college_map(student=None):
    closures = (StudentEligibility(student).closures() if student else OfficeClosure.objects.all()).filter(is_closed=True)
    result = {}
    for c in closures:
        office = Office.objects.filter(code__iexact=c.college).first()
        college = College.objects.filter(code__iexact=c.college).first()
        label = c.department.name if c.department_id else office.name if office else college.name if college else get_college_label(c.college) or c.college
        result[label] = c.reason or f"{label} is currently closed."
    return result

def _faculty_for_schedule(request):
    eligible = StudentEligibility(request.user).faculty()
    faculty_id = request.GET.get('faculty_id')
    faculty_name = (request.GET.get('faculty') or '').strip()
    faculty = get_object_or_404(eligible.select_related('user'), faculty_id=faculty_id, user__is_active=True, user__account_status='active') if faculty_id else None
    if faculty is None and faculty_name:
        faculty = eligible.select_related('user').filter(
            user__first_name__iexact=faculty_name,
            user__is_active=True, user__account_status='active',
        ).first()
        if faculty is None:
            faculty = eligible.select_related('user').filter(
                user__username__iexact=faculty_name,
                user__is_active=True, user__account_status='active',
            ).first()
    return faculty


def _faculty_directory(closed_college_codes=None, student=None, *, refresh_status=False):
    closed_college_codes = closed_college_codes or set()
    subscribed_faculty_ids = set()
    if student:
        subscribed_faculty_ids = set(
            FacultyStatusSubscription.objects.filter(student=student)
            .values_list('faculty_id', flat=True)
        )
    offices = {
        office.code.casefold(): office
        for office in Office.objects.filter(school_id=student.school_id).only('code', 'name')
    } if student else {}
    colleges = {
        college.code.casefold(): college
        for college in College.objects.filter(school_id=student.school_id).only('code', 'name')
    } if student else {}
    closed_units = OfficeClosure.objects.filter(
        school_id=student.school_id, is_closed=True,
    ).values_list('department_id', 'college') if student else []
    closed_department_ids = {department_id for department_id, _ in closed_units if department_id}
    closed_office_codes = {
        str(college_code).strip().casefold()
        for department_id, college_code in closed_units
        if not department_id and college_code
    }
    directory = []
    for faculty in StudentEligibility(student).faculty().select_related('user__department__college'):
        if refresh_status:
            try:
                refresh_faculty_status(faculty)
            except FacultyProfile.DoesNotExist:
                # The directory query runs before the per-profile locking query.
                # A concurrently deleted account can disappear in between.
                continue
        unit_code = str(faculty.college_id or '').strip().casefold()
        office = offices.get(unit_code)
        college = colleges.get(unit_code)
        is_department = bool(faculty.user.department_id)
        is_closed = (
            faculty.user.department_id in closed_department_ids
            if is_department else unit_code in closed_office_codes
        )
        directory.append({
            'faculty_id': faculty.faculty_id,
            'name': faculty.user.get_full_name() or faculty.user.username,
            'photo_url': faculty.user.avatar_url,
            'college': faculty.user.department.name if faculty.user.department_id else office.name if office else college.name if college else faculty.college_name,
            'college_label': faculty.user.department.college.name if faculty.user.department_id and faculty.user.department.college_id else '',
            'unit_type': 'office' if office and not is_department else 'college',
            'status': faculty.current_status,
            'note': 'Department closed' if is_closed else faculty.status_note,
            'walk_ins_enabled': faculty.walk_ins_enabled,
            'updated_at': faculty.status_updated_at.isoformat() if faculty.status_updated_at else None,
            'is_college_closed': is_closed,
            'is_subscribed': faculty.faculty_id in subscribed_faculty_ids,
        })
    return directory

def _closed_college_codes():
    return set(OfficeClosure.objects.filter(is_closed=True, department__isnull=True).values_list('college', flat=True))

@login_required
@role_required('student')
@student_profile_required
def dashboard(request):
    # Keep the first HTML response small so the dashboard can paint immediately.
    # The browser loads the directory through api_faculty_statuses after first
    # paint, which also ensures the initial cards use a fresh status snapshot.
    closed_colleges = _closed_college_map(request.user)
    return render(request, 'students/dashboardStudent.html', {
        'faculty_directory': [],
        'existing_walk_ins': WalkInQueue.objects.filter(user=request.user, status__in=['waiting', 'called'])
            .exclude(faculty_id__in=StudentEligibility(request.user).faculty().values('pk')).select_related('faculty__user'),
        'availability_questions': [(key, text) for key, text in QUESTIONS.items() if key not in UPDATE_QUESTIONS],
        'department_questions': [(key, QUESTIONS[key]) for key in UPDATE_QUESTIONS],
        'closed_colleges': closed_colleges,
        'announcements': get_active_announcements(request.user.college, audience='students', student=request.user),
    })


@login_required
@role_required('student')
@require_GET
@never_cache
def profile(request):
    return render(request, 'students/profile.html')

@login_required
@role_required('student')
def view_schedule(request):
    queue = WalkInQueue.objects.filter(user=request.user, faculty_id=request.GET.get('faculty_id'),
        status__in=['waiting', 'called']).select_related('faculty__user').first()
    if queue and not StudentEligibility(request.user).allows(queue.faculty):
        return render(request, 'students/existingQueue.html', {'queue': queue, 'queue_access_changed': True})
    if not profile_ready(request.user):
        return profile_response(request)
    faculty = _faculty_for_schedule(request)
    return render(request, 'students/viewSchedule.html', {
        'selected_faculty': faculty,
        # Closure and subscription presentation are hydrated after first paint.
        # Booking and queue endpoints still enforce these rules server-side.
        'college_closure': None,
        'consultation_note_max_length': CONSULTATION_NOTE_MAX_LENGTH,
        'is_subscribed': False,
    })


@login_required
@role_required('student')
@student_profile_required
def api_schedule_events(request):
    """Return the selected faculty member's published schedule events."""
    if request.method != 'GET':
        return HttpResponse(status=405)

    faculty = get_object_or_404(StudentEligibility(request.user).faculty(), faculty_id=request.GET.get('faculty_id'))
    events = ScheduleEvent.objects.filter(faculty=faculty).order_by('date', 'start_time')
    calendar_events = [serialize_schedule_event(event) for event in events]
    approved_consultations = ConsultationRequest.objects.filter(
        faculty=faculty,
        status__in=['approved', 'cancellation_requested'],
    ).select_related('faculty__user').order_by('date', 'start_time')
    calendar_events.extend(
        serialize_consultation_event(
            consultation,
            viewer='student',
            include_student_message=consultation.user_id == request.user.id,
        )
        for consultation in approved_consultations
    )
    calendar_events.sort(key=lambda event: (event['date'] or '', event['start_time'] or ''))
    return JsonResponse({
        'faculty_id': faculty.faculty_id,
        'events': calendar_events,
    })

@login_required
@role_required('student')
@require_GET
@never_cache
def active_announcements(request):
    announcements = active_announcement_queryset(audience='students', student=request.user)
    if request.GET.get('unseen') == '1':
        announcements = announcements.exclude(pk__in=AnnouncementDismissal.objects.filter(
            student=request.user).values('announcement_id'))
    return JsonResponse({'announcements': [
        {'id': item.pk, 'college': item.department.name if item.department_id else item.get_college_display(),
         'message': item.message, 'posted_at': timezone.localtime(item.posted_at).strftime('%b %d, %Y')}
        for item in announcements.select_related('department')
    ]})


@login_required
@role_required('student')
@require_http_methods(['POST'])
@csrf_protect
def dismiss_announcements(request):
    try:
        ids = _json_body(request).get('announcement_ids')
        if not isinstance(ids, list) or not ids or any(type(pk) is not int or pk <= 0 for pk in ids):
            raise ValueError()
    except ValueError:
        return JsonResponse({'error': 'Provide valid announcement IDs.'}, status=400)
    ids = set(ids)
    eligible = active_announcement_queryset(audience='students', student=request.user).filter(pk__in=ids)
    with transaction.atomic():
        announcements = list(eligible)
        if {item.pk for item in announcements} != ids:
            return JsonResponse({'error': 'An announcement is no longer available. Refresh the page to see current announcements.'}, status=404)
        for item in announcements:
            AnnouncementDismissal.objects.get_or_create(student=request.user, announcement=item)
    return JsonResponse({'success': True})


@login_required
@role_required('student')
@ensure_csrf_cookie
def consultation_requests(request):
    """Show only the signed-in student's consultation requests."""
    consultations = ConsultationRequest.objects.filter(
        user=request.user,
    ).exclude(pk__in=StudentConsultationHide.objects.filter(
        student=request.user).values('consultation_id')).select_related('faculty__user').order_by(
        'date', 'start_time', 'requested_at', 'request_id',
    )
    for consultation in consultations:
        if consultation.status == 'approved' and not consultation.google_meet_link:
            connection = GoogleCalendarConnection.objects.filter(user_id=consultation.faculty.user_id).first()
            if connection:
                refresh_consultation_meet_link(connection, consultation)
        if consultation.status in {'pending', 'approved'}:
            appointment_end = consultation.end_time or consultation.start_time
            today = timezone.localdate()
            current_time = timezone.localtime().time()
            consultation.student_can_cancel = bool(
                consultation.date < today
                or (consultation.date == today and appointment_end and appointment_end < current_time)
            )
    return render(request, 'students/consultationRequests.html', {
        'consultations': consultations,
    })


@login_required
@role_required('student')
@require_http_methods(['POST'])
@csrf_protect
def api_hide_consultation(request, request_id):
    """Hide an owned consultation from the student's list without deleting it."""
    consultation = get_object_or_404(ConsultationRequest, request_id=request_id, user=request.user)
    if consultation.status in {'pending', 'approved'}:
        return JsonResponse(
            {'error': 'Pending or approved consultation requests cannot be hidden.'},
            status=409,
        )
    StudentConsultationHide.objects.get_or_create(student=request.user, consultation=consultation)
    return JsonResponse({'success': True, 'request_id': request_id})


@login_required
@role_required('student')
@require_http_methods(['DELETE'])
@csrf_protect
def api_delete_consultation(request, request_id):
    """Delete an owned request after removing any linked calendar event."""
    with transaction.atomic():
        consultation = get_object_or_404(
            ConsultationRequest.objects.select_for_update(),
            request_id=request_id, user=request.user,
        )
        if consultation.status == 'pending':
            return JsonResponse(
                {'error': 'Pending consultation requests cannot be deleted.'},
                status=409,
            )
        if consultation.status in {'approved', 'cancellation_requested'}:
            return JsonResponse(
                {'error': 'Cancel this consultation before deleting it.'},
                status=409,
            )
        if consultation.google_event_id:
            connection = GoogleCalendarConnection.objects.filter(
                user_id=consultation.faculty.user_id,
            ).first()
            if not connection or (
                consultation.google_calendar_id
                and consultation.google_calendar_id != connection.calendar_id
            ):
                return JsonResponse({'error': 'The faculty calendar must be reconnected before this request can be deleted.'}, status=409)
            try:
                delete_consultation_event(connection, consultation)
            except GoogleCalendarError:
                return JsonResponse({'error': 'Unable to remove the calendar event. Please try again later.'}, status=502)
        consultation.delete()
    return HttpResponse(status=204)


@login_required
@role_required('student')
@require_http_methods(['POST'])
@csrf_protect
def api_bulk_delete_consultations(request):
    """Delete multiple owned, non-active consultation requests atomically."""
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    request_ids = payload.get('request_ids') if isinstance(payload, dict) else None
    if not isinstance(request_ids, list) or not request_ids:
        return JsonResponse({'error': 'Select at least one consultation to delete.'}, status=400)
    request_ids = list(dict.fromkeys(str(item) for item in request_ids if item))
    if not request_ids or len(request_ids) > 100:
        return JsonResponse({'error': 'Select between 1 and 100 consultations.'}, status=400)

    with transaction.atomic():
        consultations = list(ConsultationRequest.objects.select_for_update().filter(
            request_id__in=request_ids, user=request.user,
        ).select_related('faculty'))
        if len(consultations) != len(request_ids):
            return JsonResponse({'error': 'One or more selected consultations are no longer available.'}, status=409)
        for consultation in consultations:
            if consultation.status in {'pending', 'approved', 'cancellation_requested'}:
                return JsonResponse({'error': 'Pending or active consultations cannot be deleted.'}, status=409)
            if consultation.google_event_id:
                connection = GoogleCalendarConnection.objects.filter(
                    user_id=consultation.faculty.user_id,
                ).first()
                if not connection or (
                    consultation.google_calendar_id
                    and consultation.google_calendar_id != connection.calendar_id
                ):
                    return JsonResponse({'error': 'Reconnect the faculty calendar before deleting the selected consultations.'}, status=409)
                try:
                    delete_consultation_event(connection, consultation)
                except GoogleCalendarError:
                    return JsonResponse({'error': 'Unable to remove a linked calendar event. Please try again later.'}, status=502)
        ConsultationRequest.objects.filter(
            request_id__in=request_ids, user=request.user,
        ).delete()
    return JsonResponse({'success': True, 'deleted': len(request_ids)})


@login_required
@role_required('student')
@require_http_methods(['POST'])
@csrf_protect
def api_request_consultation_cancellation(request, request_id):
    """Cancel an owned pending/approved request after its appointment has passed."""
    with transaction.atomic():
        consultation = get_object_or_404(
            ConsultationRequest.objects.select_for_update().select_related('faculty__user'),
            request_id=request_id, user=request.user,
        )
        if consultation.status not in {'pending', 'approved'}:
            return JsonResponse({'error': 'Only pending or approved consultations can be cancelled.'}, status=409)
        appointment_end = consultation.end_time or consultation.start_time
        now = timezone.localtime()
        appointment_passed = consultation.date < now.date() or (
            consultation.date == now.date() and appointment_end and appointment_end < now.time()
        )
        if not appointment_passed:
            return JsonResponse({'error': 'You can cancel this consultation after its scheduled time has passed.'}, status=409)
        if consultation.status == 'approved' and consultation.google_event_id:
            connection = GoogleCalendarConnection.objects.filter(user=consultation.faculty.user).first()
            if not connection or (consultation.google_calendar_id and consultation.google_calendar_id != connection.calendar_id):
                return JsonResponse({'error': 'Reconnect the faculty calendar before cancelling this appointment.'}, status=409)
            try:
                delete_consultation_event(connection, consultation)
            except GoogleCalendarError:
                return JsonResponse({'error': 'Unable to remove the calendar event. Please try again later.'}, status=502)
        consultation.status = 'cancelled'
        consultation.google_event_id = None
        consultation.google_calendar_id = None
        consultation.google_meet_link = ''
        consultation.calendar_sync_status = 'cancelled'
        consultation.calendar_sync_error = ''
        consultation.save(update_fields=['status', 'google_event_id', 'google_calendar_id', 'google_meet_link', 'calendar_sync_status', 'calendar_sync_error'])
        create_notification(recipient=consultation.faculty.user, notification_type='booking_confirmation',
            title='Consultation cancelled', message=f'{request.user.get_full_name() or request.user.username} cancelled consultation {consultation.request_id}.',
            url='/faculty/dashboard/')
    return JsonResponse({'success': True, 'status': consultation.status, 'request_id': consultation.request_id})

def _consultation_json(consultation):
    """Serialize a student's consultation for the booking and listing APIs."""
    return {
        'request_id': consultation.request_id,
        'faculty_name': consultation.faculty.user.get_full_name() or consultation.faculty.user.username,
        'status': consultation.status,
        'status_label': consultation.get_status_display(),
        'date': consultation.date.isoformat(),
        'start_time': consultation.start_time.isoformat() if consultation.start_time else None,
        'end_time': consultation.end_time.isoformat() if consultation.end_time else None,
        'agenda': consultation.agenda,
        'agenda_label': consultation.get_agenda_display(),
        'consultation_type': consultation.consultation_type,
        'consultation_type_label': consultation.get_consultation_type_display(),
        'google_meet_link': consultation.google_meet_link if consultation.status == 'approved' else '',
        'student_message': consultation.student_message,
        'faculty_note': consultation.faculty_note,
        'satisfaction_rating': consultation.satisfaction_rating,
        'rating_editable': consultation.rating_editable,
        'rating_edit_deadline': consultation.rating_edit_deadline.isoformat() if consultation.rating_edit_deadline else None,
    }


@login_required
@role_required('student')
@require_http_methods(['POST'])
@csrf_protect
def rate_consultation(request, request_id):
    try:
        rating = _json_body(request).get('rating')
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    if type(rating) is not int or not 1 <= rating <= 5:
        return JsonResponse({'error': 'Choose a whole-number rating from 1 to 5.'}, status=400)
    with transaction.atomic():
        consultation = get_object_or_404(ConsultationRequest.objects.select_for_update(),
            pk=request_id, user=request.user)
        if consultation.status != 'completed':
            return JsonResponse({'error': 'Only completed consultations can be rated.'}, status=409)
        now = timezone.now()
        if consultation.rating_submitted_at and now >= consultation.rating_edit_deadline:
            return JsonResponse({'error': 'The 48-hour editing window has ended. Your rating is locked.'}, status=409)
        consultation.satisfaction_rating = rating
        consultation.rating_submitted_at = consultation.rating_submitted_at or now
        consultation.rating_updated_at = now
        consultation.save(update_fields=['satisfaction_rating', 'rating_submitted_at', 'rating_updated_at'])
    return JsonResponse({'success': True, **_consultation_json(consultation)})


@login_required
@role_required('student')
@csrf_protect
def api_consultation_requests(request):
    """List or create consultation requests owned by the signed-in student."""
    consultations = ConsultationRequest.objects.filter(
        user=request.user,
    ).select_related('faculty__user').order_by(
        'date', 'start_time', 'requested_at', 'request_id',
    )

    if request.method == 'GET':
        for consultation in consultations:
            if consultation.status == 'approved' and not consultation.google_meet_link:
                connection = GoogleCalendarConnection.objects.filter(user_id=consultation.faculty.user_id).first()
                if connection:
                    refresh_consultation_meet_link(connection, consultation)
        return JsonResponse({'consultations': [_consultation_json(item) for item in consultations]})
    if request.method != 'POST':
        return HttpResponse(status=405)

    if not profile_ready(request.user):
        return profile_response(request)
    try:
        payload = _json_body(request)
        faculty_id = str(payload.get('faculty_id') or '').strip()
        date_value = date.fromisoformat(str(payload.get('date') or ''))
        start_time = time.fromisoformat(str(payload.get('start_time') or ''))
        if start_time.tzinfo is not None:
            raise ValueError('Use a local appointment time.')
    except (TypeError, ValueError, KeyError) as exc:
        return JsonResponse({'error': 'A valid faculty, date, and start time are required.'}, status=400)

    appointment_timezone = ZoneInfo(
        getattr(settings, 'GOOGLE_CALENDAR_TIME_ZONE', settings.TIME_ZONE)
    )
    appointment_start = timezone.make_aware(datetime.combine(date_value, start_time), appointment_timezone)
    if appointment_start <= timezone.now():
        return JsonResponse({'error': 'Choose a future consultation date and time.'}, status=400)
    if date_value.weekday() == 6 or not time(9) <= start_time <= time(17):
        return JsonResponse({'error': 'Choose a consultation starting between 9 AM and 5 PM, Monday–Saturday (Philippine time).'}, status=400)

    student_message = str(payload.get('message') or '').strip()
    if len(student_message) > CONSULTATION_NOTE_MAX_LENGTH:
        return JsonResponse({'error': CONSULTATION_NOTE_LIMIT_ERROR}, status=400)

    faculty = get_object_or_404(StudentEligibility(request.user).faculty().select_related('user'), faculty_id=faculty_id)
    refresh_faculty_status(faculty)
    if faculty.current_status == 'on_leave':
        return JsonResponse(
            {'error': 'This faculty member is currently on leave and is not accepting consultation requests.'},
            status=409,
        )
    agenda = str(payload.get('agenda') or '').strip()
    if agenda not in dict(ConsultationRequest.AGENDA_CHOICES):
        return JsonResponse({'error': 'Please select a valid consultation agenda.'}, status=400)
    consultation_type = str(payload.get('consultation_type') or 'face_to_face').strip()
    if consultation_type not in dict(ConsultationRequest.CONSULTATION_TYPE_CHOICES):
        return JsonResponse({'error': 'Please select a valid consultation type.'}, status=400)
    if faculty_closed(faculty):
        return JsonResponse({'error': 'This college is currently closed and not accepting consultation requests.'}, status=409)
    requested_end_time = payload.get('end_time')
    try:
        end_time = time.fromisoformat(str(requested_end_time)) if requested_end_time else (
            datetime.combine(date_value, start_time) + timedelta(hours=1)
        ).time()
    except (TypeError, ValueError):
        return JsonResponse({'error': 'Invalid consultation end time.'}, status=400)

    if end_time.tzinfo is not None or end_time <= start_time:
        return JsonResponse({'error': 'The consultation must end after it starts.'}, status=400)

    with transaction.atomic():
        # Serialize this student's submissions, including requests from another tab.
        # Lock an existing row: locking a nonexistent matching request is insufficient.
        from apps.core.models import School
        School.objects.select_for_update().get(pk=request.user.school_id)
        student = User.objects.select_for_update().get(pk=request.user.pk)
        if not StudentEligibility(student).allows(faculty):
            return JsonResponse({'error': 'This department or office does not serve your educational level.'}, status=403)
        get_object_or_404(User.objects.select_for_update(), pk=faculty.user_id, is_active=True, account_status='active')
        from apps.faculty.services.consultation_conflicts import booking_conflict_payload
        conflict = booking_conflict_payload(faculty, date_value, start_time, end_time, consultation_type)
        if conflict:
            return JsonResponse(conflict, status=409)
        if ConsultationRequest.objects.filter(
            user=request.user, faculty=faculty, date=date_value, start_time=start_time,
            status__in=['pending', 'approved', 'cancellation_requested'],
        ).exists():
            return JsonResponse({'error': 'You already have a request for this faculty member at this time.'}, status=409)
        consultation = ConsultationRequest.objects.create(
            request_id=uuid.uuid4().hex,
            user=request.user,
            faculty=faculty,
            department_id=faculty.user.department_id,
            date=date_value,
            start_time=start_time,
            end_time=end_time,
            agenda=agenda,
            consultation_type=consultation_type,
            student_message=student_message,
        )
    create_notification(
        recipient=faculty.user,
        notification_type='consultation_request',
        title='New consultation request',
        message=(
            f'{request.user.get_full_name() or request.user.username} requested a consultation '
            f'on {consultation.date.strftime("%B %d, %Y")}.'
        ),
        url='/faculty/dashboard/',
    )
    queue_consultation_email(consultation, 'requested')
    return JsonResponse(_consultation_json(consultation), status=201)

@login_required
@role_required('student')
@student_profile_required
def home(request):
    """Render student summary counts and the student's college announcement."""
    today = timezone.localdate()
    current_time = timezone.localtime().time()
    upcoming_bookings = ConsultationRequest.objects.filter(
        user=request.user,
        status__in=['approved', 'cancellation_requested'],
    ).select_related('faculty').order_by('date', 'start_time')
    upcoming_booking_count = sum(
        1 for booking in upcoming_bookings
        if booking.date > today
        or (booking.date == today and (booking.start_time is None or booking.start_time >= current_time))
    )

    student_college = request.user.department.name if request.user.department_id else request.user.school.name
    student_announcements = list(active_announcement_queryset(request.user.college, audience='students', student=request.user))
    eligible_faculty = StudentEligibility(request.user).faculty()
    available_faculty = eligible_faculty.filter(current_status='available')
    available_faculty_count = available_faculty.count()
    department_faculty_count = (
        available_faculty.filter(user__department_id=request.user.department_id).count()
        if request.user.department_id else 0
    )

    return render(request, 'students/homeStudent.html', {
        'upcoming_booking_count': upcoming_booking_count,
        'available_faculty_count': available_faculty_count,
        'department_faculty_count': department_faculty_count,
        'student_college': student_college,
        'student_announcements': student_announcements,
    })


@login_required
@role_required('student')
@student_profile_required
def api_faculty_statuses(request):
    if request.method != 'GET':
        return HttpResponse(status=405)
    # Cached statuses make the first directory response fast. The browser can
    # request a fresh snapshot in the background without blocking first paint.
    refresh_status = request.GET.get('refresh') == '1'
    return JsonResponse({
        'faculty': _faculty_directory(_closed_college_codes(), request.user, refresh_status=refresh_status),
        'closed_colleges': _closed_college_map(request.user),
    })


@login_required
@role_required('student')
@csrf_protect
def api_faculty_status_subscription(request, faculty_id):
    if request.method not in {'GET', 'POST', 'DELETE'}:
        return HttpResponse(status=405)

    if not profile_ready(request.user):
        return profile_response(request)
    eligible = StudentEligibility(request.user).faculty()
    faculty = get_object_or_404(eligible, faculty_id=faculty_id)
    subscription = FacultyStatusSubscription.objects.filter(
        student=request.user,
        faculty=faculty,
    ).first()

    if request.method == 'GET':
        return JsonResponse({'subscribed': subscription is not None})

    if request.method == 'POST':
        from apps.core.models import School
        with transaction.atomic():
            School.objects.select_for_update().get(pk=request.user.school_id)
            student = User.objects.select_for_update().get(pk=request.user.pk)
            faculty = get_object_or_404(StudentEligibility(student).faculty(), pk=faculty.pk)
            FacultyStatusSubscription.objects.get_or_create(student=student, faculty=faculty)
        return JsonResponse({'subscribed': True})

    if subscription:
        subscription.delete()
    return JsonResponse({'subscribed': False})


@login_required
@role_required('student')
def api_walk_in_status(request):
    """Return walk-in availability and the signed-in student's queue state."""
    if request.method != 'GET':
        return HttpResponse(status=405)

    faculty_id = request.GET.get('faculty_id')
    faculty = get_object_or_404(FacultyProfile.objects.select_related('user'), faculty_id=faculty_id, user__is_active=True, user__account_status='active')
    queue = WalkInQueue.objects.filter(
        faculty=faculty,
        user=request.user,
        status__in=['waiting', 'called'],
    ).first()
    allowed = StudentEligibility(request.user).allows(faculty)
    if not allowed and queue is None:
        if not profile_ready(request.user):
            return profile_response(request)
        return JsonResponse({'error': 'This department or office does not serve your educational level.'}, status=403)
    if allowed:
        refresh_faculty_status(faculty)
    closure = unit_closures(faculty.user).filter(is_closed=True).first() if allowed else None
    restriction = StudentWalkInRestriction.objects.filter(student=request.user).first()
    banned_until = restriction.banned_until if restriction and restriction.banned_until and restriction.banned_until > timezone.now() else None
    return JsonResponse({
        'faculty_id': faculty.faculty_id,
        'faculty_name': faculty.user.get_full_name() or faculty.user.username,
        'faculty_status': faculty.current_status if allowed else None,
        'can_join': allowed,
        'walk_ins_enabled': faculty.walk_ins_enabled if allowed else False,
        'college_closed': bool(closure),
        'closure_reason': closure.reason if closure else '',
        'walk_in_banned_until': banned_until.isoformat() if banned_until else None,
        'queue': _walk_in_json(queue) if queue else None,
    })


@login_required
@role_required('student')
@csrf_protect
def api_join_walk_in_queue(request):
    """Join a walk-in queue only while the faculty member is available."""
    if request.method != 'POST':
        return HttpResponse(status=405)

    try:
        payload = _json_body(request)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))

    faculty_id = payload.get('faculty_id')
    if not faculty_id:
        return JsonResponse({'error': 'faculty_id is required.'}, status=400)

    with transaction.atomic():
        from apps.core.models import School
        School.objects.select_for_update().get(pk=request.user.school_id)
        student = User.objects.select_for_update().get(pk=request.user.pk)
        restriction = StudentWalkInRestriction.objects.filter(student=student).first()
        now = timezone.now()
        if restriction and restriction.banned_until and restriction.banned_until > now:
            return JsonResponse({
                'error': 'You are temporarily unable to join walk-in queues after three cancellations.',
                'banned_until': restriction.banned_until.isoformat(),
            }, status=429)
        if restriction and restriction.banned_until:
            restriction.cancellation_count = 0
            restriction.banned_until = None
            restriction.save(update_fields=['cancellation_count', 'banned_until'])
        faculty = get_object_or_404(
            FacultyProfile.objects.select_for_update().select_related('user'),
            faculty_id=faculty_id, user__is_active=True, user__account_status='active',
        )
        get_object_or_404(User.objects.select_for_update(), pk=faculty.user_id, is_active=True, account_status='active')
        existing = WalkInQueue.objects.filter(faculty=faculty, user=request.user, status__in=['waiting', 'called']).first()
        if existing:
            return JsonResponse(_walk_in_json(existing), status=200)
        if not profile_ready(student):
            return profile_response(request)
        if not StudentEligibility(student).allows(faculty):
            return JsonResponse({'error': 'This department or office does not serve your educational level.'}, status=403)
        refresh_faculty_status(faculty)
        if faculty_closed(faculty):
            return JsonResponse({'error': 'This college is currently closed and not accepting walk-ins.'}, status=409)
        if faculty.current_status != 'available':
            return JsonResponse(
                {'error': 'This faculty member must be Available before students can join the walk-in queue.'},
                status=409,
            )
        if not faculty.walk_ins_enabled:
            return JsonResponse({'error': 'This faculty member is not accepting walk-ins.'}, status=409)

        last_position = WalkInQueue.objects.filter(
            faculty=faculty,
            status__in=['waiting', 'called'],
        ).order_by('-position').values_list('position', flat=True).first() or 0
        queue = WalkInQueue.objects.create(
            queue_id=uuid.uuid4().hex,
            faculty=faculty,
            user=request.user,
            position=last_position + 1,
            joined_at=timezone.now(),
            student_message=str(payload.get('message') or '').strip(),
        )

    return JsonResponse(_walk_in_json(queue), status=201)


@login_required
@role_required('student')
@require_GET
@never_cache
def existing_walk_in(request, queue_id):
    queue = get_object_or_404(WalkInQueue.objects.select_related('faculty__user'), pk=queue_id, user=request.user)
    return render(request, 'students/existingQueue.html', {'queue': queue,
        'queue_access_changed': not StudentEligibility(request.user).allows(queue.faculty)})


@login_required
@role_required('student')
@require_GET
@never_cache
def existing_walk_in_status(request, queue_id):
    # This entry is accessible by ownership, without granting faculty schedule access.
    queue = get_object_or_404(WalkInQueue.objects.select_related('faculty__user'), pk=queue_id, user=request.user)
    return JsonResponse({**_walk_in_json(queue), 'status_label': queue.get_status_display(),
        'active': queue.status in {'waiting', 'called'}})


@login_required
@role_required('student')
@require_GET
@never_cache
@student_profile_required
def availability_browser_api(request):
    college = StudentEligibility(request.user).scope()
    metric = request.GET.get('metric', '')
    if metric not in QUESTIONS:
        return JsonResponse({'error': 'Unknown availability question.'}, status=400)
    return JsonResponse(availability_answer(metric, college, student=request.user))
