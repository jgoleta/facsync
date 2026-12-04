"""School-only School Admin accounts and invitations; no account removal actions."""
import logging

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.decorators import role_required
from apps.core.audit import record_account_action
from apps.core.invitations import validate_invite_identity, validate_school_invite_email, school_invite_email_help, invitation_domain_error
from apps.core.school_scope import require_school
from apps.core.models import OfficeAdminInvite, School, SuperAdminInvite, User
from apps.core.services import send_superadmin_invite_email
from apps.core.school_admin_access import FEATURES, default_school_admin_permissions
from .department_views import form_error

logger = logging.getLogger(__name__)


class SchoolAdminPermissionsForm(forms.Form):
    permissions = forms.MultipleChoiceField(choices=FEATURES[1:], required=False,
        initial=default_school_admin_permissions()[1:], widget=forms.CheckboxSelectMultiple,
        label='Feature access', help_text='School Overview is always available. Managing School Admin access remains restricted to full-access admins.')

    def clean_permissions(self):
        return ['overview', *self.cleaned_data['permissions']]


class SchoolSuperAdminInviteForm(SchoolAdminPermissionsForm):
    email = forms.EmailField(label='Google email')

    def __init__(self, *args, school=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.school = require_school(school)
        self.fields['email'].help_text = school_invite_email_help(self.school)

    def clean_email(self):
        email = validate_school_invite_email(self.cleaned_data['email'], self.school)
        # Only this school's cancelled, unused invitation may be reused.
        self.reusable_invite = SuperAdminInvite.objects.filter(
            school=self.school, email__iexact=email, used=False, is_active=False,
        ).first()
        email = validate_invite_identity(email, instance=self.reusable_invite)
        if OfficeAdminInvite._base_manager.filter(email__iexact=email).exists():
            raise ValidationError('This email is already registered or has a pending invitation.')
        return email


def _deliver(invite):
    if not (invite.email or '').strip():
        return False
    try:
        if send_superadmin_invite_email(invite.email, invite.school):
            return True
        logger.warning('school_superadmin_invite_email_not_accepted invite=%s', invite.pk)
    except Exception as error:
        logger.warning('school_superadmin_invite_email_failed invite=%s category=%s', invite.pk, type(error).__name__)
    return False


@login_required
@role_required('superadmin')
def manage_superadmins(request):
    accounts = list(User.objects.filter(role__in=['schooladmin', 'superadmin'], school=request.user.school).order_by('first_name', 'email', 'pk'))
    invites = SuperAdminInvite.objects.filter(school=request.user.school, used=False).select_related('invited_by')
    return render(request, 'schooladmin/manageSchoolAdmins.html', {
        'superadmin_count': len(accounts),
        'superadmin_accounts': Paginator(accounts, 8).get_page(request.GET.get('accounts_page')),
        'superadmin_invites': Paginator(invites, 8).get_page(request.GET.get('invitations_page')),
        'invite_form': SchoolSuperAdminInviteForm(auto_id='invite_%s', school=request.user.school),
        'permissions_form': SchoolAdminPermissionsForm(auto_id='edit_%s'),
    })


def _school_lock(request):
    return get_object_or_404(School.objects.select_for_update(), pk=request.user.school_id, is_active=True)


@login_required
@role_required('superadmin')
@require_POST
def invite_superadmin(request):
    try:
        with transaction.atomic():
            school = _school_lock(request)
            form = SchoolSuperAdminInviteForm(request.POST, school=school)
            if not form.is_valid():
                return form_error(form)
            reactivated = form.reusable_invite is not None
            if reactivated:
                invite = get_object_or_404(SuperAdminInvite.objects.select_for_update(),
                    pk=form.reusable_invite.pk, school=school, used=False, is_active=False)
                invite.created_at = timezone.now()
            else:
                invite = SuperAdminInvite(school=school)
            invite.email = form.cleaned_data['email']
            invite.invited_by = request.user
            invite.is_active = True
            invite.school_admin_full_access = False
            invite.school_admin_permissions = form.cleaned_data['permissions']
            invite.full_clean()
            invite.save()
    except (ValidationError, IntegrityError):
        return JsonResponse({'success': False, 'error': 'This email is already registered or has a pending invitation.'}, status=400)
    sent = _deliver(invite)
    if reactivated:
        message = ('School Admin invitation reactivated and emailed.' if sent else
            'Invitation reactivated, but the email could not be sent. Use Resend email to try again.')
    else:
        message = ('School Admin invitation saved and emailed.' if sent else
            'Invitation saved, but the email could not be sent. Use Resend email to try again.')
    return JsonResponse({'success': True, 'email_sent': sent, 'message':
        message})


@login_required
@role_required('superadmin')
@require_POST
def resend_superadmin_invite(request, invite_id):
    with transaction.atomic():
        _school_lock(request)
        invite = get_object_or_404(SuperAdminInvite.objects.select_for_update().select_related('school'),
            pk=invite_id, school=request.user.school, used=False, is_active=True)
        domain_error = invitation_domain_error(invite)
        if domain_error:
            return JsonResponse({'success': False, 'error': domain_error}, status=400)
    sent = _deliver(invite)
    return JsonResponse({'success': True, 'email_sent': sent, 'message':
        'Invitation email sent.' if sent else 'The invitation remains saved, but its email could not be sent. Try Resend email again later.'})


@login_required
@role_required('superadmin')
@require_POST
def cancel_superadmin_invite(request, invite_id):
    with transaction.atomic():
        _school_lock(request)
        invite = get_object_or_404(SuperAdminInvite.objects.select_for_update(),
            pk=invite_id, school=request.user.school, used=False)
        if invite.is_active:
            invite.is_active = False
            invite.invited_by = request.user
            invite.save(update_fields=['is_active', 'invited_by'])
    return JsonResponse({'success': True, 'message': 'Invitation cancelled. It can no longer activate a School Admin account.'})


@login_required
@role_required('superadmin')
@require_POST
def edit_school_admin_permissions(request, user_id):
    form = SchoolAdminPermissionsForm(request.POST)
    if not form.is_valid():
        return form_error(form)
    with transaction.atomic():
        _school_lock(request)
        target = get_object_or_404(User.objects.select_for_update(), pk=user_id,
            school=request.user.school, role__in=['schooladmin', 'superadmin'])
        if target.pk == request.user.pk:
            return JsonResponse({'success': False, 'error': 'You cannot restrict your own full-access account.'}, status=400)
        from apps.systemadmin.services import require_replacement_superadmin
        try:
            require_replacement_superadmin(target, removing_full_access=True)
        except ValidationError as error:
            return JsonResponse({'success': False, 'error': ' '.join(error.messages)}, status=400)
        before = {'full_access': target.school_admin_full_access, 'permissions': target.school_admin_permissions}
        target.school_admin_full_access = False
        target.school_admin_permissions = form.cleaned_data['permissions']
        target.save(update_fields=['school_admin_full_access', 'school_admin_permissions'])
        after = {'full_access': target.school_admin_full_access, 'permissions': target.school_admin_permissions}
        if before != after:
            record_account_action(actor=request.user, target=target, action='account_edited', before=before, after=after)
    return JsonResponse({'success': True, 'message': 'School Admin permissions updated.'})


@login_required
@role_required('superadmin')
@require_POST
def edit_school_admin_invite_permissions(request, invite_id):
    form = SchoolAdminPermissionsForm(request.POST)
    if not form.is_valid():
        return form_error(form)
    with transaction.atomic():
        _school_lock(request)
        invite = get_object_or_404(SuperAdminInvite.objects.select_for_update(), pk=invite_id,
            school=request.user.school, used=False)
        before = {'full_access': invite.school_admin_full_access, 'permissions': invite.school_admin_permissions}
        invite.school_admin_full_access = False
        invite.school_admin_permissions = form.cleaned_data['permissions']
        invite.invited_by = request.user
        invite.save(update_fields=['school_admin_full_access', 'school_admin_permissions', 'invited_by'])
        after = {'full_access': invite.school_admin_full_access, 'permissions': invite.school_admin_permissions}
        if before != after:
            record_account_action(actor=request.user, target=invite, action='invite_edited', before=before, after=after)
    return JsonResponse({'success': True, 'message': 'Invitation permissions updated. They apply when the account activates.'})
