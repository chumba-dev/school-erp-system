from django.db import transaction
from django.db.models import Q
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Notification
from .serializers import NotificationSerializer


def get_visible_notifications(user, request):
    school = getattr(request, 'school', None) or getattr(user, 'school', None)
    if school is None:
        return Notification.objects.none()

    if user.role == 'parent':
        audience = 'parents'
    elif user.role == 'teacher':
        audience = 'teachers'
    elif user.role == 'admin':
        audience = 'admins'
    elif user.student_profile_id:
        audience = 'students'
    else:
        audience = None

    queryset = Notification.objects.filter(school=school).filter(
        Q(user=user) | Q(user__isnull=True, audience='all')
    )
    if audience:
        queryset = queryset | Notification.objects.filter(
            school=school, user__isnull=True, audience=audience
        )
    return queryset.distinct()


class NotificationListCreateView(generics.ListCreateAPIView):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return get_visible_notifications(self.request.user, self.request).select_related(
            'school', 'user', 'created_by'
        )

    def create(self, request, *args, **kwargs):
        if request.user.role != 'admin' and not request.user.is_superuser:
            raise PermissionDenied('Only administrators can create notifications.')
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save()


class NotificationMarkReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        notification = self._get_visible_notification(request, pk)
        notification.read_by.add(request.user)
        return Response({'id': str(notification.pk), 'is_read': True})

    def _get_visible_notification(self, request, pk):
        school = getattr(request, 'school', None) or getattr(request.user, 'school', None)
        if school is None:
            raise PermissionDenied('No school is associated with this account.')

        try:
            return get_visible_notifications(request.user, request).get(pk=pk)
        except Notification.DoesNotExist:
            from rest_framework.exceptions import NotFound
            raise NotFound('Notification not found.')


class NotificationMarkAllReadView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        notifications = get_visible_notifications(request.user, request)
        with transaction.atomic():
            unread_ids = list(
                notifications.exclude(read_by=request.user).values_list('pk', flat=True)
            )
            if unread_ids:
                through_model = Notification.read_by.through
                through_model.objects.bulk_create(
                    [
                        through_model(notification_id=notification_id, user_id=request.user.pk)
                        for notification_id in unread_ids
                    ],
                    ignore_conflicts=True,
                )
        return Response({'marked_read': len(unread_ids)}, status=status.HTTP_200_OK)
