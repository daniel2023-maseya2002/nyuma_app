"""
Nyuma custom User model.

Roles:
    OWNER - property owner / manager. Requires JWT auth, approval, and not suspended.
    ADMIN - platform administrator. Full access.

Clients are NOT users; they browse anonymously.

Suspension is reversible and non-destructive: a suspended owner keeps all data
(properties, stats, commissions) but loses write access and cannot log in.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone

from .managers import UserManager


class User(AbstractUser):
    """Custom user model for Nyuma owners and admins."""

    class Role(models.TextChoices):
        OWNER = 'OWNER', 'Property Owner'
        ADMIN = 'ADMIN', 'Administrator'

    class ApprovalStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    # Identify users by email — username is auto-derived and optional
    email = models.EmailField('email address', unique=True)
    username = models.CharField(
        'username',
        max_length=150,
        unique=True,
        blank=True,
        help_text='Optional display handle. Auto-derived from email if blank.',
    )

    # Role and lifecycle
    role = models.CharField(
        max_length=10,
        choices=Role.choices,
        default=Role.OWNER,
        db_index=True,
    )
    approval_status = models.CharField(
        max_length=10,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
        help_text='Owners are APPROVED by an admin before their listings go live.',
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    # Suspension (non-destructive)
    is_suspended = models.BooleanField(default=False, db_index=True)
    suspension_reason = models.TextField(blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)

    # Contact
    phone = models.CharField(max_length=30, blank=True)
    whatsapp_number = models.CharField(
        max_length=30,
        blank=True,
        help_text='Full international format, e.g. +243900000000.',
    )

    # Locale
    class PreferredLanguage(models.TextChoices):
        FR = 'fr', 'French'
        EN = 'en', 'English'

    preferred_language = models.CharField(
        max_length=2,
        choices=PreferredLanguage.choices,
        default=PreferredLanguage.FR,
    )

    # Profile
    profile_picture = models.ImageField(
        upload_to='users/avatars/',
        blank=True,
        null=True,
    )
    bio = models.TextField(blank=True)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Use email as the login field
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []  # for createsuperuser (email is USERNAME_FIELD)

    objects = UserManager()

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['role', 'approval_status']),
            models.Index(fields=['is_suspended']),
        ]

    def __str__(self):
        return f'{self.email} ({self.role})'

    # ---------- Convenience helpers used by permission classes ----------

    @property
    def is_owner(self):
        return self.role == self.Role.OWNER

    @property
    def is_admin_role(self):
        return self.role == self.Role.ADMIN

    @property
    def can_manage_properties(self):
        """
        Can this user write to property-level endpoints?

        - Admins: yes, provided the account is active.
        - Owners: only if approved, not suspended, and active.
        """
        if not self.is_active:
            return False
        if self.is_admin_role:
            return True
        return (
            self.is_owner
            and self.approval_status == self.ApprovalStatus.APPROVED
            and not self.is_suspended
        )

    # ---------- Mutators ----------

    def approve(self):
        self.approval_status = self.ApprovalStatus.APPROVED
        self.approved_at = timezone.now()
        self.save(update_fields=['approval_status', 'approved_at'])

    def reject(self):
        self.approval_status = self.ApprovalStatus.REJECTED
        self.save(update_fields=['approval_status'])

    def suspend(self, reason=''):
        self.is_suspended = True
        self.suspension_reason = reason
        self.suspended_at = timezone.now()
        self.save(update_fields=['is_suspended', 'suspension_reason', 'suspended_at'])

    def reactivate(self):
        self.is_suspended = False
        self.suspension_reason = ''
        self.suspended_at = None
        self.save(update_fields=['is_suspended', 'suspension_reason', 'suspended_at'])

    # Auto-derive username from email if empty
    def save(self, *args, **kwargs):
        if not self.username:
            base = self.email.split('@')[0][:140] or 'user'
            candidate = base
            n = 1
            while User.objects.filter(username=candidate).exclude(pk=self.pk).exists():
                n += 1
                candidate = f'{base}{n}'[:150]
            self.username = candidate
        # Force admins to always be approved and active
        if self.role == self.Role.ADMIN:
            self.approval_status = self.ApprovalStatus.APPROVED
            self.is_active = True
        super().save(*args, **kwargs)