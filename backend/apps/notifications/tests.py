from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.schools.models import School
from datetime import date
from decimal import Decimal
from unittest.mock import patch

from apps.core.models import Department, Student, Staff
from apps.academics.models import Class, Stream, Subject, AcademicYear, Term
from apps.exams.models import Exam, ExamType
from apps.teacher_portal.models import Attendance, Assignment
from apps.notifications.triggers import (
    notify_payment_completed, notify_exam_published,
    notify_attendance_absent, notify_assignment_posted,
)
from apps.finance.models import Payment
from .models import Notification


User = get_user_model()


class NotificationAPITests(TestCase):
    def setUp(self):
        self.school = School.objects.create(
            name='Test School', code='TEST', subdomain='test-school', phone='', email='test@example.com'
        )
        self.admin = User.objects.create_user(
            username='admin', password='test-password', role='admin', school=self.school
        )
        self.parent = User.objects.create_user(
            username='parent', password='test-password', role='parent', school=self.school,
            email='parent@example.com',
        )
        self.client = APIClient()

    def _student(self, *, class_obj=None, stream=None):
        class_obj = class_obj or self.class_obj
        stream = stream or self.stream
        return Student.objects.create(
            admission_number=f'STU-{Student.objects.count() + 1}',
            first_name='Taylor', last_name='Student', parent_name='Parent',
            parent_phone='+254700000000', parent_email=self.parent.email,
            class_obj=class_obj, stream=stream, school=self.school,
        )

    def _academic_setup(self):
        department = Department.objects.create(name='Tests Department')
        self.class_obj = Class.objects.create(
            school=self.school, code='C1', name='Class 1', curriculum='CBC'
        )
        self.stream = Stream.objects.create(class_obj=self.class_obj, name='A', school=self.school)
        self.subject = Subject.objects.create(
            school=self.school, department=department, name='Mathematics'
        )
        self.academic_year = AcademicYear.objects.create(
            school=self.school, year=2026, start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        self.term = Term.objects.create(
            school=self.school, academic_year=self.academic_year, term_number=1,
            name='Term 1', start_date=date(2026, 1, 1), end_date=date(2026, 4, 30)
        )
        self.teacher = Staff.objects.create(
            school=self.school, tsc_number='TSC-1', first_name='Teacher', last_name='Test',
            tenure_type='Permanent', phone='+254711111111',
        )

    def test_admin_can_create_broadcast_notification(self):
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            '/api/v1/notifications/',
            {'title': 'Term starts', 'message': 'Term begins Monday', 'audience': 'parents'},
            format='json',
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(Notification.objects.get().created_by, self.admin)

    def test_non_admin_cannot_create_notification(self):
        self.client.force_authenticate(self.parent)
        response = self.client.post(
            '/api/v1/notifications/',
            {'title': 'Not allowed', 'message': 'Test', 'audience': 'all'},
            format='json',
        )
        self.assertEqual(response.status_code, 403)

    def test_parent_only_sees_matching_broadcast(self):
        matching = Notification.objects.create(
            school=self.school, title='For parents', message='Hello', audience='parents'
        )
        Notification.objects.create(
            school=self.school, title='For students', message='Hello', audience='students'
        )
        self.client.force_authenticate(self.parent)
        response = self.client.get('/api/v1/notifications/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item['id'] for item in response.data], [str(matching.pk)])

    def test_user_can_mark_visible_notification_read(self):
        notification = Notification.objects.create(
            school=self.school, title='For parents', message='Hello', audience='parents'
        )
        self.client.force_authenticate(self.parent)
        response = self.client.post(f'/api/v1/notifications/{notification.pk}/read/')
        self.assertEqual(response.status_code, 200)
        self.assertTrue(notification.read_by.filter(pk=self.parent.pk).exists())

    @patch('apps.notifications.delivery.send_mail')
    def test_completed_payment_creates_notification_and_sends_email(self, send_mail_mock):
        _dept = self._academic_setup()
        student = self._student()
        payment = Payment.objects.create(
            transaction_reference='PAY-TEST-1', student=student, amount=Decimal('125.00'),
            payment_method='cash', payment_channel='manual', status='completed',
            recorded_by=self.teacher, school=self.school,
        )
        with self.captureOnCommitCallbacks(execute=True):
            notify_payment_completed(payment, send_email=True)
        self.assertTrue(Notification.objects.filter(title='Payment received').exists())
        self.assertTrue(send_mail_mock.called)

    @patch('apps.notifications.delivery.send_mail')
    def test_absence_creates_notification_and_email(self, send_mail_mock):
        self._academic_setup()
        student = self._student()
        attendance = Attendance.objects.create(
            school=self.school, student=student, class_obj=self.class_obj,
            stream=self.stream, date=date(2026, 12, 5), status='absent',
            recorded_by=self.teacher,
        )
        with self.captureOnCommitCallbacks(execute=True):
            notification = notify_attendance_absent(attendance, send_email=True, send_sms=False)
        self.assertTrue(Notification.objects.filter(pk=notification.pk).exists())
        self.assertTrue(send_mail_mock.called)

    @patch('apps.notifications.delivery.send_mail')
    def test_exam_publication_notifies_class_parent(self, send_mail_mock):
        self._academic_setup()
        self._student()
        exam_type = ExamType.objects.create(school=self.school, name='Final')
        exam = Exam.objects.create(
            school=self.school, exam_type=exam_type, academic_year=self.academic_year,
            term=self.term, class_obj=self.class_obj, subject=self.subject,
            date=date(2026, 12, 10), max_marks=Decimal('100'), created_by=self.teacher,
            status='published',
        )
        with self.captureOnCommitCallbacks(execute=True):
            notify_exam_published(exam, send_email=True)
        self.assertTrue(Notification.objects.filter(title__startswith='Exam published:').exists())
        self.assertTrue(send_mail_mock.called)

    @patch('apps.notifications.delivery.send_mail')
    def test_assignment_creation_hook_notifies_class_parent(self, send_mail_mock):
        self._academic_setup()
        self._student()
        assignment = Assignment.objects.create(
            school=self.school, title='Practice', description='Complete exercises',
            subject=self.subject, class_obj=self.class_obj, stream=self.stream,
            due_date='2026-12-15T12:00:00Z', max_score=Decimal('20'),
            created_by=self.teacher,
        )
        with self.captureOnCommitCallbacks(execute=True):
            notify_assignment_posted(assignment, send_email=True)
        self.assertTrue(Notification.objects.filter(title='New assignment: Practice').exists())
        self.assertTrue(send_mail_mock.called)
