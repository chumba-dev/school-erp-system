"""Small event hooks used by feature modules to create school notifications."""
from django.db import transaction

from apps.accounts.models import User
from apps.core.models import Student

from .delivery import create_notification, _deliver_to_student_contacts


def _users_for_students(students, role, school):
    student_ids = students.values_list('pk', flat=True)
    if role == 'student':
        return User.objects.filter(school=school, student_profile_id__in=student_ids)
    # Parent accounts are linked through the child's parent email when present.
    parent_emails = students.exclude(parent_email='').values_list('parent_email', flat=True)
    return User.objects.filter(school=school, role='parent', email__in=parent_emails)


def _notify_student_group(*, students, school, title, message, send_email=False, send_sms=False):
    students = students.filter(school=school)
    recipient_users = _users_for_students(students, 'student', school)
    parent_users = _users_for_students(students, 'parent', school)

    for recipient in recipient_users.iterator():
        create_notification(
            title=title, message=message, school=school, recipient=recipient,
            send_email=send_email, send_sms=send_sms,
        )
    for recipient in parent_users.iterator():
        create_notification(
            title=title, message=message, school=school, recipient=recipient,
            send_email=send_email, send_sms=send_sms,
        )

    # Deliver directly to guardian contact fields for this class/stream. These
    # contacts may not have user accounts; do not create a school-wide broadcast.
    transaction.on_commit(lambda: _deliver_to_student_contacts(
        students=students, title=title, message=message,
        send_email=send_email, send_sms=send_sms,
    ))


def notify_payment_completed(payment, *, send_email=True, send_sms=False):
    """Notify the linked parent/student after a payment is completed."""
    if payment.status != 'completed':
        return None
    student = payment.student
    school = payment.school or getattr(student, 'school', None)
    if school is None:
        return None
    title = 'Payment received'
    message = f"Payment of {payment.amount} for {student.first_name} {student.last_name} was received. Reference: {payment.transaction_reference}."
    linked_student_user = User.objects.filter(
        school=school, student_profile=student
    ).first()
    linked_parent = User.objects.filter(
        school=school, role='parent', email=student.parent_email
    ).first() if student.parent_email else None

    def deliver():
        created = None
        for recipient in (linked_student_user, linked_parent):
            if recipient:
                created = create_notification(
                    title=title, message=message, school=school, recipient=recipient,
                    send_email=send_email, send_sms=send_sms,
                )
        if student.parent_phone or student.parent_email:
            create_notification(
                title=title, message=message, school=school, audience='parents',
                send_email=False, send_sms=False,
            )
            transaction.on_commit(lambda: _deliver_to_student_contacts(
                students=Student.objects.filter(pk=student.pk, school=school),
                title=title, message=message, send_email=send_email, send_sms=send_sms,
            ))
        elif created is None:
            create_notification(
                title=title, message=message, school=school, audience='parents',
                send_email=False, send_sms=False,
            )

    transaction.on_commit(deliver)
    return None


def notify_exam_published(exam, *, send_email=True, send_sms=False):
    """Notify students and parents in the exam's class when it is published."""
    students = Student.objects.filter(class_obj=exam.class_obj, school=exam.school)
    title = f'Exam published: {exam.exam_type.name}'
    message = f"{exam.subject.name} exam for {exam.class_obj} is scheduled for {exam.date}."
    transaction.on_commit(lambda: _notify_student_group(
        students=students, school=exam.school, title=title, message=message,
        send_email=send_email, send_sms=send_sms,
    ))


def notify_attendance_absent(attendance, *, send_email=True, send_sms=True):
    """Notify the parent contact and linked accounts for a recorded absence."""
    if attendance.status != 'absent':
        return None
    student = attendance.student
    school = attendance.school
    title = 'Absence recorded'
    message = f"{student.first_name} {student.last_name} was marked absent on {attendance.date}."
    linked_parent = User.objects.filter(
        school=school, role='parent', email=student.parent_email
    ).first() if student.parent_email else None
    if linked_parent:
        return create_notification(
            title=title, message=message, school=school, recipient=linked_parent,
            send_email=send_email, send_sms=send_sms,
        )
    notification = create_notification(
        title=title, message=message, school=school, audience='parents',
        send_email=False, send_sms=False,
    )
    transaction.on_commit(lambda: _deliver_to_student_contacts(
        students=Student.objects.filter(pk=student.pk, school=school),
        title=title, message=message, send_email=send_email, send_sms=send_sms,
    ))
    return notification


def notify_assignment_posted(assignment, *, send_email=True, send_sms=False):
    """Notify students and parents in the assignment's class/stream."""
    students = Student.objects.filter(
        class_obj=assignment.class_obj, school=assignment.school
    )
    if assignment.stream_id:
        students = students.filter(stream_id=assignment.stream_id)
    title = f'New assignment: {assignment.title}'
    message = f"A new assignment in {assignment.subject.name} is due {assignment.due_date}."
    transaction.on_commit(lambda: _notify_student_group(
        students=students, school=assignment.school, title=title, message=message,
        send_email=send_email, send_sms=send_sms,
    ))
