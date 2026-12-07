from django.db import models
from django.utils import timezone
from apps.common.models import BaseModel
from apps.accounts.models import User
from apps.core.models import Student
from apps.schools.models import School

class ParentStudent(BaseModel):
    parent = models.ForeignKey(User, on_delete=models.CASCADE, related_name='children')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='parents')
    is_primary = models.BooleanField(default=False)
    is_verified = models.BooleanField(default=False)
    relationship = models.CharField(max_length=50, blank=True)  # e.g., 'Father', 'Mother', 'Guardian'

    class Meta:
        unique_together = ('parent', 'student')

    def __str__(self):
        return f"{self.parent.username} - {self.student.admission_number}"


class ParentStudentLinkRequest(BaseModel):
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    parent = models.ForeignKey(User, on_delete=models.CASCADE, related_name='student_link_requests')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='parent_link_requests')
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='parent_link_requests')
    relationship = models.CharField(max_length=50, blank=True)
    verification_code_hash = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    approved_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name='approved_parent_link_requests'
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['parent', 'student', 'status'])]

    def is_expired(self):
        return not self.expires_at or timezone.now() >= self.expires_at