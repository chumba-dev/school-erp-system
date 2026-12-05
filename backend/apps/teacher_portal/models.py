from django.db import models
from apps.common.models import BaseModel
from apps.schools.models import School
from apps.core.models import Student, Staff
from apps.academics.models import Class, Stream, Subject

class Attendance(BaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='attendances')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendances')
    class_obj = models.ForeignKey(Class, on_delete=models.CASCADE)
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, null=True, blank=True)
    date = models.DateField()
    status = models.CharField(max_length=20, choices=[('present', 'Present'), ('absent', 'Absent'), ('late', 'Late'), ('excused', 'Excused')])
    remarks = models.TextField(blank=True)
    recorded_by = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name='attendance_records')

    class Meta:
        unique_together = ('student', 'date', 'class_obj')
        ordering = ['-date']

    def __str__(self):
        return f"{self.student} - {self.date} - {self.status}"

class Assignment(BaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='assignments')
    title = models.CharField(max_length=200)
    description = models.TextField()
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    class_obj = models.ForeignKey(Class, on_delete=models.CASCADE)
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, null=True, blank=True)
    due_date = models.DateTimeField()
    max_score = models.DecimalField(max_digits=6, decimal_places=2)
    created_by = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name='assignments_created')
    file = models.FileField(upload_to='assignments/', null=True, blank=True)

    class Meta:
        ordering = ['-due_date']

    def __str__(self):
        return self.title

class AssignmentSubmission(BaseModel):
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='submissions')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='assignment_submissions')
    submitted_at = models.DateTimeField(auto_now_add=True)
    score = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    remarks = models.TextField(blank=True)
    file = models.FileField(upload_to='submissions/', null=True, blank=True)

    class Meta:
        unique_together = ('assignment', 'student')

class Material(BaseModel):
    school = models.ForeignKey(School, on_delete=models.CASCADE, related_name='materials')
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT)
    class_obj = models.ForeignKey(Class, on_delete=models.CASCADE)
    stream = models.ForeignKey(Stream, on_delete=models.CASCADE, null=True, blank=True)
    file = models.FileField(upload_to='materials/')
    created_by = models.ForeignKey(Staff, on_delete=models.PROTECT, related_name='materials_created')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title