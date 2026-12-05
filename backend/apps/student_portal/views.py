from django.db import models
from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from apps.accounts.permissions import IsStudent
from apps.core.models import Student
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry
from apps.teacher_portal.models import Assignment, AssignmentSubmission, Material, Attendance
from apps.teacher_portal.serializers import (
    AssignmentSerializer, AssignmentSubmissionSerializer, MaterialSerializer
)
from .models import Notification
from .serializers import (
    StudentProfileSerializer, ResultSerializer, TimetableEntrySerializer,
    AttendanceSerializer, NotificationSerializer
)

# ---------- Profile ----------
class StudentProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = StudentProfileSerializer
    permission_classes = [IsStudent]

    def get_object(self):
        return self.request.user.student_profile

# ---------- Results ----------
class StudentResultsView(generics.ListAPIView):
    serializer_class = ResultSerializer
    permission_classes = [IsStudent]

    def get_queryset(self):
        student = self.request.user.student_profile
        return ExamResult.objects.filter(student=student).select_related(
            'exam__exam_type', 'exam__subject', 'exam__term', 'exam__academic_year'
        )

# ---------- Report Card ----------
class StudentReportCardView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        student = request.user.student_profile
        if not student:
            return Response({'error': 'No student profile linked'}, status=404)
        # Use existing report card generator from exams
        from apps.exams.report_utils import generate_report_card
        from apps.academics.models import Term
        from django.http import HttpResponse

        term_id = request.query_params.get('term_id')
        if not term_id:
            return Response({'error': 'term_id required'}, status=400)
        term = get_object_or_404(Term, id=term_id, academic_year__school=student.school)

        results = ExamResult.objects.filter(
            student=student,
            exam__term=term,
            exam__academic_year=term.academic_year
        ).select_related('exam__subject')

        if not results.exists():
            return Response({'error': 'No results found for this term'}, status=404)

        pdf_bytes = generate_report_card(student, results, term, term.academic_year)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'inline; filename="report_card_{student.admission_number}_{term.name}.pdf"'
        return response

# ---------- Timetable ----------
class StudentTimetableView(generics.ListAPIView):
    serializer_class = TimetableEntrySerializer
    permission_classes = [IsStudent]

    def get_queryset(self):
        student = self.request.user.student_profile
        qs = TimetableEntry.objects.filter(class_obj=student.class_obj)
        if student.stream:
            qs = qs.filter(stream=student.stream)
        return qs

# ---------- Assignments ----------
class StudentAssignmentsView(generics.ListAPIView):
    permission_classes = [IsStudent]
    serializer_class = AssignmentSerializer

    def get_queryset(self):
        student = self.request.user.student_profile
        return Assignment.objects.filter(class_obj=student.class_obj).filter(
            models.Q(stream=student.stream) | models.Q(stream__isnull=True)
        )

class StudentAssignmentDetailView(generics.RetrieveAPIView):
    permission_classes = [IsStudent]
    serializer_class = AssignmentSerializer

    def get_queryset(self):
        student = self.request.user.student_profile
        return Assignment.objects.filter(class_obj=student.class_obj).filter(
            models.Q(stream=student.stream) | models.Q(stream__isnull=True)
        )

class StudentAssignmentSubmitView(APIView):
    permission_classes = [IsStudent]

    def post(self, request, pk):
        assignment = get_object_or_404(Assignment, pk=pk)
        student = request.user.student_profile
        if AssignmentSubmission.objects.filter(assignment=assignment, student=student).exists():
            return Response({'error': 'Already submitted'}, status=400)
        submission = AssignmentSubmission.objects.create(
            assignment=assignment,
            student=student,
            file=request.FILES.get('file'),
            remarks=request.data.get('remarks', '')
        )
        return Response({'status': 'submitted', 'submission_id': submission.id}, status=201)

# ---------- Learning Materials ----------
class StudentMaterialsView(generics.ListAPIView):
    permission_classes = [IsStudent]
    serializer_class = MaterialSerializer

    def get_queryset(self):
        student = self.request.user.student_profile
        return Material.objects.filter(class_obj=student.class_obj).filter(
            models.Q(stream=student.stream) | models.Q(stream__isnull=True)
        )

class StudentMaterialDetailView(generics.RetrieveAPIView):
    permission_classes = [IsStudent]
    serializer_class = MaterialSerializer

    def get_queryset(self):
        student = self.request.user.student_profile
        return Material.objects.filter(class_obj=student.class_obj).filter(
            models.Q(stream=student.stream) | models.Q(stream__isnull=True)
        )

# ---------- Attendance ----------
class StudentAttendanceView(generics.ListAPIView):
    permission_classes = [IsStudent]
    serializer_class = AttendanceSerializer

    def get_queryset(self):
        student = self.request.user.student_profile
        return Attendance.objects.filter(student=student).order_by('-date')

# ---------- Notifications ----------
class StudentNotificationsView(generics.ListAPIView):
    permission_classes = [IsStudent]
    serializer_class = NotificationSerializer

    def get_queryset(self):
        user = self.request.user
        return Notification.objects.filter(user=user) | Notification.objects.filter(audience='all') | Notification.objects.filter(audience='students')

class StudentNotificationReadView(APIView):
    permission_classes = [IsStudent]

    def patch(self, request, pk):
        notification = get_object_or_404(Notification, pk=pk)
        if notification.user != request.user and notification.audience not in ['all', 'students']:
            return Response({'error': 'Not allowed'}, status=403)
        notification.is_read = True
        notification.save()
        return Response({'status': 'read'})