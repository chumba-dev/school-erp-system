import hashlib
import hmac
import secrets
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsParent
from apps.accounts.models import User
from apps.core.models import Student
from apps.exams.models import ExamResult
from apps.timetable.models import TimetableEntry
from apps.finance.models import FeeInvoice, Payment
from apps.schools.models import School
from .models import ParentStudent, ParentStudentLinkRequest
from .serializers import (
    StudentSerializer, ResultSerializer, TimetableEntrySerializer,
    InvoiceSerializer, PaymentSerializer, ParentStudentLinkSerializer,
    ParentStudentLinkVerifySerializer,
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
        linked_ids = ParentStudent.objects.filter(parent=user, is_verified=True).values_list('student_id', flat=True)
        return Student.objects.filter(id__in=linked_ids).distinct()

    def get_linked_student_ids(self, user):
        ids = ParentStudent.objects.filter(parent=user, is_verified=True).values_list('student_id', flat=True)
        return ids

class ParentResultsView(generics.ListAPIView):
    permission_classes = [IsParent]
    serializer_class = ResultSerializer
    def get_queryset(self):
        student_ids = ParentStudent.objects.filter(parent=self.request.user, is_verified=True).values_list('student_id', flat=True)
        return ExamResult.objects.filter(student_id__in=student_ids)

class ParentTimetableView(generics.ListAPIView):
    permission_classes = [IsParent]
    serializer_class = TimetableEntrySerializer
    def get_queryset(self):
        student_ids = ParentStudent.objects.filter(parent=self.request.user, is_verified=True).values_list('student_id', flat=True)
        students = Student.objects.filter(id__in=student_ids)
        class_ids = students.values_list('class_obj_id', flat=True)
        stream_ids = students.values_list('stream_id', flat=True)
        return TimetableEntry.objects.filter(class_obj_id__in=class_ids, stream_id__in=stream_ids)

class ParentFeeStatementView(APIView):
    permission_classes = [IsParent]
    def get(self, request):
        student_ids = ParentStudent.objects.filter(parent=request.user, is_verified=True).values_list('student_id', flat=True)
        invoices = FeeInvoice.objects.filter(student_id__in=student_ids)
        payments = Payment.objects.filter(student_id__in=student_ids, status='completed')
        return Response({
            'invoices': InvoiceSerializer(invoices, many=True).data,
            'payments': PaymentSerializer(payments, many=True).data
        })

class ParentStudentLinkView(APIView):
    permission_classes = [IsParent]
    generic_detail = 'If the details match a student record, a verification code has been sent to the contact on file, or the request is awaiting school review.'

    def post(self, request):
        serializer = ParentStudentLinkSerializer(data=request.data)
        if not serializer.is_valid():
            # Keep student/school lookup failures indistinguishable from accepted
            # requests so this endpoint cannot be used to enumerate students.
            return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)
        student = serializer.validated_data['student']
        parent = request.user

        existing_link = ParentStudent.objects.filter(parent=parent, student=student, is_verified=True).exists()
        if existing_link:
            return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)

        now = timezone.now()
        try:
            requested_school = School.objects.get(pk=serializer.validated_data['school_id'], is_active=True)
        except School.DoesNotExist:
            return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)
        if requested_school.pk != student.school_id:
            return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)

        # A parent must not be able to replace an active code by repeatedly
        # submitting the same student details. Active OTPs remain usable.
        pending = ParentStudentLinkRequest.objects.filter(
            parent=parent,
            student=student,
            status=ParentStudentLinkRequest.STATUS_PENDING,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=now)).first()
        if pending:
            return Response({'detail': self.generic_detail, 'request_id': str(pending.pk)}, status=status.HTTP_202_ACCEPTED)

        code = None
        recorded_email = (student.parent_email or '').strip()
        with transaction.atomic():
            request_record = ParentStudentLinkRequest(
                parent=parent,
                student=student,
                school=requested_school,
                relationship=serializer.validated_data.get('relationship', ''),
            )
            if recorded_email:
                code = f'{secrets.randbelow(1_000_000):06d}'
                request_record.verification_code_hash = self._code_digest(request_record, code)
                request_record.expires_at = now + timedelta(minutes=10)
                request_record.save()
            else:
                # No verified delivery channel: keep pending for authorized school review.
                request_record.expires_at = now + timedelta(days=7)
                request_record.save()

        if recorded_email:
            try:
                sent = send_mail(
                    subject='Verify parent access to student records',
                    message=f'Your verification code is {code}. It expires in 10 minutes.',
                    from_email=settings.DEFAULT_FROM_EMAIL,
                    recipient_list=[recorded_email],
                    fail_silently=False,
                )
            except Exception:
                request_record.delete()
                return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)
            if sent != 1:
                request_record.delete()
                return Response({'detail': self.generic_detail}, status=status.HTTP_202_ACCEPTED)

        return Response({
            'detail': self.generic_detail,
            'request_id': str(request_record.pk),
        }, status=status.HTTP_202_ACCEPTED)

    @staticmethod
    def _code_digest(request_record, code):
        secret = getattr(settings, 'SECRET_KEY', '').encode('utf-8')
        value = f'{request_record.pk}:{request_record.parent_id}:{code}'.encode('utf-8')
        return hmac.new(secret, value, hashlib.sha256).hexdigest()


class ParentStudentLinkVerifyView(APIView):
    permission_classes = [IsParent]

    def post(self, request):
        serializer = ParentStudentLinkVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        now = timezone.now()
        with transaction.atomic():
            link_request = ParentStudentLinkRequest.objects.select_for_update().filter(
                pk=serializer.validated_data['request_id'], parent=request.user,
                status=ParentStudentLinkRequest.STATUS_PENDING,
            ).first()
            if not link_request or link_request.is_expired() or not link_request.verification_code_hash:
                return Response({'detail': 'We could not verify this request. Start a new request or contact the school.'}, status=400)
            if link_request.failed_attempts >= 5:
                link_request.delete()
                return Response({'detail': 'We could not verify this request. Start a new request or contact the school.'}, status=400)
            supplied = ParentStudentLinkView._code_digest(link_request, serializer.validated_data['verification_code'])
            if not hmac.compare_digest(supplied, link_request.verification_code_hash):
                link_request.failed_attempts += 1
                link_request.save(update_fields=['failed_attempts', 'updated_at'])
                return Response({'detail': 'We could not verify this request. Start a new request or contact the school.'}, status=400)
            ParentStudent.objects.update_or_create(
                parent=request.user,
                student=link_request.student,
                defaults={'relationship': link_request.relationship, 'is_verified': True},
            )
            link_request.delete()
        return Response({'detail': 'Child linked.'}, status=200)


class ParentStudentLinkApprovalView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        request_id = request.data.get('request_id')
        if not request_id:
            return Response({'detail': 'request_id is required.'}, status=400)
        if request.user.role not in ('principal', 'admin') or not request.user.school_id:
            return Response({'detail': 'Not authorized.'}, status=403)
        if request.user.role == 'principal' and not request.user.staff_profile_id:
            return Response({'detail': 'Not authorized.'}, status=403)
        if (
            request.user.role == 'principal'
            and request.user.staff_profile.school_id != request.user.school_id
        ):
            return Response({'detail': 'Not authorized.'}, status=403)

        with transaction.atomic():
            try:
                request_uuid = UUID(str(request_id))
            except (TypeError, ValueError, AttributeError):
                return Response({'detail': 'Request not found or not awaiting approval.'}, status=404)
            link_request = ParentStudentLinkRequest.objects.select_for_update().filter(
                pk=request_uuid, school_id=request.user.school_id,
                status=ParentStudentLinkRequest.STATUS_PENDING,
                verification_code_hash='',
            ).first()
            if not link_request or link_request.is_expired():
                return Response({'detail': 'Request not found or not awaiting approval.'}, status=404)
            link_request.status = ParentStudentLinkRequest.STATUS_APPROVED
            link_request.approved_by = request.user
            link_request.approved_at = timezone.now()
            link_request.save(update_fields=['status', 'approved_by', 'approved_at', 'updated_at'])
            ParentStudent.objects.update_or_create(
                parent=link_request.parent,
                student=link_request.student,
                defaults={'relationship': link_request.relationship, 'is_verified': True},
            )
            link_request.delete()
        return Response({'detail': 'Parent link approved.'}, status=200)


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