"""
URL routing for the analytics app.

Mounted under /api/analytics/ in config/urls.py.
"""

from django.urls import path

from .views import (
    AdminAnalyticsSummaryView,
    MyEngagementSummaryView,
    TrackViewView,
    TrackWhatsAppClickView,
)

app_name = 'analytics'

urlpatterns = [
    path('track-view/', TrackViewView.as_view(), name='track-view'),
    path('track-whatsapp-click/', TrackWhatsAppClickView.as_view(), name='track-whatsapp-click'),
    path('my/summary/', MyEngagementSummaryView.as_view(), name='my-summary'),
    path('admin/summary/', AdminAnalyticsSummaryView.as_view(), name='admin-summary'),
]