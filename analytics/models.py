"""
Analytics models for Nyuma.

Tracks two engagement events that feed the owner and admin dashboards:
  - ViewModel      : someone opened a property detail page
  - WhatsAppClick  : someone clicked the WhatsApp contact button

Counters on Property (view_count, whatsapp_click_count) are updated
automatically via post_save signals declared in analytics/signals.py.
"""

from django.conf import settings
from django.db import models


class ViewModel(models.Model):
    """One row per property view event."""

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        related_name='views',
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='property_views',
        help_text='Set if an authenticated user viewed the property.',
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'Property View'
        verbose_name_plural = 'Property Views'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['property', '-created_at']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f'View of {self.property.reference} at {self.created_at:%Y-%m-%d %H:%M}'


class WhatsAppClick(models.Model):
    """One row per WhatsApp contact click."""

    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        related_name='whatsapp_clicks',
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = 'WhatsApp Click'
        verbose_name_plural = 'WhatsApp Clicks'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['property', '-created_at']),
            models.Index(fields=['-created_at']),
        ]

    def __str__(self):
        return f'WhatsApp click on {self.property.reference} at {self.created_at:%Y-%m-%d %H:%M}'