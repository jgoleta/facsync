"""Reviewed academic corrections; identity and consultation records stay intact."""
from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import JsonResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.education import YEAR_CHOICES
from apps.core.models import Department, School, User
from apps.core.student_access import StudentEligibility
from apps.students.models import FacultyStatusSubscription
from apps.faculty.models import WalkInQueue
from .forms import StudentAdminForm

EDITABLE = ('first_name', 'last_name', 'student_id', 'educational_level', 'year_level', 'department')
STATE_FIELDS = ('first_name', 'last_name', 'email', 'student_id', 'educational_level', 'year_level',
                'department_id', 'college', 'role', 'school_id', 'is_active', 'account_status', 'profile_completed')
SALT = 'school-admin-student-edit'


def state(student):
    return {key: getattr(student, key) for key in STATE_FIELDS}


def display(student):
    return [student.first_name, student.last_name, student.student_id,
        student.get_educational_level_display(), student.get_year_level_display(),
        student.department.name if student.department_id else 'Not assigned',
        student.department.college.name if student.department_id and student.department.college_id else 'No college']


def placement(department):
    if not department:
        return None
    return [department.pk, department.name, department.is_active, department.student_levels,
            department.college_id, department.college.code if department.college_id else '',
            department.college.name if department.college_id else '',
            department.college.is_active if department.college_id else None]


def edit_student_profile(request, user_id):
    if request.method not in {'GET', 'POST'}:
        return HttpResponseNotAllowed(['GET', 'POST'])
    ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
    with transaction.atomic():
        school = School.objects.select_for_update().get(pk=request.user.school_id)
        student = get_object_or_404(User.objects.select_for_update(), pk=user_id, school=school, role='student')
        original = state(student)
        old_display = display(student)
        snapshot = signing.dumps({'user': student.pk, 'school': school.pk, 'state': original}, salt=SALT)
        if request.method == 'GET' and ajax:
            return JsonResponse({'success': True, 'snapshot': snapshot,
                'values': {**{key: getattr(student, key) for key in EDITABLE if key != 'department'},
                           'department': student.department_id, 'email': student.email}})
        data = request.POST if request.method == 'POST' else None
        confirmation = request.POST.get('review_token') if request.method == 'POST' else None
        error = None
        if request.method == 'POST':
            try:
                payload = signing.loads(confirmation or request.POST.get('snapshot', ''), salt=SALT, max_age=3600)
                if payload.get('user') != student.pk or payload.get('school') != school.pk or payload.get('state') != original:
                    raise signing.BadSignature
                if confirmation:
                    if not isinstance(payload.get('changes'), dict):
                        raise signing.BadSignature
                    # Only the exact values reviewed by the administrator can be saved.
                    if set(request.POST) - {'review_token', 'csrfmiddlewaretoken', 'back'}:
                        raise signing.BadSignature
                    data = payload['changes']
            except (signing.BadSignature, TypeError, AttributeError):
                error = 'This form expired, was changed, or the student was updated elsewhere. Close and reopen Edit Student before trying again.'
        form = StudentAdminForm(data, instance=student, school=school)
        context = {'form': form, 'student': student, 'snapshot': snapshot, 'year_choices': YEAR_CHOICES,
            'departments': list(Department.objects.filter(school=school, is_active=True).select_related('college').order_by('name')),
            'college_label': old_display[-1]}
        context['department_choices'] = [{'id': str(unit.pk), 'name': unit.name, 'levels': unit.student_levels,
            'college': unit.college.name if unit.college_id else 'No college'} for unit in context['departments']]
        if error:
            if ajax:
                return JsonResponse({'success': False, 'error': error}, status=409)
            form.add_error(None, error)
            return render(request, 'schooladmin/editStudent.html', context, status=409)
        if data is not None:
            if form.is_valid():
                if confirmation and not request.POST.get('back'):
                    if payload.get('placement') != placement(form.cleaned_data['department']):
                        message = 'The selected department or college changed. Reopen Edit Student and review the update again.'
                        if ajax:
                            return JsonResponse({'success': False, 'error': message}, status=409)
                        form.add_error(None, message)
                        return render(request, 'schooladmin/editStudent.html', context, status=409)
                    saved = form.save(commit=False)
                    saved.save(update_fields=[*EDITABLE, 'college'])
                    FacultyStatusSubscription.objects.filter(student=saved).exclude(
                        faculty__in=StudentEligibility(saved).faculty()).delete()
                    if ajax:
                        return JsonResponse({'success': True, 'message': 'Student account updated.'})
                    messages.success(request, 'Student account updated.')
                    return redirect('superadmin:manage_students')
                department = form.cleaned_data['department']
                changes = {key: form.cleaned_data[key] for key in EDITABLE}
                changes['department'] = str(department.pk) if department else ''
                review_token = signing.dumps({'user': student.pk, 'school': school.pk, 'state': original, 'changes': changes,
                                              'placement': placement(department)}, salt=SALT)
                labels = [form[key].label for key in EDITABLE] + ['College (automatic)']
                rows = list(zip(labels, old_display, display(student)))
                active_walk_ins = WalkInQueue.objects.filter(user=student, status__in=['waiting', 'called']).count()
                if ajax:
                    return JsonResponse({'success': True, 'review_required': True, 'review_token': review_token,
                                         'changes': rows, 'active_walk_ins': active_walk_ins})
                context.update(review=request.POST.get('back') != 'yes', review_token=review_token, changes=rows,
                               college_label=display(student)[-1], active_walk_ins=active_walk_ins)
            else:
                if ajax:
                    return JsonResponse({'success': False, 'errors': form.errors.get_json_data()}, status=400)
                return render(request, 'schooladmin/editStudent.html', context, status=400)
        return render(request, 'schooladmin/editStudent.html', context)
