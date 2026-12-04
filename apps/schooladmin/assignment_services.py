"""Validated assignments shared by School Admin forms and first-login activation."""
from django.core.exceptions import ValidationError

from django.db import transaction

from apps.core.models import Department, DeptHeadInvite, School, User, UserRole
from apps.core.audit import record_account_action
from apps.core.role_access import has_role, role_filter
from apps.faculty.models import ConsultationRequest, ScheduleEvent, StatusHistory, WalkInQueue


def lock_departments(departments, school):
    ids = {item.pk for item in departments}
    locked = list(Department.objects.select_for_update().filter(pk__in=ids, school=school, is_active=True).order_by('pk'))
    if not ids or len(locked) != len(ids):
        raise ValidationError('A selected department is no longer active or available. Please refresh and try again.')
    return locked


def ensure_unique_college_head(school, departments, title, *, exclude_user_id=None, exclude_invite_id=None):
    """Ensure a college has at most one active College Head assignment/invite."""
    if title != 'dean':
        return
    college_ids = {department.college_id for department in departments if department.college_id}
    for college_id in college_ids:
        heads = User.objects.filter(
            school=school,
            is_active=True,
            account_status='active',
            title='dean',
        ).filter(role_filter('depthead'), managed_departments__college_id=college_id)
        if exclude_user_id is not None:
            heads = heads.exclude(pk=exclude_user_id)
        if heads.exists():
            raise ValidationError('This college already has an active College Head.')

        invites = DeptHeadInvite.objects.filter(
            school=school,
            title='dean',
            used=False,
            departments__college_id=college_id,
        )
        if exclude_invite_id is not None:
            invites = invites.exclude(pk=exclude_invite_id)
        if invites.exists():
            raise ValidationError('This college already has a pending College Head invitation.')


def validate_faculty_head_assignment(faculty, departments, title):
    """Keep a Faculty member's Head assignment aligned with their academic home."""
    home = faculty.department
    if home is None:
        raise ValidationError('Assign this Faculty account to a department before adding Head access.')
    if title == 'chairperson' and {department.pk for department in departments} != {home.pk}:
        raise ValidationError(f'Faculty Department Heads must manage their Faculty department: {home.name}.')
    if title == 'dean' and (
            not home.college_id
            or any(department.college_id != home.college_id for department in departments)
    ):
        raise ValidationError(
            f'Faculty College Heads must manage departments within their Faculty college: '
            f'{home.college.name if home.college_id else "their assigned college"}.'
        )


def faculty_has_activity(user):
    return (ConsultationRequest.objects.filter(faculty__user=user).exists()
            or WalkInQueue.objects.filter(faculty__user=user).exists()
            or StatusHistory.objects.filter(faculty__user=user).exists()
            or ScheduleEvent.objects.filter(faculty__user=user).exists())


@transaction.atomic
def add_head_access_to_faculty(actor, user_id, departments, title):
    """Promote a same-school Faculty account while preserving its Faculty data."""
    School.objects.select_for_update().get(pk=actor.school_id, is_active=True)
    target = User.objects.select_for_update().get(pk=user_id, school_id=actor.school_id)
    if not has_role(target, 'faculty'):
        raise ValidationError('Only an active Faculty account in this school can receive Head access directly.')
    if has_role(target, 'depthead'):
        raise ValidationError('This account already has Head access. Use Edit to change its assignments.')
    if not target.is_active or target.account_status != 'active':
        raise ValidationError('Reactivate this Faculty account before adding Head access.')
    locked_departments = lock_departments(departments, actor.school)
    validate_faculty_head_assignment(target, locked_departments, title)
    ensure_unique_college_head(
        actor.school,
        locked_departments,
        title,
        exclude_user_id=target.pk,
    )

    faculty_role, created = UserRole.objects.get_or_create(
        user=target, role='faculty', defaults={'assigned_by': actor},
    )
    if not created and not faculty_role.is_active:
        faculty_role.is_active = True
        faculty_role.assigned_by = actor
        faculty_role.save(update_fields=['is_active', 'assigned_by'])

    target.role = 'depthead'
    target.title = title
    # ``department`` and ``college`` remain the Faculty home assignment.
    target.save(update_fields=['role', 'title'])
    target.managed_departments.set(locked_departments)
    DeptHeadInvite.objects.filter(
        school_id=actor.school_id, email__iexact=target.email, used=False,
    ).delete()
    record_account_action(actor=actor, target=target, action='role_added',
        before={'role': 'faculty'}, after={'role': 'depthead'},
        details={'role': 'depthead', 'title': title, 'department_ids': [d.pk for d in locked_departments]})
    return target, locked_departments
