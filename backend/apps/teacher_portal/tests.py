from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.academics.models import Class, Stream, Subject
from apps.core.models import Department, Staff, Student
from apps.schools.models import School

from .models import Assignment, AssignmentSubmission


User = get_user_model()


class AssignmentSubmissionTeacherAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.school = School.objects.create(
            name='Submission Test School', code='SUB-1', subdomain='submission-test',
            phone='0700000000', email='submission@example.com',
        )
        self.other_school = School.objects.create(
            name='Other Submission School', code='SUB-2', subdomain='other-submission',
            phone='0700000001', email='other-submission@example.com',
        )
        self.teacher_staff = self._staff(self.school, 'TSC-SUB-1')
        self.teacher = User.objects.create_user(
            username='submission-teacher', password='test-password', role='teacher',
            school=self.school, staff_profile=self.teacher_staff,
        )
        other_staff = self._staff(self.school, 'TSC-SUB-2')
        foreign_staff = self._staff(self.other_school, 'TSC-SUB-3')
        self.other_teacher_assignment = self._assignment(self.school, other_staff, 'OTHER')
        self.foreign_assignment = self._assignment(self.other_school, foreign_staff, 'FOREIGN')
        own_assignment = self._assignment(self.school, self.teacher_staff, 'OWN')

        self.own_submission = self._submission(own_assignment, self.school, 'OWN-STU')
        self.other_teacher_submission = self._submission(
            self.other_teacher_assignment, self.school, 'OTHER-STU'
        )
        self.foreign_submission = self._submission(
            self.foreign_assignment, self.other_school, 'FOREIGN-STU'
        )
        self.client.force_authenticate(self.teacher)

    def _staff(self, school, tsc_number):
        return Staff.objects.create(
            school=school, tsc_number=tsc_number, first_name='Test', last_name='Teacher',
            tenure_type='Permanent', phone='0700000000',
        )

    def _assignment(self, school, staff, suffix):
        department = Department.objects.create(name=f'Department {suffix}')
        class_obj = Class.objects.create(
            school=school, code=f'C{suffix}', name=f'Class {suffix}', curriculum='CBC',
        )
        subject = Subject.objects.create(
            school=school, department=department, name=f'Subject {suffix}',
        )
        return Assignment.objects.create(
            school=school, title=f'Assignment {suffix}', description='Test assignment',
            subject=subject, class_obj=class_obj, due_date='2026-12-31T12:00:00Z',
            max_score=100, created_by=staff,
        )

    def _submission(self, assignment, school, suffix):
        class_obj = assignment.class_obj
        stream = Stream.objects.create(
            school=school, class_obj=class_obj, name=f'Stream {suffix}',
        )
        student = Student.objects.create(
            admission_number=f'ADM-{suffix}', first_name='Test', last_name='Student',
            parent_name='Parent', parent_phone='0700000000', class_obj=class_obj,
            stream=stream, school=school,
        )
        return AssignmentSubmission.objects.create(assignment=assignment, student=student)

    def test_list_only_returns_submissions_for_teacher_assignments(self):
        response = self.client.get('/api/v1/teacher/submissions/')

        self.assertEqual(response.status_code, 200)
        returned_ids = {item['id'] for item in response.data}
        self.assertEqual(returned_ids, {str(self.own_submission.pk)})

    def test_teacher_cannot_retrieve_submission_for_another_assignment(self):
        response = self.client.get(
            f'/api/v1/teacher/submissions/{self.other_teacher_submission.pk}/'
        )

        self.assertEqual(response.status_code, 404)

    def test_teacher_cannot_retrieve_submission_from_another_school(self):
        response = self.client.get(
            f'/api/v1/teacher/submissions/{self.foreign_submission.pk}/'
        )

        self.assertEqual(response.status_code, 404)
