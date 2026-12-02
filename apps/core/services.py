import logging
from time import perf_counter
from .colleges import get_college_label
from django.utils import timezone
from .models import CollegeAnnouncement, Notification, User
from django.core.mail import send_mail, EmailMultiAlternatives, get_connection
from django.conf import settings
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.urls import reverse
from .school_scope import school_service, require_school
from .role_access import role_filter, roles_filter


def create_notification(recipient, notification_type, title, message, url=''):
    return Notification.objects.create(
        recipient=recipient,
        notification_type=notification_type,
        title=title,
        message=message,
        url=url,
    )


@school_service
def notify_college_users(college, notification_type, title, message, url='', exclude_user_id=None, roles=('student', 'faculty', 'officeadmin'), *, department=None, student_levels=None):
    recipients = User.objects.filter(
        roles_filter(roles),
        account_status='active',
    ).distinct()
    if department and student_levels is not None:
        from .student_announcements import student_recipients
        from django.db.models import Q
        recipients = recipients.filter(role_filter('faculty') & Q(department=department) | student_recipients(department, student_levels)).distinct()
    else:
        recipients = recipients.filter(department=department) if department else recipients.filter(department__isnull=True, college=college)
    if exclude_user_id:
        recipients = recipients.exclude(pk=exclude_user_id)
    return Notification.objects.bulk_create([
        Notification(
            recipient=recipient,
            notification_type=notification_type,
            title=title,
            message=message,
            url=url,
        )
        for recipient in recipients
    ])


def notify_faculty_status_subscribers(faculty, status, *, history=None, deferred=False):
    """Create an in-app notification and send an email for students following a faculty member."""
    from apps.students.models import FacultyStatusSubscription

    status_label = dict(faculty.STATUS_CHOICES).get(status, status)
    school = require_school(faculty.user.school)
    # Do not expose the faculty account username/ID in student notifications.
    faculty_name = faculty.user.get_full_name() or 'This faculty member'
    url = f'/student/view-schedule/?faculty_id={faculty.faculty_id}'
    subscriptions = FacultyStatusSubscription.objects.filter(
        faculty=faculty,
        student__school_id=school.pk, student__school__is_active=True,
        student__is_active=True, student__account_status='active', student__role='student',
    ).select_related('student__school')
    from .student_access import student_can_access_faculty
    subscriptions = [subscription for subscription in subscriptions
        if student_can_access_faculty(subscription.student, faculty)]

    notifications = Notification.objects.bulk_create([
        Notification(
            recipient=subscription.student,
            notification_type='faculty_status_update',
            title='Faculty status updated',
            message=f'{faculty_name} is now {status_label}.',
            url=url,
        )
        for subscription in subscriptions
    ])

    if deferred:
        from apps.faculty.models import StatusEmailDelivery
        if history is None:
            raise ValueError('A status transition is required for deferred delivery.')
        deliveries = []
        from zoneinfo import ZoneInfo
        recorded_at = timezone.localtime(history.changed_at, ZoneInfo(settings.GOOGLE_CALENDAR_TIME_ZONE)).strftime('%B %d, %Y at %I:%M %p (%Z)')
        for subscription in subscriptions:
            if not subscription.student.email:
                continue
            subject = f"{faculty_name}: status changed to {status_label}"[:255]
            context = {
                'student_name': subscription.student.get_full_name() or subscription.student.username,
                'faculty_name': faculty_name, 'status_label': status_label,
                'url': url, 'recorded_at': recorded_at,
                'site_url': settings.SITE_URL.rstrip('/'),
            }
            html_body = render_to_string('emails/faculty_status_update.html', context)
            body = (f"Hi {context['student_name']},\n\n"
                    f"{faculty_name} changed status to {status_label}.\n"
                    f"Recorded at: {recorded_at}.\n\n"
                    f"View their schedule: {settings.SITE_URL.rstrip('/')}{url}")
            deliveries.append(StatusEmailDelivery(
                history=history, recipient=subscription.student,
                email=subscription.student.email, subject=subject,
                body=body, html_body=html_body,
            ))
        StatusEmailDelivery.objects.bulk_create(deliveries)
    else:
        # After commit, still within the triggering request; no background thread.
        from django.db import transaction
        recipients = [subscription.student for subscription in subscriptions if subscription.student.email]
        def send_immediate():
            for student in recipients:
                current_student = User._base_manager.select_related('school').filter(pk=student.pk).first()
                if current_student is None or not student_can_access_faculty(current_student, faculty):
                    continue
                try:
                    send_faculty_status_email(student, faculty_name, status_label, url)
                except Exception:
                    logging.getLogger(__name__).warning('Immediate status email failed.')
        transaction.on_commit(send_immediate)

    return notifications


def send_faculty_status_email(student, faculty_name, status_label, url):
    send_mail(
        f"{faculty_name} is now {status_label}",
        f"Hi {student.get_full_name() or student.username},\n\n"
        f"{faculty_name}, a faculty member you're following on FacSync, is now {status_label}.\n\n"
        f"View their schedule: {settings.SITE_URL}{url}",
        settings.DEFAULT_FROM_EMAIL, [student.email], fail_silently=True,
    )

@school_service
def active_announcement_queryset(college=None, *, audience='both', department=None, student=None):
    audiences = {'faculty': ('faculty', 'both'), 'students': ('students', 'both'), 'both': ('both',)}
    qs = CollegeAnnouncement.objects.filter(
        expiry__gt=timezone.now(), audience__in=audiences[audience],
    )
    if student is not None:
        from .student_announcements import student_announcement_queryset
        return student_announcement_queryset(student, qs)
    if department is not None:
        return qs.filter(department=department)
    qs = qs.filter(department__isnull=True)
    if audience != 'both' and not college:
        return qs.none()
    if college is not None:
        qs = qs.filter(college__iexact=college)
    return qs


@school_service
def get_active_announcements(college=None, *, audience='both', department=None, student=None):
    qs = active_announcement_queryset(college, audience=audience, department=department, student=student)
    return [
        {
            'college': a.department.name if a.department_id else a.get_college_display(),
            'message': a.message,
            'posted_at': a.posted_at.strftime('%b %d, %Y'),
        }
        for a in qs
    ]

def _build_html_email(subject, template_name, context, recipient_list):
    context = {**context, 'site_url': settings.SITE_URL}
    html_content = render_to_string(f'emails/{template_name}', context)
    text_content = strip_tags(html_content)
    msg = EmailMultiAlternatives(subject, text_content, settings.DEFAULT_FROM_EMAIL, recipient_list)
    msg.attach_alternative(html_content, "text/html")
    return msg


def _send_html_email(subject, template_name, context, recipient_list, fail_silently=False, *, text_content=None):
    msg = _build_html_email(subject, template_name, context, recipient_list)
    if text_content is not None:
        msg.body = text_content
    return msg.send(fail_silently=fail_silently)


def send_schedule_uploaded_email(faculty_user, uploaded_events, uploaded_by):
    """Notify the recipient about only the newly saved College Head upload."""
    school = require_school(faculty_user.school)
    if uploaded_by.school_id != school.pk:
        raise ValueError('A schedule upload must stay within the sender’s school.')
    email = (faculty_user.email or '').strip()
    if not email:
        return False
    entries = []
    for event in uploaded_events:
        start_date = event.recurrence_start_date or event.date
        end_date = event.recurrence_end_date or event.date or start_date
        entries.append({
            'event': event,
            'start_date': start_date,
            'end_date': end_date if end_date != start_date else None,
        })
    return bool(_send_html_email(
        'Your College Head uploaded your schedule — FacSync',
        'schedule_uploaded.html',
        {
            'name': faculty_user.get_full_name() or faculty_user.username,
            'uploader_name': uploaded_by.get_full_name() or uploaded_by.username,
            'entries': entries,
            'entry_count': len(entries),
            'schedule_url': settings.SITE_URL.rstrip('/') + reverse('faculty:schedule'),
        },
        [email],
    ))


def send_faculty_invite_email(email, college):
    email = (email or '').strip()
    if not email:
        return False
    return bool(_send_html_email(
        "You’re invited to join FacSync as a faculty member",
        'faculty_invite.html',
        {'college': college},
        [email],
    ))


def send_faculty_role_added_email(user, college, *, needs_setup=True):
    """Notify an existing account that Faculty access was added."""
    email = (user.email or '').strip()
    if not email:
        return False
    login_url = settings.SITE_URL.rstrip('/') + reverse('core:login')
    return bool(_send_html_email(
        'Faculty access added to your FacSync account',
        'faculty_role_added.html',
        {'name': user.get_full_name() or user.username, 'college': college,
         'login_url': login_url, 'needs_setup': needs_setup},
        [email],
        text_content=(f'Hi {user.get_full_name() or user.username},\n\n'
                      f'Faculty access has been added to your FacSync account for {college}. '
                      f'Sign in to FacSync at {login_url} and choose Faculty.'
                      + (' Complete Faculty setup using your Faculty ID.' if needs_setup else '')),
    ))


def send_faculty_deactivated_email(user):
    return send_faculty_removed_email(user.email, user.get_full_name() or user.username)


def send_faculty_removed_email(email, name):
    email = (email or '').strip()
    if not email:
        return False
    return bool(_send_html_email(
        "Your FacSync faculty account was deactivated",
        'faculty_removed.html',
        {'name': name},
        [email],
    ))


def send_faculty_status_email(student, faculty_name, status_label, url):
    _send_html_email(
        f"{faculty_name} is now {status_label}",
        'faculty_status_update.html',
        {
            'student_name': student.get_full_name() or student.username,
            'faculty_name': faculty_name,
            'status_label': status_label,
            'url': url,
        },
        [student.email],
        fail_silently=True,
    )

def send_depthead_invite_email(email, college, title, include_faculty_access=False, faculty_department=''):
    title_label = dict(User.TITLE_CHOICES).get(title, 'College Head')
    return bool(_send_html_email(
        "You've been invited to FacSync",
        'depthead_invite.html',
        {'college': college, 'title_label': title_label, 'include_faculty_access': include_faculty_access,
         'faculty_department': faculty_department},
        [email],
    ))


def send_head_role_added_email(user, departments, title):
    """Notify an existing Faculty account that Head access was added."""
    email = (user.email or '').strip()
    if not email:
        return False
    title_label = dict(User.TITLE_CHOICES).get(title, 'Department Head')
    login_url = settings.SITE_URL.rstrip('/') + reverse('core:login')
    return bool(_send_html_email(
        f'{title_label} access added to your FacSync account',
        'head_role_added.html',
        {'name': user.get_full_name() or user.username, 'title_label': title_label,
         'departments': departments, 'login_url': login_url},
        [email],
        text_content=(f'Hi {user.get_full_name() or user.username},\n\n'
                      f'{title_label} access has been added to your existing FacSync account for {departments}. '
                      f'Your Faculty profile and history are unchanged. Sign in at {login_url}.'),
    ))

def send_head_role_changed_email(user, previous_title, departments):
    """Notify a head after a saved change between head designations."""
    email = (user.email or '').strip()
    if not email:
        return False
    titles = dict(User.TITLE_CHOICES)
    previous_label = titles.get(previous_title, 'Department Head')
    title_label = titles.get(user.title, 'Department Head')
    login_url = settings.SITE_URL.rstrip('/') + reverse('core:login')
    return bool(_send_html_email(
        f'Your FacSync role has changed to {title_label}',
        'head_role_changed.html',
        {'name': user.get_full_name() or user.username, 'previous_label': previous_label,
         'title_label': title_label, 'departments': departments, 'login_url': login_url},
        [email],
        text_content=(f'Hi {user.get_full_name() or user.username},\n\n'
                      f'Your head role in FacSync has changed from {previous_label} to {title_label}.\n'
                      f'Assigned departments: {departments}.\n\n'
                      f'Sign in with your usual Google account at {login_url}.'),
    ))


def send_office_admin_invite_email(email, office):
    return _send_html_email(
        "You've been invited to FacSync as an Office Admin",
        'office_admin_invite.html',
        {'office': office},
        [email],
    )


def send_depthead_deactivated_email(user):
    _send_html_email(
        "Your FacSync College Head account was deactivated",
        'depthead_deactivated.html',
        {'name': user.get_full_name() or user.username},
        [user.email],
    )


def send_superadmin_invite_email(email, school):
    email = (email or '').strip()
    if not email:
        return False
    login_url = settings.SITE_URL.rstrip('/') + reverse('core:login')
    return bool(_send_html_email(
        "You've been invited to FacSync as a School Admin",
        'superadmin_invite.html', {'school': school, 'login_url': login_url}, [email],
        text_content=(f'You have been invited as a School Admin for {school.name} ({school.code}) on FacSync.\n\n'
                      'Sign in with Google using the email address that received this invitation. '
                      f'Your account will activate on your first login.\n\nActivate Account: {login_url}'),
    ))


def send_school_request_receipt(item):
    return bool(_send_html_email('School registration request received', 'school_request_receipt.html',
        {'application': item, 'status_url': settings.SITE_URL.rstrip('/') + reverse('core:school_registration')},
        [item.applicant_email]))


def send_school_inquiry_receipt(item):
    return bool(_send_html_email('School access inquiry received', 'school_access_update.html',
        {'heading': 'Inquiry received', 'inquiry': item,
         'message': 'Your inquiry is awaiting initial review. This has not created a school or reserved its domain.'}, [item.email]))


def send_school_inquiry_notification(item):
    recipients = list(User._base_manager.filter(role='systemadmin', school__isnull=True,
        is_active=True, account_status='active').exclude(email='').values_list('email', flat=True))
    if not recipients:
        return True
    return bool(_send_html_email('School onboarding awaiting review', 'school_access_update.html',
        {'heading': 'School onboarding update', 'inquiry': item, 'message': item.get_stage_display(),
         'action_url': settings.SITE_URL.rstrip('/') + reverse('systemadmin:inquiry_review', args=[item.pk]),
         'action_label': 'Review inquiry'}, list(dict.fromkeys(recipients))))


def send_school_access_update(item, token, applicant_message=''):
    registration = item.stage == 'registration_wait'
    heading = ('Complete school registration' if registration else 'Complete school verification') if token else 'School inquiry update'
    context = {'heading': heading, 'inquiry': item, 'message': applicant_message,
        'rejected': item.stage == 'rejected', 'has_invitation': bool(token)}
    if token:
        context.update(action_url=settings.SITE_URL.rstrip('/') + reverse('core:school_access_link', args=[token]),
            action_label='Register school' if registration else 'Complete verification')
    return bool(_send_html_email(heading, 'school_access_update.html', context, [item.email]))


def send_school_request_notification(item):
    from .models import User
    recipients = list(User._base_manager.filter(role='systemadmin', school__isnull=True,
        is_active=True, account_status='active').exclude(email='').values_list('email', flat=True))
    if not recipients:
        return True
    return bool(_send_html_email('School registration request awaiting review', 'school_request_notification.html',
        {'application': item, 'review_url': settings.SITE_URL.rstrip('/') + reverse('systemadmin:request_review', args=[item.pk])},
        list(dict.fromkeys(recipients))))


def send_school_request_rejection(item):
    return bool(_send_html_email('School registration request update', 'school_request_rejected.html',
        {'application': item, 'status_url': settings.SITE_URL.rstrip('/') + reverse('core:school_registration')},
        [item.applicant_email]))


def send_superadmin_deactivated_email(user):
    email = (user.email or '').strip()
    if not email:
        return False
    name = user.get_full_name() or user.username
    return bool(_send_html_email(
        'Your FacSync School Admin account was deactivated',
        'superadmin_deactivated.html', {'name': name, 'school': user.school}, [email],
        text_content=(f'Hi {name},\n\nYour School Admin account for {user.school.name} '
                      f'({user.school.code}) has been deactivated through FacSync Super Admin. '
                      'You will not be able to sign in until it is reactivated. '
                      'If you believe this was a mistake, please contact FacSync Super Admin.'),
    ))

logger = logging.getLogger(__name__)


@school_service
def _email_college_faculty(college, subject, template, context, *, department=None):
    if not college and department is None:
        return
    recipients = User.objects.filter(
        role_filter('faculty'), account_status='active', is_active=True,
    ).distinct().exclude(email='')
    recipients = recipients.filter(department=department) if department else recipients.filter(department__isnull=True, college__iexact=college)
    backend = get_connection()
    batch_sender = getattr(backend, 'send_personalized_batch', None)
    if callable(batch_sender):
        started = perf_counter()
        messages = [
            _build_html_email(subject, template, {
                **context, 'name': faculty.get_full_name() or faculty.username,
                'college': department.name if department else get_college_label(college),
            }, [faculty.email.strip()])
            for faculty in recipients if faculty.email.strip()
        ]
        try:
            result = batch_sender(messages)
        except Exception:
            # Provider error details can contain addresses, content or credentials.
            logger.error('Faculty email batch failed before a complete result; not retrying.')
            return
        log = logger.warning if result.rejected or result.unknown else logger.info
        log('Faculty email batch: template=%s recipients=%s accepted=%s rejected=%s unknown=%s duration_ms=%.0f',
            template, len(messages), result.accepted, result.rejected, result.unknown,
            (perf_counter() - started) * 1000)
        return result
    for faculty in recipients:
        if not faculty.email.strip():
            continue
        try:
            _send_html_email(subject, template, {
                **context, 'name': faculty.get_full_name() or faculty.username,
                'college': department.name if department else get_college_label(college),
            }, [faculty.email])
        except Exception:
            logger.exception('Failed to send %s to faculty %s', template, faculty.pk)


def send_announcement_email_to_faculty(announcement):
    if announcement.audience not in ('faculty', 'both'):
        return
    _email_college_faculty(
        announcement.college, 'New department announcement' if announcement.department_id else 'New college announcement', 'college_announcement.html',
        {'message': announcement.message, 'expiry': announcement.expiry, 'unit_label': 'Department' if announcement.department_id else 'College'},
        school=announcement.school, department=announcement.department,
    )


@school_service
def _email_college_students(college, subject, template, context, *, department=None, student_levels=None):
    from django.db.models import Q
    from .student_announcements import student_recipients

    recipients = User.objects.filter(
        role_filter('student'), account_status='active', is_active=True,
    ).distinct().exclude(email='')
    if department is not None:
        recipients = recipients.filter(student_recipients(department, student_levels or []))
        unit_label = department.name
    else:
        # College-level announcements target students whose academic department
        # belongs to the college, while retaining support for legacy college-only
        # student records.
        recipients = recipients.filter(
            Q(department__college__code__iexact=college) | Q(college__iexact=college)
        )
        unit_label = get_college_label(college)
    for student in recipients:
        if not student.email.strip():
            continue
        try:
            _send_html_email(subject, template, {
                **context, 'name': student.get_full_name() or student.username,
                'college': unit_label,
            }, [student.email.strip()])
        except Exception:
            logger.exception('Failed to send %s to student %s', template, student.pk)


def send_announcement_email_to_students(announcement):
    if announcement.audience not in ('students', 'both'):
        return
    _email_college_students(
        announcement.college, 'New department announcement' if announcement.department_id else 'New college announcement',
        'college_announcement.html',
        {'message': announcement.message, 'expiry': announcement.expiry,
         'unit_label': 'Department' if announcement.department_id else 'College'},
        school=announcement.school, department=announcement.department,
        student_levels=announcement.student_levels,
    )


def send_closure_email_to_faculty(closure):
    if not closure.is_closed:
        return
    _email_college_faculty(
        closure.college, 'Department closed for new consultation requests' if closure.department_id else 'College closed for new consultation requests', 'college_closure.html',
        {'reason': closure.reason, 'closure_start': closure.closure_start, 'closure_end': closure.closure_end,
         'unit_label': 'Department' if closure.department_id else 'College'},
        school=closure.school, department=closure.department,
    )
