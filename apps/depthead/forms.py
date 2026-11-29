from django import forms
from django.core.validators import MaxValueValidator
from apps.core.models import Department, FacultyInvite, OfficeClosure, User
from .services.shared_windows import DURATION_CHOICES
from datetime import date, timedelta
from apps.core.school_forms import SchoolBoundModelForm
from apps.core.role_access import has_role


class AnalyticsDateRangeForm(forms.Form):
    start_date = forms.DateField(label='Start date', input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    end_date = forms.DateField(label='End date', input_formats=['%Y-%m-%d'],
        widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date', 'max': '9999-12-30'}),
        # Analytics uses an exclusive next-day boundary.
        validators=[MaxValueValidator(date(9999, 12, 30))])

    def clean(self):
        data = super().clean()
        if data.get('start_date') and data.get('end_date') and data['start_date'] > data['end_date']:
            self.add_error('end_date', 'End date must be on or after the start date.')
        elif data.get('start_date') and data.get('end_date'):
            try:
                data['start_date'] - timedelta(days=(data['end_date'] - data['start_date']).days + 1)
            except OverflowError:
                self.add_error('start_date', 'Choose a later start date or a shorter date range.')
        return data


class WeekDaySelect(forms.Select):
    def __init__(self, *, disabled_dates, **kwargs):
        super().__init__(**kwargs)
        self.disabled_dates = disabled_dates

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if str(value) in self.disabled_dates:
            option['attrs']['disabled'] = True
        return option


class PlannerFacultyChoices(forms.CheckboxSelectMultiple):
    def create_option(self, *args, **kwargs):
        option = super().create_option(*args, **kwargs)
        option['attrs'].update(getattr(self, 'faculty_metadata', {}).get(str(option['value']), {}))
        return option


class SharedWindowForm(forms.Form):
    date = forms.DateField()
    duration = forms.TypedChoiceField(choices=DURATION_CHOICES, coerce=int)
    faculty = forms.MultipleChoiceField(label='Select faculty members',
        widget=PlannerFacultyChoices, error_messages={'required': 'Select at least one faculty member.'})

    def __init__(self, *args, week, faculty=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.week = week
        first_day = week['today'] + timedelta(days=7 - week['today'].weekday()) if week['ended'] else week['today']
        self.fields['date'].initial = first_day
        self.fields['duration'].initial = 120
        self.fields['date'].widget = forms.DateInput(format='%Y-%m-%d', attrs={
            'type': 'date', 'min': week['today'].isoformat(), 'max': '9998-12-31'})
        self.fields['faculty'].choices = [(profile.pk, profile.user.get_full_name() or profile.user.username)
                                          for profile in faculty]
        self.fields['faculty'].initial = [value for value, _ in self.fields['faculty'].choices]
        self.fields['faculty'].widget.faculty_metadata = {
            str(profile.pk): {'data-department': profile.user.department_id or '',
                             'data-college': profile.user.department.college_id if profile.user.department_id else ''}
            for profile in faculty}

    def clean_date(self):
        day = self.cleaned_data['date']
        if day < self.week['today'] or day.weekday() >= 5 or day.year >= 9999:
            raise forms.ValidationError('Choose today or a future Monday–Friday date before the year 9999.')
        return day

class FacultyInviteForm(SchoolBoundModelForm):
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)
    class Meta:
        model = FacultyInvite
        fields = ['email', 'department']

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user and has_role(user, 'depthead'):
            from .scope import managed_departments
            self.active_departments = list(managed_departments(user).order_by('name'))
            self.fields['department'].queryset = Department.objects.filter(
                pk__in=[department.pk for department in self.active_departments]
            )
            self.fields['department'].required = True
            if len(self.active_departments) == 1:
                self.fields['department'].initial = self.active_departments[0]
                self.fields['department'].disabled = True
        else:
            self.active_departments = []
            self.fields.pop('department')

    def clean(self):
        data = super().clean()
        if self.user and has_role(self.user, 'depthead'):
            if len(self.active_departments) != 1:
                self.add_error('department', 'Select one active department before inviting Faculty.')
            else:
                # The active department comes from the authenticated scope,
                # never from a tampered POST value.
                data['department'] = self.active_departments[0]
        return data

    def clean_email(self):
        from apps.core.invitations import unique_registered_user, validate_invite_identity
        email = self.cleaned_data['email']
        existing = unique_registered_user(email)
        if existing and self.user and existing.school_id == self.user.school_id:
            return email
        return validate_invite_identity(email, instance=self.instance)

class OfficeClosureForm(SchoolBoundModelForm):
    class Meta:
        model = OfficeClosure
        fields = ['is_closed', 'reason', 'closure_start', 'closure_end']
        widgets = {
            'is_closed': forms.CheckboxInput(attrs={'class': 'toggle-switch', 'id': 'closure-toggle'}),
            'reason': forms.Textarea(attrs={'rows': 2}),
            'closure_start': forms.DateInput(attrs={'type': 'date'}),
            'closure_end': forms.DateInput(attrs={'type': 'date'}),
        }
