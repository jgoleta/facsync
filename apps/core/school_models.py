"""School identity, scoped maintenance and audited changes."""

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models, router, transaction
from django.db.models.deletion import ProtectedError
from django.db.models.functions import Lower
from .education import default_levels, validate_school_levels, ordered_levels


def validate_school_domain(value):
    # Keep this import path stable for historical migrations.
    from .school_domains import validate_school_owned_domain
    validate_school_owned_domain(value)


def require_system_admin(actor):
    if (actor is None or not actor.pk or actor.role != 'systemadmin'
            or actor.school_id is not None or not actor.is_active
            or actor.account_status != 'active'):
        raise PermissionDenied('Only a schoolless Super Admin can manage schools and domains.')


class ManagedSchoolQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied('Use an audited school/domain save with a Super Admin actor.')

    def bulk_create(self, *args, **kwargs):
        raise PermissionDenied('Use an audited school/domain save with a Super Admin actor.')

    def bulk_update(self, *args, **kwargs):
        raise PermissionDenied('Use an audited school/domain save with a Super Admin actor.')

    def delete(self):
        raise ProtectedError('Schools are suspended, never deleted; domain removal requires an actor.', [])


class School(models.Model):
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=20, unique=True, validators=[
        RegexValidator(r'^[A-Z][A-Z0-9_-]{1,19}$', 'Use a 2–20 character school code starting with a letter.'),
    ])
    is_active = models.BooleanField(default=True)
    educational_levels = models.JSONField(default=default_levels, validators=[validate_school_levels])
    student_id_length = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(20)],
    )
    faculty_id_length = models.PositiveSmallIntegerField(
        default=1, validators=[MinValueValidator(1), MaxValueValidator(64)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    objects = ManagedSchoolQuerySet.as_manager()

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(Lower('code'), name='school_code_ci_unique')]

    def __str__(self):
        return self.name

    @property
    def offers_college(self):
        return 'college' in (self.educational_levels or [])

    def set_identifier_lengths(self, *, student_id_length, faculty_id_length, actor):
        """Update profile identifier requirements for this school admin's school."""
        from .models import User
        from .school_scope import require_school
        require_school(self)
        persisted_actor = User._base_manager.filter(pk=getattr(actor, 'pk', None), school_id=self.pk).first()
        from .school_admin_access import has_school_admin_permission
        if persisted_actor is None or not has_school_admin_permission(persisted_actor, 'settings'):
            raise PermissionDenied('Only this school\'s School Admin can configure identifier requirements.')
        student_id_length = int(student_id_length)
        faculty_id_length = int(faculty_id_length)
        if not 1 <= student_id_length <= 20:
            raise ValidationError({'student_id_length': 'Choose between 1 and 20 characters.'})
        if not 1 <= faculty_id_length <= 64:
            raise ValidationError({'faculty_id_length': 'Choose between 1 and 64 characters.'})
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            changes = {
                'student_id_length': student_id_length,
                'faculty_id_length': faculty_id_length,
            }
            changed_fields = [field for field, value in changes.items() if getattr(locked, field) != value]
            if changed_fields:
                before = {field: getattr(locked, field) for field in changed_fields}
                for field, value in changes.items():
                    setattr(locked, field, value)
                super(School, locked).save(update_fields=[*changed_fields, 'updated_at'])
                for field in changed_fields:
                    SchoolChangeLog.objects.create(
                        school=locked, actor=actor, actor_label=actor.username,
                        field=field, old_value=before[field], new_value=changes[field],
                    )
            self.student_id_length = locked.student_id_length
            self.faculty_id_length = locked.faculty_id_length

    def save(self, *args, actor=None, **kwargs):
        require_system_admin(actor)
        alias = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        self.code = self.code.strip().upper()
        self.name = self.name.strip()
        validate_school_levels(self.educational_levels)
        with transaction.atomic(using=alias):
            old = type(self).objects.using(alias).select_for_update().filter(pk=self.pk).first() if self.pk else None
            if old and old.code != self.code:
                raise ValidationError({'code': 'A school code is locked after creation.'})
            if old and (kwargs.get('update_fields') is None or 'educational_levels' in kwargs['update_fields']):
                from .models import User
                removed = set(old.educational_levels) - set(self.educational_levels)
                if User._base_manager.using(alias).filter(school_id=self.pk, role='student', educational_level__in=removed).exists():
                    raise ValidationError('A level cannot be removed while students are assigned to it.')
            self.full_clean()
            super().save(*args, **kwargs)
            fields = kwargs.get('update_fields')
            for field in ('name', 'is_active', 'educational_levels'):
                if fields is not None and field not in fields:
                    continue
                previous = getattr(old, field) if old else None
                if previous != getattr(self, field):
                    SchoolChangeLog.objects.using(alias).create(
                        school=self, actor=actor, actor_label=actor.username,
                        field=field, old_value=previous, new_value=getattr(self, field),
                    )

    def set_educational_levels(self, levels, *, actor):
        """School Admins may change levels, without school identity privileges."""
        from .models import User
        from .school_scope import require_school
        require_school(self)
        from .school_admin_access import has_school_admin_permission
        persisted_actor = User._base_manager.filter(pk=getattr(actor, 'pk', None), school_id=self.pk).first()
        if persisted_actor is None or not has_school_admin_permission(persisted_actor, 'settings'):
            raise PermissionDenied('Only this school\'s School Admin can configure educational levels.')
        validate_school_levels(levels)
        levels = ordered_levels(levels)
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            removed = set(locked.educational_levels) - set(levels)
            if User._base_manager.filter(school_id=self.pk, role='student', educational_level__in=removed).exists():
                raise ValidationError(
                    'A level cannot be removed while students are assigned to it. '
                    'This does not change existing student profiles.'
                )
            before = locked.educational_levels
            if before != levels:
                locked.educational_levels = levels
                super(School, locked).save(update_fields=['educational_levels', 'updated_at'])
                SchoolChangeLog.objects.create(school=locked, actor=actor, actor_label=actor.username,
                    field='educational_levels', old_value=before, new_value=levels)
            self.educational_levels = levels

    def set_school_details(self, *, name, domain, actor):
        """Allow an active school's own School Admin to replace its name/domain."""
        from .models import User
        from .school_scope import require_school
        require_school(self)
        name = str(name or '').strip()
        domain = str(domain or '').strip().lower()
        name = self._meta.get_field('name').clean(name, self)
        validate_school_domain(domain)
        with transaction.atomic():
            locked = type(self).objects.select_for_update().get(pk=self.pk)
            require_school(locked)
            from .school_admin_access import has_school_admin_permission
            persisted_actor = User._base_manager.filter(pk=getattr(actor, 'pk', None), school_id=locked.pk).first()
            if persisted_actor is None or not has_school_admin_permission(persisted_actor, 'settings'):
                raise PermissionDenied('Only this school\'s School Admin can edit its details.')
            domains = list(locked.domains.select_for_update().order_by('pk'))
            if len(domains) > 1:
                raise ValidationError('This school has multiple domains. Contact support before replacing them.')
            row = domains[0] if domains else SchoolDomain(school=locked)
            before_domains = [item.domain for item in domains]
            row.domain = domain
            row.full_clean()
            # Bypass only the Super Admin actor gate, after the scoped actor
            # check and model validation above. No code/status/level edits here.
            if locked.name != name:
                before_name = locked.name
                locked.name = name
                super(School, locked).save(update_fields=['name', 'updated_at'])
                SchoolChangeLog.objects.create(school=locked, actor=actor, actor_label=actor.username,
                    field='name', old_value=before_name, new_value=name)
            if before_domains != [domain]:
                super(SchoolDomain, row).save()
                row._log_change(actor, router.db_for_write(SchoolDomain), before_domains)
            self.name = locked.name

    def delete(self, *args, **kwargs):
        raise ProtectedError('Schools are suspended, never deleted.', [self])


class SchoolDomain(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name='domains')
    domain = models.CharField(max_length=253, validators=[validate_school_domain])
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ManagedSchoolQuerySet.as_manager()

    class Meta:
        ordering = ['domain']
        constraints = [
            models.UniqueConstraint(Lower('domain'), name='school_domain_ci_unique'),
            models.CheckConstraint(condition=models.Q(domain=Lower('domain')), name='school_domain_lowercase'),
            models.UniqueConstraint(fields=['school'], name='school_domain_one_per_school'),
        ]

    def __str__(self):
        return self.domain

    def _domain_list(self, alias):
        return list(type(self).objects.using(alias).filter(school_id=self.school_id).order_by('domain').values_list('domain', flat=True))

    def save(self, *args, actor=None, **kwargs):
        require_system_admin(actor)
        alias = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        self.domain = self.domain.strip().lower()
        with transaction.atomic(using=alias):
            School.objects.using(alias).select_for_update().get(pk=self.school_id)
            old = type(self).objects.using(alias).filter(pk=self.pk).first() if self.pk else None
            if old and old.school_id != self.school_id:
                raise ValidationError('A domain cannot be moved to another school. Remove it and assign it explicitly.')
            before = self._domain_list(alias)
            self.full_clean()
            super().save(*args, **kwargs)
            self._log_change(actor, alias, before)

    def _log_change(self, actor, alias, before):
        after = self._domain_list(alias)
        if before != after:
            SchoolChangeLog.objects.using(alias).create(
                school_id=self.school_id, actor=actor, actor_label=actor.username,
                field='domains', old_value=before, new_value=after,
            )

    def delete(self, *args, actor=None, **kwargs):
        require_system_admin(actor)
        alias = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=alias):
            School.objects.using(alias).select_for_update().get(pk=self.school_id)
            before = self._domain_list(alias)
            if len(before) <= 1:
                raise ValidationError('An institution must retain at least one assigned domain. Replace the last domain instead.')
            result = super().delete(*args, **kwargs)
            self._log_change(actor, alias, before)
            return result


class ImmutableLogQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise PermissionDenied('School history cannot be edited.')

    def bulk_update(self, *args, **kwargs):
        raise PermissionDenied('School history cannot be edited.')

    def delete(self):
        raise ProtectedError('School history cannot be deleted.', [])


class SchoolChangeLog(models.Model):
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name='changes')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='school_changes')
    actor_label = models.CharField(max_length=150)
    changed_at = models.DateTimeField(auto_now_add=True)
    field = models.CharField(max_length=24, choices=[
        ('name', 'Name'), ('domains', 'Domains'), ('is_active', 'Active'),
        ('educational_levels', 'Educational levels'),
        ('student_id_length', 'Student ID length'),
        ('faculty_id_length', 'Faculty ID length'),
    ])
    old_value = models.JSONField(null=True)
    new_value = models.JSONField(null=True)
    objects = ImmutableLogQuerySet.as_manager()

    class Meta:
        ordering = ['-changed_at', '-pk']

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise PermissionDenied('School history cannot be edited.')
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ProtectedError('School history cannot be deleted.', [self])
