"""
Serializers for the Nyuma users app.

Registration is OWNER-only — there is no client registration.
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    """Read-only representation of a user (owner profile or admin view)."""

    class Meta:
        model = User
        fields = [
            'id',
            'email',
            'username',
            'role',
            'approval_status',
            'approved_at',
            'is_suspended',
            'suspension_reason',
            'suspended_at',
            'phone',
            'whatsapp_number',
            'preferred_language',
            'profile_picture',
            'bio',
            'is_active',
            'date_joined',
            'created_at',
            'updated_at',
        ]
        read_only_fields = fields


class OwnerRegistrationSerializer(serializers.ModelSerializer):
    """Public owner registration endpoint."""

    password = serializers.CharField(
        write_only=True,
        required=True,
        validators=[validate_password],
        style={'input_type': 'password'},
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'},
    )

    class Meta:
        model = User
        fields = [
            'email',
            'password',
            'password_confirm',
            'phone',
            'whatsapp_number',
            'preferred_language',
            'bio',
        ]
        extra_kwargs = {
            'email': {'required': True},
        }

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return value.lower()

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError(
                {'password_confirm': 'Passwords do not match.'}
            )
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')
        user = User(
            role=User.Role.OWNER,
            approval_status=User.ApprovalStatus.PENDING,
            is_active=True,
            **validated_data,
        )
        user.set_password(password)
        user.save()
        return user


class LoginSerializer(TokenObtainPairSerializer):
    """
    Custom login serializer that rejects suspended accounts and
    adds role/approval info to the token payload + response body.
    """

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token['role'] = user.role
        token['email'] = user.email
        token['approval_status'] = user.approval_status
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user

        if user.is_suspended:
            raise serializers.ValidationError(
                {'detail': 'This account has been suspended. '
                           'Contact support for more information.'}
            )

        if user.is_owner and user.approval_status == User.ApprovalStatus.REJECTED:
            raise serializers.ValidationError(
                {'detail': 'This owner account was rejected.'}
            )

        data['user'] = UserSerializer(user).data
        return data


class ProfileUpdateSerializer(serializers.ModelSerializer):
    """Owner self-service profile update. Cannot change role or status."""

    class Meta:
        model = User
        fields = [
            'phone',
            'whatsapp_number',
            'preferred_language',
            'bio',
            'profile_picture',
        ]


class PasswordChangeSerializer(serializers.Serializer):
    """Authenticated password change. Requires current password."""

    current_password = serializers.CharField(write_only=True, style={'input_type': 'password'})
    new_password = serializers.CharField(
        write_only=True,
        validators=[validate_password],
        style={'input_type': 'password'},
    )
    new_password_confirm = serializers.CharField(
        write_only=True,
        style={'input_type': 'password'},
    )

    def validate_current_password(self, value):
        if not self.context['request'].user.check_password(value):
            raise serializers.ValidationError('Current password is incorrect.')
        return value

    def validate(self, attrs):
        if attrs['new_password'] != attrs['new_password_confirm']:
            raise serializers.ValidationError(
                {'new_password_confirm': 'New passwords do not match.'}
            )
        return attrs

    def save(self, **kwargs):
        user = self.context['request'].user
        user.set_password(self.validated_data['new_password'])
        user.save(update_fields=['password'])
        return user