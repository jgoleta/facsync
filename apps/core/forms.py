from django import forms
from zoneinfo import ZoneInfo
from .models import College, Department, Office, User
from .education import LEVEL_CHOICES, YEAR_CHOICES
from .colleges import COLLEGE_CHOICES, get_unit_choices
from django.utils import timezone
from apps.core.models import CollegeAnnouncement
from .school_forms import SchoolBoundModelForm, UnitStudentLevelsMixin

class StudentProfileForm(SchoolBoundModelForm):
    educational_level = forms.ChoiceField(
        choices=[], label='Educational level', required=True,
        error_messages={'required': 'Select your educational level.'},
    )
    year_level = forms.ChoiceField(
        choices=[], label='Grade / year', required=True,
        error_messages={'required': 'Select your grade / year.'},
    )
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False)

    class Meta:
        model = User
        fields = ['student_id', 'educational_level', 'year_level', 'department']
        widgets = {
            'student_id': forms.TextInput(attrs={
                'inputmode': 'text',
                'pattern': '[A-Za-z0-9]+',
                'title': 'Use letters and numbers only.',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        offered = self.instance.school.educational_levels
        self.fields['educational_level'].choices = [('', 'Select your level')] + [(k, v) for k, v in LEVEL_CHOICES if k in offered]
        level = self.data.get('educational_level') if self.is_bound else self.initial.get('educational_level', '')
        if not self.is_bound and len(offered) == 1:
            level = offered[0]
        departments = Department.objects.filter(school=self.instance.school, is_active=True).select_related('college')
        department_ids = [unit.pk for unit in departments if not level or level in (unit.student_levels or [])]
        department_required = bool(department_ids)
        # Retain an existing academic home after its served levels change.
        # Its current permissions are still enforced separately for new requests.
        if self.instance.profile_completed and self.instance.department_id:
            department_ids.append(self.instance.department_id)
        self.fields['department'].queryset = departments.filter(pk__in=department_ids)
        self.fields['department'].required = department_required
        self.fields['department'].empty_label = 'Select your department'
        self.fields['department'].help_text = 'Choose the department for your educational level. Contact your School Admin if yours is missing.'
        self.fields['student_id'].required = True
        student_id_length = getattr(self.instance.school, 'student_id_length', 1)
        self.fields['student_id'].widget.attrs.update({'minlength': student_id_length, 'maxlength': student_id_length})
        self.fields['student_id'].error_messages['required'] = 'Enter your Student ID.'
        if len(offered) == 1:
            self.initial['educational_level'] = offered[0]
        self.fields['year_level'].choices = [('', 'Select your grade / year')] + YEAR_CHOICES.get(level, [])
        if len(offered) == 1 and (not self.is_bound or self.data.get('educational_level') == offered[0]):
            self.fields['educational_level'].widget = forms.HiddenInput()

    def clean(self):
        data = super().clean()
        level, department = data.get('educational_level'), data.get('department')
        if level and department:
            self.instance.college = department.college.code if department.college else ''
        elif level and self.fields['department'].required:
            self.add_error('department', 'Select an active department in your school.')
        elif level:
            self.instance.department = None
            self.instance.college = None
        return data

    def clean_student_id(self):
        value = self.cleaned_data['student_id'].strip()
        if not value:
            raise forms.ValidationError('Enter your Student ID.')
        if not value.isascii() or not value.isalnum():
            raise forms.ValidationError('Student ID may contain letters and numbers only.')
        required_length = getattr(self.instance.school, 'student_id_length', 1)
        if len(value) != required_length:
            raise forms.ValidationError(f'Student ID must be exactly {required_length} characters long.')
        return value

class StudentRegistrationProfileForm(StudentProfileForm):
    correct_name = forms.BooleanField(required=False, label='Correct my name')
    first_name = forms.CharField(max_length=150, label='First name')
    last_name = forms.CharField(max_length=150, label='Last name')

    class Meta(StudentProfileForm.Meta):
        fields = ['first_name', 'last_name', *StudentProfileForm.Meta.fields]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name_correction_required = not (self.instance.first_name and self.instance.last_name)
        correcting = self.name_correction_required or (
            self.is_bound and self.fields['correct_name'].widget.value_from_datadict(
                self.data, self.files, self.add_prefix('correct_name'))
        )
        self.initial['correct_name'] = self.name_correction_required
        for name in ('first_name', 'last_name'):
            self.fields[name].disabled = not correcting
            self.fields[name].widget.attrs['data-original-name'] = self.initial.get(name, '')


class FacultyProfileSetupForm(forms.Form):
    faculty_id = forms.CharField(
        max_length=64, label="Faculty ID", required=True,
        widget=forms.TextInput(attrs={
            'inputmode': 'text',
            'pattern': '[A-Za-z0-9]+',
            'title': 'Use letters and numbers only.',
        }),
        error_messages={'required': 'Enter your Faculty ID.'},
    )
    office_location = forms.CharField(
        max_length=40, label="Office / Room", required=True,
        error_messages={'required': 'Enter your office or room.'},
    )

    def __init__(self, *args, school=None, **kwargs):
        self.school = school
        super().__init__(*args, **kwargs)
        faculty_id_length = getattr(school, 'faculty_id_length', 1)
        self.fields['faculty_id'].widget.attrs.update({'minlength': faculty_id_length, 'maxlength': faculty_id_length})

    def clean_faculty_id(self):
        value = self.cleaned_data['faculty_id'].strip()
        if not value:
            raise forms.ValidationError('Enter your Faculty ID.')
        if not value.isascii() or not value.isalnum():
            raise forms.ValidationError('Faculty ID may contain letters and numbers only.')
        required_length = getattr(self.school, 'faculty_id_length', 1)
        if len(value) != required_length:
            raise forms.ValidationError(f'Faculty ID must be exactly {required_length} characters long.')
        from apps.faculty.models import FacultyProfile
        # Profile IDs remain globally unique; reveal no owner or institution.
        if FacultyProfile._base_manager.filter(pk=value).exists():
            raise forms.ValidationError('This faculty identifier is unavailable.')
        return value

    def clean_office_location(self):
        value = self.cleaned_data['office_location'].strip()
        if not value:
            raise forms.ValidationError('Enter your office or room.')
        return value

class CollegeAnnouncementForm(SchoolBoundModelForm):
    student_levels = forms.MultipleChoiceField(choices=[], required=False, label='Student educational levels', widget=forms.CheckboxSelectMultiple)
    expiry_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'type': 'date', 'id': 'ann-expiry'}),
        help_text="Leave blank to auto-expire 7 days after posting."
    )

    class Meta:
        model = CollegeAnnouncement
        fields = ['message', 'audience', 'student_levels']
        widgets = {'audience': forms.Select(attrs={'id': 'ann-audience'})}

    def __init__(self, *args, target_levels=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.target_levels = target_levels
        if target_levels:
            self.fields['student_levels'].choices = [(k, v) for k, v in LEVEL_CHOICES if k in self.instance.school.educational_levels]
        else:
            self.fields.pop('student_levels')
        self.fields['expiry_date'].widget.attrs['min'] = timezone.localdate(timezone=ZoneInfo('Asia/Manila')).isoformat()

    def clean(self):
        data = super().clean()
        if self.target_levels:
            if data.get('audience') in ('students', 'both') and not data.get('student_levels'):
                self.add_error('student_levels', 'Select at least one student educational level.')
            elif data.get('audience') == 'faculty':
                data['student_levels'] = []
        return data

    def clean_expiry_date(self):
        value = self.cleaned_data['expiry_date']
        if value and value < timezone.localdate(timezone=ZoneInfo('Asia/Manila')):
            raise forms.ValidationError('Choose today or a future expiry date.')
        return value

    def save(self, commit=True):
        instance = super().save(commit=False)
        expiry_date = self.cleaned_data.get('expiry_date')
        if expiry_date:
            instance.expiry = timezone.make_aware(
                timezone.datetime.combine(expiry_date, timezone.datetime.max.time()),
                timezone=ZoneInfo('Asia/Manila'),
            )
        if commit:
            instance.save()
        return instance

class CollegeForm(SchoolBoundModelForm):
    class Meta:
        model = College
        fields = ['name', 'code']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['name'].disabled = True
            self.fields['code'].disabled = True
            self.fields['name'].help_text = 'College names are locked after creation.'
            self.fields['code'].help_text = 'College codes are locked after creation because existing records use them.'

    def clean_name(self):
        value = self.cleaned_data['name']
        if College.objects.filter(name__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('A college with this name already exists in your school.')
        return value

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()

class CollegeDescriptionForm(SchoolBoundModelForm):
    class Meta:
        model = College
        fields = ['description']

class OfficeForm(UnitStudentLevelsMixin, SchoolBoundModelForm):
    class Meta:
        model = Office
        fields = ['name', 'code', 'student_levels']

    def clean_name(self):
        value = self.cleaned_data['name']
        if Office.objects.filter(name__iexact=value).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('An office with this name already exists in your school.')
        return value

    def clean_code(self):
        return self.cleaned_data['code'].strip().upper()

class OfficeDescriptionForm(SchoolBoundModelForm):
    class Meta:
        model = Office
        fields = ['description']
