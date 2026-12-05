from django.conf import settings
from django.db import models
from apps.faculty.models import StatusHistory as FacultyStatusHistory
from apps.faculty.models import WalkInQueue as FacultyWalkInQueue
from apps.core.school_scope import SchoolScopedModel


class AnnouncementDismissal(SchoolScopedModel):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    announcement = models.ForeignKey('core.CollegeAnnouncement', on_delete=models.CASCADE)
    dismissed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['student', 'announcement'], name='unique_student_announcement_dismissal',
        )]


class StudentConsultationHide(SchoolScopedModel):
    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    consultation = models.ForeignKey('faculty.ConsultationRequest', on_delete=models.CASCADE)
    hidden_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['student', 'consultation'], name='unique_student_consultation_hide',
        )]


class StudentWalkInRestriction(SchoolScopedModel):
    """Tracks walk-in cancellations and the student's current cooldown."""

    student = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    cancellation_count = models.PositiveSmallIntegerField(default=0)
    banned_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['student'], name='unique_student_walk_in_restriction',
        )]


class StudentWalkInQueue(FacultyWalkInQueue):
    class Meta:
        proxy = True
        app_label = 'students'
        verbose_name = 'Student Walk-In Queue'
        verbose_name_plural = 'Student Walk-In Queues'


class StudentStatusHistory(FacultyStatusHistory):
    class Meta:
        proxy = True
        app_label = 'students'
        verbose_name = 'Student Status History'
        verbose_name_plural = 'Student Status Histories'


class FacultyStatusSubscription(SchoolScopedModel):
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='faculty_status_subscriptions',
    )
    faculty = models.ForeignKey(
        'faculty.FacultyProfile',
        on_delete=models.CASCADE,
        related_name='student_status_subscriptions',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['student', 'faculty'],
                name='unique_student_faculty_status_subscription',
            ),
        ]

    def __str__(self):
        return f'{self.student} follows {self.faculty}'


class FacultyFavorite(SchoolScopedModel):
    """A student's explicitly selected faculty member for quick access."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='faculty_favorites',
    )
    faculty = models.ForeignKey(
        'faculty.FacultyProfile',
        on_delete=models.CASCADE,
        related_name='student_favorites',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['student', 'faculty'], name='unique_student_faculty_favorite',
        )]

    def __str__(self):
        return f'{self.student} favorites {self.faculty}'
