"""Immutable audit records for security-sensitive account decisions."""

from .models import AccountActionLog


def _snapshot(target):
    fields = ('email', 'role', 'account_status', 'is_active', 'school_id', 'title', 'used')
    return {field: getattr(target, field, None) for field in fields if hasattr(target, field)}


def record_account_action(*, actor, target, action, before=None, after=None, school=None, department=None, details=None):
    """Record an account/invitation decision without storing sensitive payloads."""
    target_type = target._meta.label_lower
    target_label = getattr(target, 'email', None) or getattr(target, 'username', None) or str(target)
    school_id = school.pk if school is not None else getattr(target, 'school_id', None)
    if department is None:
        department = getattr(target, 'department', None)
        if department is None and getattr(target, 'user_id', None):
            department = getattr(getattr(target, 'user', None), 'department', None)
        if department is None and target_type == 'core.department':
            department = target
    department_id = getattr(department, 'pk', None)
    if department_id and school_id and getattr(department, 'school_id', None) != school_id:
        department_id = None
    if school_id is None and department_id:
        school_id = department.school_id
    return AccountActionLog.objects.create(
        school_id=school_id,
        department_id=department_id,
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
