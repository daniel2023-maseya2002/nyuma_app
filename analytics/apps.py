from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    name = 'analytics'
    default_auto_field = 'django.db.models.BigAutoField'

    def ready(self):
        from django.db.models.signals import post_save

        from .models import ViewModel, WhatsAppClick
        from .signals import increment_view_count, increment_whatsapp_click_count

        post_save.connect(
            increment_view_count,
            sender=ViewModel,
            dispatch_uid='analytics.increment_view_count',
        )
        post_save.connect(
            increment_whatsapp_click_count,
            sender=WhatsAppClick,
            dispatch_uid='analytics.increment_whatsapp_click_count',
        )