"""
Tests for the analytics app.

Run with: python manage.py test analytics -v 2
"""

from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from properties.commission_config import CommissionConfig
from properties.models import Category, Location, Property
from users.models import User

from .models import ViewModel, WhatsAppClick


def _make_owner(email=None, approved=True):
    if email is None:
        email = f'owner-{uuid4().hex[:8]}@example.com'
    user = User.objects.create_user(email=email, password='Passw0rd!23')
    if approved:
        user.approve()
    return user


def _make_admin(email=None):
    if email is None:
        email = f'admin-{uuid4().hex[:8]}@example.com'
    return User.objects.create_superuser(email=email, password='Passw0rd!23')


def _make_category():
    cat, _ = Category.objects.get_or_create(
        slug='apartment', defaults={'name': 'Apartment'},
    )
    return cat


def _make_location(city='Goma'):
    return Location.objects.create(country='DRC', city=city, neighborhood='Himbi')


def _make_property(owner=None, city='Goma'):
    owner = owner or _make_owner()
    p = Property.objects.create(
        owner=owner,
        title=f'Test Prop {uuid4().hex[:6]}',
        description='Test.',
        category=_make_category(),
        transaction_type=Property.TransactionType.RENT,
        price=Decimal('100.00'),
        currency='USD',
        location=_make_location(city=city),
    )
    p.approve()
    return p


def _auth(client, user):
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
    return client


# ===========================================================================
# Signal-based counter tests
# ===========================================================================

class SignalCounterTests(TestCase):
    def test_view_creation_increments_property_counter(self):
        prop = _make_property()
        self.assertEqual(prop.view_count, 0)
        ViewModel.objects.create(property=prop)
        prop.refresh_from_db()
        self.assertEqual(prop.view_count, 1)

    def test_multiple_views_increment(self):
        prop = _make_property()
        for _ in range(5):
            ViewModel.objects.create(property=prop)
        prop.refresh_from_db()
        self.assertEqual(prop.view_count, 5)

    def test_whatsapp_click_increments_counter(self):
        prop = _make_property()
        WhatsAppClick.objects.create(property=prop)
        prop.refresh_from_db()
        self.assertEqual(prop.whatsapp_click_count, 1)

    def test_update_does_not_increment(self):
        """post_save fires on update too; signal must ignore created=False."""
        prop = _make_property()
        vm = ViewModel.objects.create(property=prop)
        prop.refresh_from_db()
        self.assertEqual(prop.view_count, 1)
        # Save the ViewModel without changing it
        vm.save()
        prop.refresh_from_db()
        self.assertEqual(prop.view_count, 1)


# ===========================================================================
# Public tracking endpoints
# ===========================================================================

class TrackViewApiTests(APITestCase):
    def setUp(self):
        self.prop = _make_property()

    def test_anonymous_can_track_view(self):
        url = reverse('analytics:track-view')
        resp = self.client.post(url, {'property': self.prop.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.view_count, 1)
        self.assertEqual(ViewModel.objects.count(), 1)

    def test_tracking_records_ip_and_ua(self):
        url = reverse('analytics:track-view')
        self.client.post(
            url,
            {'property': self.prop.pk},
            format='json',
            HTTP_USER_AGENT='Mozilla/5.0 Test',
        )
        vm = ViewModel.objects.first()
        self.assertEqual(vm.user_agent, 'Mozilla/5.0 Test')
        self.assertIsNotNone(vm.ip_address)

    def test_authenticated_viewer_is_recorded(self):
        owner = _make_owner()
        _auth(self.client, owner)
        url = reverse('analytics:track-view')
        self.client.post(url, {'property': self.prop.pk}, format='json')
        vm = ViewModel.objects.first()
        self.assertEqual(vm.viewer_id, owner.id)

    def test_404_for_unknown_property(self):
        url = reverse('analytics:track-view')
        resp = self.client.post(url, {'property': 999999}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_400_for_missing_property(self):
        url = reverse('analytics:track-view')
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)


class TrackWhatsAppClickApiTests(APITestCase):
    def setUp(self):
        self.prop = _make_property()

    def test_anonymous_can_track_click(self):
        url = reverse('analytics:track-whatsapp-click')
        resp = self.client.post(url, {'property': self.prop.pk}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)
        self.prop.refresh_from_db()
        self.assertEqual(self.prop.whatsapp_click_count, 1)

    def test_404_for_unknown_property(self):
        url = reverse('analytics:track-whatsapp-click')
        resp = self.client.post(url, {'property': 999999}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


# ===========================================================================
# Owner summary
# ===========================================================================

class MyEngagementSummaryTests(APITestCase):
    def setUp(self):
        self.owner = _make_owner()
        self.other_owner = _make_owner()
        self.prop_a = _make_property(owner=self.owner)
        self.prop_b = _make_property(owner=self.owner)
        self.other_prop = _make_property(owner=self.other_owner)

    def test_requires_auth(self):
        url = reverse('analytics:my-summary')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_returns_own_properties_with_counts(self):
        ViewModel.objects.create(property=self.prop_a)
        ViewModel.objects.create(property=self.prop_a)
        WhatsAppClick.objects.create(property=self.prop_a)
        ViewModel.objects.create(property=self.other_prop)  # shouldn't appear

        _auth(self.client, self.owner)
        url = reverse('analytics:my-summary')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        rows = {r['property_id']: r for r in resp.data}
        self.assertIn(self.prop_a.pk, rows)
        self.assertIn(self.prop_b.pk, rows)
        self.assertNotIn(self.other_prop.pk, rows)
        self.assertEqual(rows[self.prop_a.pk]['view_count'], 2)
        self.assertEqual(rows[self.prop_a.pk]['whatsapp_click_count'], 1)
        self.assertEqual(rows[self.prop_b.pk]['view_count'], 0)

    def test_sorted_by_views_desc(self):
        for _ in range(3):
            ViewModel.objects.create(property=self.prop_b)
        ViewModel.objects.create(property=self.prop_a)

        _auth(self.client, self.owner)
        resp = self.client.get(reverse('analytics:my-summary'))
        self.assertEqual(resp.data[0]['property_id'], self.prop_b.pk)


# ===========================================================================
# Admin summary
# ===========================================================================

class AdminAnalyticsSummaryTests(APITestCase):
    def setUp(self):
        # Reset config to canonical so any commission created here is deterministic
        CommissionConfig.objects.update_or_create(
            pk=1,
            defaults={
                'commission_reference_months': 1,
                'client_savings_pct': Decimal('20.00'),
                'owner_incentive_pct': Decimal('10.00'),
                'nyuma_revenue_pct': Decimal('70.00'),
                'default_guarantee_months': 4,
                'grace_days': 30,
            },
        )
        self.owner = _make_owner()
        self.admin = _make_admin()
        self.prop = _make_property(owner=self.owner)
        ViewModel.objects.create(property=self.prop)
        WhatsAppClick.objects.create(property=self.prop)

    def test_requires_admin(self):
        _auth(self.client, self.owner)
        url = reverse('analytics:admin-summary')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_sees_totals(self):
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('analytics:admin-summary'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['totals']['total_views'], 1)
        self.assertEqual(resp.data['totals']['total_whatsapp_clicks'], 1)
        self.assertEqual(resp.data['totals']['total_properties'], 1)
        self.assertEqual(len(resp.data['top_properties_by_views']), 1)
        self.assertEqual(resp.data['top_properties_by_views'][0]['property_id'], self.prop.pk)

    def test_views_by_city(self):
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('analytics:admin-summary'))
        self.assertEqual(len(resp.data['views_by_city']), 1)
        self.assertEqual(resp.data['views_by_city'][0]['city'], 'Goma')
        self.assertEqual(resp.data['views_by_city'][0]['views'], 1)