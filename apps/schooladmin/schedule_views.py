"""School-scoped faculty schedule planning."""
from datetime import date

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.core.decorators import role_required
from apps.core.models import College, Department
from apps.core.role_access import roles_filter
from apps.depthead.forms import SharedWindowForm
from apps.depthead.services.shared_windows import find_shared_windows, planning_week
from apps.faculty.models import ConsultationRequest, FacultyProfile
from apps.faculty.services.schedule_conflicts import eligible_schedule_events, occurs_on, schedule_intervals


def school_faculty(school):
    return FacultyProfile.objects.filter(roles_filter(['faculty', 'officeadmin'], 'user__'),
        user__school=school, user__is_active=True, user__account_status='active').select_related('user__department__college')


def planner_context(request):
    planning = planning_week()
    roster = list(school_faculty(request.user.school).order_by('user__first_name', 'faculty_id'))
    form = SharedWindowForm(request.GET or None, week=planning, faculty=roster)
    form.fields['faculty'].initial = []
    result = None
    if form.is_bound and form.is_valid():
        try:
            result = find_shared_windows(request.user.school.name, form.cleaned_data['date'],
                form.cleaned_data['duration'], now=planning['now'], faculty_ids=form.cleaned_data['faculty'],
                faculty_queryset=school_faculty(request.user.school))
        except ValueError as error:
            form.add_error(None, str(error))
    return {'planning': planning, 'planner_form': form, 'planner_result': result,
        'roster_departments': Department.objects.filter(school=request.user.school).order_by('name'),
        'roster_colleges': College.objects.filter(school=request.user.school).order_by('name'),
        'school_planner': True}


@login_required
@role_required('superadmin')
@require_GET
@never_cache
def faculty_schedule_matching(request):
    return render(request, 'schooladmin/facultyScheduleMatching.html', planner_context(request))


@login_required
@role_required('superadmin')
@require_GET
@never_cache
def school_shared_windows(request):
    context = planner_context(request)
    return JsonResponse({'html': render_to_string('depthead/partials/shared_windows_content.html', context, request=request)},
        status=400 if context['planner_form'].errors else 200)


@login_required
@role_required('superadmin')
@require_GET
@never_cache
def school_faculty_schedule(request, faculty_id):
    faculty = get_object_or_404(school_faculty(request.user.school), pk=faculty_id)
    try:
        day = date.fromisoformat(request.GET.get('date', ''))
        if day.year >= 9999:
            raise ValueError
    except ValueError:
        return JsonResponse({'error': 'Choose a valid date.'}, status=400)
    rows = []
    for event in eligible_schedule_events().filter(faculty=faculty):
        if occurs_on(event, day):
            rows.append({'title': event.title, 'start': event.start_time.strftime('%I:%M %p') if event.start_time else 'All day',
                         'end': event.end_time.strftime('%I:%M %p') if event.end_time else ''})
        elif schedule_intervals(event, day):
            rows.append({'title': event.title, 'start': 'Continues from previous day', 'end': event.end_time.strftime('%I:%M %p') if event.end_time else ''})
    for appointment in ConsultationRequest.objects.filter(faculty=faculty, date=day, status__in=['approved', 'cancellation_requested']):
        rows.append({'title': 'Approved consultation', 'start': appointment.start_time.strftime('%I:%M %p'),
                     'end': appointment.end_time.strftime('%I:%M %p')})
    return JsonResponse({'name': faculty.user.get_full_name() or faculty.user.username, 'date': day.isoformat(), 'events': rows})

