"""
Nyuma property models.

This module defines:
    - Category       : 8 property categories (Apartment, Villa, Land, ...)
    - Location       : country/city/neighborhood + coordinates + approximate flag
    - Amenity        : named amenities (Water, Electricity, ...) — M2M on Property
    - Property       : the central listing model
    - PropertyImage  : images attached to a property, with size/format validation

CRITICAL: Property carries THREE independent status fields:
    - approval_status   : admin moderation (PENDING / APPROVED / REJECTED)
    - availability_status: market state (AVAILABLE / RENTED / SOLD)
    - visibility_status : public visibility (ACTIVE / SUSPENDED / ARCHIVED)

A single property can be APPROVED + RENTED + SUSPENDED simultaneously
(e.g. an approved listing that was rented but hidden because the owner
hasn't paid their commission yet). Reactivating restores
visibility_status=SUSPENDED -> ACTIVE without touching availability_status.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from .validators import validate_image_file


# ---------------------------------------------------------------------------
# Category
# ---------------------------------------------------------------------------

class Category(models.Model):
    """
    Property category (Apartment, Villa, Land, ...).
    Stored as a row (not only TextChoices) so admins can rename labels,
    add translations, and later attach category-specific fields.
    """

    class Slug(models.TextChoices):
        APARTMENT = 'apartment', 'Apartment'
        HOUSE_VILLA = 'house-villa', 'House / Villa'
        LAND = 'land', 'Land'
        COMMERCIAL = 'commercial', 'Commercial Property'
        OFFICE = 'office', 'Office'
        SHOP = 'shop', 'Shop'
        WAREHOUSE = 'warehouse', 'Warehouse'
        OTHER = 'other', 'Other'

    slug = models.SlugField(
        max_length=32,
        unique=True,
        choices=Slug.choices,
        help_text='Stable identifier. Do not change once set.',
    )
    name = models.CharField(max_length=64)
    description = models.TextField(blank=True)
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Category'
        verbose_name_plural = 'Categories'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------

class Location(models.Model):
    """
    A property location. Country/city/neighborhood are stored as indexed
    CharFields for fast filtering. Coordinates are optional; when the owner
    does not want to reveal the exact address, `is_approximate=True` and the
    coordinates mark the neighborhood center rather than the building.
    """

    country = models.CharField(max_length=64, db_index=True, default='DRC')
    city = models.CharField(max_length=64, db_index=True)
    neighborhood = models.CharField(max_length=128, db_index=True, blank=True)

    address_description = models.CharField(
        max_length=255,
        blank=True,
        help_text='Free-form description shown to clients. Avoid private details.',
    )

    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text='Decimal degrees. Range: -90.000000 to 90.000000.',
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        null=True,
        blank=True,
        help_text='Decimal degrees. Range: -180.000000 to 180.000000.',
    )

    is_approximate = models.BooleanField(
        default=False,
        help_text='When true, coordinates represent the neighborhood, not the exact building.',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Location'
        verbose_name_plural = 'Locations'
        ordering = ['country', 'city', 'neighborhood']
        indexes = [
            models.Index(fields=['country', 'city']),
            models.Index(fields=['city', 'neighborhood']),
        ]

    def __str__(self):
        parts = [self.city]
        if self.neighborhood:
            parts.append(self.neighborhood)
        return f'{", ".join(parts)} ({self.country})'

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.latitude is not None and not (Decimal('-90') <= self.latitude <= Decimal('90')):
            raise ValidationError({'latitude': 'Latitude must be between -90 and 90.'})
        if self.longitude is not None and not (Decimal('-180') <= self.longitude <= Decimal('180')):
            raise ValidationError({'longitude': 'Longitude must be between -180 and 180.'})
        if (self.latitude is None) != (self.longitude is None):
            raise ValidationError(
                'Latitude and longitude must be provided together, or both left empty.'
            )


# ---------------------------------------------------------------------------
# Amenity
# ---------------------------------------------------------------------------

class Amenity(models.Model):
    """Named amenity (Water, Electricity, Parking, Furnished, ...)."""

    name = models.CharField(max_length=64, unique=True)
    slug = models.SlugField(max_length=64, unique=True, blank=True)
    icon = models.CharField(
        max_length=32,
        blank=True,
        help_text='Optional icon key used by the frontend (e.g. "water-drop").',
    )
    display_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Amenity'
        verbose_name_plural = 'Amenities'
        ordering = ['display_order', 'name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)[:64]
        super().save(*args, **kwargs)


# ---------------------------------------------------------------------------
# Property
# ---------------------------------------------------------------------------

class Property(models.Model):

    class TransactionType(models.TextChoices):
        RENT = 'RENT', 'For Rent'
        SALE = 'SALE', 'For Sale'

    class Currency(models.TextChoices):
        USD = 'USD', 'US Dollar'
        CDF = 'CDF', 'Congolese Franc'
        EUR = 'EUR', 'Euro'

    class ApprovalStatus(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = 'AVAILABLE', 'Available'
        RENTED = 'RENTED', 'Rented'
        SOLD = 'SOLD', 'Sold'

    class VisibilityStatus(models.TextChoices):
        ACTIVE = 'ACTIVE', 'Active'
        SUSPENDED = 'SUSPENDED', 'Suspended'
        ARCHIVED = 'ARCHIVED', 'Archived'

    # Ownership
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,   # never delete users who own listings
        related_name='properties',
    )

    # Core info
    title = models.CharField(max_length=160)
    description = models.TextField()
    reference = models.CharField(
        max_length=24,
        unique=True,
        blank=True,
        help_text='Auto-generated stable reference like RE-1025.',
    )

    category = models.ForeignKey(
        Category,
        on_delete=models.PROTECT,
        related_name='properties',
    )
    transaction_type = models.CharField(
        max_length=8,
        choices=TransactionType.choices,
        db_index=True,
    )

    # Pricing
    price = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        validators=[MinValueValidator(Decimal('0.01'))],
    )
    currency = models.CharField(
        max_length=3,
        choices=Currency.choices,
        default=Currency.USD,
    )

    # Characteristics
    bedrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    bathrooms = models.PositiveSmallIntegerField(null=True, blank=True)
    surface_area = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Square meters.',
    )
    has_parking = models.BooleanField(default=False)
    has_water = models.BooleanField(default=False)
    has_electricity = models.BooleanField(default=False)
    is_furnished = models.BooleanField(default=False)

    amenities = models.ManyToManyField(
        Amenity,
        related_name='properties',
        blank=True,
    )

    # Location
    location = models.OneToOneField(
        Location,
        on_delete=models.PROTECT,
        related_name='property',
    )

    # Contact override — falls back to owner.whatsapp_number if blank
    owner_whatsapp_override = models.CharField(
        max_length=30,
        blank=True,
        help_text='If set, overrides the owner profile WhatsApp number for this listing.',
    )

    # --- Rental guarantee stubs (filled in by Step 5) ---------------------
    standard_guarantee_months = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        help_text='Number of months required as a guarantee (rental only).',
    )
    standard_guarantee_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Total guarantee amount, typically months × monthly rent.',
    )
    nyuma_participates = models.BooleanField(
        default=False,
        help_text='Owner accepts Nyuma reduced guarantee + commission-sharing model.',
    )
    nyuma_reduced_guarantee_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text='Reduced guarantee amount accepted under Nyuma savings program.',
    )
    first_month_rent_required = models.BooleanField(
        default=True,
        help_text='Whether the first month rent is payable in addition to the guarantee.',
    )
    other_mandatory_fees = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=Decimal('0.00'),
        help_text='Other mandatory fees disclosed up front.',
    )

    # --- Three independent statuses (per requirements §5) -----------------

    approval_status = models.CharField(
        max_length=10,
        choices=ApprovalStatus.choices,
        default=ApprovalStatus.PENDING,
        db_index=True,
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)

    availability_status = models.CharField(
        max_length=10,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.AVAILABLE,
        db_index=True,
    )
    rented_or_sold_at = models.DateTimeField(null=True, blank=True)

    visibility_status = models.CharField(
        max_length=10,
        choices=VisibilityStatus.choices,
        default=VisibilityStatus.ACTIVE,
        db_index=True,
    )
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspension_reason = models.TextField(blank=True)

    # --- Counters (denormalized; updated by Step 8) -----------------------

    view_count = models.PositiveIntegerField(default=0, db_index=True)
    whatsapp_click_count = models.PositiveIntegerField(default=0, db_index=True)

    # --- Timestamps -------------------------------------------------------

    published_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text='Set when approval_status becomes APPROVED.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Property'
        verbose_name_plural = 'Properties'
        ordering = ['-published_at', '-created_at']
        indexes = [
            models.Index(fields=['approval_status', 'visibility_status', 'availability_status']),
            models.Index(fields=['transaction_type', 'price']),
            models.Index(fields=['category']),
            models.Index(fields=['-published_at']),
        ]

    def __str__(self):
        return f'{self.reference or self.pk} — {self.title}'

    # ---------- Generation ----------

    def save(self, *args, **kwargs):
        # Auto-generate reference on first save
        if not self.reference:
            self.reference = self._generate_reference()
        # Auto-set published_at when approved and not already set
        if (
            self.approval_status == self.ApprovalStatus.APPROVED
            and self.published_at is None
        ):
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def _generate_reference(self):
        """
        Generate a unique reference like RE-1001.
        Uses the smallest available number >= 1001 so admins see predictable codes.
        """
        prefix = 'RE-'
        existing = Property.objects.filter(
            reference__startswith=prefix
        ).values_list('reference', flat=True)
        numbers = set()
        for ref in existing:
            try:
                numbers.add(int(ref[len(prefix):]))
            except (TypeError, ValueError):
                continue
        candidate = 1001
        while candidate in numbers:
            candidate += 1
        return f'{prefix}{candidate}'

    # ---------- Business helpers ----------

    @property
    def is_publicly_visible(self):
        """
        The single source of truth for "should this appear in public search?".
        Requires: approved, active, and available (not rented/sold).
        """
        return (
            self.approval_status == self.ApprovalStatus.APPROVED
            and self.visibility_status == self.VisibilityStatus.ACTIVE
            and self.availability_status == self.AvailabilityStatus.AVAILABLE
        )

    @property
    def effective_whatsapp_number(self):
        """Return the per-listing number if set, otherwise the owner's number."""
        return self.owner_whatsapp_override or self.owner.whatsapp_number

    # ---------- Status transitions ----------

    def approve(self):
        self.approval_status = self.ApprovalStatus.APPROVED
        self.approved_at = timezone.now()
        self.rejection_reason = ''
        if self.published_at is None:
            self.published_at = timezone.now()
        self.save(update_fields=[
            'approval_status', 'approved_at', 'rejection_reason', 'published_at',
        ])

    def reject(self, reason=''):
        self.approval_status = self.ApprovalStatus.REJECTED
        self.rejection_reason = reason
        self.save(update_fields=['approval_status', 'rejection_reason'])

    def suspend(self, reason=''):
        """Hide from public without touching availability or approval."""
        self.visibility_status = self.VisibilityStatus.SUSPENDED
        self.suspended_at = timezone.now()
        self.suspension_reason = reason
        self.save(update_fields=[
            'visibility_status', 'suspended_at', 'suspension_reason',
        ])

    def reactivate(self):
        """
        Restore to ACTIVE. Deliberately preserves approval_status and
        availability_status, so a property that was SUSPENDED while RENTED
        comes back as ACTIVE + RENTED (not AVAILABLE).
        """
        self.visibility_status = self.VisibilityStatus.ACTIVE
        self.suspended_at = None
        self.suspension_reason = ''
        self.save(update_fields=[
            'visibility_status', 'suspended_at', 'suspension_reason',
        ])

    def archive(self):
        self.visibility_status = self.VisibilityStatus.ARCHIVED
        self.save(update_fields=['visibility_status'])

    def mark_rented(self):
        if self.transaction_type != self.TransactionType.RENT:
            raise ValueError('Only rental properties can be marked as rented.')
        self.availability_status = self.AvailabilityStatus.RENTED
        self.rented_or_sold_at = timezone.now()
        self.save(update_fields=['availability_status', 'rented_or_sold_at'])

    def mark_sold(self):
        if self.transaction_type != self.TransactionType.SALE:
            raise ValueError('Only sale properties can be marked as sold.')
        self.availability_status = self.AvailabilityStatus.SOLD
        self.rented_or_sold_at = timezone.now()
        self.save(update_fields=['availability_status', 'rented_or_sold_at'])

    def mark_available(self):
        self.availability_status = self.AvailabilityStatus.AVAILABLE
        self.rented_or_sold_at = None
        self.save(update_fields=['availability_status', 'rented_or_sold_at'])


# ---------------------------------------------------------------------------
# PropertyImage
# ---------------------------------------------------------------------------

class PropertyImage(models.Model):
    """A single image attached to a property."""

    property = models.ForeignKey(
        Property,
        on_delete=models.CASCADE,
        related_name='images',
    )
    image = models.ImageField(
        upload_to='properties/images/%Y/%m/',
        validators=[validate_image_file],
    )
    caption = models.CharField(max_length=160, blank=True)
    is_cover = models.BooleanField(
        default=False,
        help_text='Exactly one cover image per property. Enforced on save.',
    )
    display_order = models.PositiveSmallIntegerField(default=0)

    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Property Image'
        verbose_name_plural = 'Property Images'
        ordering = ['-is_cover', 'display_order', 'uploaded_at']
        constraints = [
            # Only one cover image per property
            models.UniqueConstraint(
                fields=['property'],
                condition=models.Q(is_cover=True),
                name='unique_cover_image_per_property',
            ),
        ]

    def __str__(self):
        return f'{self.property_id} — image {self.pk}'

    def save(self, *args, **kwargs):
        # If this is the first image for the property, force it to be cover
        if not self.property.images.exclude(pk=self.pk).exists():
            self.is_cover = True
        # If we're setting this as cover, unset cover on other images
        if self.is_cover:
            PropertyImage.objects.filter(
                property=self.property, is_cover=True
            ).exclude(pk=self.pk).update(is_cover=False)
        super().save(*args, **kwargs)