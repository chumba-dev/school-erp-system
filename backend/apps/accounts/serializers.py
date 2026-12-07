from django.db import transaction
from rest_framework import serializers
from django.contrib.auth import authenticate
from .models import User
from apps.core.models import Staff
from apps.schools.models import School

class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'first_name', 'last_name', 'role')

class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8)

    class Meta:
        model = User
        fields = ('username', 'email', 'password', 'first_name', 'last_name')

    def create(self, validated_data):
        return User.objects.create_user(role='parent', school=None, **validated_data)


class PrincipalOnboardingSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    school_name = serializers.CharField(max_length=200)
    school_code = serializers.CharField(max_length=20)
    school_email = serializers.EmailField()
    school_phone = serializers.CharField(max_length=15)
    address = serializers.CharField(required=False, allow_blank=True)
    subdomain = serializers.SlugField(max_length=50, required=False, allow_blank=True)

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is already in use.')
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already in use.')
        return value

    def validate_school_name(self, value):
        if School.objects.filter(name__iexact=value.strip()).exists():
            raise serializers.ValidationError('A school with this name already exists.')
        return value.strip()

    def validate_school_code(self, value):
        if School.objects.filter(code__iexact=value.strip()).exists():
            raise serializers.ValidationError('This school code is already in use.')
        return value.strip()

    @transaction.atomic
    def create(self, validated_data):
        school_fields = {
            'name': validated_data.pop('school_name'),
            'code': validated_data.pop('school_code'),
            'email': validated_data.pop('school_email'),
            'phone': validated_data.pop('school_phone'),
            'address': validated_data.pop('address', ''),
            'subdomain': validated_data.pop('subdomain', ''),
        }
        principal_fields = {key: validated_data[key] for key in (
            'username', 'email', 'password', 'first_name', 'last_name'
        )}
        principal = User.objects.create_user(
            **principal_fields, role='principal', school=None
        )
        staff = Staff.objects.create(
            school=None,
            tsc_number=f'PRINCIPAL-{principal.pk}',
            first_name=principal.first_name,
            last_name=principal.last_name,
            tenure_type='Permanent',
            status='Active',
            phone=school_fields['phone'],
        )
        school = School.objects.create(**school_fields, created_by=staff)
        staff.school = school
        staff.save(update_fields=['school'])
        principal.school = school
        principal.staff_profile = staff
        principal.save(update_fields=['school', 'staff_profile'])
        return principal


class StaffOnboardingSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=8)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    role = serializers.ChoiceField(choices=(('teacher', 'Teacher'), ('bursar', 'Bursar'), ('admin', 'Admin')))
    tsc_number = serializers.CharField(max_length=50)
    phone = serializers.CharField(max_length=15)
    tenure_type = serializers.ChoiceField(choices=Staff.TENURE_CHOICES, default='Permanent')

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('This username is already in use.')
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('This email is already in use.')
        return value

    def validate_tsc_number(self, value):
        if Staff.objects.filter(tsc_number=value).exists():
            raise serializers.ValidationError('This TSC number is already in use.')
        return value

    @transaction.atomic
    def create(self, validated_data):
        role = validated_data.pop('role')
        school = self.context['request'].user.school
        staff = Staff.objects.create(school=school, **{
            key: validated_data[key] for key in (
                'tsc_number', 'first_name', 'last_name', 'phone', 'tenure_type'
            )
        })
        user = User.objects.create_user(
            **{key: validated_data[key] for key in (
                'username', 'email', 'password', 'first_name', 'last_name'
            )},
            role=role, school=school, staff_profile=staff,
        )
        return user

class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField()

    def validate(self, data):
        user = authenticate(**data)
        if user and user.is_active:
            return user
        raise serializers.ValidationError("Invalid credentials")

class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()

class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField()
    uid = serializers.CharField()
    new_password = serializers.CharField()