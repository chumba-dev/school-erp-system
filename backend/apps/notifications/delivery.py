"""Shared creation and optional email/SMS delivery for notifications.

Email uses Django's configured EMAIL_BACKEND. SMS is an extension point until
an SMS provider is configured; no provider credentials are required here.
"""
from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils.html import strip_tags

from apps.accounts.models import User
from .models import Notification


def _school_for(user, school):
    return school or getattr(user, 'school', None)


def _recipients(school, audience, recipient=None):
    if recipient is not None:
        return User.objects.filter(pk=recipient.pk, school=school)

    users = User.objects.filter(school=school)
    if audience == 'parents':
        return users.filter(role='parent')
    if audience == 'teachers':
        return users.filter(role='teacher')
    if audience == 'admins':
        return users.filter(role='admin')
    if audience == 'students':
        return User.objects.filter(school=school, student_profile__isnull=False)
    if audience == 'all':
        return users
    return users.none()


def _dispatch(*, title, message, email_targets=(), phone_numbers=(), send_email=False, send_sms=False):
    email_targets = list(set(email_targets)) if send_email else []
    phone_numbers = list(set(phone_numbers)) if send_sms else []
    if email_targets:
        transaction.on_commit(lambda: send_mail(
            subject=title,
            message=strip_tags(message),
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', None),
            recipient_list=email_targets,
            html_message=message,
            fail_silently=True,
        ))
    if phone_numbers and getattr(settings, 'SMS_BACKEND', None):
        from django.utils.module_loading import import_string
        sms_backend_path = settings.SMS_BACKEND

        def send_sms_message():
            sms_backend = import_string(sms_backend_path)()
            sms_backend.send(phone_numbers, message)

        transaction.on_commit(send_sms_message)


def _deliver_to_student_contacts(*, students, title, message, send_email=False, send_sms=False):
    """Send to guardian contact fields for only the supplied students."""
    email_targets = students.exclude(parent_email='').values_list('parent_email', flat=True)
    phone_numbers = students.exclude(parent_phone='').values_list('parent_phone', flat=True)
    _dispatch(
        title=title, message=message, email_targets=email_targets,
        phone_numbers=phone_numbers, send_email=send_email, send_sms=send_sms,
    )


def create_notification(*, title, message, school=None, audience='all', recipient=None,
                        created_by=None, send_email=False, send_sms=False):
    """Create an in-app notification and optionally send email/SMS.

    SMS is skipped until an SMS backend is configured. Email is sent only when
    requested and matching account or guardian contact addresses are available.
    """
    school = _school_for(recipient or created_by, school)
    if school is None:
        raise ValueError('A school is required to create a notification.')
    if recipient is not None and recipient.school_id != school.pk:
        raise ValueError('Notification recipient must belong to the same school.')

    notification = Notification.objects.create(
        school=school,
        title=title,
        message=message,
        audience=audience,
        user=recipient,
        created_by=created_by,
    )

    recipients = _recipients(school, audience, recipient)
    student_contacts = None
    if recipient is not None and recipient.role == 'parent':
        from apps.core.models import Student
        student_contacts = Student.objects.filter(school=school, parent_email=recipient.email)
    elif recipient is not None and recipient.student_profile_id:
        from apps.core.models import Student
        student_contacts = Student.objects.filter(pk=recipient.student_profile_id, school=school)
    elif audience == 'students':
        from apps.core.models import Student
        student_contacts = Student.objects.filter(
            school=school, pk__in=recipients.values_list('student_profile_id', flat=True)
        )
    elif audience == 'parents':
        from apps.core.models import Student
        student_contacts = Student.objects.filter(
            school=school,
            parent_email__in=recipients.exclude(email='').values_list('email', flat=True),
        )
    elif audience == 'all':
        from apps.core.models import Student
        student_contacts = Student.objects.filter(school=school)

    email_targets = list(recipients.exclude(email='').values_list('email', flat=True)) if send_email else []
    phone_numbers = []
    if send_sms:
        staff_contacts = recipients.exclude(staff_profile__isnull=True).exclude(staff_profile__phone='')
        phone_numbers = list(staff_contacts.values_list('staff_profile__phone', flat=True))
    if student_contacts is not None:
        if send_email:
            email_targets.extend(student_contacts.exclude(parent_email='').values_list('parent_email', flat=True))
        if send_sms:
            phone_numbers.extend(student_contacts.exclude(parent_phone='').values_list('parent_phone', flat=True))

    _dispatch(
        title=title, message=message, email_targets=email_targets,
        phone_numbers=phone_numbers, send_email=send_email, send_sms=send_sms,
    )
    return notification
