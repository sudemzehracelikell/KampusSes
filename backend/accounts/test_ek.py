"""Ek beyaz kutu testleri (TC-01, TC-11): çıkış, kendi hesabını silememe, rol güncelleme serileştiricisi."""
from django.test import TestCase
from rest_framework.test import APIClient

from accounts.models import Role, User
from accounts.views import UserViewSet
from accounts.serializers import RoleUpdateSerializer


class LogoutTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        User.objects.create_user(username="ogr", email="ogr@test.edu", password="Gizli-Parola-123")

    def login(self):
        creds = {"email": "ogr@test.edu", "password": "Gizli-Parola-123"}
        res = self.client.post("/api/auth/login/", creds, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        return res.data["token"]

    def test_logout_invalidates_token(self):
        token = self.login()
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 204)
        # Aynı token artık geçersiz (FR-02).
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)

    def test_logout_requires_login(self):
        self.assertEqual(self.client.post("/api/auth/logout/").status_code, 401)


class AdminUserDeleteTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username="adm", email="adm@test.edu", password="x", role=Role.ADMIN)
        self.student = User.objects.create_user(username="ogr", email="ogr@test.edu", password="x")

    def test_admin_cannot_delete_own_account(self):
        self.client.force_authenticate(self.admin)
        res = self.client.delete(f"/api/users/{self.admin.pk}/")
        self.assertEqual(res.status_code, 400)
        self.assertTrue(User.objects.filter(pk=self.admin.pk).exists())

    def test_admin_can_delete_another_user(self):
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.client.delete(f"/api/users/{self.student.pk}/").status_code, 204)
        self.assertFalse(User.objects.filter(pk=self.student.pk).exists())

    def test_student_cannot_delete_users(self):
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.delete(f"/api/users/{self.admin.pk}/").status_code, 403)


class UserViewSetSerializerTests(TestCase):
    def test_partial_update_uses_role_serializer_other_actions_use_user_serializer(self):
        view = UserViewSet()
        view.action = "partial_update"
        self.assertIs(view.get_serializer_class(), RoleUpdateSerializer)
        view.action = "list"
        self.assertIsNot(view.get_serializer_class(), RoleUpdateSerializer)
