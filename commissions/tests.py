"""
Tests for the commissions app.

Covers:
  - create_from_transaction: lifecycle guards, snapshot requirement, due_date
  - Lifecycle transitions: mark_paid, mark_overdue, cancel
  - §16.9 preservation: config changes don't affect frozen amounts
  - The invariant: total_reference_amount == snapshot.reference_amount
  - Admin API surface (list, detail, mark-paid, mark-overdue, cancel, summary)
  - Owner API surface (read-only, own commissions only)

Run with: python manage.py test commissions -v 2
"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from properties.commission_config import CommissionConfig
from properties.models import Category, Location, Property
from transactions.models import RentalTerms, SaleTerms, Transaction
from users.models import User

from .models import Commission


# ===========================================================================
# Helpers
# ===========================================================================

def _reset_config(grace_days=30):
    CommissionConfig.objects.update_or_create(
        pk=1,
        defaults={
            'commission_reference_months': 1,
            'client_savings_pct': Decimal('20.00'),
            'owner_incentive_pct': Decimal('10.00'),
            'nyuma_revenue_pct': Decimal('70.00'),
            'default_guarantee_months': 4,
            'grace_days': grace_days,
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


def _make_completed_rental_txn(prop=None):
    prop = prop or _make_rental_property()
    txn = Transaction.objects.create(
        property_obj=prop,
        owner=prop.owner,
        transaction_type=Transaction.TransactionType.RENT,
        client_name='Renter',
        client_phone='+243900000111',
        status=Transaction.Status.PENDING,
    )
    RentalTerms.objects.create(
        transaction=txn,
        guarantee_months=4,
        standard_guarantee_amount=Decimal('400.00'),
        nyuma_participates=True,
        reduced_guarantee_amount=Decimal('320.00'),
        first_month_rent_required=True,
        other_fees=Decimal('0.00'),
    )
    txn.confirm()
    txn.complete()
    return txn


def _make_completed_sale_txn(prop=None):
    prop = prop or _make_sale_property()
    txn = Transaction.objects.create(
        property_obj=prop,
        owner=prop.owner,
        transaction_type=Transaction.TransactionType.SALE,
        client_name='Buyer',
        client_phone='+243900000222',
        status=Transaction.Status.PENDING,
    )
    SaleTerms.objects.create(
        transaction=txn,
        sale_price=Decimal('50000.00'),
        deposit_amount=Decimal('5000.00'),
        other_fees=Decimal('0.00'),
    )
    txn.confirm()
    txn.complete()
    return txn


def _auth(client, user):
    token = RefreshToken.for_user(user)
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
    return client


# ===========================================================================
# Factory tests
# ===========================================================================

class CommissionFactoryTests(TestCase):
    def setUp(self):
        _reset_config()

    def test_create_from_completed_rental(self):
        txn = _make_completed_rental_txn()
        self.assertIsNotNone(txn.commission_record)
        comm = txn.commission_record
        self.assertEqual(comm.transaction_id, txn.id)
        self.assertEqual(comm.owner_id, txn.owner_id)
        self.assertEqual(comm.nyuma_revenue_amount, Decimal('70.00'))
        self.assertEqual(comm.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(comm.client_savings_amount, Decimal('20.00'))
        self.assertEqual(comm.currency, 'USD')
        self.assertEqual(comm.status, Commission.Status.PENDING)

    def test_create_from_completed_sale(self):
        txn = _make_completed_sale_txn()
        comm = txn.commission_record
        self.assertIsNotNone(comm)
        self.assertEqual(comm.nyuma_revenue_amount, Decimal('35000.00'))
        self.assertEqual(comm.owner_incentive_amount, Decimal('5000.00'))
        self.assertEqual(comm.client_savings_amount, Decimal('10000.00'))

    def test_rejects_non_completed_transaction(self):
        prop = _make_rental_property()
        txn = Transaction.objects.create(
            property_obj=prop,
            owner=prop.owner,
            transaction_type=Transaction.TransactionType.RENT,
            client_name='X',
            client_phone='+243900000000',
            status=Transaction.Status.PENDING,
        )
        with self.assertRaises(ValueError):
            Commission.create_from_transaction(txn)

    def test_rejects_transaction_without_snapshot(self):
        prop = _make_rental_property()
        txn = Transaction.objects.create(
            property_obj=prop,
            owner=prop.owner,
            transaction_type=Transaction.TransactionType.RENT,
            client_name='X',
            client_phone='+243900000000',
            status=Transaction.Status.COMPLETED,
        )
        with self.assertRaises(ValueError):
            Commission.create_from_transaction(txn)

    def test_rejects_duplicate_commission(self):
        txn = _make_completed_rental_txn()
        with self.assertRaises(ValueError):
            Commission.create_from_transaction(txn)

    def test_due_date_derived_from_completed_at_plus_grace(self):
        _reset_config(grace_days=15)
        txn = _make_completed_rental_txn()
        comm = txn.commission_record
        expected_due = txn.completed_at.date() + timedelta(days=15)
        self.assertEqual(comm.due_date, expected_due)


# ===========================================================================
# Invariant — the 3 components must sum to reference_amount
# ===========================================================================

class CommissionInvariantTests(TestCase):
    def setUp(self):
        _reset_config()

    def test_rental_invariant(self):
        txn = _make_completed_rental_txn()
        comm = txn.commission_record
        self.assertEqual(
            comm.total_reference_amount,
            comm.snapshot.reference_amount,
        )

    def test_sale_invariant(self):
        txn = _make_completed_sale_txn()
        comm = txn.commission_record
        self.assertEqual(
            comm.total_reference_amount,
            comm.snapshot.reference_amount,
        )


# ===========================================================================
# §16.9 preservation — config change after commission creation
# ===========================================================================

class CommissionConfigPreservationTests(TestCase):
    def test_config_change_does_not_alter_existing_commission(self):
        _reset_config()
        txn = _make_completed_rental_txn()
        comm = txn.commission_record

        # Change config drastically
        config = CommissionConfig.load()
        config.client_savings_pct = Decimal('50.00')
        config.owner_incentive_pct = Decimal('25.00')
        config.nyuma_revenue_pct = Decimal('25.00')
        config.save()

        # Commission amounts unchanged
        comm.refresh_from_db()
        self.assertEqual(comm.nyuma_revenue_amount, Decimal('70.00'))
        self.assertEqual(comm.owner_incentive_amount, Decimal('10.00'))
        self.assertEqual(comm.client_savings_amount, Decimal('20.00'))

        # Snapshot unchanged
        comm.snapshot.refresh_from_db()
        self.assertEqual(comm.snapshot.client_savings_pct, Decimal('20.00'))
        self.assertEqual(comm.snapshot.owner_incentive_pct, Decimal('10.00'))
        self.assertEqual(comm.snapshot.nyuma_revenue_pct, Decimal('70.00'))


# ===========================================================================
# Lifecycle transitions — model level
# ===========================================================================

class CommissionLifecycleTests(TestCase):
    def setUp(self):
        _reset_config()
        self.txn = _make_completed_rental_txn()
        self.comm = self.txn.commission_record

    def test_mark_paid_from_pending(self):
        self.comm.mark_paid(
            payment_reference='RCPT-001',
            payment_method='Airtel Money',
            payment_notes='Paid on time',
        )
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.PAID)
        self.assertIsNotNone(self.comm.paid_at)
        self.assertEqual(self.comm.payment_reference, 'RCPT-001')
        self.assertEqual(self.comm.payment_method, 'Airtel Money')

    def test_mark_paid_from_overdue(self):
        self.comm.mark_overdue()
        self.comm.mark_paid(payment_reference='RCPT-002')
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.PAID)

    def test_cannot_mark_paid_twice(self):
        self.comm.mark_paid()
        with self.assertRaises(ValueError):
            self.comm.mark_paid()

    def test_cannot_mark_paid_cancelled(self):
        self.comm.cancel('Voided')
        with self.assertRaises(ValueError):
            self.comm.mark_paid()

    def test_mark_overdue_only_from_pending(self):
        self.comm.mark_overdue()
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.OVERDUE)
        # Cannot mark overdue twice
        with self.assertRaises(ValueError):
            self.comm.mark_overdue()

    def test_cannot_mark_overdue_paid(self):
        self.comm.mark_paid()
        with self.assertRaises(ValueError):
            self.comm.mark_overdue()

    def test_cancel_from_pending(self):
        self.comm.cancel('Admin voided')
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.CANCELLED)
        self.assertIsNotNone(self.comm.cancelled_at)
        self.assertEqual(self.comm.cancellation_reason, 'Admin voided')

    def test_cancel_from_overdue(self):
        self.comm.mark_overdue()
        self.comm.cancel('Still cancelled')
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.CANCELLED)

    def test_cannot_cancel_paid(self):
        self.comm.mark_paid()
        with self.assertRaises(ValueError):
            self.comm.cancel()

    def test_cannot_cancel_cancelled(self):
        self.comm.cancel('first')
        with self.assertRaises(ValueError):
            self.comm.cancel('second')

    def test_is_outstanding(self):
        self.assertTrue(self.comm.is_outstanding)
        self.comm.mark_paid()
        self.comm.refresh_from_db()
        self.assertFalse(self.comm.is_outstanding)

    def test_is_outstanding_overdue(self):
        self.comm.mark_overdue()
        self.comm.refresh_from_db()
        self.assertTrue(self.comm.is_outstanding)


# ===========================================================================
# Admin API
# ===========================================================================

class CommissionAdminApiTests(APITestCase):
    def setUp(self):
        _reset_config()
        self.admin = _make_admin()
        self.owner = _make_owner()
        self.txn = _make_completed_rental_txn(prop=_make_rental_property(owner=self.owner))
        self.comm = self.txn.commission_record

    def test_non_admin_cannot_access(self):
        _auth(self.client, self.owner)
        resp = self.client.get(reverse('admin-commission-list'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_anonymous_cannot_access(self):
        resp = self.client.get(reverse('admin-commission-list'))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_admin_can_list(self):
        _auth(self.client, self.admin)
        resp = self.client.get(reverse('admin-commission-list'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['count'], 1)

    def test_admin_can_filter_by_status(self):
        _auth(self.client, self.admin)
        # Create a second commission in PAID state
        txn2 = _make_completed_rental_txn()
        txn2.commission_record.mark_paid()

        resp = self.client.get(reverse('admin-commission-list'), {'status': 'PENDING'})
        self.assertEqual(resp.data['count'], 1)
        self.assertEqual(resp.data['results'][0]['status'], 'PENDING')

        resp = self.client.get(reverse('admin-commission-list'), {'status': 'PAID'})
        self.assertEqual(resp.data['count'], 1)
        self.assertEqual(resp.data['results'][0]['status'], 'PAID')

    def test_admin_can_mark_paid(self):
        _auth(self.client, self.admin)
        url = reverse('admin-commission-mark-paid', args=[self.comm.pk])
        resp = self.client.post(
            url,
            {'payment_reference': 'RCPT-X', 'payment_method': 'Cash'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.PAID)
        self.assertEqual(self.comm.payment_reference, 'RCPT-X')

    def test_mark_paid_on_paid_returns_400(self):
        self.comm.mark_paid()
        _auth(self.client, self.admin)
        url = reverse('admin-commission-mark-paid', args=[self.comm.pk])
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_mark_overdue(self):
        _auth(self.client, self.admin)
        url = reverse('admin-commission-mark-overdue', args=[self.comm.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.OVERDUE)

    def test_admin_can_cancel(self):
        _auth(self.client, self.admin)
        url = reverse('admin-commission-cancel', args=[self.comm.pk])
        resp = self.client.post(url, {'reason': 'Voided by admin'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.CANCELLED)

    def test_admin_summary(self):
        _auth(self.client, self.admin)
        # Add a paid commission
        txn2 = _make_completed_rental_txn()
        txn2.commission_record.mark_paid()

        resp = self.client.get(reverse('admin-commission-summary'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['total_commissions'], 2)
        statuses = {row['status']: row for row in resp.data['by_status']}
        self.assertIn('PENDING', statuses)
        self.assertIn('PAID', statuses)


# ===========================================================================
# Owner API
# ===========================================================================

class CommissionOwnerApiTests(APITestCase):
    def setUp(self):
        _reset_config()
        self.owner = _make_owner()
        self.other_owner = _make_owner()
        self.admin = _make_admin()

        prop1 = _make_rental_property(owner=self.owner)
        self.txn1 = _make_completed_rental_txn(prop=prop1)
        self.comm1 = self.txn1.commission_record

        prop2 = _make_rental_property(owner=self.other_owner)
        self.txn2 = _make_completed_rental_txn(prop=prop2)
        self.comm2 = self.txn2.commission_record

    def test_anonymous_cannot_access(self):
        resp = self.client.get(reverse('owner-commission-list'))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_sees_only_own_commissions(self):
        _auth(self.client, self.owner)
        resp = self.client.get(reverse('owner-commission-list'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['count'], 1)
        self.assertEqual(resp.data['results'][0]['id'], self.comm1.id)

    def test_owner_cannot_view_other_owners_commission_detail(self):
        _auth(self.client, self.owner)
        url = reverse('owner-commission-detail', args=[self.comm2.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_owner_can_view_own_commission_detail(self):
        _auth(self.client, self.owner)
        url = reverse('owner-commission-detail', args=[self.comm1.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['status'], 'PENDING')
        self.assertIn('snapshot', resp.data)

    def test_owner_cannot_use_admin_actions(self):
        _auth(self.client, self.owner)
        url = reverse('admin-commission-mark-paid', args=[self.comm1.pk])
        resp = self.client.post(url, {}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

class CommissionSweepOverdueTests(APITestCase):
    """Tests for POST /api/commissions/admin/sweep-overdue/."""

    def setUp(self):
        _reset_config()
        self.admin = _make_admin()
        self.owner = _make_owner()
        self.txn = _make_completed_rental_txn(prop=_make_rental_property(owner=self.owner))
        self.comm = self.txn.commission_record

    def _auth_admin(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def test_sweep_flips_past_due_pending_to_overdue(self):
        from datetime import timedelta
        from django.utils import timezone
        self.comm.due_date = timezone.now().date() - timedelta(days=1)
        self.comm.save(update_fields=['due_date'])

        self._auth_admin()
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['updated'], 1)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.OVERDUE)

    def test_sweep_ignores_future_due(self):
        self._auth_admin()
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['updated'], 0)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.PENDING)

    def test_sweep_is_idempotent(self):
        from datetime import timedelta
        from django.utils import timezone
        self.comm.due_date = timezone.now().date() - timedelta(days=1)
        self.comm.save(update_fields=['due_date'])

        self._auth_admin()
        resp1 = self.client.post(reverse('admin-commission-sweep-overdue'))
        resp2 = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp1.data['updated'], 1)
        self.assertEqual(resp2.data['updated'], 0)

    def test_sweep_requires_admin(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.owner)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

class CommissionSweepOverdueTests(APITestCase):
    """Tests for POST /api/commissions/admin/sweep-overdue/."""

    def setUp(self):
        _reset_config()
        self.admin = _make_admin()
        self.owner = _make_owner()
        self.txn = _make_completed_rental_txn(prop=_make_rental_property(owner=self.owner))
        self.comm = self.txn.commission_record

    def _auth_admin(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def test_sweep_flips_past_due_pending_to_overdue(self):
        from datetime import timedelta
        from django.utils import timezone
        self.comm.due_date = timezone.now().date() - timedelta(days=1)
        self.comm.save(update_fields=['due_date'])
        self._auth_admin()
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['updated'], 1)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.OVERDUE)

    def test_sweep_ignores_future_due(self):
        self._auth_admin()
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['updated'], 0)
        self.comm.refresh_from_db()
        self.assertEqual(self.comm.status, Commission.Status.PENDING)

    def test_sweep_is_idempotent(self):
        from datetime import timedelta
        from django.utils import timezone
        self.comm.due_date = timezone.now().date() - timedelta(days=1)
        self.comm.save(update_fields=['due_date'])
        self._auth_admin()
        resp1 = self.client.post(reverse('admin-commission-sweep-overdue'))
        resp2 = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp1.data['updated'], 1)
        self.assertEqual(resp2.data['updated'], 0)

    def test_sweep_requires_admin(self):
        from rest_framework_simplejwt.tokens import RefreshToken
        token = RefreshToken.for_user(self.owner)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')
        resp = self.client.post(reverse('admin-commission-sweep-overdue'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
