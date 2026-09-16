from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404
from apps.exams.serializers import ExamResultSerializer
from apps.accounts.permissions import IsParent
from apps.core.models import Student
from apps.academics.models import Class, Stream
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry
from apps.finance.models import FeeInvoice, Payment
from .serializers import (
    StudentSerializer, ResultSerializer, TimetableEntrySerializer,
    InvoiceSerializer, PaymentSerializer
)

class ParentProfileView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsParent]
    def get_object(self):
        return self.request.user

class MyChildrenView(generics.ListAPIView):
    permission_classes = [IsParent]
    serializer_class = StudentSerializer
    def get_queryset(self):
        user = self.request.user
        # Assuming a parent can have multiple children linked via a relationship
        # For simplicity, we use the `student_profile` field on User (single child)
        if user.student_profile:
            return Student.objects.filter(id=user.student_profile.id)
        return Student.objects.none()

class ParentResultsView(generics.ListAPIView):
    permission_classes = [IsParent]
    serializer_class = ResultSerializer
    def get_queryset(self):
        user = self.request.user
        if user.student_profile:
            return ExamResult.objects.filter(student=user.student_profile)
        return ExamResult.objects.none()

class ParentTimetableView(generics.ListAPIView):
    permission_classes = [IsParent]
    serializer_class = TimetableEntrySerializer
    def get_queryset(self):
        user = self.request.user
        if user.student_profile:
            qs = TimetableEntry.objects.filter(class_obj=user.student_profile.class_obj)
            if user.student_profile.stream:
                qs = qs.filter(stream=user.student_profile.stream)
            return qs
        return TimetableEntry.objects.none()

class ParentFeeStatementView(APIView):
    permission_classes = [IsParent]
    def get(self, request):
        user = request.user
        if not user.student_profile:
            return Response({'error': 'No child linked'}, status=404)
        invoices = FeeInvoice.objects.filter(student=user.student_profile)
        payments = Payment.objects.filter(student=user.student_profile, status='completed')
        return Response({
            'invoices': InvoiceSerializer(invoices, many=True).data,
            'payments': PaymentSerializer(payments, many=True).data
        })

class ParentPaymentInitView(APIView):
    permission_classes = [IsParent]
    def post(self, request):
        # Stub: implement STK Push later
        return Response({'message': 'Payment initiation coming soon'}, status=200)

class ParentNotificationsView(generics.ListAPIView):
    permission_classes = [IsParent]
    def get(self, request):
        return Response({'message': 'Notifications coming soon'}, status=200)

class ParentNotificationReadView(APIView):
    permission_classes = [IsParent]
    def patch(self, request, pk):
        return Response({'message': 'Notifications coming soon'}, status=200)