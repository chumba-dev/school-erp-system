from django.shortcuts import render
from rest_framework.views import APIView
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.db.models import Q
from django.utils import timezone
from django.shortcuts import get_object_or_404
from apps.common.mixins import SchoolFilterMixin
from apps.accounts.permissions import IsTeacher, IsAdmin, IsPrincipal
from apps.core.models import Student
from apps.academics.models import Class, Stream
from apps.exams.models import Exam, ExamResult
from apps.timetable.models import TimetableEntry
from apps.exams.serializers import ExamResultSerializer
from .models import Attendance, Assignment, AssignmentSubmission, Material
from .serializers import (
    AttendanceSerializer, AssignmentSerializer, AssignmentSubmissionSerializer,
    MaterialSerializer
)

# ---------- Helper permission: Teacher can only access their own classes ----------
def get_teacher_classes(user):
    # Assuming teacher's subjects are linked via StaffSubject (many-to-many)
    # We'll filter classes that the teacher teaches via subject allocations
    from apps.timetable.models import SubjectAllocation
    allocations = SubjectAllocation.objects.filter(teacher=user.staff_profile)
    class_ids = allocations.values_list('class_obj_id', flat=True)
    return Class.objects.filter(id__in=class_ids)

# ---------- My Classes ----------
class MyClassesView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request):
        classes = get_teacher_classes(request.user)
        data = [{'id': c.id, 'name': c.name, 'code': c.code} for c in classes]
        return Response(data)

# ---------- Attendance ViewSet ----------
class AttendanceViewSet(SchoolFilterMixin, viewsets.ModelViewSet):
    queryset = Attendance.objects.all()
    serializer_class = AttendanceSerializer
    permission_classes = [IsTeacher]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == 'teacher':
            # Only show attendance for classes the teacher teaches
            class_ids = get_teacher_classes(user).values_list('id', flat=True)
            qs = qs.filter(class_obj_id__in=class_ids)
        return qs

    def perform_create(self, serializer):
        attendance = serializer.save(recorded_by=self.request.user.staff_profile, school=self.request.school)
        if attendance.status == 'absent':
            from apps.notifications.triggers import notify_attendance_absent
            notify_attendance_absent(attendance)

# ---------- Marks (using ExamResult) ----------
class MarksViewSet(SchoolFilterMixin, viewsets.ModelViewSet):
    queryset = ExamResult.objects.all()
    serializer_class = ExamResultSerializer  # from apps.exams.serializers
    permission_classes = [IsTeacher]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == 'teacher':
            # Only marks for subjects the teacher teaches
            taught_subjects = user.staff_profile.subjects_taught.values_list('subject_id', flat=True)
            qs = qs.filter(exam__subject_id__in=taught_subjects)
        return qs

    def perform_create(self, serializer):
        # Ensure the teacher is allowed to enter marks for this exam's subject
        exam = serializer.validated_data.get('exam')
        if not self.request.user.staff_profile.subjects_taught.filter(subject=exam.subject).exists():
            raise PermissionDenied("You are not allowed to enter marks for this subject.")
        serializer.save(school=self.request.school)

# ---------- Assignment ViewSet ----------
class AssignmentViewSet(SchoolFilterMixin, viewsets.ModelViewSet):
    queryset = Assignment.objects.all()
    serializer_class = AssignmentSerializer
    permission_classes = [IsTeacher]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == 'teacher':
            class_ids = get_teacher_classes(user).values_list('id', flat=True)
            qs = qs.filter(class_obj_id__in=class_ids)
        return qs

    def perform_create(self, serializer):
        assignment = serializer.save(created_by=self.request.user.staff_profile, school=self.request.school)
        from apps.notifications.triggers import notify_assignment_posted
        notify_assignment_posted(assignment)

# ---------- Assignment Submission (for teachers to view and grade) ----------
class AssignmentSubmissionViewSet(viewsets.ModelViewSet):
    queryset = AssignmentSubmission.objects.select_related(
        'assignment', 'assignment__school', 'assignment__created_by', 'student'
    )
    serializer_class = AssignmentSubmissionSerializer
    permission_classes = [IsTeacher]
    # Submissions are created by students. Teachers may review and grade them,
    # but must not create, delete, or move a submission to another student/task.
    http_method_names = ['get', 'put', 'patch', 'head', 'options']

    def get_queryset(self):
        user = self.request.user
        school = getattr(self.request, 'school', None) or getattr(user, 'school', None)
        if school is None or user.staff_profile_id is None:
            return AssignmentSubmission.objects.none()

        # AssignmentSubmission has no direct school FK; enforce tenant scope
        # through its assignment, and retain teacher ownership restrictions.
        return self.queryset.filter(
            assignment__school=school,
            assignment__created_by_id=user.staff_profile_id,
        )

# ---------- Material ViewSet ----------
class MaterialViewSet(SchoolFilterMixin, viewsets.ModelViewSet):
    queryset = Material.objects.all()
    serializer_class = MaterialSerializer
    permission_classes = [IsTeacher]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.role == 'teacher':
            class_ids = get_teacher_classes(user).values_list('id', flat=True)
            qs = qs.filter(class_obj_id__in=class_ids)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user.staff_profile, school=self.request.school)

# ---------- Teacher Timetable ----------
class TeacherTimetableView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request):
        teacher = request.user.staff_profile
        if not teacher:
            return Response({'error': 'Teacher profile not found'}, status=404)
        entries = TimetableEntry.objects.filter(teacher=teacher).select_related('day', 'period', 'subject', 'room', 'class_obj')
        # Custom serializer or use existing TimetableEntrySerializer
        data = []
        for e in entries:
            data.append({
                'day': e.day.name,
                'period': e.period.name,
                'subject': e.subject.name,
                'class': e.class_obj.name,
                'stream': e.stream.name if e.stream else None,
                'room': e.room.name,
            })
        return Response(data)

# ---------- Teacher Dashboard ----------
class TeacherDashboardView(APIView):
    permission_classes = [IsTeacher]

    def get(self, request):
        teacher = request.user.staff_profile
        # Summary: number of classes, today's lessons, upcoming deadlines, etc.
        today = timezone.now().date()
        classes_taught = get_teacher_classes(request.user).count()
        today_lessons = TimetableEntry.objects.filter(teacher=teacher, day__name=today.strftime('%A')).count()
        upcoming_assignments = Assignment.objects.filter(
            created_by=teacher, due_date__gte=timezone.now()
        ).count()
        data = {
            'classes_taught': classes_taught,
            'today_lessons': today_lessons,
            'upcoming_assignments': upcoming_assignments,
            'total_students': Student.objects.filter(class_obj__in=get_teacher_classes(request.user)).count(),
        }
        return Response(data)