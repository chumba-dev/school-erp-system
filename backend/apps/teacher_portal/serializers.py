from rest_framework import serializers
from .models import Attendance, Assignment, AssignmentSubmission, Material
from apps.core.models import Student
from apps.academics.models import Class, Stream
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry

# ---- Attendance ----
class AttendanceSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.first_name', read_only=True)
    class_name = serializers.CharField(source='class_obj.name', read_only=True)
    stream_name = serializers.CharField(source='stream.name', read_only=True)

    class Meta:
        model = Attendance
        fields = '__all__'
        read_only_fields = ('id', 'created_at', 'updated_at', 'school', 'recorded_by')

# ---- Assignment ----
class AssignmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Assignment
        fields = '__all__'
        read_only_fields = ('id', 'created_at', 'updated_at', 'school', 'created_by')

class AssignmentSubmissionSerializer(serializers.ModelSerializer):
    student_name = serializers.CharField(source='student.first_name', read_only=True)

    class Meta:
        model = AssignmentSubmission
        fields = '__all__'
        read_only_fields = ('id', 'submitted_at', 'assignment', 'student', 'file')

# ---- Material ----
class MaterialSerializer(serializers.ModelSerializer):
    class Meta:
        model = Material
        fields = '__all__'
        read_only_fields = ('id', 'created_at', 'updated_at', 'school', 'created_by')