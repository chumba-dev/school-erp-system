from rest_framework import serializers

from .models import Notification


class NotificationSerializer(serializers.ModelSerializer):
    school = serializers.PrimaryKeyRelatedField(queryset=Notification._meta.get_field('school').remote_field.model.objects.all(), required=False)
    is_read = serializers.SerializerMethodField()
    created_by = serializers.StringRelatedField(read_only=True)

    class Meta:
        model = Notification
        fields = [
            'id',
            'school',
            'title',
            'message',
            'audience',
            'user',
            'created_by',
            'created_at',
            'is_read',
        ]
        read_only_fields = ['id', 'created_by', 'created_at', 'is_read']

    def get_is_read(self, notification):
        request = self.context.get('request')
        return bool(request and request.user.is_authenticated and notification.read_by.filter(pk=request.user.pk).exists())

    def validate(self, attrs):
        request = self.context.get('request')
        school = attrs.get('school') or getattr(request, 'school', None) or getattr(request.user, 'school', None)
        recipient = attrs.get('user')

        if school is None:
            raise serializers.ValidationError({'school': 'A school is required.'})
        if recipient and recipient.school_id != school.id:
            raise serializers.ValidationError({'user': 'Recipient must belong to the same school.'})
        attrs['school'] = school
        return attrs

    def create(self, validated_data):
        request = self.context['request']
        validated_data['created_by'] = request.user
        return super().create(validated_data)
