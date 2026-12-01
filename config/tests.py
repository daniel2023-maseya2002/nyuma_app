"""Tests for platform-level admin endpoints."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from properties.commission_config import CommissionConfig
from properties.models import Category, Location, Property
from transactions.models import RentalTerms, Transaction
from users.models import User


def _make_admin(email='admin-dash@example.com'):
    return User.objects.create_superuser(email=email, password='Passw0rd!23')


def _make_owner(email='owner-dash@example.com', approved=True):
    u = User.objects.create_user(email=email, password='Passw0rd!23')
    if approved:
        u.approve()
    return u


def _auth(client, user):
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')


class AdminDashboardTests(APITestCase):
    def setUp(self):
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
        self.admin = _make_admin()
        self.owner = _make_owner()

    def test_anonymous_cannot_access(self):
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_cannot_access(self):
        _auth(self.client, self.owner)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_access_with_empty_state(self):
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['pending']['properties_awaiting_approval'], 0)
        self.assertEqual(resp.data['pending']['owners_awaiting_approval'], 0)

    def test_counts_pending_owner(self):
        _make_owner(email='pending@example.com', approved=False)
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.data['pending']['owners_awaiting_approval'], 1)

    def test_counts_pending_property(self):
        cat, _ = Category.objects.get_or_create(slug='apartment', defaults={'name': 'Apartment'})
        loc = Location.objects.create(country='DRC', city='Goma', neighborhood='Himbi')
        Property.objects.create(
            owner=self.owner, title='Pending Prop', description='Test',
            category=cat, transaction_type='RENT', price=Decimal('100.00'),
            location=loc,
        )
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.data['pending']['properties_awaiting_approval'], 1)

    def test_counts_overdue_commissions(self):
        cat, _ = Category.objects.get_or_create(slug='apartment', defaults={'name': 'Apartment'})
        loc = Location.objects.create(country='DRC', city='Goma', neighborhood='Himbi')
        prop = Property.objects.create(
            owner=self.owner, title='R', description='Test',
            category=cat, transaction_type='RENT', price=Decimal('100.00'),
            location=loc, standard_guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            nyuma_participates=True,
            nyuma_reduced_guarantee_amount=Decimal('320.00'),
        )
        prop.approve()
        txn = Transaction.objects.create(
            property_obj=prop, owner=self.owner,
            transaction_type=Transaction.TransactionType.RENT,
            client_name='X', client_phone='+243900000111',
        )
        RentalTerms.objects.create(
            transaction=txn, guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            nyuma_participates=True,
            reduced_guarantee_amount=Decimal('320.00'),
            first_month_rent_required=True,
            other_fees=Decimal('0.00'),
        )
        txn.confirm()
        txn.complete()
        comm = txn.commission_record
        comm.due_date = timezone.now().date() - timedelta(days=1)
        comm.save(update_fields=['due_date'])
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertEqual(resp.data['pending']['commissions_overdue'], 1)
        self.assertEqual(resp.data['money']['overdue_nyuma_revenue'], '70.00')

    def test_recent_includes_latest_items(self):
        cat, _ = Category.objects.get_or_create(slug='apartment', defaults={'name': 'Apartment'})
        loc = Location.objects.create(country='DRC', city='Goma', neighborhood='Himbi')
        Property.objects.create(
            owner=self.owner, title='Rec Prop', description='Test',
            category=cat, transaction_type='RENT', price=Decimal('100.00'),
            location=loc,
        )
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('platform-admin:dashboard'))
        self.assertGreater(len(resp.data['recent']), 0)
        types = [e['type'] for e in resp.data['recent']]
        self.assertIn('property', types)
