from django.conf import settings
from django.db import models

from apps.common.models import BaseModel
from apps.schools.models import School


class Notification(BaseModel):
    AUDIENCE_CHOICES = [
        ('all', 'All'),
        ('students', 'Students'),
        ('parents', 'Parents'),
        ('teachers', 'Teachers'),
        ('admins', 'Admins'),
    ]

    school = models.ForeignKey(
        School,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    title = models.CharField(max_length=200)
    message = models.TextField()
    audience = models.CharField(
        max_length=20,
        choices=AUDIENCE_CHOICES,
        default='all',
    )
    # A null recipient means the notification is broadcast to its audience.
    # A non-null recipient means it is directed to one specific account.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
        null=True,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name='notifications_created',
        null=True,
        blank=True,
    )
    read_by = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        related_name='read_notifications',
        blank=True,
    )

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['school', 'audience', 'created_at'], name='notif_school_aud_created'),
            models.Index(fields=['school', 'user', 'created_at'], name='notif_school_user_created'),
        ]

    def __str__(self):
        return self.title
