"""Immutable audit records for security-sensitive account decisions."""

from .models import AccountActionLog


def _snapshot(target):
    fields = ('email', 'role', 'account_status', 'is_active', 'school_id', 'title', 'used')
    return {field: getattr(target, field, None) for field in fields if hasattr(target, field)}


def record_account_action(*, actor, target, action, before=None, after=None, school=None, details=None):
    """Record an account/invitation decision without storing sensitive payloads."""
    target_type = target._meta.label_lower
    target_label = getattr(target, 'email', None) or getattr(target, 'username', None) or str(target)
    school_id = school.pk if school is not None else getattr(target, 'school_id', None)
    return AccountActionLog.objects.create(
        school_id=school_id,
        actor=actor,
        actor_label=getattr(actor, 'email', None) or getattr(actor, 'username', 'system'),
        action=action,
        target_type=target_type,
        target_id=str(target.pk),
        target_label=target_label[:150],
        before=before if before is not None else _snapshot(target),
        after=after if after is not None else _snapshot(target),
        details=details or {},
    )
