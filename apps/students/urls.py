from django.urls import path
from . import views

app_name = 'students'

urlpatterns = [
    path('walk-ins/<str:queue_id>/', views.existing_walk_in, name='existing_walk_in'),
    path('api/walk-ins/<str:queue_id>/entry/', views.existing_walk_in_status, name='existing_walk_in_status'),
    path('profile/', views.profile, name='profile'),
    path('api/availability-browser/', views.availability_browser_api, name='availability_browser_api'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('home/', views.home, name='home'),
    path('view-schedule/', views.view_schedule, name='view_schedule'),
    path('api/schedule-events/', views.api_schedule_events, name='api_schedule_events'),
    path('consultation-requests/', views.consultation_requests, name='consultation_requests'),
    path('api/consultation-requests/', views.api_consultation_requests, name='api_consultation_requests'),
    path('api/consultation-requests/bulk-delete/', views.api_bulk_delete_consultations, name='api_bulk_delete_consultations'),
    path('api/consultation-requests/<str:request_id>/', views.api_delete_consultation, name='api_delete_consultation'),
    path('api/consultation-requests/<str:request_id>/rating/', views.rate_consultation, name='rate_consultation'),
    path('api/consultation-requests/<str:request_id>/request-cancellation/', views.api_request_consultation_cancellation, name='api_request_consultation_cancellation'),
    path('api/consultation-requests/<str:request_id>/hide/', views.api_hide_consultation, name='api_hide_consultation'),
    path('api/walk-ins/status/', views.api_walk_in_status, name='api_walk_in_status'),
    path('api/walk-ins/join/', views.api_join_walk_in_queue, name='api_join_walk_in_queue'),
    path('api/faculty-statuses/', views.api_faculty_statuses, name='api_faculty_statuses'),
    path('api/faculty/<str:faculty_id>/notification-subscription/', views.api_faculty_status_subscription, name='api_faculty_status_subscription'),
    path('announcements/active/', views.active_announcements, name='active_announcements'),
    path('announcements/dismiss/', views.dismiss_announcements, name='dismiss_announcements'),
]
