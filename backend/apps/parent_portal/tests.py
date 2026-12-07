from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from django.core import mail

from apps.schools.models import School
from apps.core.models import Student, Staff
from apps.academics.models import Class, Stream
from .models import ParentStudent, ParentStudentLinkRequest


User = get_user_model()


class ParentStudentLinkFlowTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.school = School.objects.get_or_create(
            code='LINK-SCH-1',
            defaults={
                'name': 'Link Test School',
                'subdomain': 'linktest',
                'phone': '0700000000',
                'email': 'linkschool@example.com',
            }
        )[0]
        self.other_school = School.objects.get_or_create(
            code='LINK-SCH-2',
            defaults={
                'name': 'Other Link School',
                'subdomain': 'otherlink',
                'phone': '0700000001',
                'email': 'otherlinkschool@example.com',
            }
        )[0]
        self.class_obj = Class.objects.create(
            school=self.school, code='C1', name='Class 1', curriculum='CBC'
        )
        self.stream = Stream.objects.create(
            school=self.school, class_obj=self.class_obj, name='Stream A'
        )
        self.student_with_email = Student.objects.create(
            admission_number='ADM-001',
            first_name='Alice',
            last_name='Smith',
            parent_name='Parent Smith',
            parent_email='alice.parent@example.com',
            parent_phone='0711111111',
            school=self.school,
            class_obj=self.class_obj,
            stream=self.stream,
        )
        self.student_without_email = Student.objects.create(
            admission_number='ADM-002',
            first_name='Bob',
            last_name='Jones',
            parent_name='Parent Jones',
            parent_email='',
            parent_phone='0722222222',
            school=self.school,
            class_obj=self.class_obj,
            stream=self.stream,
        )

        self.parent_user = User.objects.create_user(
            username='parent-test', password='password123', role='parent'
        )
        self.principal_staff = Staff.objects.create(
            school=self.school, tsc_number='TSC-P-1', first_name='Principal',
            last_name='User', tenure_type='Permanent', phone='0733333333'
        )
        self.principal_user = User.objects.create_user(
            username='principal-test', password='password123', role='principal',
            school=self.school, staff_profile=self.principal_staff
        )
        self.admin_user = User.objects.create_user(
            username='admin-test', password='password123', role='admin',
            school=self.school
        )

    def test_link_request_with_email_sends_otp(self):
        self.client.force_authenticate(self.parent_user)
        response = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.school.pk),
            'admission_number': 'ADM-001',
            'first_name': 'Alice',
            'last_name': 'Smith',
            'relationship': 'Mother',
        }, format='json')

        self.assertEqual(response.status_code, 202)
        self.assertIn('request_id', response.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('alice.parent@example.com', mail.outbox[0].to)

        link_request = ParentStudentLinkRequest.objects.get(pk=response.data['request_id'])
        self.assertEqual(link_request.status, ParentStudentLinkRequest.STATUS_PENDING)
        self.assertTrue(link_request.verification_code_hash)

        # Unverified link should not exist yet
        self.assertFalse(
            ParentStudent.objects.filter(parent=self.parent_user, student=self.student_with_email, is_verified=True).exists()
        )

    def test_link_request_without_email_creates_pending_school_approval(self):
        self.client.force_authenticate(self.parent_user)
        response = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.school.pk),
            'admission_number': 'ADM-002',
            'first_name': 'Bob',
            'last_name': 'Jones',
            'relationship': 'Father',
        }, format='json')

        self.assertEqual(response.status_code, 202)
        self.assertEqual(len(mail.outbox), 0)

        link_request = ParentStudentLinkRequest.objects.get(pk=response.data['request_id'])
        self.assertEqual(link_request.verification_code_hash, '')

    def test_verify_otp_creates_verified_link(self):
        self.client.force_authenticate(self.parent_user)
        res = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.school.pk),
            'admission_number': 'ADM-001',
            'first_name': 'Alice',
            'last_name': 'Smith',
        }, format='json')
        request_id = res.data['request_id']

        # Extract code from mail body
        message_body = mail.outbox[0].body
        code = ''.join([c for c in message_body if c.isdigit()][:6])

        verify_res = self.client.post('/api/v1/parent/link-child/verify/', {
            'request_id': request_id,
            'verification_code': code,
        }, format='json')

        self.assertEqual(verify_res.status_code, 200)
        self.assertTrue(
            ParentStudent.objects.filter(
                parent=self.parent_user, student=self.student_with_email, is_verified=True
            ).exists()
        )
        self.assertFalse(ParentStudentLinkRequest.objects.filter(pk=request_id).exists())

    def test_wrong_otp_does_not_create_verified_link(self):
        self.client.force_authenticate(self.parent_user)
        response = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.school.pk),
            'admission_number': 'ADM-001',
            'first_name': 'Alice',
            'last_name': 'Smith',
        }, format='json')
        request_id = response.data['request_id']

        verify_response = self.client.post('/api/v1/parent/link-child/verify/', {
            'request_id': request_id,
            'verification_code': '000000',
        }, format='json')

        self.assertEqual(verify_response.status_code, 400)
        self.assertFalse(ParentStudent.objects.filter(
            parent=self.parent_user, student=self.student_with_email, is_verified=True
        ).exists())
        self.assertEqual(
            ParentStudentLinkRequest.objects.get(pk=request_id).failed_attempts, 1
        )

    def test_school_mismatch_does_not_create_link_request(self):
        self.client.force_authenticate(self.parent_user)
        response = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.other_school.pk),
            'admission_number': 'ADM-001',
            'first_name': 'Alice',
            'last_name': 'Smith',
        }, format='json')

        # Student lookup is school-scoped; mismatched school is accepted generically.
        self.assertEqual(response.status_code, 202)
        self.assertFalse(ParentStudentLinkRequest.objects.exists())
        self.assertFalse(ParentStudent.objects.filter(parent=self.parent_user).exists())

    def test_school_approval_creates_verified_link(self):
        self.client.force_authenticate(self.parent_user)
        res = self.client.post('/api/v1/parent/link-child/', {
            'school_id': str(self.school.pk),
            'admission_number': 'ADM-002',
            'first_name': 'Bob',
            'last_name': 'Jones',
        }, format='json')
        request_id = res.data['request_id']

        # Principal approves
        self.client.force_authenticate(self.principal_user)
        approve_res = self.client.post('/api/v1/parent/link-child/approve/', {
            'request_id': request_id,
        }, format='json')

        self.assertEqual(approve_res.status_code, 200)
        self.assertTrue(
            ParentStudent.objects.filter(
                parent=self.parent_user, student=self.student_without_email, is_verified=True
            ).exists()
        )
        self.assertFalse(ParentStudentLinkRequest.objects.filter(pk=request_id).exists())
