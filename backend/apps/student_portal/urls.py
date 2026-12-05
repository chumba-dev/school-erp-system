from django.urls import path
from .views import (
    StudentProfileView, StudentResultsView, StudentReportCardView,
    StudentTimetableView, StudentAssignmentsView, StudentAssignmentDetailView,
    StudentAssignmentSubmitView, StudentMaterialsView, StudentMaterialDetailView,
    StudentAttendanceView, StudentNotificationsView, StudentNotificationReadView
)

urlpatterns = [
    path('profile/', StudentProfileView.as_view(), name='student-profile'),
    path('results/', StudentResultsView.as_view(), name='student-results'),
    path('report-card/', StudentReportCardView.as_view(), name='student-report-card'),
    path('timetable/', StudentTimetableView.as_view(), name='student-timetable'),

    # Assignments
    path('assignments/', StudentAssignmentsView.as_view(), name='student-assignments'),
    path('assignments/<uuid:pk>/', StudentAssignmentDetailView.as_view(), name='student-assignment-detail'),
    path('assignments/<uuid:pk>/submit/', StudentAssignmentSubmitView.as_view(), name='student-assignment-submit'),

    # Materials
    path('materials/', StudentMaterialsView.as_view(), name='student-materials'),
    path('materials/<uuid:pk>/', StudentMaterialDetailView.as_view(), name='student-material-detail'),

    # Attendance
    path('attendance/', StudentAttendanceView.as_view(), name='student-attendance'),

    # Notifications
    path('notifications/', StudentNotificationsView.as_view(), name='student-notifications'),
    path('notifications/<uuid:pk>/read/', StudentNotificationReadView.as_view(), name='student-notification-read'),
]