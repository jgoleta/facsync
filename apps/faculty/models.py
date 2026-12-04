from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.core.colleges import get_college_label
from apps.core.school_scope import SchoolScopedModel


class FacultyProfile(SchoolScopedModel):
    STATUS_CHOICES = [
        ('not_set', 'Not Set'),
        ('available', 'Available'),
        ('busy', 'Busy'),
        ('virtual_only', 'Virtual Only'),
        ('on_leave', 'On Leave'),
        ('unavailable', 'Unavailable'),
    ]

    faculty_id = models.CharField(max_length=64, primary_key=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='faculty_profile', db_column='user_id')
    college_id = models.CharField(max_length=64, db_column='college_id')
    office_location = models.CharField(max_length=128, blank=True)
    consultation_note = models.CharField(max_length=255, blank=True)
    biography = models.TextField(blank=True)
    current_status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='not_set')
    status_note = models.TextField(blank=True)
    status_updated_at = models.DateTimeField(null=True, blank=True)
    # Manual status is retained so a failed/revoked calendar sync can safely
    # fall back to the faculty member's last explicit status.
    manual_status = models.CharField(max_length=16, choices=STATUS_CHOICES, default='not_set')
    manual_status_override = models.BooleanField(default=False)
    manual_status_expires_at = models.DateTimeField(null=True, blank=True)
    # Preserve the previous connected-calendar behavior for existing users;
    # disconnecting explicitly turns this off.
    sync_enabled = models.BooleanField(default=True)
    walk_ins_enabled = models.BooleanField(default=False)
    last_calendar_sync_at = models.DateTimeField(null=True, blank=True)
    schedule_last_updated_at = models.DateTimeField(null=True, blank=True)
    daily_check_in_date = models.DateField(null=True, blank=True)
    daily_check_in_at_office = models.BooleanField(null=True, blank=True)
    daily_check_in_override_until = models.DateTimeField(null=True, blank=True)
    photo_url = models.URLField(blank=True)
    biography = models.TextField(blank=True, default='')

    def save(self, *args, **kwargs):
        # Calendar synchronization is a product-wide invariant.
        self.sync_enabled = True
        super().save(*args, **kwargs)

    @property
    def college_name(self):
        """Return the full college name, including for legacy CCS records."""
        return get_college_label(self.college_id)

    class Meta:
        verbose_name = 'Faculty Profile'
        verbose_name_plural = 'Faculty Profiles'

    def __str__(self):
        """Display the faculty member's name and stable profile identifier."""
        return f"{self.user.get_full_name() or self.user.username} ({self.faculty_id})"


class GoogleCalendarConnection(SchoolScopedModel):
    """OAuth credentials used to synchronize one faculty member's calendar."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='google_calendar_connection',
    )
    google_user_id = models.CharField(max_length=255)
    calendar_id = models.CharField(max_length=1024, default='primary')
    access_token = models.TextField()
    refresh_token = models.TextField(blank=True)
    token_expires_at = models.DateTimeField(null=True, blank=True)
    connected_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_sync_error = models.TextField(blank=True)

    def __str__(self):
        """Display which user owns this Google Calendar connection."""
        return f"Google Calendar for {self.user}"


class StatusHistory(SchoolScopedModel):
    STATUS_CHOICES = [
        ('not_set', 'Not Set'),
        ('available', 'Available'),
        ('busy', 'Busy'),
        ('virtual_only', 'Virtual Only'),
        ('on_leave', 'On Leave'),
        ('unavailable', 'Unavailable'),
    ]

    history_id = models.CharField(max_length=64, primary_key=True, unique=True)
    faculty = models.ForeignKey(
        FacultyProfile,
        on_delete=models.CASCADE,
        related_name='status_history',
        db_column='faculty_id',
    )
    status = models.CharField(max_length=16, choices=STATUS_CHOICES)
    changed_at = models.DateTimeField()

    class Meta:
        ordering = ['-changed_at']
        verbose_name = 'Status History'
        verbose_name_plural = 'Status Histories'

    def __str__(self):
        """Describe the faculty status-history entry."""
        return f"{self.faculty} status changed from {self.status} at {self.changed_at}"


class StatusEmailDelivery(SchoolScopedModel):
    """One recipient's automatic-status email, tied to a recorded transition."""

    history = models.ForeignKey(StatusHistory, on_delete=models.CASCADE, related_name='email_deliveries')
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    email = models.EmailField()
    subject = models.CharField(max_length=255)
    body = models.TextField()
    html_body = models.TextField(blank=True, default="")
    state = models.CharField(max_length=16, default='pending', choices=[
        ('pending', 'Pending'), ('sending', 'Sending'), ('accepted', 'Accepted by Brevo'),
        ('failed', 'Failed'), ('unknown', 'Outcome unknown'), ('cancelled', 'Cancelled'),
    ])
    attempts = models.PositiveSmallIntegerField(default=0)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    claimed_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['history', 'recipient'], name='unique_status_email_recipient')]
        indexes = [models.Index(fields=['state', 'next_attempt_at'], name='status_email_pending_idx')]


class StatusSchedulerState(models.Model):
    """Database-backed lease and rotating cursor, shared by Vercel instances."""

    name = models.CharField(max_length=32, primary_key=True)
    lease_token = models.CharField(max_length=64, blank=True)
    lease_until = models.DateTimeField(null=True, blank=True)
    faculty_cursor = models.CharField(max_length=64, blank=True)
    last_finished_at = models.DateTimeField(null=True, blank=True)


class ScheduleEvent(SchoolScopedModel):
    WEEKDAY_CHOICES = [
        ('monday', 'Monday'),
        ('tuesday', 'Tuesday'),
        ('wednesday', 'Wednesday'),
        ('thursday', 'Thursday'),
        ('friday', 'Friday'),
        ('saturday', 'Saturday'),
        ('sunday', 'Sunday'),
    ]
    EVENT_TYPES = [
        ('busy', 'Busy'),
        ('unavailable', 'Unavailable'),
        ('on-leave', 'On Leave'),
        ('virtual', 'Virtual Only'),
    ]

    faculty = models.ForeignKey(FacultyProfile, on_delete=models.CASCADE, related_name='schedule_events')
    title = models.CharField(max_length=128)
    offering_id = models.CharField(max_length=128, blank=True)
    subject_code = models.CharField(max_length=64, blank=True)
    section = models.CharField(max_length=64, blank=True)
    units = models.CharField(max_length=32, blank=True)
    lecture = models.CharField(max_length=32, blank=True)
    lab = models.CharField(max_length=32, blank=True)
    extra_attributes = models.JSONField(default=dict, blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='uploaded_schedule_events')
    description = models.TextField(blank=True)
    location = models.CharField(max_length=128, blank=True)
    schedule_status = models.CharField(max_length=32, blank=True)
    event_type = models.CharField(max_length=16, choices=EVENT_TYPES, default='busy')
    date = models.DateField(null=True, blank=True)
    day_of_week = models.CharField(max_length=9, choices=WEEKDAY_CHOICES, blank=True)
    start_month = models.PositiveSmallIntegerField(null=True, blank=True)
    end_month = models.PositiveSmallIntegerField(null=True, blank=True)
    recurrence_start_date = models.DateField(null=True, blank=True)
    recurrence_end_date = models.DateField(null=True, blank=True)
    recurrence_excluded_dates = models.JSONField(default=list, blank=True)
    recurring_parent = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='edited_occurrences',
    )
    original_occurrence_date = models.DateField(null=True, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    google_event_id = models.CharField(max_length=1024, null=True, blank=True, db_index=True)
    google_calendar_id = models.CharField(max_length=1024, null=True, blank=True)
    managed_by_facsync = models.BooleanField(default=False)
    is_csv_upload = models.BooleanField(default=False)
    sync_state = models.CharField(max_length=16, default='local')
    sync_error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['date', 'start_time']
        verbose_name = 'Schedule Event'
        verbose_name_plural = 'Schedule Events'

    def __str__(self):
        """Display the schedule event title, faculty, and date."""
        return f"{self.title} — {self.faculty} on {self.date}"


class ConsultationRequest(SchoolScopedModel):
    # Historical academic scope; office consultations retain a null department.
    department = models.ForeignKey('core.Department', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='consultations')
    CONSULTATION_TYPE_CHOICES = [
        ('face_to_face', 'Face-to-Face'),
        ('online', 'Online'),
    ]

    AGENDA_CHOICES = [
        ('grade_consultation', 'Grade Consultation'),
        ('project_consultation', 'Project Consultation'),
        ('general_concern', 'General Concern / Talk'),
        ('academic_advising', 'Academic Advising'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('approved', 'Approved'),
        ('cancellation_requested', 'Cancellation Requested'),
        ('declined', 'Declined'),
        ('cancelled', 'Cancelled'),
        ('completed', 'Completed'),
    ]

    request_id = models.CharField(max_length=64, primary_key=True, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='student_consultation_requests',
        db_column='user_id',
    )
    faculty = models.ForeignKey(
        FacultyProfile,
        on_delete=models.PROTECT,
        related_name='consultation_requests',
        db_column='faculty_id',
    )
    date = models.DateField()
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    agenda = models.CharField(max_length=32, choices=AGENDA_CHOICES, default='general_concern')
    consultation_type = models.CharField(
        max_length=16,
        choices=CONSULTATION_TYPE_CHOICES,
        default='face_to_face',
    )
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='pending')
    student_message = models.TextField(blank=True, default='')
    faculty_note = models.TextField(blank=True)
    google_event_id = models.CharField(max_length=1024, null=True, blank=True, db_index=True)
    google_calendar_id = models.CharField(max_length=1024, null=True, blank=True)
    google_meet_link = models.URLField(max_length=2048, blank=True)
    calendar_sync_status = models.CharField(max_length=16, default='not_configured')
    calendar_sync_error = models.TextField(blank=True)
    last_calendar_sync_at = models.DateTimeField(null=True, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    satisfaction_rating = models.PositiveSmallIntegerField(null=True, blank=True)
    rating_remarks = models.TextField(max_length=500, blank=True, default='')
    rating_submitted_at = models.DateTimeField(null=True, blank=True)
    rating_updated_at = models.DateTimeField(null=True, blank=True)

    @property
    def rating_edit_deadline(self):
        from datetime import timedelta
        return self.rating_submitted_at + timedelta(hours=48) if self.rating_submitted_at else None

    @property
    def rating_editable(self):
        return self.status == 'completed' and (
            self.rating_submitted_at is None or timezone.now() < self.rating_edit_deadline)

    class Meta:
        ordering = ['-date']
        verbose_name = 'Consultation Request'
        verbose_name_plural = 'Consultation Requests'
        constraints = [
            models.CheckConstraint(condition=(
                models.Q(satisfaction_rating__isnull=True, rating_submitted_at__isnull=True, rating_updated_at__isnull=True)
                | models.Q(satisfaction_rating__isnull=False, satisfaction_rating__gte=1, satisfaction_rating__lte=5,
                           rating_submitted_at__isnull=False, rating_updated_at__isnull=False)
            ), name='consultation_rating_valid'),
        ]

    def __str__(self):
        """Display the consultation identifier and faculty member."""
        return f"Consultation request {self.request_id} for {self.faculty} on {self.date}"


class FacultyConsultationHide(SchoolScopedModel):
    """Stores completed consultations hidden from one faculty member's history."""

    faculty = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    consultation = models.ForeignKey(ConsultationRequest, on_delete=models.CASCADE)
    hidden_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=['faculty', 'consultation'], name='unique_faculty_consultation_hide',
        )]


class WalkInQueue(SchoolScopedModel):
    department = models.ForeignKey('core.Department', on_delete=models.PROTECT, null=True, blank=True,
                                   related_name='walk_ins')
    QUEUE_STATUS_CHOICES = [
        ('waiting', 'Waiting'),
        ('called', 'Called to Office'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    queue_id = models.CharField(max_length=64, primary_key=True, unique=True)
    faculty = models.ForeignKey(
        FacultyProfile,
        on_delete=models.CASCADE,
        related_name='walk_in_queues',
        db_column='faculty_id',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='walk_in_queues',
        db_column='user_id',
    )
    position = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=QUEUE_STATUS_CHOICES, default='waiting')
    joined_at = models.DateTimeField()
    served_at = models.DateTimeField(null=True, blank=True)
    notified_at = models.DateTimeField(null=True, blank=True)
    student_message = models.TextField(blank=True)
    faculty_note = models.TextField(blank=True)

    class Meta:
        ordering = ['position', 'joined_at']
        verbose_name = 'Walk-In Queue'
        verbose_name_plural = 'Walk-In Queues'

    def __str__(self):
        """Display the walk-in queue identifier and participants."""
        return f"Walk-in queue {self.queue_id} for {self.user} with {self.faculty}"
