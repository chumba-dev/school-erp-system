from django.db import transaction
from rest_framework import viewsets, permissions
from .models import School
from .serializers import SchoolSerializer
from apps.accounts.permissions import IsAdmin, IsPlatformAdmin
from rest_framework.permissions import IsAuthenticated
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework import status, serializers
import uuid
class SchoolViewSet(viewsets.ModelViewSet):
    queryset = School.objects.all()
    serializer_class = SchoolSerializer
    permission_classes = [IsAdmin]

    def perform_create(self, serializer):
        raise permissions.PermissionDenied('Use the platform-admin exceptional-create endpoint or principal onboarding.')

    @action(detail=False, methods=['post'], permission_classes=[IsPlatformAdmin], url_path='exceptional-create')
    @transaction.atomic
    def exceptional_create(self, request):
        data = request.data.copy()
        reason = data.pop('exception_reason', None)
        if not reason or not str(reason).strip():
            raise serializers.ValidationError({'exception_reason': 'This field is required.'})
        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        school = serializer.save(created_by=None, registration_creation_reason=str(reason).strip())
        return Response(
            {**SchoolSerializer(school).data, 'exception_reason': str(reason).strip()},
            status=status.HTTP_201_CREATED,
        )