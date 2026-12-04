from apps.core.account_lifecycle import access_response, with_consultation_counts
from apps.core.audit import record_account_action
from django.shortcuts import get_object_or_404, render, redirect
from django.contrib.auth.decorators import login_required
from django.contrib.auth import get_user_model
from apps.core.decorators import role_required
from django.contrib import messages
from django.http import JsonResponse
import logging
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.deletion import ProtectedError
from apps.core.colleges import get_college_choices, get_unit_choices
from apps.core.faculty import mark_inactive_faculty
from .forms import DeptHeadInviteForm, FacultySuperInviteForm, OfficeAdminInviteForm, HeadAssignmentForm, StudentAdminForm, FacultyAdminForm
from .assignment_services import add_head_access_to_faculty, ensure_unique_college_head, lock_departments, validate_faculty_head_assignment
from .department_views import form_error
from apps.core.models import AccountActionLog, User, UserRole, College, Department, DeptHeadInvite, Office, FacultyInvite, OfficeAdminInvite, OfficeClosure, CollegeAnnouncement, School
from apps.core.role_access import role_filter, available_roles, has_role
from apps.core.invitations import invitation_domain_error
from apps.core.forms import CollegeForm, OfficeForm
from apps.core.education import LEVEL_CHOICES
from apps.core.services import (
    send_depthead_invite_email,
    send_head_role_added_email,
    send_head_role_changed_email,
    send_depthead_deactivated_email,
    send_faculty_invite_email,
    send_faculty_removed_email,
    send_office_admin_invite_email,
)
from apps.faculty.models import FacultyProfile, ConsultationRequest

logger = logging.getLogger(__name__)


def _pending_admin_invitation_exists(school, email):
    """Return whether an email already appears in the Admin Invitations table."""
    normalized = (email or '').strip().casefold()
    if not normalized:
        return False
    return (
        DeptHeadInvite.objects.filter(school=school, used=False, email__iexact=normalized).exists()
        or OfficeAdminInvite.objects.filter(school=school, used=False, email__iexact=normalized).exists()
    )


def _invite_domain_response(request, invite, back):
    error = invitation_domain_error(invite)
    if error:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'error': error}, status=400)
        messages.error(request, error)
        return redirect(back)
    return None


def _choice_filter(request, key, choices):
    value = request.GET.get(key, '')
    return value if value.isdecimal() and choices.filter(pk=value).exists() else ''


def _department_filter(request, allow_unassigned=False):
    if allow_unassigned and request.GET.get('department') == 'unassigned':
        return 'unassigned'
    return _choice_filter(request, 'department', Department.objects.all())


def _filter_query(request, keys):
    from urllib.parse import urlencode
    return urlencode({key: request.GET[key] for key in keys if request.GET.get(key)})


@login_required
@role_required('superadmin')
def school_settings(request):
    from .forms import SchoolDetailsForm, SchoolEducationForm, SchoolIdentifierLengthForm
    details_action = request.method == 'POST' and request.POST.get('action') == 'school_details'
    identifiers_action = request.method == 'POST' and request.POST.get('action') == 'identifier_lengths'
    domain = request.user.school.domains.order_by('pk').first()
    details_form = SchoolDetailsForm(request.POST if details_action else None, school=request.user.school,
        initial={'name': request.user.school.name, 'domain': domain.domain if domain else ''})
    form = SchoolEducationForm(request.POST if request.method == 'POST' and not details_action else None,
        initial={'educational_levels': request.user.school.educational_levels})
    identifier_form = SchoolIdentifierLengthForm(
        request.POST if identifiers_action else None,
        initial={'student_id_length': request.user.school.student_id_length,
                 'faculty_id_length': request.user.school.faculty_id_length},
    )
    if request.method == 'POST':
        if details_action:
            if details_form.is_valid():
                try:
                    request.user.school.set_school_details(actor=request.user, **details_form.cleaned_data)
                except ValidationError as error:
                    details_form.add_error(None, error.messages)
                except IntegrityError:
                    details_form.add_error('domain', 'This domain is already assigned to another school.')
                else:
                    return JsonResponse({'success': True, 'message': 'School details updated.'})
            return form_error(details_form)
        if identifiers_action:
            if identifier_form.is_valid():
                try:
                    request.user.school.set_identifier_lengths(actor=request.user, **identifier_form.cleaned_data)
                except ValidationError as error:
                    if hasattr(error, 'message_dict'):
                        for field, messages in error.message_dict.items():
                            for message in messages:
                                identifier_form.add_error(field, message)
                    else:
                        identifier_form.add_error(None, error.messages)
                else:
                    return JsonResponse({'success': True, 'message': 'Profile ID requirements updated.'})
            return form_error(identifier_form)
        if form.is_valid():
            try:
                request.user.school.set_educational_levels(form.cleaned_data['educational_levels'], actor=request.user)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return JsonResponse({'success': True, 'message': 'School educational levels updated.'})
        return form_error(form)
    return render(request, 'schooladmin/schoolSettings.html', {
        'form': form, 'details_form': details_form, 'identifier_form': identifier_form,
        'locked_educational_levels': set(User.objects.filter(
            school=request.user.school, role='student',
            educational_level__in=request.user.school.educational_levels,
        ).values_list('educational_level', flat=True)),
    })


@login_required
@role_required('superadmin')
def account_action_logs(request):
    logs = list(AccountActionLog.objects.filter(
        school_id=request.user.school_id,
    ).select_related('actor').order_by('-created_at', '-pk')[:100])
    action_labels = {
        'account_edited': 'Account edited', 'invite_edited': 'Invitation edited',
        'department_edited': 'Department edited', 'college_edited': 'College edited',
        'office_edited': 'Office edited',
        'office_deactivate': 'Office deactivated', 'office_reactivate': 'Office reactivated',
        'college_deactivate': 'College deactivated', 'college_reactivate': 'College reactivated',
        'department_deactivate': 'Department deactivated', 'department_reactivate': 'Department reactivated',
        'deactivate': 'Account deactivated', 'reactivate': 'Account reactivated',
        'remove': 'Account removed', 'role_added': 'Role added', 'role_removed': 'Role removed',
        'account_activated': 'Account activated', 'invite_created': 'Invitation created',
        'invite_removed': 'Invitation removed',
    }
    target_labels = {
        'core.office': 'Office', 'core.college': 'College', 'core.department': 'Department',
        'core.user': 'Account', 'core.deptheadinvite': 'Department Head invitation',
        'core.officeadmininvite': 'Office Admin invitation', 'core.facultyinvite': 'Faculty invitation',
    }
    for log in logs:
        log.action_label = action_labels.get(log.action, log.action.replace('_', ' ').capitalize())
        log.target_kind = target_labels.get(log.target_type, 'Record')
        log.action_tone = ('negative' if any(word in log.action for word in ('deactivate', 'remove'))
                           else 'positive' if any(word in log.action for word in ('reactivate', 'activate', 'added', 'created'))
                           else 'neutral')
    return render(request, 'schooladmin/accountActionLogs.html', {'account_action_logs': logs})


def _send_saved_email(sender, *args):
    try:
        return sender(*args) is not False
    except Exception as error:
        logger.warning('admin_assignment_email_failed category=%s', type(error).__name__)
        return False


def _save_head_invitation(request):
    existing_assignment = None
    try:
        with transaction.atomic():
            school = School.objects.select_for_update().get(pk=request.user.school_id, is_active=True)
            if _pending_admin_invitation_exists(school, request.POST.get('email')):
                return JsonResponse({'success': False, 'error': 'This account already appears in Admin Invitations. Use Resend or remove the existing invitation first.'}, status=400)
            form = DeptHeadInviteForm(request.POST, school=school)
            if not form.is_valid():
                return form_error(form)
            departments = lock_departments(form.cleaned_data['departments'], school)
            ensure_unique_college_head(school, departments, form.cleaned_data['title'])
            existing = User.objects.filter(
                email__iexact=form.cleaned_data['email'], school=school,
            ).first()
            if existing:
                target, departments = add_head_access_to_faculty(
                    request.user, existing.pk, departments, form.cleaned_data['title'],
                )
                existing_assignment = (target, departments, form.cleaned_data['title'])
            else:
                saved = form.save(commit=False)
                if not saved.pk:
                    saved.invited_by = request.user
                saved.save()
                saved.departments.set(departments)
                record_account_action(actor=request.user, target=saved, action='invite_created',
                    details={'invite_type': saved._meta.label_lower, 'email': saved.email})
    except (ValidationError, IntegrityError) as error:
        message = ' '.join(error.messages) if isinstance(error, ValidationError) else 'This invitation already exists. Refresh and try again.'
        return JsonResponse({'success': False, 'error': message}, status=400)
    if existing_assignment:
        target, departments, title = existing_assignment
        labels = ', '.join(department.name for department in departments)
        sent = _send_saved_email(send_head_role_added_email, target, labels, title)
        return JsonResponse({
            'success': True,
            'existing_account': True,
            'email_sent': sent,
            'message': ('Head access added to the existing Faculty account.' if sent else
                        'Head access added, but the email could not be sent.'),
        })
    sent = _send_saved_email(send_depthead_invite_email, saved.email, ', '.join(d.name for d in departments),
        saved.title, saved.include_faculty_access, saved.faculty_department.name if saved.faculty_department_id else '')
    return JsonResponse({'success': True, 'email_sent': sent, 'message':
        'Head invitation saved and emailed.' if sent else 'Head invitation saved, but the email could not be sent.'})

@login_required
@role_required('superadmin')
def invite_depthead(request):
    if request.method == 'POST':
        return _save_head_invitation(request)
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)

@login_required
@role_required('superadmin')
def edit_depthead(request, user_id):
    if request.method == 'POST':
        if request.POST.get('role', 'depthead') != 'depthead':
            return JsonResponse({'success': False, 'error': 'Use this form to manage head assignments, not change account roles.'}, status=400)
        form = HeadAssignmentForm(request.POST, school=request.user.school, exclude_user_id=user_id)
        if not form.is_valid():
            return form_error(form)
        try:
            with transaction.atomic():
                school = School.objects.select_for_update().get(pk=request.user.school_id, is_active=True)
                departments = lock_departments(form.cleaned_data['departments'], school)
                depthead = get_object_or_404(
                    User.objects.select_for_update().filter(role_filter('depthead')), pk=user_id,
                )
                before = {'title': depthead.title, 'department_ids': list(depthead.managed_departments.values_list('pk', flat=True))}
                ensure_unique_college_head(
                    school,
                    departments,
                    form.cleaned_data['title'],
                    exclude_user_id=depthead.pk,
                )
                if has_role(depthead, 'faculty'):
                    validate_faculty_head_assignment(depthead, departments, form.cleaned_data['title'])
                previous_title = depthead.title or 'chairperson'
                depthead.title = form.cleaned_data['title']
                first = departments[0]
                update_fields = ['title']
                if not has_role(depthead, 'faculty'):
                    depthead.college = first.college.code if first.college else ''
                    update_fields.append('college')
                depthead.save(update_fields=update_fields)
                depthead.managed_departments.set(departments)
                after = {'title': depthead.title, 'department_ids': [item.pk for item in departments]}
                if before != after:
                    record_account_action(actor=request.user, target=depthead, action='account_edited',
                        before=before, after=after)
        except ValidationError as error:
            return JsonResponse({'success': False, 'error': ' '.join(error.messages)}, status=400)
        if previous_title != depthead.title:
            labels = ', '.join(department.name for department in departments)
            sent = _send_saved_email(send_head_role_changed_email, depthead, previous_title, labels)
            return JsonResponse({'success': True, 'email_sent': sent, 'message': (
                'Head assignments saved. Role-change email accepted for sending.' if sent else
                'Head assignments saved, but the role-change email could not be sent.'
            )})
        return JsonResponse({'success': True, 'message': 'Head assignments saved. Account status is unchanged.'})
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def remove_admin_invite(request, invite_type, invite_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    model = {'head': DeptHeadInvite, 'office': OfficeAdminInvite}.get(invite_type)
    if model is None:
        raise PermissionDenied('Unknown invitation type.')
    with transaction.atomic():
        invite = get_object_or_404(model.objects.select_for_update(), pk=invite_id, used=False)
        record_account_action(actor=request.user, target=invite, action='invite_removed',
            details={'invite_type': invite._meta.label_lower, 'email': invite.email})
        invite.delete()
    return JsonResponse({'success': True, 'message': 'Invitation removed.'})


@login_required
@role_required('superadmin')
def resend_head_invite(request, invite_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    with transaction.atomic():
        get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
        invite = get_object_or_404(DeptHeadInvite.objects.select_for_update(), pk=invite_id, used=False)
        domain_response = _invite_domain_response(request, invite, 'superadmin:manage_admins')
        if domain_response is not None:
            return domain_response
        departments = list(invite.departments.select_related('college'))
        faculty_department = invite.faculty_department
        invalid = (
            not departments
            or any(not unit.is_active or (unit.college_id and not unit.college.is_active) for unit in departments)
            or (invite.include_faculty_access and (
                faculty_department is None or not faculty_department.is_active
            ))
            or User._base_manager.filter(email__iexact=invite.email).exists()
        )
        if invalid:
            return JsonResponse({
                'success': False,
                'error': 'This invitation is no longer available. Refresh the account list.',
            }, status=400)
    sent = _send_saved_email(
        send_depthead_invite_email,
        invite.email,
        ', '.join(unit.name for unit in departments),
        invite.title,
        invite.include_faculty_access,
        faculty_department.name if faculty_department else '',
    )
    return _office_invite_result(
        request,
        'Invitation emailed.' if sent else 'Invitation remains saved, but the email could not be sent.',
        sent,
    )


@login_required
@role_required('superadmin')
def remove_depthead(request, user_id):
    depthead = get_object_or_404(User.objects.filter(role_filter('depthead')), id=user_id)
    if request.method == 'POST':
        if has_role(depthead, 'faculty'):
            return JsonResponse({'success': False, 'error':
                'This is a dual-role account. Use Remove Head access to preserve the Faculty account.'}, status=409)
        response = access_response(depthead, reactivate=request.POST.get('action') == 'reactivate', actor=request.user)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return response
        messages.success(request, 'Account access updated. Consultation history is preserved.')
        return redirect('superadmin:manage_admins')
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def delete_depthead(request, user_id):
    depthead = get_object_or_404(User.objects.filter(role_filter('depthead')), id=user_id)
    if request.method == 'POST':
        if has_role(depthead, 'faculty'):
            with transaction.atomic():
                target = get_object_or_404(User.objects.select_for_update(), pk=depthead.pk)
                target.managed_departments.clear()
                target.role = 'faculty'
                target.title = None
                target.save(update_fields=['role', 'title'])
                UserRole.objects.filter(user=target, role__in=['faculty', 'depthead']).delete()
                record_account_action(actor=request.user, target=target, action='role_removed',
                    before={'role': 'depthead'}, after={'role': 'faculty'}, details={'removed_role': 'depthead'})
            return JsonResponse({'success': True, 'message':
                'Head access removed. The Faculty account and its history were preserved.'})
        try:
            with transaction.atomic():
                record_account_action(actor=request.user, target=depthead, action='remove',
                    before={'role': depthead.role, 'account_status': depthead.account_status}, after={'removed': True})
                depthead.delete()
        except ProtectedError:
            return JsonResponse({'success': False, 'error':
                'This Department Head has linked consultation history or records and cannot be removed. Deactivate the account instead.'}, status=409)
        return JsonResponse({'success': True, 'message': 'Department Head account removed.'})
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def remove_office_admin(request, user_id):
    office_admin = get_object_or_404(User, id=user_id, role='officeadmin')
    if request.method == 'POST':
        return access_response(office_admin, reactivate=request.POST.get('action') == 'reactivate', actor=request.user)
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def delete_office_admin(request, user_id):
    office_admin = get_object_or_404(User, id=user_id, role='officeadmin')
    if request.method == 'POST':
        try:
            with transaction.atomic():
                record_account_action(actor=request.user, target=office_admin, action='remove',
                    before={'role': office_admin.role, 'account_status': office_admin.account_status}, after={'removed': True})
                office_admin.delete()
        except ProtectedError:
            return JsonResponse({'success': False, 'error':
                'This Office Admin has linked records and cannot be removed. Deactivate the account instead.'}, status=409)
        return JsonResponse({'success': True, 'message': 'Office Admin account removed.'})
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def superadmin_dashboard(request):
    from django.db.models import Count
    from django.db.models.functions import Upper

    offers_college = request.user.school.offers_college
    colleges = list((College if offers_college else Department).objects.order_by('name'))
    total_colleges = len(colleges)
    total_faculty = User.objects.filter(role_filter('faculty'), account_status='active').distinct().count()
    total_consultations = ConsultationRequest.objects.count()

    # Aggregate all units together; distinct profiles avoid multiplying faculty
    # totals when the consultation join contains several requests per person.
    profiles = FacultyProfile.objects.all()
    if offers_college:
        profiles = profiles.annotate(unit_key=Upper('college_id'))
        group_field = 'unit_key'
    else:
        group_field = 'user__department_id'
    summaries = {
        row[group_field]: row
        for row in profiles.order_by().values(group_field).annotate(
            faculty_count=Count('pk', distinct=True),
            available_count=Count('pk', filter=Q(current_status='available'), distinct=True),
            consultation_count=Count('consultation_requests',
                filter=Q(consultation_requests__user__school_id=request.user.school_id)),
        )
    }
    college_data = []
    for college in colleges:
        summary = summaries.get(college.code.upper() if offers_college else college.pk, {})
        faculty_count = summary.get('faculty_count', 0)
        available_count = summary.get('available_count', 0)
        college_data.append({
            'code': college.code,
            'name': college.name,
            'total_consultations': summary.get('consultation_count', 0),
            'active_faculty': faculty_count,
            'availability_rate': round((available_count / faculty_count * 100), 0) if faculty_count else 0,
        })

    return render(request, 'schooladmin/schoolAdminDashboard.html', {
        'total_colleges': total_colleges,
        'total_faculty': total_faculty,
        'total_consultations': total_consultations,
        'colleges': colleges,
        'college_data_json': college_data,
    })

@login_required
@role_required('superadmin')
def manage_colleges(request):
    if not request.user.school.offers_college and not request.user.school_admin_access['departments']:
        raise PermissionDenied('College is not an offered educational level.')
    colleges = College.objects.all().prefetch_related('departments').order_by('name')
    from django.db.models import Count
    from .forms import DepartmentForm
    departments = Department.objects.select_related('college').annotate(
        member_count=Count('members', distinct=True), head_count=Count('head_assignments', distinct=True)).order_by('name', 'pk')
    college_count = colleges.count()
    department_count = departments.count()
    colleges_page = Paginator(colleges, 8).get_page(request.GET.get('colleges_page'))
    departments_page = Paginator(departments, 8).get_page(request.GET.get('departments_page'))
    return render(request, 'schooladmin/manageAcademicUnits.html', {
        'college_count': college_count, 'department_count': department_count,
        'colleges': colleges_page,
        'departments': departments_page,
        'department_form': DepartmentForm(),
    })

@login_required
@role_required('superadmin')
def manage_offices(request):
    from django.db.models.functions import Upper

    offices = list(Office.objects.all().order_by('name'))
    admins_by_code = {}
    for admin in User.objects.filter(role='officeadmin').annotate(office_code=Upper('college')):
        admins_by_code.setdefault(admin.office_code, []).append(admin)
    for office in offices:
        office.head_users = admins_by_code.get(office.code.upper(), [])
    from .forms import OfficeEditForm
    return render(request, 'schooladmin/manageOffices.html', {'offices': offices,
        'office_count': len(offices),
        'office_form': OfficeForm(auto_id='createOffice_%s'),
        'office_edit_form': OfficeEditForm(auto_id='editOffice_%s')})

@login_required
@role_required('superadmin')
def manage_admins(request):
    department_filter = _department_filter(request)
    depthead_accounts = list(with_consultation_counts(
        User.objects.filter(role_filter('depthead')),
    ).prefetch_related('managed_departments__college', 'role_assignments').distinct())
    for user in depthead_accounts:
        user.department_ids = ','.join(str(item.pk) for item in user.managed_departments.all())
        user.department_names = ', '.join(item.name for item in user.managed_departments.all())
        user.college_labels = ', '.join(sorted({item.college.name for item in user.managed_departments.all() if item.college}))
        user.has_faculty_role = has_role(user, 'faculty')
    if department_filter:
        depthead_accounts = [user for user in depthead_accounts if department_filter in user.department_ids.split(',')]
    invites = list(DeptHeadInvite.objects.filter(used=False).prefetch_related('departments__college'))
    for invite in invites:
        invite.department_ids = ','.join(str(item.pk) for item in invite.departments.all())
        invite.department_names = ', '.join(item.name for item in invite.departments.all())
        invite.invite_type = 'head'
    if department_filter:
        invites = [invite for invite in invites if department_filter in invite.department_ids.split(',')]
    office_admin_accounts = list(with_consultation_counts(User.objects.filter(role='officeadmin')).order_by('email'))
    office_invites = list(OfficeAdminInvite.objects.filter(used=False).order_by('email'))
    for invite in office_invites:
        invite.invite_type = 'office'
    admin_invites = sorted(invites + office_invites, key=lambda invite: (invite.email or '').casefold())
    depthead_count = len(depthead_accounts)
    office_admin_count = len(office_admin_accounts)
    return render(request, 'schooladmin/manageAdmins.html', {
        'department_filter': department_filter,
        'depthead_count': depthead_count, 'office_admin_count': office_admin_count,
        'filter_query': _filter_query(request, ['department']),
        'depthead_accounts': Paginator(depthead_accounts, 8).get_page(request.GET.get('depthead_page')),
        'admin_invites': Paginator(admin_invites, 8).get_page(request.GET.get('admin_invites_page')),
        'departments': Department.objects.filter(is_active=True).select_related('college'),
        'office_admin_accounts': Paginator(office_admin_accounts, 8).get_page(request.GET.get('office_admin_page')),
        'college_choices': get_college_choices(),
        'dept_head_form': DeptHeadInviteForm(),
        'head_colleges': College.objects.filter(is_active=True),
        'role_choices': [choice for choice in User.ROLE_CHOICES if choice[0] in {'student', 'faculty', 'depthead'}],
        'title_choices': User.TITLE_CHOICES,
        'education_level_choices': [choice for choice in LEVEL_CHOICES if choice[0] in request.user.school.educational_levels],
        'office_admin_form': OfficeAdminInviteForm(),
    })

@login_required
@role_required('superadmin')
def manage_faculty(request):
    from apps.core.education import LEVEL_CHOICES
    from apps.core.role_access import ROLE_LABELS, SINGLE_ROLES
    explicit_faculty_users = UserRole.objects.filter(role='faculty').values('user_id')
    faculty_users = list(with_consultation_counts(User.objects.filter(
        role_filter('faculty') | Q(pk__in=explicit_faculty_users),
    )).select_related('faculty_profile', 'department__college').prefetch_related(
        'role_assignments').distinct().order_by(
        'first_name', 'last_name', 'username'
    ))
    mark_inactive_faculty(faculty_users)
    offices = {office.code.casefold(): office for office in Office.objects.all()}
    for user in faculty_users:
        assignments = {assignment.role: assignment.is_active for assignment in user.role_assignments.all()}
        user.faculty_access_active = assignments.get('faculty', user.role == 'faculty')
        # Match available_roles() using the assignments already prefetched for
        # this page, instead of values_list() querying each user's roles again.
        roles = {role for role, enabled in assignments.items()
                 if enabled and role in ROLE_LABELS and role not in SINGLE_ROLES}
        if user.role in SINGLE_ROLES:
            roles.clear()
        if user.role in ROLE_LABELS and assignments.get(user.role, True):
            roles.add(user.role)
        user.has_other_active_role = bool(roles - {'faculty'})
        office = offices.get(str(user.college or '').casefold()) if not user.department_id else None
        user.unit_value = f'department:{user.department_id}' if user.department_id else f'office:{office.pk}' if office else ''
        user.unit_label = user.department.name if user.department_id else office.name if office else 'Not assigned'
        user.college_label = user.department.college.name if user.department_id and user.department.college else ''
        user.college_filter = str(user.department.college_id) if user.department_id and user.department.college_id else ''
    department_filter = _department_filter(request)
    college_filter = _choice_filter(request, 'college', College.objects.all()) if request.user.school.offers_college else ''
    office_filter = _choice_filter(request, 'office', Office.objects.all())
    faculty_level_filter = request.GET.get('faculty_level', '') if request.GET.get('faculty_level') in {'shs', 'college'} else ''
    faculty_search = request.GET.get('faculty_search', '').strip()
    if faculty_level_filter and faculty_level_filter != 'college':
        college_filter = ''
    if faculty_level_filter:
        faculty_users = [user for user in faculty_users if user.department_id and faculty_level_filter in (user.department.student_levels or [])]
    if department_filter:
        faculty_users = [user for user in faculty_users if str(user.department_id) == department_filter]
    if college_filter:
        faculty_users = [user for user in faculty_users if user.college_filter == college_filter]
    if office_filter:
        faculty_users = [user for user in faculty_users if user.unit_value == 'office:' + office_filter]
    faculty_profiles = {user.pk: user.faculty_profile for user in faculty_users
                        if hasattr(user, 'faculty_profile')}
    if faculty_search:
        needle = faculty_search.casefold()
        faculty_users = [
            user for user in faculty_users
            if needle in ' '.join((
                user.first_name, user.last_name, user.username, user.email,
                faculty_profiles.get(user.pk).faculty_id if faculty_profiles.get(user.pk) else '',
            )).casefold()
        ]
    faculty_users.sort(key=lambda user: (
        faculty_profiles.get(user.pk).faculty_id.casefold()
        if faculty_profiles.get(user.pk) else '~',
    ))
    faculty_count = len(faculty_users)
    invites = list(FacultyInvite.objects.filter(used=False).select_related('department__college'))
    for invite in invites:
        office = offices.get(str(invite.college or '').casefold())
        invite.unit_label = invite.department.name if invite.department_id else office.name if office else invite.college
        invite.unit_value = f'department:{invite.department_id}' if invite.department_id else f'office:{office.pk}' if office else ''
        invite.college_filter = str(invite.department.college_id) if invite.department_id and invite.department.college_id else ''
    if department_filter:
        invites = [invite for invite in invites if str(invite.department_id) == department_filter]
    if college_filter:
        invites = [invite for invite in invites if invite.college_filter == college_filter]
    if office_filter:
        invites = [invite for invite in invites if invite.unit_value == 'office:' + office_filter]

    return render(request, 'schooladmin/manageFaculty.html', {
        'department_filter': department_filter, 'college_filter': college_filter, 'office_filter': office_filter,
        'faculty_level_filter': faculty_level_filter, 'faculty_search': faculty_search,
        'departments': Department.objects.filter(school=request.user.school, is_active=True).select_related('college').order_by('name'),
        'offices': Office.objects.filter(school=request.user.school).order_by('name'),
        'filter_query': _filter_query(request, ['department', 'college', 'office', 'faculty_level', 'faculty_search']),
        'faculty_count': faculty_count,
        'education_level_choices': [choice for choice in LEVEL_CHOICES if choice[0] in (request.user.school.educational_levels or [])],
        'active_faculty': Paginator(faculty_users, 12).get_page(request.GET.get('faculty_page')),
        'college_choices': get_unit_choices(),
        'faculty_invite_form': FacultySuperInviteForm(),
        'faculty_invites': Paginator(invites, 12).get_page(request.GET.get('faculty_invites_page')),
        'colleges': College.objects.all(),
        'faculty_filter_levels': [(key, label) for key, label in LEVEL_CHOICES if key in {'shs', 'college'} and key in request.user.school.educational_levels],
        'faculty_edit_levels': [
            (key, label) for key, label in LEVEL_CHOICES
            if key in request.user.school.educational_levels
        ] + [('office', 'Office')],
    })


@login_required
@role_required('superadmin')
def edit_faculty_superadmin(request, user_id):
    faculty = get_object_or_404(FacultyProfile.objects.select_related('user'), user_id=user_id)
    if request.method != 'POST':
        return redirect('superadmin:manage_faculty')
    with transaction.atomic():
        faculty = get_object_or_404(FacultyProfile.objects.select_for_update().select_related('user'), user_id=user_id)
        form = FacultyAdminForm(request.POST, faculty=faculty)
        if form.is_valid():
            data = form.cleaned_data
            department, office = data['assignment']
            before = {'department_id': faculty.user.department_id, 'college': faculty.user.college}
            faculty.user.department = department
            faculty.user.college = office.code if office else (department.college.code if department and department.college else '')
            faculty.user.save(update_fields=['department', 'college'])
            after = {'department_id': faculty.user.department_id, 'college': faculty.user.college}
            if before != after:
                record_account_action(actor=request.user, target=faculty.user, action='account_edited',
                    before=before, after=after)
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'message': 'Faculty account updated.'})
            messages.success(request, 'Faculty account updated.')
            return redirect('superadmin:manage_faculty')
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'success': False, 'errors': form.errors.get_json_data()}, status=400)
    return redirect('superadmin:manage_faculty')

@login_required
@role_required('superadmin')
def manage_students(request):
    from apps.core.education import LEVEL_CHOICES, YEAR_CHOICES
    student_accounts = with_consultation_counts(User.objects.filter(role='student')).select_related('department__college').order_by('first_name', 'last_name', 'pk')
    student_search = request.GET.get('student_search', '').strip()
    if student_search:
        student_accounts = student_accounts.filter(
            Q(first_name__icontains=student_search)
            | Q(last_name__icontains=student_search)
            | Q(username__icontains=student_search)
            | Q(email__icontains=student_search)
            | Q(student_id__icontains=student_search)
        )
    college_filter = _choice_filter(request, 'college', College.objects.all()) if request.user.school.offers_college else ''
    offered_levels = request.user.school.educational_levels or []
    student_level_filter = request.GET.get('student_level', '') if request.GET.get('student_level') in offered_levels else ''
    if student_level_filter and student_level_filter != 'college':
        college_filter = ''
    allowed_years = dict(YEAR_CHOICES.get(student_level_filter, []))
    student_year_filter = request.GET.get('student_year', '') if request.GET.get('student_year') in allowed_years else ''
    departments = Department.objects.select_related('college').order_by('name')
    if student_level_filter:
        eligible_department_ids = [department.pk for department in departments
                                   if student_level_filter in (department.student_levels or [])]
        departments = departments.filter(pk__in=eligible_department_ids)
    department_filter = _choice_filter(request, 'department', departments)
    if request.GET.get('department') == 'unassigned':
        department_filter = 'unassigned'
    if department_filter == 'unassigned':
        student_accounts = student_accounts.filter(department__isnull=True)
    elif department_filter:
        student_accounts = student_accounts.filter(department_id=department_filter)
    if college_filter:
        student_accounts = student_accounts.filter(department__college_id=college_filter)
    if student_level_filter:
        student_accounts = student_accounts.filter(educational_level=student_level_filter)
    if student_year_filter:
        student_accounts = student_accounts.filter(year_level=student_year_filter)
    student_accounts = student_accounts.order_by(
        F('student_id').asc(nulls_last=True), 'first_name', 'last_name', 'pk',
    )
    student_count = student_accounts.count()
    return render(request, 'schooladmin/manageStudents.html', {
        'departments': departments, 'department_filter': department_filter,
        'edit_departments': Department.objects.select_related('college').order_by('name'),
        'college_filter': college_filter, 'colleges': College.objects.order_by('name'),
        'filter_query': _filter_query(request, ['department', 'college', 'student_level', 'student_year', 'student_search']),
        'student_filter_levels': [(key, label) for key, label in LEVEL_CHOICES if key in offered_levels],
        'student_level_filter': student_level_filter, 'student_year_filter': student_year_filter,
        'student_search': student_search,
        'student_year_choices': {key: YEAR_CHOICES[key] for key, _ in LEVEL_CHOICES if key in offered_levels},
        'student_edit_levels': [(key, label) for key, label in LEVEL_CHOICES if key in offered_levels],
        'student_count': student_count,
        'student_accounts': Paginator(student_accounts, 12).get_page(request.GET.get('students_page'))
    })


@login_required
@role_required('superadmin')
def edit_student_superadmin(request, user_id):
    from .student_edit import edit_student_profile
    return edit_student_profile(request, user_id)


@login_required
@role_required('superadmin')
def remove_student_superadmin(request, user_id):
    student_user = get_object_or_404(User, id=user_id, role='student')
    if request.method == 'POST':
        if request.POST.get('action') == 'delete':
            try:
                with transaction.atomic():
                    record_account_action(actor=request.user, target=student_user, action='remove',
                        before={'role': student_user.role, 'account_status': student_user.account_status}, after={'removed': True})
                    student_user.delete()
            except ProtectedError:
                return JsonResponse({'success': False, 'error':
                    'This student has consultation history and cannot be deleted. Deactivate the account instead; history will be preserved.'}, status=409)
            return JsonResponse({'success': True, 'message': 'Student account permanently removed.'})
        return access_response(student_user, reactivate=request.POST.get('action') == 'reactivate', actor=request.user)
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)

@login_required
@role_required('superadmin')
def create_college(request):
    if not request.user.school.offers_college:
        return JsonResponse({'error': 'College is not an offered educational level.'}, status=403)
    if request.method == 'POST':
        form = CollegeForm(request.POST)
        if form.is_valid():
            college = form.save()
            record_account_action(actor=request.user, target=college, action='college_added',
                after={'name': college.name, 'code': college.code, 'description': college.description})
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'message': 'College created.'})
            messages.success(request, f"College '{college.name}' created with code {college.code}.")
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return form_error(form)
            for error_list in form.errors.values():
                for error in error_list:
                    messages.error(request, error)
    return redirect('superadmin:manage_colleges')

@login_required
@role_required('superadmin')
def create_office(request):
    if request.method == 'POST':
        form = OfficeForm(request.POST)
        if form.is_valid():
            office = form.save()
            record_account_action(actor=request.user, target=office, action='office_added',
                after={'name': office.name, 'code': office.code, 'description': office.description,
                       'student_levels': office.student_levels})
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'message': 'Office created.'})
            messages.success(request, f"Office '{office.name}' created with code {office.code}.")
        else:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return form_error(form)
            for error_list in form.errors.values():
                for error in error_list:
                    messages.error(request, error)
    return redirect('superadmin:manage_offices')

@login_required
@role_required('superadmin')
def delete_office(request, office_id):
    if request.method == 'POST':
        with transaction.atomic():
            get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
            office = get_object_or_404(Office.objects.select_for_update(), id=office_id)
            code = office.code
            referenced = (
                User.objects.filter(college__iexact=code).exists()
                or FacultyProfile.objects.filter(college_id__iexact=code).exists()
                or FacultyInvite.objects.filter(college__iexact=code).exists()
                or DeptHeadInvite.objects.filter(college__iexact=code).exists()
                or OfficeAdminInvite.objects.filter(office__iexact=code).exists()
                or OfficeClosure.objects.filter(college__iexact=code).exists()
                or CollegeAnnouncement.objects.filter(college__iexact=code).exists()
            )
            if referenced:
                message = 'This office is still referenced by accounts, invitations or history. Keep it to preserve those records.'
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'success': False, 'error': message}, status=409)
                messages.error(request, message)
            else:
                record_account_action(actor=request.user, target=office, action='office_removed',
                    before={'name': office.name, 'code': office.code}, after={'removed': True})
                office.delete()
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({'success': True, 'message': 'Office removed.'})
                messages.success(request, f"Office '{office.name}' removed.")
    return redirect('superadmin:manage_offices')

@login_required
@role_required('superadmin')
def invite_office_admin(request):
    if request.method == 'POST':
        try:
            with transaction.atomic():
                get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
                email = request.POST.get('email', '').strip().lower()
                school = request.user.school
                if _pending_admin_invitation_exists(school, email) and not OfficeAdminInvite.objects.filter(
                        school=school, used=False, email__iexact=email, office=request.POST.get('office')).exists():
                    message = 'This account already appears in Admin Invitations. Use Resend or remove the existing invitation first.'
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return JsonResponse({'success': False, 'error': message}, status=400)
                    messages.error(request, message)
                    return redirect('superadmin:manage_admins')
                existing = OfficeAdminInvite.objects.filter(email__iexact=email, used=False,
                                                            office=request.POST.get('office')).first()
                form = OfficeAdminInviteForm(request.POST, instance=existing)
                if not form.is_valid():
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return form_error(form)
                    for errors in form.errors.values():
                        for error in errors:
                            messages.error(request, error)
                    return redirect('superadmin:manage_admins')
                if existing:
                    return _office_invite_result(request, 'This invitation already exists. Use Resend for the saved invitation.')
                invite = form.save(commit=False)
                invite.invited_by = request.user
                invite.save()
                record_account_action(actor=request.user, target=invite, action='invite_created',
                    details={'invite_type': invite._meta.label_lower, 'email': invite.email})
        except (ValidationError, IntegrityError):
            message = 'This email is already registered or has a pending invitation. Refresh the list before retrying.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'error': message}, status=400)
            messages.error(request, message)
            return redirect('superadmin:manage_admins')
        sent = _deliver_office_invite(invite)
        return _office_invite_result(request, 'Office Admin invitation saved and emailed.' if sent else
                                    'Invitation saved, but the email could not be sent. Use Resend to try delivery again.', sent)
    return redirect('superadmin:manage_admins')


def _deliver_office_invite(invite):
    if not (invite.email or '').strip():
        return False
    try:
        sent = bool(send_office_admin_invite_email(invite.email, invite.office))
        if not sent:
            logger.warning('office_admin_invite_email_not_accepted invite_id=%s', invite.pk)
        return sent
    except Exception as error:
        logger.warning('office_admin_invite_email_failed invite_id=%s category=%s', invite.pk, type(error).__name__)
        return False


def _office_invite_result(request, message, sent=None):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        result = {'success': True, 'message': message}
        if sent is not None:
            result['email_sent'] = sent
        return JsonResponse(result)
    (messages.warning if sent is False else messages.success)(request, message)
    return redirect('superadmin:manage_admins')


@login_required
@role_required('superadmin')
def resend_office_admin_invite(request, invite_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    with transaction.atomic():
        get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
        invite = get_object_or_404(OfficeAdminInvite.objects.select_for_update(), pk=invite_id, used=False)
        domain_response = _invite_domain_response(request, invite, 'superadmin:manage_admins')
        if domain_response is not None:
            return domain_response
        if (not Office.objects.filter(code__iexact=invite.office, is_active=True).exists()
                or User._base_manager.filter(email__iexact=invite.email).exists()):
            message = 'This invitation is no longer available. Refresh the account list.'
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'error': message}, status=400)
            messages.error(request, message)
            return redirect('superadmin:manage_admins')
    sent = _deliver_office_invite(invite)
    return _office_invite_result(request, 'Invitation emailed.' if sent else
                                'Invitation remains saved, but the email could not be sent.', sent)

@login_required
@role_required('superadmin')
def edit_college(request, college_id):
    if not request.user.school.offers_college:
        return JsonResponse({'error': 'College is not an offered educational level.'}, status=403)
    college = get_object_or_404(College, id=college_id)
    if request.method == 'POST':
        form = CollegeForm(request.POST, instance=college)
        if form.is_valid():
            before = {'name': college.name, 'code': college.code, 'description': college.description}
            college = form.save()
            after = {'name': college.name, 'code': college.code, 'description': college.description}
            if before != after:
                record_account_action(actor=request.user, target=college, action='college_edited',
                    before=before, after=after)
            messages.success(request, f"College '{college.name}' updated.")
        else:
            for error_list in form.errors.values():
                for error in error_list:
                    messages.error(request, error)
    return redirect('superadmin:manage_colleges')

@login_required
@role_required('superadmin')
def delete_college(request, college_id):
    if not request.user.school.offers_college:
        return JsonResponse({'error': 'College is not an offered educational level.'}, status=403)
    if request.method == 'POST':
        try:
            with transaction.atomic():
                get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
                college = get_object_or_404(College.objects.select_for_update(), id=college_id)
                name = college.name
                # Legacy assignments use text codes rather than protected FKs.
                referenced = (
                    User.objects.filter(college__iexact=college.code).exists()
                    or FacultyProfile.objects.filter(college_id__iexact=college.code).exists()
                    or FacultyInvite.objects.filter(college__iexact=college.code).exists()
                    or DeptHeadInvite.objects.filter(college__iexact=college.code).exists()
                    or OfficeClosure.objects.filter(college__iexact=college.code).exists()
                    or CollegeAnnouncement.objects.filter(college__iexact=college.code).exists()
                )
                if referenced:
                    raise ProtectedError('College still has legacy references.', [college])
                record_account_action(actor=request.user, target=college, action='college_removed',
                    before={'name': college.name, 'code': college.code}, after={'removed': True})
                college.delete()
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': True, 'message': 'College removed.'})
            messages.success(request, f"College '{name}' removed.")
        except ProtectedError:
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({'success': False, 'error': 'This college still has assigned accounts, departments or linked records. Reassign them before deleting it.'}, status=409)
            messages.error(request, 'This college still has assigned accounts, departments or linked records. Reassign them before deleting it.')
    return redirect('superadmin:manage_colleges')



@login_required
@role_required('superadmin')
def invite_faculty_superadmin(request, invite_id=None):
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    if request.method == 'POST':
        # Editing is limited to unconsumed invitations in this school's scope.
        editing = get_object_or_404(FacultyInvite, pk=invite_id, used=False) if invite_id is not None else None
        requested_email = request.POST.get('email', '').strip()
        used_invite = FacultyInvite.objects.filter(
            email__iexact=requested_email,
            used=True,
        ).first()
        form = FacultySuperInviteForm(request.POST, instance=editing or used_invite)
        if form.is_valid():
            try:
                with transaction.atomic():
                    get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)
                    if editing is not None:
                        editing = get_object_or_404(FacultyInvite.objects.select_for_update(), pk=editing.pk, used=False)
                        form = FacultySuperInviteForm(request.POST, instance=editing)
                        if not form.is_valid():
                            return form_error(form)
                    invite = form.save(commit=False)
                    if invite.department:
                        invite.department = lock_departments([invite.department], request.user.school)[0]
                    elif not Office.objects.filter(code__iexact=invite.college, is_active=True).exists():
                        raise ValidationError('Choose an active office.')
                    invite.invited_by = request.user
                    invite.used = False
                    invite.save()
                    record_account_action(actor=request.user, target=invite, action='invite_created',
                        details={'invite_type': invite._meta.label_lower, 'email': invite.email})
            except (ValidationError, IntegrityError):
                return JsonResponse({'success': False, 'error': 'The assignment or invitation changed. Refresh and try again.'}, status=400)
            office = Office.objects.filter(code=invite.college).first() if not invite.department_id else None
            label = invite.department.name if invite.department_id else (office.name if office else invite.college)
            sent = _send_saved_email(send_faculty_invite_email, invite.email, label)
            if is_ajax:
                return JsonResponse({
                    'success': True,
                    'message': 'Faculty invitation saved and emailed.' if sent else 'Faculty invitation saved, but the email could not be sent.',
                    'email_sent': sent,
                }, status=201)
            messages.success(request, 'Faculty invitation saved and emailed.' if sent else 'Faculty invitation saved, but the email could not be sent.')
        else:
            errors = ' '.join(
                error for error_list in form.errors.values() for error in error_list
            )
            if is_ajax:
                return JsonResponse({
                    'success': False,
                    'error': errors or 'Unable to create the faculty invitation.',
                }, status=400)
            for error_list in form.errors.values():
                for error in error_list:
                    messages.error(request, error)
    return redirect('superadmin:manage_faculty')


@login_required
@role_required('superadmin')
def remove_faculty_invite(request, invite_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    with transaction.atomic():
        invite = get_object_or_404(
            FacultyInvite.objects.select_for_update(),
            pk=invite_id,
            used=False,
        )
        record_account_action(actor=request.user, target=invite, action='invite_removed',
            details={'invite_type': invite._meta.label_lower, 'email': invite.email})
        invite.delete()
    return JsonResponse({'success': True, 'message': 'Faculty invitation removed.'})


@login_required
@role_required('superadmin')
def resend_faculty_invite(request, invite_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    with transaction.atomic():
        invite = get_object_or_404(
            # Do not combine FOR UPDATE with a nullable select_related join;
            # PostgreSQL rejects locking the nullable side of that outer join.
            FacultyInvite.objects.select_for_update(),
            pk=invite_id,
            used=False,
        )
        domain_response = _invite_domain_response(request, invite, 'superadmin:manage_faculty')
        if domain_response is not None:
            return domain_response
        if invite.department_id:
            if not invite.department.is_active or (
                invite.department.college_id and not invite.department.college.is_active
            ):
                return JsonResponse({'success': False, 'error': 'This invitation is assigned to an inactive department or college.'}, status=409)
            label = invite.department.name
        else:
            office = Office.objects.filter(code__iexact=invite.college, is_active=True).first()
            if office is None:
                return JsonResponse({'success': False, 'error': 'This invitation is assigned to an inactive office.'}, status=409)
            label = office.name
    try:
        email_sent = send_faculty_invite_email(invite.email, label)
    except Exception:
        logger.exception('Faculty invitation resend failed.')
        email_sent = False
    return JsonResponse({
        'success': True,
        'email_sent': email_sent,
        'message': 'Invitation emailed.' if email_sent else 'Invitation remains saved, but the email could not be sent.',
    })


@login_required
@role_required('superadmin')
def remove_faculty_superadmin(request, user_id):
    faculty_user = get_object_or_404(User.objects.filter(role_filter('faculty')), id=user_id)
    if request.method == 'POST':
        if any(role != 'faculty' for role, _ in available_roles(faculty_user)):
            return JsonResponse({'success': False, 'error':
                'Use Deactivate Faculty access for dual-role accounts. Admin login must remain active.'}, status=409)
        return access_response(faculty_user, reactivate=request.POST.get('action') == 'reactivate', actor=request.user)
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)


@login_required
@role_required('superadmin')
def faculty_access_superadmin(request, user_id):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Only POST requests are allowed.'}, status=405)
    action = request.POST.get('action')
    if action not in {'deactivate', 'reactivate'}:
        return JsonResponse({'success': False, 'error': 'Choose a valid Faculty access action.'}, status=400)
    with transaction.atomic():
        School.objects.select_for_update().get(pk=request.user.school_id)
        explicit_faculty_users = UserRole.objects.filter(role='faculty').values('user_id')
        target = get_object_or_404(User.objects.select_for_update().filter(
            Q(role='faculty') | Q(pk__in=explicit_faculty_users), pk=user_id))
        if not any(role != 'faculty' for role, _ in available_roles(target)):
            return JsonResponse({'success': False, 'error':
                'Faculty-only accounts must use account Deactivate instead.'}, status=409)
        if action == 'reactivate':
            if target.department_id and (not target.department.is_active or (
                    target.department.college_id and not target.department.college.is_active)):
                return JsonResponse({'success': False, 'error':
                    'Reactivate the assigned department and college before restoring Faculty access.'}, status=409)
            if not target.department_id and not Office.objects.filter(
                    code__iexact=target.college or '', is_active=True).exists():
                return JsonResponse({'success': False, 'error':
                    'Reactivate the assigned office before restoring Faculty access.'}, status=409)
        assignment, _ = UserRole.objects.get_or_create(user=target, role='faculty', defaults={
            'is_active': action == 'reactivate', 'assigned_by': request.user,
        })
        enabled = action == 'reactivate'
        if assignment.is_active != enabled:
            assignment.is_active = enabled
            assignment.assigned_by = request.user
            assignment.save(update_fields=['is_active', 'assigned_by'])
    label = target.get_full_name() or target.username
    return JsonResponse({'success': True, 'message':
        f'{label} Faculty access {"reactivated" if enabled else "deactivated"}. Admin login access is unchanged.'})


@login_required
@role_required('superadmin')
def delete_faculty_superadmin(request, user_id):
    faculty_user = get_object_or_404(User.objects.filter(role_filter('faculty')), id=user_id)
    if request.method == 'POST':
        if any(role != 'faculty' for role, _ in available_roles(faculty_user)):
            return JsonResponse({'success': False, 'error':
                'Dual-role accounts can only be removed from Manage Admins.'}, status=409)
        try:
            with transaction.atomic():
                record_account_action(actor=request.user, target=faculty_user, action='remove',
                    before={'role': faculty_user.role, 'account_status': faculty_user.account_status}, after={'removed': True})
                faculty_user.delete()
        except ProtectedError:
            return JsonResponse({'success': False, 'error':
                'This faculty account has consultation history or linked records and cannot be removed. Deactivate the account instead.'}, status=409)
        return JsonResponse({'success': True, 'message': 'Faculty account removed.'})
    return JsonResponse({'success': False, 'error': 'Invalid request method.'}, status=405)

