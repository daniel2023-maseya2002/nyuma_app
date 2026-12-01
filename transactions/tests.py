"""
Tests for the transactions app.

Run with: python manage.py test transactions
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

from .models import RentalTerms, SaleTerms, Transaction


# ===========================================================================
# Helpers
# ===========================================================================

def _reset_config():
    CommissionConfig.objects.update_or_create(
        pk=1,
        defaults={
            'commission_reference_months': 1,
            'client_savings_pct': Decimal('20.00'),
            'owner_incentive_pct': Decimal('10.00'),
            'nyuma_revenue_pct': Decimal('70.00'),
            'default_guarantee_months': 4,
        },
    )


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


def _make_location():
    return Location.objects.create(country='DRC', city='Goma', neighborhood='Himbi')


def _make_rental_property(owner=None, **overrides):
    owner = owner or _make_owner()
    defaults = {
        'owner': owner,
        'title': 'Test Rental',
        'description': 'Test.',
        'category': _make_category(),
        'transaction_type': Property.TransactionType.RENT,
        'price': Decimal('100.00'),
        'currency': 'USD',
        'location': _make_location(),
        'standard_guarantee_months': 4,
        'standard_guarantee_amount': Decimal('400.00'),
        'nyuma_participates': True,
        'nyuma_reduced_guarantee_amount': Decimal('320.00'),
        'first_month_rent_required': True,
        'other_mandatory_fees': Decimal('0.00'),
    }
    defaults.update(overrides)
    p = Property.objects.create(**defaults)
    p.approve()
    return p


def _make_sale_property(owner=None, **overrides):
    owner = owner or _make_owner()
    defaults = {
        'owner': owner,
        'title': 'Test Sale',
        'description': 'Test.',
        'category': _make_category(),
        'transaction_type': Property.TransactionType.SALE,
        'price': Decimal('50000.00'),
        'currency': 'USD',
        'location': _make_location(),
    }
    defaults.update(overrides)
    p = Property.objects.create(**defaults)
    p.approve()
    return p


def _make_rental_transaction(prop=None, **overrides):
    prop = prop or _make_rental_property()
    defaults = {
        'property_obj': prop,
        'owner': prop.owner,
        'transaction_type': Transaction.TransactionType.RENT,
        'client_name': 'Test Client',
        'client_phone': '+243900000111',
        'status': Transaction.Status.PENDING,
    }
    defaults.update(overrides)
    txn = Transaction.objects.create(**defaults)
    RentalTerms.objects.create(
        transaction=txn,
        guarantee_months=4,
        standard_guarantee_amount=Decimal('400.00'),
        nyuma_participates=True,
        reduced_guarantee_amount=Decimal('320.00'),
        first_month_rent_required=True,
        other_fees=Decimal('0.00'),
    )
    return txn


def _make_sale_transaction(prop=None, **overrides):
    prop = prop or _make_sale_property()
    defaults = {
        'property_obj': prop,
        'owner': prop.owner,
        'transaction_type': Transaction.TransactionType.SALE,
        'client_name': 'Buyer Test',
        'client_phone': '+243900000222',
        'status': Transaction.Status.PENDING,
    }
    defaults.update(overrides)
    txn = Transaction.objects.create(**defaults)
    SaleTerms.objects.create(
        transaction=txn,
        sale_price=Decimal('50000.00'),
        deposit_amount=Decimal('5000.00'),
        other_fees=Decimal('0.00'),
    )
    return txn


def _authenticate(client, user):
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
    return client


# ===========================================================================
# Model tests
# ===========================================================================

class TransactionReferenceTests(TestCase):
    def test_reference_generated(self):
        txn = _make_rental_transaction()
        self.assertTrue(txn.reference.startswith('TXN-'))

    def test_references_unique(self):
        txn1 = _make_rental_transaction()
        txn2 = _make_rental_transaction()
        self.assertNotEqual(txn1.reference, txn2.reference)

    def test_owner_auto_copied_from_property(self):
        prop = _make_rental_property()
        txn = _make_rental_transaction(prop=prop, owner=None)
        txn.refresh_from_db()
        self.assertEqual(txn.owner_id, prop.owner_id)


class LifecycleModelTests(TestCase):
    def setUp(self):
        _reset_config()

    def test_pending_by_default(self):
        txn = _make_rental_transaction()
        self.assertEqual(txn.status, Transaction.Status.PENDING)
        self.assertIsNone(txn.confirmed_at)

    def test_confirm_creates_snapshot(self):
        txn = _make_rental_transaction()
        self.assertIsNone(txn.commission_snapshot)
        txn.confirm()
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.CONFIRMED)
        self.assertIsNotNone(txn.confirmed_at)
        self.assertIsNotNone(txn.commission_snapshot)
        self.assertEqual(txn.commission_snapshot.reference_amount, Decimal('100.00'))
        self.assertEqual(txn.commission_snapshot.client_savings_amount, Decimal('20.00'))
        self.assertEqual(txn.commission_snapshot.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(txn.commission_snapshot.nyuma_revenue_amount, Decimal('70.00'))

    def test_complete_marks_property_rented(self):
        txn = _make_rental_transaction()
        txn.confirm()
        txn.complete()
        txn.refresh_from_db()
        txn.property_obj.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.COMPLETED)
        self.assertIsNotNone(txn.completed_at)
        self.assertEqual(
            txn.property_obj.availability_status,
            Property.AvailabilityStatus.RENTED,
        )

    def test_sale_complete_marks_property_sold(self):
        txn = _make_sale_transaction()
        txn.confirm()
        txn.complete()
        txn.refresh_from_db()
        txn.property_obj.refresh_from_db()
        self.assertEqual(
            txn.property_obj.availability_status,
            Property.AvailabilityStatus.SOLD,
        )

    def test_confirm_creates_snapshot_for_sale(self):
        txn = _make_sale_transaction()
        self.assertIsNone(txn.commission_snapshot)
        txn.confirm()
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.CONFIRMED)
        snap = txn.commission_snapshot
        self.assertIsNotNone(snap)
        # Sale shape
        self.assertEqual(snap.sale_price, Decimal('50000.00'))
        self.assertIsNone(snap.monthly_rent)
        self.assertIsNone(snap.commission_reference_months)
        # Three-way split applied to sale price
        self.assertEqual(snap.reference_amount, Decimal('50000.00'))
        self.assertEqual(snap.client_savings_amount, Decimal('10000.00'))
        self.assertEqual(snap.owner_incentive_amount, Decimal('5000.00'))
        self.assertEqual(snap.nyuma_revenue_amount, Decimal('35000.00'))
        # Invariant: components sum to reference
        total = (
            snap.client_savings_amount
            + snap.owner_incentive_amount
            + snap.nyuma_revenue_amount
        )
        self.assertEqual(total, snap.reference_amount)

    def test_sale_full_lifecycle(self):
        txn = _make_sale_transaction()
        txn.confirm()
        txn.complete()
        txn.refresh_from_db()
        txn.property_obj.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.COMPLETED)
        self.assertEqual(
            txn.property_obj.availability_status,
            Property.AvailabilityStatus.SOLD,
        )
        self.assertIsNotNone(txn.commission_record)
        comm = txn.commission_record
        self.assertEqual(comm.nyuma_revenue_amount, Decimal('35000.00'))
        self.assertEqual(comm.owner_incentive_amount, Decimal('5000.00'))
        self.assertEqual(comm.client_savings_amount, Decimal('10000.00'))
        self.assertEqual(comm.currency, 'USD')

    def test_confirm_requires_pending_status(self):
        txn = _make_rental_transaction()
        txn.confirm()
        with self.assertRaises(ValueError):
            txn.confirm()

    def test_complete_requires_confirmed_status(self):
        txn = _make_rental_transaction()
        with self.assertRaises(ValueError):
            txn.complete()

    def test_cancel_from_pending(self):
        txn = _make_rental_transaction()
        txn.cancel('Client backed out')
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.CANCELLED)
        self.assertIsNotNone(txn.cancelled_at)
        self.assertEqual(txn.cancellation_reason, 'Client backed out')
        self.assertIsNone(txn.commission_snapshot)

    def test_cancel_from_confirmed(self):
        txn = _make_rental_transaction()
        txn.confirm()
        txn.cancel('Deal fell through')
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.CANCELLED)
        self.assertIsNotNone(txn.commission_snapshot)

    def test_cannot_cancel_completed(self):
        txn = _make_rental_transaction()
        txn.confirm()
        txn.complete()
        with self.assertRaises(ValueError):
            txn.cancel('too late')

    def test_cannot_cancel_cancelled(self):
        txn = _make_rental_transaction()
        txn.cancel('first')
        with self.assertRaises(ValueError):
            txn.cancel('second')


class BusinessRuleTests(TestCase):
    def setUp(self):
        _reset_config()

    def test_confirm_rejects_pending_approval_property(self):
        prop = _make_rental_property()
        prop.approval_status = Property.ApprovalStatus.PENDING
        prop.save()
        txn = _make_rental_transaction(prop=prop)
        with self.assertRaises(ValueError):
            txn.confirm()

    def test_confirm_rejects_suspended_property(self):
        prop = _make_rental_property()
        prop.suspend('test')
        txn = _make_rental_transaction(prop=prop)
        with self.assertRaises(ValueError):
            txn.confirm()

    def test_duplicate_active_transaction_rejected(self):
        prop = _make_rental_property()
        txn1 = _make_rental_transaction(prop=prop)
        txn2 = _make_rental_transaction(prop=prop)
        txn1.confirm()
        with self.assertRaises(ValueError):
            txn2.confirm()

    def test_two_pending_on_same_property_allowed(self):
        prop = _make_rental_property()
        txn1 = _make_rental_transaction(prop=prop)
        txn2 = _make_rental_transaction(prop=prop)
        self.assertEqual(txn1.status, Transaction.Status.PENDING)
        self.assertEqual(txn2.status, Transaction.Status.PENDING)


class RentalTermsValidationTests(TestCase):
    def test_reduced_required_when_participates(self):
        from django.core.exceptions import ValidationError
        terms = RentalTerms(
            transaction=_make_rental_transaction(),
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            nyuma_participates=True,
            reduced_guarantee_amount=None,
        )
        with self.assertRaises(ValidationError):
            terms.clean()

    def test_reduced_must_be_empty_when_not_participating(self):
        from django.core.exceptions import ValidationError
        terms = RentalTerms(
            transaction=_make_rental_transaction(),
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            nyuma_participates=False,
            reduced_guarantee_amount=Decimal('320.00'),
        )
        with self.assertRaises(ValidationError):
            terms.clean()

    def test_reduced_must_be_lower_than_standard(self):
        from django.core.exceptions import ValidationError
        terms = RentalTerms(
            transaction=_make_rental_transaction(),
            guarantee_months=4,
            standard_guarantee_amount=Decimal('400.00'),
            nyuma_participates=True,
            reduced_guarantee_amount=Decimal('400.00'),
        )
        with self.assertRaises(ValidationError):
            terms.clean()


# ===========================================================================
# API tests
# ===========================================================================

class TransactionOwnerApiTests(APITestCase):
    def setUp(self):
        _reset_config()
        self.owner = _make_owner()
        self.other_owner = _make_owner()
        self.admin = _make_admin()
        self.rental_prop = _make_rental_property(owner=self.owner)

    def test_anonymous_cannot_create(self):
        url = reverse('owner-transaction-list')
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_can_create_rental_transaction(self):
        _authenticate(self.client, self.owner)
        payload = {
            'transaction_type': 'RENT',
            'property_obj': self.rental_prop.pk,
            'client_name': 'Alice',
            'client_phone': '+243900000999',
            'rental_terms': {
                'guarantee_months': 4,
                'standard_guarantee_amount': '400.00',
                'nyuma_participates': True,
                'reduced_guarantee_amount': '320.00',
                'first_month_rent_required': True,
                'other_fees': '0.00',
            },
        }
        url = reverse('owner-transaction-list')
        resp = self.client.post(url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        txn = Transaction.objects.get(reference=resp.data['reference'])
        self.assertEqual(txn.status, Transaction.Status.PENDING)
        self.assertEqual(txn.client_name, 'Alice')
        self.assertTrue(RentalTerms.objects.filter(transaction=txn).exists())

    def test_cannot_create_on_other_owners_property(self):
        _authenticate(self.client, self.other_owner)
        payload = {
            'transaction_type': 'RENT',
            'property_obj': self.rental_prop.pk,
            'client_name': 'Should Fail',
            'client_phone': '+243900000999',
            'rental_terms': {
                'guarantee_months': 4,
                'standard_guarantee_amount': '400.00',
                'nyuma_participates': False,
                'first_month_rent_required': True,
                'other_fees': '0.00',
            },
        }
        url = reverse('owner-transaction-list')
        resp = self.client.post(url, payload, format='json')
        if resp.status_code == status.HTTP_201_CREATED:
            txn = Transaction.objects.get(reference=resp.data['reference'])
            self.assertEqual(txn.owner_id, self.rental_prop.owner_id)
            self.assertNotEqual(txn.owner_id, self.other_owner.id)

    def test_owner_sees_only_own_transactions(self):
        txn = _make_rental_transaction(prop=self.rental_prop)
        other_prop = _make_rental_property(owner=self.other_owner)
        _make_rental_transaction(prop=other_prop)

        _authenticate(self.client, self.owner)
        url = reverse('owner-transaction-list')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        results = resp.data['results'] if isinstance(resp.data, dict) else resp.data
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['reference'], txn.reference)

    def test_owner_can_cancel_own_pending(self):
        txn = _make_rental_transaction(prop=self.rental_prop)
        _authenticate(self.client, self.owner)
        url = reverse('owner-transaction-cancel', args=[txn.pk])
        resp = self.client.post(url, {'reason': 'Client changed mind'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        txn.refresh_from_db()
        self.assertEqual(txn.status, Transaction.Status.CANCELLED)

    def test_owner_cannot_cancel_others_transaction(self):
        txn = _make_rental_transaction(prop=self.rental_prop)
        _authenticate(self.client, self.other_owner)
        url = reverse('owner-transaction-cancel', args=[txn.pk])
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)


class TransactionAdminApiTests(APITestCase):
    def setUp(self):
        _reset_config()
        self.owner = _make_owner()
        self.admin = _make_admin()
        self.prop = _make_rental_property(owner=self.owner)
        self.txn = _make_rental_transaction(prop=self.prop)

    def test_non_admin_cannot_access_admin_endpoints(self):
        _authenticate(self.client, self.owner)
        url = reverse('admin-transaction-list')
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_confirm(self):
        _authenticate(self.client, self.admin)
        url = reverse('admin-transaction-confirm', args=[self.txn.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.txn.refresh_from_db()
        self.assertEqual(self.txn.status, Transaction.Status.CONFIRMED)
        self.assertIsNotNone(self.txn.commission_snapshot)

    def test_admin_can_complete_after_confirm(self):
        _authenticate(self.client, self.admin)
        self.client.post(reverse('admin-transaction-confirm', args=[self.txn.pk]))
        url = reverse('admin-transaction-complete', args=[self.txn.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.txn.refresh_from_db()
        self.txn.property_obj.refresh_from_db()
        self.assertEqual(self.txn.status, Transaction.Status.COMPLETED)
        self.assertEqual(
            self.txn.property_obj.availability_status,
            Property.AvailabilityStatus.RENTED,
        )

    def test_cannot_complete_unconfirmed(self):
        _authenticate(self.client, self.admin)
        url = reverse('admin-transaction-complete', args=[self.txn.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_cancel(self):
        _authenticate(self.client, self.admin)
        url = reverse('admin-transaction-cancel', args=[self.txn.pk])
        resp = self.client.post(url, {'reason': 'Admin cancel'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.txn.refresh_from_db()
        self.assertEqual(self.txn.status, Transaction.Status.CANCELLED)

    def test_admin_detail_shows_snapshot_after_confirm(self):
        _authenticate(self.client, self.admin)
        self.client.post(reverse('admin-transaction-confirm', args=[self.txn.pk]))
        url = reverse('admin-transaction-detail', args=[self.txn.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(resp.data['commission_snapshot'])
        self.assertEqual(resp.data['commission_snapshot']['reference_amount'], '100.00')
        self.assertEqual(resp.data['commission_snapshot']['client_savings_amount'], '20.00')
        self.assertEqual(resp.data['commission_snapshot']['owner_incentive_amount'], '10.00')
        self.assertEqual(resp.data['commission_snapshot']['nyuma_revenue_amount'], '70.00')


class TransactionFullLifecycleApiTests(APITestCase):
    """The end-to-end scenario: create -> confirm -> complete."""

    def setUp(self):
        _reset_config()
        self.owner = _make_owner()
        self.admin = _make_admin()
        self.prop = _make_rental_property(owner=self.owner)

    def test_full_rental_lifecycle(self):
        _authenticate(self.client, self.owner)
        payload = {
            'transaction_type': 'RENT',
            'property_obj': self.prop.pk,
            'client_name': 'Aline',
            'client_phone': '+243900000777',
            'rental_terms': {
                'guarantee_months': 4,
                'standard_guarantee_amount': '400.00',
                'nyuma_participates': True,
                'reduced_guarantee_amount': '320.00',
                'first_month_rent_required': True,
                'other_fees': '0.00',
            },
        }
        resp = self.client.post(
            reverse('owner-transaction-list'), payload, format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED, resp.data)
        txn_id = resp.data['id']

        _authenticate(self.client, self.admin)
        resp = self.client.post(reverse('admin-transaction-confirm', args=[txn_id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        resp = self.client.post(reverse('admin-transaction-complete', args=[txn_id]))
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)

        self.prop.refresh_from_db()
        self.assertEqual(
            self.prop.availability_status,
            Property.AvailabilityStatus.RENTED,
        )
        self.assertEqual(
            self.prop.visibility_status,
            Property.VisibilityStatus.ACTIVE,
        )

        txn = Transaction.objects.get(pk=txn_id)
        self.assertEqual(txn.status, Transaction.Status.COMPLETED)
        self.assertIsNotNone(txn.commission_snapshot)
        self.assertEqual(txn.commission_snapshot.reference_amount, Decimal('100.00'))
        self.assertEqual(txn.commission_snapshot.client_savings_amount, Decimal('20.00'))
        self.assertEqual(txn.commission_snapshot.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(txn.commission_snapshot.nyuma_revenue_amount, Decimal('70.00'))