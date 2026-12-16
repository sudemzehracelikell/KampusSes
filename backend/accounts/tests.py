from datetime import timedelta
from django.utils.crypto import get_random_string
from django.utils import timezone
from rest_framework.authtoken.models import Token
import importlib
import os
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from accounts.models import Role, User
from config import settings as settings_module


class EmailDomainSettingTests(SimpleTestCase):
    """FR-01: .env dosyasında satır olmasa da alan adı kuralı açık gelir."""

    def _load_settings(self, **env):
        base = {k: v for k, v in os.environ.items() if k != "ALLOWED_EMAIL_DOMAINS"}
        base.update(env)
        # .env dosyası okunmaz; yalnızca verilen ortam değişkenleri kullanılır.
        with mock.patch.dict(os.environ, base, clear=True), mock.patch("dotenv.load_dotenv"):
            return importlib.reload(settings_module).ALLOWED_EMAIL_DOMAINS

    def tearDown(self):
        importlib.reload(settings_module)

    def test_default_is_university_domain_when_env_line_missing(self):
        self.assertEqual(self._load_settings(), ["istun.edu.tr"])

    def test_empty_value_turns_rule_off_only_in_development(self):
        self.assertEqual(self._load_settings(ALLOWED_EMAIL_DOMAINS="", DEBUG="True"), [])
        # Yayında (DEBUG=False) boş değer kuralı kapatmaz.
        production = self._load_settings(ALLOWED_EMAIL_DOMAINS="  ", DEBUG="False", SECRET_KEY="x")
        self.assertEqual(production, ["istun.edu.tr"])

    def test_env_value_overrides_default_and_is_lowercased(self):
        self.assertEqual(self._load_settings(ALLOWED_EMAIL_DOMAINS="A.edu.tr, b.EDU.tr"), ["a.edu.tr", "b.edu.tr"])



# Testler .env'deki alan adı ayarından bağımsız çalışır; alan adı kuralı kendi testinde ayrıca açılır.
@override_settings(ALLOWED_EMAIL_DOMAINS=[])
class AuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.password = get_random_string(24)
        self.user = User.objects.create_user(username="ayse", email="ayse@test.edu", password=self.password)

    def test_password_is_hashed(self):
        self.assertNotEqual(self.user.password, self.password)
        self.assertTrue(self.user.password.startswith("pbkdf2_"))

    def test_register_creates_student_and_never_returns_password(self):
        res = self.client.post(
            "/api/auth/register/",
            {
                "username": "mehmet",
                "email": "Mehmet@Test.edu",
                "password": "Baska.Parola9",  # pragma: allowlist secret
                "role": "ADMIN",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 201)
        self.assertNotIn("password", res.data)
        user = User.objects.get(email="mehmet@test.edu")
        self.assertEqual(user.role, Role.STUDENT)  # Kayıtta rol seçilemez.

    def test_register_rejects_weak_password_and_duplicate_email(self):
        weak = self.client.post(
            "/api/auth/register/", {"username": "x", "email": "x@test.edu", "password": "12345678"}, format="json"
        )
        self.assertEqual(weak.status_code, 400)
        dup = self.client.post(
            "/api/auth/register/",
            {"username": "y", "email": "AYSE@test.edu", "password": self.password},
            format="json",
        )
        self.assertEqual(dup.status_code, 400)

    @override_settings(ALLOWED_EMAIL_DOMAINS=["istun.edu.tr"])
    def test_register_enforces_university_domain(self):
        res = self.client.post(
            "/api/auth/register/", {"username": "z", "email": "z@gmail.com", "password": self.password}, format="json"
        )
        self.assertEqual(res.status_code, 400)
        self.assertIn("email", res.data)
        # FR-01: Üniversite adresiyle kayıt kabul edilir.
        ok = self.client.post(
            "/api/auth/register/",
            {
                "username": "zeynep",
                "email": "zeynep@istun.edu.tr",
                "password": self.password,
            },
            format="json",
        )
        self.assertEqual(ok.status_code, 201)

    @override_settings(ALLOWED_EMAIL_DOMAINS=["ISTUN.EDU.TR"])
    def test_domain_check_ignores_letter_case(self):
        res = self.client.post(
            "/api/auth/register/",
            {"username": "ali", "email": "Ali@Istun.Edu.Tr", "password": "Guclu.Parola4"},  # pragma: allowlist secret
            format="json",
        )
        self.assertEqual(res.status_code, 201)

    def test_login_returns_token_and_generic_error(self):
        ok = self.client.post(
            "/api/auth/login/", {"email": "ayse@test.edu", "password": self.password}, format="json"
        )
        self.assertEqual(ok.status_code, 200)
        self.assertIn("token", ok.data)
        self.assertNotIn("password", ok.data["user"])
        bad = self.client.post("/api/auth/login/", {"email": "ayse@test.edu", "password": "yanlis"}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.data["detail"], "E-posta veya parola hatalı.")

    def test_login_rate_limit_per_ip(self):
        url = "/api/auth/login/"
        for _ in range(20):
            self.assertEqual(self.client.post(url, {}, format="json").status_code, 400)
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 429)
        other = self.client.post(url, {}, format="json", REMOTE_ADDR="192.0.2.1")
        self.assertEqual(other.status_code, 400)

    def test_login_locks_after_five_failures(self):
        wrong = {"email": "ayse@test.edu", "password": "yanlis"}  # pragma: allowlist secret
        right = {"email": "ayse@test.edu", "password": self.password}
        for _ in range(5):
            self.client.post("/api/auth/login/", wrong, format="json")
        res = self.client.post("/api/auth/login/", right, format="json")
        self.assertEqual(res.status_code, 429)

    @override_settings(TOKEN_TTL_HOURS=24)
    def test_token_expiry_and_login(self):
        token = Token.objects.create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)
        Token.objects.filter(pk=token.pk).update(created=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        data = {"email": "ayse@test.edu", "password": self.password}
        res = self.client.post("/api/auth/login/", data, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertNotEqual(res.data["token"], token.key)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {res.data['token']}")
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 200)

    def test_me_requires_token(self):
        self.assertEqual(self.client.get("/api/auth/me/").status_code, 401)
        self.client.force_authenticate(self.user)
        self.assertEqual(self.client.get("/api/auth/me/").data["email"], "ayse@test.edu")


class UserManagementTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.admin = User.objects.create_user(username="admin", email="admin@test.edu", password="x", role=Role.ADMIN)
        self.student = User.objects.create_user(username="ogr", email="ogr@test.edu", password="x")

    def test_student_cannot_list_or_change_users(self):
        self.client.force_authenticate(self.student)
        self.assertEqual(self.client.get("/api/users/").status_code, 403)
        res = self.client.patch(f"/api/users/{self.student.pk}/", {"role": "ADMIN"}, format="json")
        self.assertEqual(res.status_code, 403)
        self.student.refresh_from_db()
        self.assertEqual(self.student.role, Role.STUDENT)

    def test_anonymous_cannot_list_users(self):
        self.assertEqual(self.client.get("/api/users/").status_code, 401)

    def test_admin_changes_role_but_not_own(self):
        self.client.force_authenticate(self.admin)
        res = self.client.patch(f"/api/users/{self.student.pk}/", {"role": "UNIT_MANAGER"}, format="json")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["role"], "UNIT_MANAGER")
        own = self.client.patch(f"/api/users/{self.admin.pk}/", {"role": "STUDENT"}, format="json")
        self.assertEqual(own.status_code, 400)

    def test_user_list_has_no_passwords(self):
        self.client.force_authenticate(self.admin)
        res = self.client.get("/api/users/")
        self.assertTrue(all("password" not in u for u in res.data))
