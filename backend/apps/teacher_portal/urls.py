from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    MyClassesView, AttendanceViewSet, MarksViewSet, AssignmentViewSet,
    AssignmentSubmissionViewSet, MaterialViewSet, TeacherTimetableView,
    TeacherDashboardView
)

router = DefaultRouter()
router.register(r'attendance', AttendanceViewSet)
router.register(r'marks', MarksViewSet)
router.register(r'assignments', AssignmentViewSet)
router.register(r'submissions', AssignmentSubmissionViewSet)
router.register(r'materials', MaterialViewSet)

urlpatterns = [
    path('classes/', MyClassesView.as_view(), name='teacher-classes'),
    path('timetable/', TeacherTimetableView.as_view(), name='teacher-timetable'),
    path('dashboard/', TeacherDashboardView.as_view(), name='teacher-dashboard'),
    path('', include(router.urls)),
]