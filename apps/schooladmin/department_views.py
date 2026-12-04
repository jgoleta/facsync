from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from apps.core.decorators import role_required
from apps.core.audit import record_account_action
from apps.core.models import Department, User, School, Office
from apps.faculty.models import FacultyProfile
from apps.core.role_access import role_filter
from .assignment_services import faculty_has_activity, lock_departments
from .forms import DepartmentForm, FacultyAssignmentForm


def form_error(form):
    message = ' '.join(str(error) for errors in form.errors.values() for error in errors)
    if any(constraint in message for constraint in ('college_school_code_unique', 'college_school_name_unique')):
        message = 'This College already exist'
    elif any(constraint in message for constraint in ('department_school_code_unique', 'department_school_name_unique')):
        message = 'This Department already exist'
    return JsonResponse({'success': False, 'error': message, 'errors': form.errors}, status=400)


@login_required
@role_required('superadmin')
def manage_departments(request):
    return redirect('superadmin:manage_colleges')


@login_required
@role_required('superadmin')
@require_POST
def save_department(request, department_id=None):
    try:
        with transaction.atomic():
            School.objects.select_for_update().get(pk=request.user.school_id)
            department = get_object_or_404(Department.objects.select_for_update(), pk=department_id) if department_id else None
            before = {'name': department.name, 'code': department.code, 'college_id': department.college_id} if department else None
            form = DepartmentForm(request.POST, instance=department)
            if not form.is_valid():
                return form_error(form)
            saved = form.save()
            record_account_action(actor=request.user, target=saved,
                action='department_edited' if before else 'department_added', before=before,
                after={'name': saved.name, 'code': saved.code, 'college_id': saved.college_id})
    except (ValidationError, IntegrityError) as error:
        message = ' '.join(error.messages) if isinstance(error, ValidationError) else 'That department name or code is already in use.'
        return JsonResponse({'success': False, 'error': message}, status=400)
    return JsonResponse({'success': True, 'message': 'Department updated.' if department_id else 'Department created.'})


@login_required
@role_required('superadmin')
@require_POST
def department_status(request, department_id):
    action = request.POST.get('action')
    if action not in {'deactivate', 'reactivate'}:
        return JsonResponse({'success': False, 'error': 'Choose a valid department action.'}, status=400)
    with transaction.atomic():
        School.objects.select_for_update().get(pk=request.user.school_id)
        department = get_object_or_404(Department.objects.select_for_update(), pk=department_id)
        if action == 'reactivate' and department.college_id and not department.college.is_active:
            return JsonResponse({'success': False, 'error': 'Reactivate the college before reactivating its department.'}, status=409)
        if action == 'deactivate' and department.is_active:
            occupied = (department.members.filter(is_active=True, account_status='active').exists()
                        or department.head_assignments.filter(user__is_active=True, user__account_status='active').exists()
                        or department.faculty_invites.filter(used=False).exists()
                        or department.invite_assignments.filter(invite__used=False).exists())
            if occupied:
                return JsonResponse({'success': False, 'error':
                    'Reassign active members and heads and resolve pending invitations before deactivating this department. Accounts and history will not be deleted.'}, status=409)
        was_active = department.is_active
        department.is_active = action == 'reactivate'
        department.save(update_fields=['is_active'])
        record_account_action(
            actor=request.user,
            target=department,
            action=f'department_{action}',
            before={'is_active': was_active},
            after={'is_active': department.is_active},
            details={'name': department.name, 'unit_type': 'department'},
        )
    return JsonResponse({'success': True, 'message': 'Department reactivated.' if department.is_active else 'Department deactivated.'})


@login_required
@role_required('superadmin')
@require_POST
def delete_department(request, department_id):
    with transaction.atomic():
        department = get_object_or_404(Department.objects.select_for_update(), pk=department_id)
        try:
            record_account_action(actor=request.user, target=department, action='department_removed',
                before={'name': department.name, 'code': department.code}, after={'removed': True})
            department.delete()
        except ProtectedError:
            return JsonResponse({'success': False, 'error':
                'This department has linked accounts or records. Preserve it and deactivate it when eligible.'}, status=409)
    return JsonResponse({'success': True, 'message': 'Empty department removed.'})


@login_required
@role_required('superadmin')
@require_POST
def assign_faculty(request, user_id):
    form = FacultyAssignmentForm(request.POST, school=request.user.school)
    if not form.is_valid():
        return form_error(form)
    try:
        with transaction.atomic():
            School.objects.select_for_update().get(pk=request.user.school_id)
            department, office = form.cleaned_data['unit']
            if department:
                department = lock_departments([department], request.user.school)[0]
            elif not Office.objects.filter(pk=office.pk, is_active=True).exists():
                raise ValidationError('Choose an active office.')
            user = get_object_or_404(User.objects.select_for_update().filter(role_filter('faculty')), pk=user_id)
            target_code = (department.college.code if department.college else '') if department else office.code
            same = user.department_id == (department.pk if department else None)
            if not department:
                same = same and str(user.college or '').casefold() == office.code.casefold()
            if not same and faculty_has_activity(user):
                return JsonResponse({'success': False, 'error':
                    'This account has activity records. Department or office transfers are not supported yet; its historical records must be preserved.'}, status=409)
            user.department = department
            user.college = target_code
            user.save(update_fields=['department', 'college'])
            profile = FacultyProfile.objects.select_for_update().filter(user=user).first()
            if profile and profile.college_id != target_code:
                profile.college_id = target_code
                profile.save(update_fields=['college_id'])
    except ValidationError as error:
        return JsonResponse({'success': False, 'error': ' '.join(error.messages)}, status=400)
    return JsonResponse({'success': True, 'message': 'Faculty assignment saved.'})
