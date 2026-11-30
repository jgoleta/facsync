from django.urls import path
from . import views
from . import scheduler_views

app_name = 'faculty'

urlpatterns = [
    path('internal/automatic-status/', scheduler_views.automatic_status, name='automatic_status_scheduler'),
    path('api/consultation-browser/', views.consultation_browser_api, name='consultation_browser_api'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('api/status/', views.update_status, name='update_status'),
    path('api/daily-check-in/', views.daily_check_in, name='daily_check_in'),
    path('api/walk-ins/preference/', views.api_walk_in_preference, name='api_walk_in_preference'),
    path('api/walk-ins/', views.api_faculty_walk_ins, name='api_faculty_walk_ins'),
    path('api/walk-ins/<str:queue_id>/', views.api_walk_in_detail, name='api_walk_in_detail'),
    path('booking-management/', views.booking_management, name='booking_management'),
    path('schedule/bookingManagement.html', views.booking_management_legacy, name='booking_management_legacy'),
    path('profile/', views.profile, name='profile'),
    path('schedule/', views.schedule, name='schedule'),
    path('schedule/template/', views.schedule_template, name='schedule_template'),
    path('api/schedule/upload/', views.upload_schedule, name='upload_schedule'),
    path('api/schedule/preview/', views.view_schedule_preview, name='view_schedule_preview'),
    path('api/schedule/clear/', views.clear_schedule, name='clear_schedule'),
    path('calendar/connect/', views.calendar_connect, name='calendar_connect'),
    path('calendar/callback/', views.calendar_callback, name='calendar_callback'),
    path('calendar/disconnect/', views.calendar_disconnect, name='calendar_disconnect'),
    path('api/calendar/status/', views.calendar_status, name='calendar_status'),
    path('api/calendar/preference/', views.calendar_preference, name='calendar_preference'),
    # API for schedule events
    path('api/events/', views.api_schedule_events, name='api_schedule_events'),
    path('api/events/bulk-delete/', views.api_schedule_events_bulk_delete, name='api_schedule_events_bulk_delete'),
    path('api/events/<int:pk>/', views.api_schedule_event_detail, name='api_schedule_event_detail'),
    path('api/consultations/<str:request_id>/hide/', views.api_hide_completed_consultation, name='api_hide_completed_consultation'),
    path('api/consultations/<str:request_id>/', views.api_consultation, name='api_consultation'),
    path('announcements/active/', views.active_announcements, name='active_announcements'),
]
