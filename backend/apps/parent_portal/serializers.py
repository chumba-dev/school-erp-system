from rest_framework import serializers
from apps.core.models import Student
from .models import ParentStudent
from apps.academics.models import Class, Stream
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry
from apps.finance.models import FeeInvoice, Payment

class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = ['id', 'admission_number', 'first_name', 'last_name', 'class_obj', 'stream']

class ParentStudentLinkSerializer(serializers.Serializer):
    school_id = serializers.UUIDField()
    admission_number = serializers.CharField(max_length=50)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    relationship = serializers.CharField(max_length=50, required=False, allow_blank=True)

    def validate(self, attrs):
        try:
            student = Student.objects.select_related('school').get(
                school_id=attrs['school_id'],
                admission_number=attrs['admission_number'].strip(),
                first_name__iexact=attrs['first_name'].strip(),
                last_name__iexact=attrs['last_name'].strip(),
            )
        except Student.DoesNotExist:
            # Keep unknown and mismatched student details indistinguishable.
            raise serializers.ValidationError('We could not verify this child. Please contact the school.')
        if not student.school_id or not student.school.is_active:
            raise serializers.ValidationError('We could not verify this child. Please contact the school.')
        attrs['student'] = student
        return attrs


class ParentStudentLinkVerifySerializer(serializers.Serializer):
    request_id = serializers.UUIDField()
    verification_code = serializers.RegexField(r'^\d{6}$')


class ParentStudentLinkRequestSerializer(serializers.Serializer):
    request_id = serializers.UUIDField()


class ResultSerializer(serializers.ModelSerializer):
    exam_name = serializers.CharField(source='exam.exam_type.name')
    subject = serializers.CharField(source='exam.subject.name')
    term = serializers.CharField(source='exam.term.name')
    academic_year = serializers.IntegerField(source='exam.academic_year.year')

    class Meta:
        model = ExamResult
        fields = ['id', 'exam_name', 'subject', 'marks_obtained', 'grade', 'remarks', 'teacher_comment', 'term', 'academic_year']

class TimetableEntrySerializer(serializers.ModelSerializer):
    day = serializers.CharField(source='day.name')
    period = serializers.CharField(source='period.name')
    subject = serializers.CharField(source='subject.name')
    teacher = serializers.CharField(source='teacher.first_name')
    room = serializers.CharField(source='room.name')

    class Meta:
        model = TimetableEntry
        fields = ['day', 'period', 'subject', 'teacher', 'room']

class InvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = FeeInvoice
        fields = ['id', 'invoice_number', 'total_amount', 'paid_amount', 'balance_due', 'status', 'due_date']

class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ['id', 'transaction_reference', 'amount', 'payment_method', 'payment_date', 'status']