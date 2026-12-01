"""
Signal handlers that keep Property counter fields in sync with analytics events.

Uses F() expressions for atomic increments — safe under concurrent writes.
Wired from analytics/apps.py::AnalyticsConfig.ready().
"""

from django.db.models import F

from properties.models import Property

from .models import ViewModel, WhatsAppClick


def increment_view_count(sender, instance, created, **kwargs):
    if not created:
        return
    Property.objects.filter(pk=instance.property_id).update(
        view_count=F('view_count') + 1,
    )


def increment_whatsapp_click_count(sender, instance, created, **kwargs):
    if not created:
        return
    Property.objects.filter(pk=instance.property_id).update(
        whatsapp_click_count=F('whatsapp_click_count') + 1,
    )