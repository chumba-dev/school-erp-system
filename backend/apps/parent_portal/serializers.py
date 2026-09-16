from rest_framework import serializers
from apps.core.models import Student
from apps.academics.models import Class, Stream
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry
from apps.finance.models import FeeInvoice, Payment

class StudentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Student
        fields = ['id', 'admission_number', 'first_name', 'last_name', 'class_obj', 'stream']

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