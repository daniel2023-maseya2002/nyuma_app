"""
Tests for the Nyuma custom user model and auth flow.

Run with: python manage.py test users
"""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

User = get_user_model()


class UserModelTests(APITestCase):
    def test_create_owner_defaults_to_pending(self):
        user = User.objects.create_user(email='owner1@example.com', password='Passw0rd!23')
        self.assertEqual(user.role, User.Role.OWNER)
        self.assertEqual(user.approval_status, User.ApprovalStatus.PENDING)
        self.assertFalse(user.can_manage_properties)

    def test_create_superuser_is_admin_approved(self):
        admin = User.objects.create_superuser(email='admin@example.com', password='Passw0rd!23')
        self.assertEqual(admin.role, User.Role.ADMIN)
        self.assertEqual(admin.approval_status, User.ApprovalStatus.APPROVED)
        self.assertTrue(admin.can_manage_properties)  # admin can manage
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)

    def test_suspend_and_reactivate(self):
        user = User.objects.create_user(email='owner2@example.com', password='Passw0rd!23')
        user.approve()
        self.assertTrue(user.can_manage_properties)
        user.suspend('Unpaid commission')
        self.assertTrue(user.is_suspended)
        self.assertFalse(user.can_manage_properties)
        user.reactivate()
        self.assertFalse(user.is_suspended)
        self.assertTrue(user.can_manage_properties)

    def test_username_auto_generated(self):
        user = User.objects.create_user(email='a.b@example.com', password='Passw0rd!23')
        self.assertTrue(user.username)
        self.assertNotEqual(user.username, '')


class AuthApiTests(APITestCase):
    register_url = reverse('auth:register')
    login_url = reverse('auth:login')
    refresh_url = reverse('auth:refresh')
    logout_url = reverse('auth:logout')
    me_url = reverse('users:user-me')
    change_pw_url = reverse('users:user-password-change')

    def _payload(self, email='newowner@example.com'):
        return {
            'email': email,
            'password': 'Str0ng!Pass#2026',
            'password_confirm': 'Str0ng!Pass#2026',
            'phone': '+243900000000',
            'whatsapp_number': '+243900000000',
            'preferred_language': 'fr',
            'bio': 'Owner in Goma.',
        }

    def test_register_creates_pending_owner(self):
        resp = self.client.post(self.register_url, self._payload(), format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email='newowner@example.com')
        self.assertEqual(user.role, User.Role.OWNER)
        self.assertEqual(user.approval_status, User.ApprovalStatus.PENDING)

    def test_register_rejects_password_mismatch(self):
        payload = self._payload()
        payload['password_confirm'] = 'different'
        resp = self.client.post(self.register_url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_cannot_register_as_admin(self):
        payload = self._payload('sneaky@example.com')
        payload['role'] = 'ADMIN'  # attempt to smuggle role
        resp = self.client.post(self.register_url, payload, format='json')
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        user = User.objects.get(email='sneaky@example.com')
        self.assertEqual(user.role, User.Role.OWNER)  # role ignored

    def test_login_success_returns_tokens_and_user(self):
        User.objects.create_user(email='owner@example.com', password='Passw0rd!23')
        resp = self.client.post(
            self.login_url,
            {'email': 'owner@example.com', 'password': 'Passw0rd!23'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertIn('access', resp.data)
        self.assertIn('refresh', resp.data)
        self.assertEqual(resp.data['user']['email'], 'owner@example.com')

    def test_suspended_owner_cannot_login(self):
        user = User.objects.create_user(email='susp@example.com', password='Passw0rd!23')
        user.suspend('Unpaid')
        resp = self.client.post(
            self.login_url,
            {'email': 'susp@example.com', 'password': 'Passw0rd!23'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_me_requires_authentication(self):
        resp = self.client.get(self.me_url)
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_current_user_when_authenticated(self):
        user = User.objects.create_user(email='me@example.com', password='Passw0rd!23')
        login = self.client.post(
            self.login_url,
            {'email': 'me@example.com', 'password': 'Passw0rd!23'},
            format='json',
        )
        access = login.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        resp = self.client.get(self.me_url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.data['email'], 'me@example.com')

    def test_logout_blacklists_refresh_token(self):
        User.objects.create_user(email='lo@example.com', password='Passw0rd!23')
        login = self.client.post(
            self.login_url,
            {'email': 'lo@example.com', 'password': 'Passw0rd!23'},
            format='json',
        )
        access, refresh = login.data['access'], login.data['refresh']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')
        resp = self.client.post(self.logout_url, {'refresh': refresh}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_204_NO_CONTENT)

        # Refresh token no longer valid
        self.client.credentials()
        resp = self.client.post(self.refresh_url, {'refresh': refresh}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_password_change_requires_current_password(self):
        User.objects.create_user(email='pc@example.com', password='Passw0rd!23')
        login = self.client.post(
            self.login_url,
            {'email': 'pc@example.com', 'password': 'Passw0rd!23'},
            format='json',
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
        resp = self.client.post(
            self.change_pw_url,
            {
                'current_password': 'WRONG',
                'new_password': 'N3w!Passw0rd',
                'new_password_confirm': 'N3w!Passw0rd',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

class AdminOwnerLifecycleTests(APITestCase):
    """Tests for /api/users/admin/ endpoints."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            email='admin-lc@example.com', password='Passw0rd!23',
        )
        self.owner_pending = User.objects.create_user(
            email='pending@example.com', password='Passw0rd!23',
        )
        self.owner_approved = User.objects.create_user(
            email='approved@example.com', password='Passw0rd!23',
        )
        self.owner_approved.approve()

    def _auth_admin(self):
        token = RefreshToken.for_user(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def _auth_owner(self):
        token = RefreshToken.for_user(self.owner_approved)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def test_anonymous_cannot_list(self):
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_cannot_list(self):
        self._auth_owner()
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_list_owners(self):
        self._auth_admin()
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        emails = {u['email'] for u in resp.data}
        self.assertIn('pending@example.com', emails)
        self.assertIn('approved@example.com', emails)

    def test_admin_can_filter_by_approval_status(self):
        self._auth_admin()
        resp = self.client.get(
            reverse('users-admin:owner-list'),
            {'approval_status': 'PENDING'},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        emails = {u['email'] for u in resp.data}
        self.assertIn('pending@example.com', emails)
        self.assertNotIn('approved@example.com', emails)

    def test_admin_can_approve_pending_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[self.owner_pending.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.owner_pending.refresh_from_db()
        self.assertEqual(
            self.owner_pending.approval_status,
            User.ApprovalStatus.APPROVED,
        )

    def test_approve_already_approved_returns_400(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_reject_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-reject', args=[self.owner_pending.pk])
        resp = self.client.post(url, {'reason': 'Invalid docs'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_pending.refresh_from_db()
        self.assertEqual(
            self.owner_pending.approval_status,
            User.ApprovalStatus.REJECTED,
        )

    def test_admin_can_suspend_approved_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-suspend', args=[self.owner_approved.pk])
        resp = self.client.post(url, {'reason': 'Unpaid fees'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_approved.refresh_from_db()
        self.assertTrue(self.owner_approved.is_suspended)
        self.assertEqual(self.owner_approved.suspension_reason, 'Unpaid fees')

    def test_suspend_already_suspended_returns_400(self):
        self._auth_admin()
        self.owner_approved.suspend('First suspension')
        url = reverse('users-admin:owner-suspend', args=[self.owner_approved.pk])
        resp = self.client.post(url, {'reason': 'Second'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_reactivate_owner(self):
        self._auth_admin()
        self.owner_approved.suspend('Temp')
        url = reverse('users-admin:owner-reactivate', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_approved.refresh_from_db()
        self.assertFalse(self.owner_approved.is_suspended)

    def test_reactivate_not_suspended_returns_400(self):
        self._auth_admin()
        url = reverse('users-admin:owner-reactivate', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_approve_nonexistent_returns_404(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[999999])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_approve_another_admin(self):
        other_admin = User.objects.create_superuser(
            email='other-admin@example.com', password='Passw0rd!23',
        )
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[other_admin.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

class AdminOwnerLifecycleTests(APITestCase):
    """Tests for /api/users/admin/ endpoints."""

    def setUp(self):
        self.admin = User.objects.create_superuser(
            email='admin-lc@example.com', password='Passw0rd!23',
        )
        self.owner_pending = User.objects.create_user(
            email='pending@example.com', password='Passw0rd!23',
        )
        self.owner_approved = User.objects.create_user(
            email='approved@example.com', password='Passw0rd!23',
        )
        self.owner_approved.approve()

    def _auth_admin(self):
        token = RefreshToken.for_user(self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def _auth_owner(self):
        token = RefreshToken.for_user(self.owner_approved)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token.access_token}')

    def test_anonymous_cannot_list(self):
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_owner_cannot_list(self):
        self._auth_owner()
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_admin_can_list_owners(self):
        self._auth_admin()
        resp = self.client.get(reverse('users-admin:owner-list'))
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        emails = {u['email'] for u in resp.data}
        self.assertIn('pending@example.com', emails)
        self.assertIn('approved@example.com', emails)

    def test_admin_can_filter_by_approval_status(self):
        self._auth_admin()
        resp = self.client.get(
            reverse('users-admin:owner-list'),
            {'approval_status': 'PENDING'},
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        emails = {u['email'] for u in resp.data}
        self.assertIn('pending@example.com', emails)
        self.assertNotIn('approved@example.com', emails)

    def test_admin_can_approve_pending_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[self.owner_pending.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK, resp.data)
        self.owner_pending.refresh_from_db()
        self.assertEqual(self.owner_pending.approval_status, User.ApprovalStatus.APPROVED)

    def test_approve_already_approved_returns_400(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_reject_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-reject', args=[self.owner_pending.pk])
        resp = self.client.post(url, {'reason': 'Invalid docs'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_pending.refresh_from_db()
        self.assertEqual(self.owner_pending.approval_status, User.ApprovalStatus.REJECTED)

    def test_admin_can_suspend_approved_owner(self):
        self._auth_admin()
        url = reverse('users-admin:owner-suspend', args=[self.owner_approved.pk])
        resp = self.client.post(url, {'reason': 'Unpaid fees'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_approved.refresh_from_db()
        self.assertTrue(self.owner_approved.is_suspended)
        self.assertEqual(self.owner_approved.suspension_reason, 'Unpaid fees')

    def test_suspend_already_suspended_returns_400(self):
        self._auth_admin()
        self.owner_approved.suspend('First')
        url = reverse('users-admin:owner-suspend', args=[self.owner_approved.pk])
        resp = self.client.post(url, {'reason': 'Second'}, format='json')
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_admin_can_reactivate_owner(self):
        self._auth_admin()
        self.owner_approved.suspend('Temp')
        url = reverse('users-admin:owner-reactivate', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.owner_approved.refresh_from_db()
        self.assertFalse(self.owner_approved.is_suspended)

    def test_reactivate_not_suspended_returns_400(self):
        self._auth_admin()
        url = reverse('users-admin:owner-reactivate', args=[self.owner_approved.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_approve_nonexistent_returns_404(self):
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[999999])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_approve_another_admin(self):
        other_admin = User.objects.create_superuser(
            email='other-admin@example.com', password='Passw0rd!23',
        )
        self._auth_admin()
        url = reverse('users-admin:owner-approve', args=[other_admin.pk])
        resp = self.client.post(url)
        self.assertEqual(resp.status_code, status.HTTP_404_NOT_FOUND)
