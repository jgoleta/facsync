"""Global identity collision checks return no account or school details."""
from django.core.exceptions import ValidationError
from django.core.validators import validate_email


IDENTITY_UNAVAILABLE = 'This email is already registered or has a pending invitation.'


SCHOOL_INVITE_MODELS = frozenset({
    'core.facultyinvite', 'core.deptheadinvite', 'core.officeadmininvite', 'core.superadmininvite',
})


def validate_school_invite_email(email, school):
    """Accept only an exact configured domain of the explicitly selected school."""
    from .models import SchoolDomain
    email = (email or '').strip().lower()
    validate_email(email)
    if school is None or not school.pk or not school.is_active:
        raise ValidationError('Choose an active school before inviting an account.')
    domains = list(SchoolDomain._base_manager.filter(school_id=school.pk).values_list('domain', flat=True))
    if not domains:
        raise ValidationError('This school has no email domain configured. Configure its school email domain before sending invitations.')
    if email.rsplit('@', 1)[1] not in {domain.lower() for domain in domains}:
        expected = ', '.join('@' + domain for domain in domains)
        raise ValidationError(f'Use an institutional Google email address on {expected}. Other domains and unconfigured subdomains are not allowed.')
    return email


def school_invite_email_help(school):
    from .models import SchoolDomain
    domains = list(SchoolDomain._base_manager.filter(school_id=school.pk).values_list('domain', flat=True))
    expected = ', '.join('@' + domain for domain in domains)
    return (f'Use the institutional Google account on {expected} that will accept this invitation.' if expected
            else 'Configure the school email domain before sending invitations.')


def invitation_domain_error(invite):
    """Explain why an existing invitation cannot currently be sent or accepted."""
    try:
        validate_school_invite_email(invite.email, invite.school)
    except ValidationError as error:
        return ' '.join(error.messages)
    return None


def unique_registered_user(email):
    """Return one exact identity match, but never guess between duplicate rows."""
    from .models import User
    matches = list(User._base_manager.filter(email__iexact=email).order_by('pk')[:2])
    if len(matches) > 1:
        raise ValidationError(IDENTITY_UNAVAILABLE)
    return matches[0] if matches else None


def validate_invite_identity(email, *, instance=None):
    from .models import User, FacultyInvite, DeptHeadInvite, OfficeAdminInvite, SuperAdminInvite
    # Exact email existence is an identity check, not tenant browsing. The base
    # manager intentionally checks across schools to prevent duplicate identities.
    if User._base_manager.filter(email__iexact=email).exists():
        raise ValidationError(IDENTITY_UNAVAILABLE)
    for model in (FacultyInvite, DeptHeadInvite, OfficeAdminInvite, SuperAdminInvite):
        rows = model._base_manager.filter(email__iexact=email)
        if isinstance(instance, model) and instance.pk:
            rows = rows.exclude(pk=instance.pk)
        if rows.exists():
            raise ValidationError(IDENTITY_UNAVAILABLE)
    return email
